"""Coordinator for the VanMoof SA5 integration."""

from __future__ import annotations
import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import VanMoofApiClient, VanMoofApiError
from .ble import VanMoofBikeBleClient, VanMoofBleError
from .const import (
    CONF_ENVIRONMENT_TEST,
    CONF_POLL_INTERVAL,
    CONF_TOPIC_SCAN,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    READING_MAX_AGE_SECONDS,
    STORAGE_VERSION,
    UPDATE_TIMEOUT_SECONDS,
    WAKE_TIMEOUT_SECONDS,
)
from .models import BikeState, VanMoofBike

_LOGGER = logging.getLogger(__name__)


def _fresh(readings: dict) -> dict:
    """Return the readings that are still young enough to show."""
    limit = dt_util.utcnow() - timedelta(seconds=READING_MAX_AGE_SECONDS)
    return {key: item for key, item in readings.items() if item[1] >= limit}


def storage_key(entry_id: str) -> str:
    """Return the name of the file holding the saved sensor values."""
    return f"{DOMAIN}.{entry_id}"


def _dump_states(states: dict[str, BikeState]) -> dict:
    """Make the values worth keeping safe to write as JSON."""
    return {
        bike_id: {
            "last_seen": state.last_seen.isoformat(),
            "readings": {
                key: [value, when.isoformat()]
                for key, (value, when) in state.readings.items()
            },
        }
        for bike_id, state in states.items()
        if state.last_seen
    }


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
        self._store: Store = Store(hass, STORAGE_VERSION, storage_key(entry.entry_id))
        self._wake_next = False
        # One BLE session at a time, also when a press overlaps a poll.
        self._ble_lock = asyncio.Lock()

    async def async_restore(self) -> None:
        """Bring back recent sensor values after a restart or reload."""
        try:
            saved = await self._store.async_load() or {}
            for bike_id, item in saved.items():
                last_seen = dt_util.parse_datetime(item["last_seen"])
                if bike_id not in self.api.bikes or not self._recently_seen(last_seen):
                    continue
                readings = {
                    key: (value, dt_util.parse_datetime(when))
                    for key, (value, when) in item["readings"].items()
                }
                self.data.states[bike_id] = BikeState(
                    available=False,
                    in_range=False,
                    last_seen=last_seen,
                    readings=_fresh(readings),
                )
        except Exception:  # noqa: BLE001 - old values are never worth a failed setup
            _LOGGER.warning("Could not restore saved bike values", exc_info=True)

    def _recently_seen(self, last_seen: datetime | None) -> bool:
        """Return True if the bike has missed at most one poll."""
        if last_seen is None:
            return False
        interval = self.entry.options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL)
        return dt_util.utcnow() - last_seen <= timedelta(seconds=2 * interval)

    async def _async_update_data(self) -> VanMoofCoordinatorData:
        try:
            await self.api.async_ensure_certificates(list(self.api.bikes.values()))
        except VanMoofApiError as err:
            if "401" in str(err) or "403" in str(err):
                raise ConfigEntryAuthFailed(str(err)) from err
            raise UpdateFailed(str(err)) from err

        wake, self._wake_next = self._wake_next, False
        timeout = WAKE_TIMEOUT_SECONDS if wake else UPDATE_TIMEOUT_SECONDS
        try:
            async with self._ble_lock:
                states = await asyncio.wait_for(
                    self._async_fetch_all_states(wake=wake), timeout=timeout
                )
        except asyncio.TimeoutError as err:
            raise UpdateFailed(
                f"Timed out after {timeout}s waiting for bike BLE updates"
            ) from err

        self.hass.async_create_task(self._async_persist_entry())
        await self._store.async_save(_dump_states(states))
        return VanMoofCoordinatorData(bikes=dict(self.api.bikes), states=states)

    async def _async_fetch_all_states(self, wake: bool = False) -> dict[str, BikeState]:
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
                    environment_test=self.entry.options.get(
                        CONF_ENVIRONMENT_TEST, False
                    ),
                    wake=wake,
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
                    # A bike that left may come back colder: drop old values,
                    # but not because of a single missed advertisement.
                    readings=(
                        _fresh(previous_state.readings)
                        if previous_state
                        and (
                            not out_of_range
                            or self._recently_seen(previous_state.last_seen)
                        )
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

    async def async_wake_and_read(self) -> None:
        """Unlock (wakes the bike) and listen longer for the environment sensors."""
        self._wake_next = True
        # Runs up to a few minutes; do not keep the button press waiting.
        self.hass.async_create_task(self.async_refresh())
