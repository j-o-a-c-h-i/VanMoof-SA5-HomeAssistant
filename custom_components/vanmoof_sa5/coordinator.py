"""Coordinator for the VanMoof SA5 integration."""

from __future__ import annotations
import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import VanMoofApiClient, VanMoofApiError
from .ble import VanMoofBikeBleClient, VanMoofBleError
from .const import (
    CONF_POLL_INTERVAL,
    CONF_TOPIC_SCAN,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    READING_MAX_AGE_SECONDS,
    UPDATE_TIMEOUT_SECONDS,
)
from .models import BikeState, VanMoofBike

_LOGGER = logging.getLogger(__name__)


def _fresh(readings: dict) -> dict:
    """Return the readings that are still young enough to show."""
    limit = dt_util.utcnow() - timedelta(seconds=READING_MAX_AGE_SECONDS)
    return {key: item for key, item in readings.items() if item[1] >= limit}


@dataclass(slots=True)
class VanMoofCoordinatorData:
    """Coordinator payload."""

    bikes: dict[str, VanMoofBike]
    states: dict[str, BikeState]


class VanMoofDataUpdateCoordinator(DataUpdateCoordinator[VanMoofCoordinatorData]):
    """Coordinator that refreshes bikes sequentially over BLE."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: VanMoofApiClient,
    ) -> None:
        self.entry = entry
        self.api = api
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
            ),
        )
        # Entities need bikes to exist immediately at setup time; BLE state is
        # filled in by the first background refresh once it completes.
        self.data = VanMoofCoordinatorData(bikes=dict(api.bikes), states={})

    async def _async_update_data(self) -> VanMoofCoordinatorData:
        try:
            await self.api.async_ensure_certificates(list(self.api.bikes.values()))
        except VanMoofApiError as err:
            if "401" in str(err) or "403" in str(err):
                raise ConfigEntryAuthFailed(str(err)) from err
            raise UpdateFailed(str(err)) from err

        try:
            states = await asyncio.wait_for(
                self._async_fetch_all_states(), timeout=UPDATE_TIMEOUT_SECONDS
            )
        except asyncio.TimeoutError as err:
            raise UpdateFailed(
                f"Timed out after {UPDATE_TIMEOUT_SECONDS}s waiting for bike BLE updates"
            ) from err

        self.hass.async_create_task(self._async_persist_entry())
        return VanMoofCoordinatorData(bikes=dict(self.api.bikes), states=states)

    async def _async_fetch_all_states(self) -> dict[str, BikeState]:
        states: dict[str, BikeState] = {}
        for bike in self.api.bikes.values():
            previous_state = None
            if self.data:
                previous_state = self.data.states.get(bike.unique_id)
            try:
                state, address = await VanMoofBikeBleClient(
                    self.hass,
                    bike,
                    topic_scan=self.entry.options.get(CONF_TOPIC_SCAN, False),
                ).async_fetch_state()
                if address and bike.ble_address != address:
                    bike.ble_address = address
                state.last_seen = dt_util.utcnow()
                # Keep earlier answers: many topics are only sent on change.
                if previous_state:
                    state.probe = {**previous_state.probe, **state.probe}
                    state.readings = {
                        **_fresh(previous_state.readings),
                        **state.readings,
                    }
                states[bike.unique_id] = state
            except VanMoofBleError as err:
                _LOGGER.warning(
                    "VanMoof BLE update failed for %s: %s", bike.frame_number, err
                )
                out_of_range = "No nearby VanMoof BLE advertisements were found" in str(err)
                states[bike.unique_id] = BikeState(
                    available=False,
                    in_range=False,
                    power_level=previous_state.power_level if previous_state else None,
                    light_mode=previous_state.light_mode if previous_state else None,
                    speed_limit=previous_state.speed_limit if previous_state else None,
                    connection_state="out_of_range" if out_of_range else "error",
                    last_seen=previous_state.last_seen if previous_state else None,
                    errors=str(err),
                    probe=previous_state.probe if previous_state else {},
                    # A bike that left may come back colder: drop old values.
                    readings=(
                        previous_state.readings
                        if previous_state and not out_of_range
                        else {}
                    ),
                )
        return states

    async def _async_persist_entry(self) -> None:
        new_data = self.api.export_entry_data()
        if new_data != self.entry.data:
            self.hass.config_entries.async_update_entry(self.entry, data=new_data)

    async def async_manual_refresh(self) -> None:
        """Run an immediate refresh."""
        await self.async_request_refresh()
