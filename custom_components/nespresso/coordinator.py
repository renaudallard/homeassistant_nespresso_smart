# Copyright (c) 2026, Renaud Allard <renaud@allard.it>
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions are met:
#
# 1. Redistributions of source code must retain the above copyright notice,
#    this list of conditions and the following disclaimer.
# 2. Redistributions in binary form must reproduce the above copyright notice,
#    this list of conditions and the following disclaimer in the documentation
#    and/or other materials provided with the distribution.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
# AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
# IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
# ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE
# LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
# CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
# SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
# INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
# CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
# ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.

"""Data update coordinator for Nespresso BLE machines."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bleak import BleakClient, BleakError
from bleak_retry_connector import establish_connection
from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .ble.parsing import (
    decode_ble_string,
    parse_barista_machine_info,
    parse_barista_machine_params,
    parse_barista_status,
    parse_caps_counter,
    parse_error_information,
    parse_expert_lever,
    parse_expert_status,
    parse_general_user_settings,
    parse_profile_version,
    parse_venus_advertisement,
    parse_vertuo_wifi_status,
    parse_vertuonext_machine_info,
    parse_vertuonext_status,
    parse_vmini_asset_versions,
    parse_vmini_fota_status,
    parse_vmini_status,
)
from .ble.protocol import (
    _authenticate,
    _read,
    _write,
    async_configure_wifi,
    async_scan_wifi,
    generate_auth_key,
    get_protocol,
    link_is_plain,
    needs_encryption,
    read_error_hint,
    remember_encryption,
)
from .ble.recipe import parse_recipe_info
from .const import (
    AUTH_CHARS,
    BARISTA_CHAR_STATUS,
    COMMAND_RESPONSE_WAIT,
    COUNTER_SAVE_DELAY,
    COUNTER_STORAGE_VERSION,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    VERTUO_CHAR_ERROR_INFO,
    VERTUO_CHAR_MACHINE_PARAMS,
    VERTUO_CHAR_STATUS,
    VMINI_CHAR_SHADOW_DATA,
    WATCH_MAX_EVENTS,
    WATCH_SAMPLE_PAUSE,
    MachineFamily,
)
from .models import (
    NespressoMachineData,
    RawMachineData,
    counts_as_brew,
    machine_triggers,
)

if TYPE_CHECKING:
    # Only an annotation needs it, and the tests stub bleak as a bare module.
    from bleak.backends.device import BLEDevice

_LOGGER = logging.getLogger(__name__)

_VERSION = json.loads((Path(__file__).parent / "manifest.json").read_text()).get(
    "version", "unknown"
)


# Fields a status parse can refresh on an existing dataset, per family. The
# notification and the advertisement carry the same MachineStatus bytes as the
# poll, so every field the poll takes from those bytes belongs here: one left
# out would hold its polled value until the next poll while the state beside it
# moved, which is what the Barista heater flag did for a long time.
_COMMON_STATUS_FIELDS: tuple[str, ...] = ("machine_state", "error_present")
_VERTUO_STATUS_FIELDS: tuple[str, ...] = (
    "water_tank_empty",
    "cleaning_needed",
    "descaling_needed",
    "capsule_container_full",
    "brewing_unit_closed",
    "milk_frother_running",
    "milk_unit_state",
    "led_signaling",
    "cup_length_prog",
)
_BARISTA_STATUS_FIELDS: tuple[str, ...] = (
    "motor_running",
    "induction_heating",
    "setup_complete",
)
_VMINI_STATUS_FIELDS: tuple[str, ...] = (
    "error_code_text",
    "descaling_needed",
    "water_hardness",
    "shadow_data",
)
# A Vertuo Up that has slept since before Home Assistant started: asleep, and
# nothing else known.
_ASLEEP_STUB = NespressoMachineData(
    machine_state="asleep",
    error_present=False,
    firmware_version=None,
    hardware_version=None,
    serial_number=None,
)

# The field each slot of the Vertuo error information feeds, by its index.
_ERROR_SLOT_FIELDS: dict[int, str] = {0: "error_code", 1: "error_list_code"}

_STATUS_FIELDS: dict[MachineFamily, tuple[str, ...]] = {
    MachineFamily.BARISTA: _COMMON_STATUS_FIELDS + _BARISTA_STATUS_FIELDS,
    MachineFamily.VERTUO_NEXT: _COMMON_STATUS_FIELDS + _VERTUO_STATUS_FIELDS,
    MachineFamily.VMINI: _COMMON_STATUS_FIELDS + _VMINI_STATUS_FIELDS,
}


class _Unloaded(UpdateFailed):
    """The entry unloaded while a poll was on its way to the machine."""

    def __init__(self) -> None:
        super().__init__("The entry has been unloaded")


async def _stop_listening(client: BleakClient, uuids: list[str]) -> None:
    """Drop the subscriptions a command or a watch made on a link it keeps."""
    for uuid in uuids:
        try:
            await client.stop_notify(uuid)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Cannot stop listening on %s: %s", uuid, err)


async def _close(client: BleakClient) -> None:
    """Disconnect a link that is being given up.

    bleak can raise here, a TimeoutError after ten seconds on BlueZ, and a
    raise would replace the error or the result the caller is returning.
    """
    try:
        await client.disconnect()
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("Error disconnecting from %s: %s", client.address, err)


def counter_store(hass: HomeAssistant, address: str) -> Store:
    """Return the store holding the brew counters for one machine."""
    return Store(hass, COUNTER_STORAGE_VERSION, f"{DOMAIN}.counters.{address}")


class NespressoCoordinator(DataUpdateCoordinator[NespressoMachineData]):
    """Coordinator that connects to a Nespresso machine via BLE and reads status."""

    # Stays None until the first successful refresh, so every read guards it.
    data: NespressoMachineData | None

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        family: MachineFamily,
        scan_interval: int = DEFAULT_SCAN_INTERVAL,
        persistent: bool = False,
        send_tx_level: bool = True,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"Nespresso {address}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.address = address
        self.family = family
        # Set by async_setup_entry from the BLE name, as the app's ExpertModule does.
        self.is_expert = False
        self.persistent = persistent
        # Whether onboarding sends the TX level request. See CONF_SEND_TX_LEVEL.
        self.send_tx_level = send_tx_level
        self.auth_key: str | None = None
        # What the last command write did, for diagnostics. A brew that goes
        # unanswered is only evidence once it is known whether the machine
        # could have answered at all.
        self.last_command: dict[str, Any] | None = None
        self.last_watch: dict[str, Any] | None = None
        # Pairing state as last seen in an advertisement. Kept apart from
        # self.data because it is at its most useful before the first
        # successful poll, when there is no data at all.
        self.pairing_key_state: str | None = None
        self.brew_type: str = "espresso"
        self.brew_temperature: str = "medium"
        self._keep_connection = False
        self._ble_lock = asyncio.Lock()
        # Set once the entry unloads. A poll started from async_request_refresh
        # is not the entry's task, so the unload does not cancel it, and it
        # must neither keep its link nor publish, count or save when it ends.
        self._closed = False

        # Brew counters. Persisted separately from the config entry so a
        # reload does not reset them.
        self.brew_total = 0
        self.brews_since_descaling = 0
        self.last_descaling: float | None = None
        # Last machine state actually read, baseline for brew counting. Kept
        # across "unknown" reads so a brew running through a read gap is not
        # counted twice, and a brew started inside one is not missed.
        self._brew_track_baseline: str | None = None
        # Whether the poll in progress applied the status it read.
        self._status_polled = False
        # Whether the Expert notified its lever during the poll in progress.
        self._lever_notified = False
        # The error fields notified since the poll in progress read them.
        self._errors_notified: set[str] = set()
        # What the persistent link subscribed to, which leaves out anything
        # the machine refused.
        self._held_subscriptions: set[str] = set()
        self.descaling_capsules = 0
        self.descaling_days = 0
        self._counter_store = counter_store(hass, address)
        # Whether the store already says this machine wants an encrypted link.
        self._encryption_saved = False
        # Whether async_load_counters ran. Until it has, the counters are the
        # defaults, and writing them would wipe the ones on disk.
        self._counters_loaded = False
        self._client: BleakClient | None = None
        self._status_uuid = self._get_status_uuid()
        # Schema of the VMini device shadow, cached from the last full read
        # so shadow notifications can be decoded without reading the header.
        self._vmini_shadow_schema: str | None = None
        self._device_id: str | None = None

    def set_device_id(self, device_id: str) -> None:
        """Set the HA device ID for event firing."""
        self._device_id = device_id

    def _fire_triggers(
        self, old: NespressoMachineData | None, new: NespressoMachineData
    ) -> None:
        """Fire bus events for the device triggers an update sets off.

        No baseline means no triggers: the first dataset after a restart or a
        reload describes a machine that may have been in that state for hours.
        A Vertuo Up asleep since before the restart is no baseline either, but
        one that fell asleep while we watched is, so the first brew after it
        wakes still fires brewing_started.
        """
        if self._device_id is None or old is None or old is _ASLEEP_STUB:
            return
        triggers = machine_triggers(old, new)
        if not triggers:
            return
        _LOGGER.debug(
            "Update %s -> %s fires %s", old.machine_state, new.machine_state, triggers
        )
        for trigger_type in triggers:
            self.hass.bus.async_fire(
                f"{DOMAIN}_state_change",
                {
                    "device_id": self._device_id,
                    "type": trigger_type,
                    "old_state": old.machine_state,
                    "new_state": new.machine_state,
                },
            )

    def _get_status_uuid(self) -> str | None:
        """Return the status characteristic UUID for GATT notifications."""
        if self.family == MachineFamily.BARISTA:
            return BARISTA_CHAR_STATUS
        if self.family == MachineFamily.VERTUO_NEXT:
            return VERTUO_CHAR_STATUS
        if self.family == MachineFamily.VMINI:
            return VMINI_CHAR_SHADOW_DATA
        return None

    async def async_shutdown(self) -> None:
        """Stop taking updates, write the counters and drop the link.

        Home Assistant runs this on an unload and after a failed setup alike.
        The counters are written now, in place of any delayed write still
        pending: a reload reads the store before that write would land, and
        after a removal it would bring the file back. Nothing is saved after
        this. The timers stop before the disconnect, so none starts a poll
        while it runs, which can take ten seconds on BlueZ.
        """
        self._closed = True
        await super().async_shutdown()
        if self._counters_loaded:
            await self._counter_store.async_save(self._counters())
        await self._disconnect()

    async def _disconnect(self) -> None:
        """Disconnect the persistent BLE client if connected."""
        client = self._client
        self._client = None  # Clear reference first to prevent re-entry
        if client is not None:
            await _close(client)

    def _on_status_notification(self, _sender: object, data: bytearray) -> None:
        """Handle BLE GATT notification for status changes.

        bleak calls this on the event loop, from inside its own callback, so
        the update is scheduled to run after it rather than in it.
        """
        _LOGGER.debug("BLE notification received: %s (len=%d)", data.hex(), len(data))
        self.hass.loop.call_soon_threadsafe(self._handle_status_update, bytes(data))

    def _on_params_notification(self, _sender: object, data: bytearray) -> None:
        """Handle a notification of the Expert's params, which hold its lever."""
        _LOGGER.debug("BLE params notification received: %s", data.hex())
        self.hass.loop.call_soon_threadsafe(self._handle_params_update, bytes(data))

    def _handle_params_update(self, data: bytes) -> None:
        """Apply the lever an Expert notified."""
        current = self.data
        if current is None:
            return
        try:
            closed = parse_expert_lever(data)
        except ValueError as err:
            _LOGGER.debug("Failed to parse params %s: %s", data.hex(), err)
            return
        self._lever_notified = True
        self._async_publish(current, replace(current, brewing_unit_closed=closed))

    def _on_error_notification(self, _sender: object, data: bytearray) -> None:
        """Handle a notification of the Vertuo error information."""
        _LOGGER.debug("BLE error notification received: %s", data.hex())
        self.hass.loop.call_soon_threadsafe(self._handle_error_update, bytes(data))

    def _handle_error_update(self, data: bytes) -> None:
        """Apply a notified error to the field of the slot it is for."""
        current = self.data
        if current is None:
            return
        try:
            err = parse_error_information(data)
        except ValueError as exc:
            _LOGGER.debug("Failed to parse error %s: %s", data.hex(), exc)
            return
        field = _ERROR_SLOT_FIELDS.get(err["error_selection_index"])
        if field is None:
            return
        self._errors_notified.add(field)
        change: dict[str, Any] = {field: err["error_code"]}
        self._async_publish(current, replace(current, **change))

    def _on_polled_error(self, index: int) -> None:
        """Note the poll read an error slot, newer than any notified before.

        index is the slot the read answered with, not the one selected.
        """
        field = _ERROR_SLOT_FIELDS.get(index)
        if field is not None:
            self._errors_notified.discard(field)

    def _notify_handlers(self) -> dict[str, Callable[[object, bytearray], None]]:
        """The characteristics a persistent link listens on, and their handlers.

        The Expert's lever is not in its status but in its params, and the app
        listens on both. The app also listens on the Vertuo error information,
        and an error shorter than the poll interval is only seen that way.
        """
        handlers: dict[str, Callable[[object, bytearray], None]] = {}
        if self._status_uuid:
            handlers[self._status_uuid] = self._on_status_notification
        if self.is_expert:
            handlers[VERTUO_CHAR_MACHINE_PARAMS] = self._on_params_notification
        if self.family == MachineFamily.VERTUO_NEXT:
            handlers[VERTUO_CHAR_ERROR_INFO] = self._on_error_notification
        return handlers

    def _note_pairing_key_state(self, status: dict[str, object]) -> None:
        """Record the pairing state an advertisement carries, and log changes.

        A machine that will not accept our auth token refuses every connected
        read, so this is the only place its pairing state stays visible. The
        advertisement carries it whether or not the machine talks to us.
        """
        state = status.get("pairing_key_state")
        if not isinstance(state, str) or state == self.pairing_key_state:
            return
        self.pairing_key_state = state
        _LOGGER.debug("Pairing key state for %s is now %s", self.address, state)

    def _status_fields(self, status: dict[str, object]) -> dict[str, Any]:
        """Pick the fields of a status parse that apply to this family."""
        keys = _STATUS_FIELDS.get(self.family, _COMMON_STATUS_FIELDS)
        return {key: status[key] for key in keys if key in status}

    def _parse_status(self, data: bytes) -> dict[str, object] | None:
        """Decode a status payload, or None if this family has no parser.

        The notification path and the watch record both come through here so
        the choice of parser is made in one place.
        """
        try:
            if self.family == MachineFamily.BARISTA:
                return parse_barista_status(data)
            if self.family == MachineFamily.VERTUO_NEXT:
                if self.is_expert:
                    # The lever is not in these bytes, so it is left out.
                    return parse_expert_status(data)
                return parse_vertuonext_status(data)
            if self.family == MachineFamily.VMINI:
                # Bytes after the value's terminator are not part of it.
                text = decode_ble_string(data)
                return parse_vmini_status(self._vmini_shadow_schema, text) or None
        except (ValueError, IndexError) as err:
            _LOGGER.debug("Failed to parse status %s: %s", data.hex(), err)
        return None

    def _handle_status_update(self, data: bytes) -> bool:
        """Apply a status payload, returning whether it was applied."""
        current = self.data
        status = self._parse_status(data)
        if current is None or status is None:
            return False
        self._async_publish(current, replace(current, **self._status_fields(status)))
        return True

    def _on_polled_status(self, data: bytes) -> None:
        """Apply the status a poll read, before its other reads.

        Those take a few seconds with debug logging, and a notification or
        an advertisement landing meanwhile is newer than what the poll read.
        Applied at the end, the poll's status would put the older state back
        for a whole poll interval, and a machine put back into a brew it had
        left would count that brew again. Applied now, both are seen in the
        order they happened.
        """
        self._status_polled = self._handle_status_update(data)

    def _device(self) -> BLEDevice:
        """The machine as the Bluetooth stack last saw it."""
        device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if device is None:
            raise BleakError("Machine not found")
        return device

    async def _async_connected(self) -> BleakClient:
        """Connect and authenticate, for a one-shot operation.

        The caller holds _ble_lock, owns the client and must disconnect it.
        Kept separate from the poll, which manages its own connection lifetime
        and generates the auth key on its way through.

        Two failures earn one more try after a pause. "Operation already in
        progress" is the adapter still tearing down the poll's connection, and
        "connection abort" is usually a stale bond on a factory reset machine,
        which the README covers when the retry does not help either.
        """
        if self._closed:
            # A write or a watch queued on the lock when the entry unloaded.
            raise BleakError("The entry has been unloaded")
        device = self._device()
        try:
            client = await establish_connection(
                BleakClient, device, self.address, max_attempts=2
            )
        except (BleakError, TimeoutError) as err:
            text = str(err).lower()
            if "already in progress" not in text and "connection abort" not in text:
                raise
            _LOGGER.info(
                "Connecting to %s failed with %s, retrying after a delay",
                self.address,
                err,
            )
            await asyncio.sleep(3)
            if self._closed:
                raise BleakError("The entry has been unloaded")
            client = await establish_connection(
                BleakClient, self._device(), self.address, max_attempts=2
            )
        try:
            if self._closed:
                # The entry went while the connect was under way, and the
                # auth below could onboard its token.
                raise BleakError("The entry has been unloaded")
            if self.auth_key and not await _authenticate(
                client,
                self.auth_key,
                self.family,
                self.send_tx_level,
                self._unloaded,
            ):
                raise BleakError("Machine did not accept the auth token")
        except BaseException:
            await _close(client)
            raise
        return client

    def _held_link(self) -> BleakClient | None:
        """The link a persistent connection or a brew holds open, if it is up.

        The link itself is asked, since a persistent client stays set after
        the machine drops it.
        """
        client = self._client
        if client is not None and client.is_connected:
            return client
        return None

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[BleakClient]:
        """One connected, authenticated session, held under the BLE lock.

        A held link is used as it stands and left open. A second connect
        would not find the machine once the Bluetooth cache has dropped it,
        and before that it would share the held link, so closing it would
        close both.
        """
        async with self._ble_lock:
            if (held := self._held_link()) is not None:
                _LOGGER.debug("Reusing the open link to %s", self.address)
                yield held
                return
            client = await self._async_connected()
            try:
                yield client
            finally:
                await _close(client)

    async def async_scan_wifi(self) -> list[dict[str, object]]:
        """Return the WiFi networks the machine can see."""
        if self.family is not MachineFamily.VERTUO_NEXT:
            raise BleakError("WiFi setup is only supported on Vertuo machines")
        async with self._session() as client:
            return await async_scan_wifi(client)

    async def async_configure_wifi(
        self,
        market: str,
        ssid: str,
        password: str,
        security_type: int,
        connection_index: int,
    ) -> None:
        """Put the machine on a WiFi network, then refresh so the status shows."""
        if self.family is not MachineFamily.VERTUO_NEXT:
            raise BleakError("WiFi setup is only supported on Vertuo machines")
        async with self._session() as client:
            await async_configure_wifi(
                client, market, ssid, password, security_type, connection_index
            )

        # The machine takes a while to join, so the first refresh usually shows
        # connecting rather than connected. The poll cycle catches up.
        await self.async_request_refresh()

    async def async_write_char(self, char_uuid: str, data: bytes) -> None:
        """Write one characteristic on a fresh authenticated session."""
        async with self._session() as client:
            await _write(client, char_uuid, data)
            _LOGGER.debug("Write %s: %s", char_uuid, data.hex())

    @staticmethod
    def _notifiable_chars(client: BleakClient) -> list[str]:
        """Every characteristic the machine will push values on."""
        return [
            char.uuid
            for service in client.services
            for char in service.characteristics
            if "notify" in char.properties
        ]

    async def _read_hex(self, client: BleakClient) -> str | None:
        """Read the status characteristic, or None if that is not possible."""
        if self._status_uuid is None:
            return None
        try:
            return bytes(await _read(client, self._status_uuid)).hex()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Status read failed: %s", err)
            return None

    async def _acquire_client(self) -> tuple[BleakClient, bool]:
        """Return a connected, authenticated client, and whether we own it.

        The caller must hold _ble_lock and must disconnect the client if it
        owns it. A persistent connection is reused as it stands, since the poll
        that opened it has already authenticated on that session.
        """
        if (client := self._held_link()) is not None:
            _LOGGER.debug("Reusing persistent connection for command")
            return client, False

        # The poll that ran for this command disconnected as it finished, and
        # BlueZ wants a moment between a disconnect and the next connect to the
        # same address. Without it the connect came back "Operation already in
        # progress".
        await asyncio.sleep(2)
        return await self._async_connected(), True

    async def async_send_command(
        self,
        cmd_uuid: str,
        rsp_uuid: str,
        data: bytes,
        probe: bool = False,
    ) -> bytes | None:
        """Send a command once and wait for the response notification.

        Reuses the persistent connection if available (same session as
        the poll that authenticated and read status). Falls back to a
        new connection otherwise.

        Probing listens on every characteristic that can notify rather than
        only the one the answer is expected on, which costs a subscription per
        characteristic and is why it is not the default. It is what the
        send_command action uses, where the question is what the machine does
        rather than whether a known command worked.
        """
        async with self._ble_lock:
            client, own_client = await self._acquire_client()
            # Undone in the finally too. On a held link nothing else would,
            # and a refused write would leave every subscription in place.
            listening: list[str] = []

            try:
                response: bytearray | None = None
                notifications: dict[str, str] = {}

                def handler(uuid: str) -> Callable[[object, bytearray], None]:
                    def on_notify(_sender: object, rsp_data: bytearray) -> None:
                        nonlocal response
                        notifications[uuid] = bytes(rsp_data).hex()
                        if uuid == rsp_uuid:
                            response = rsp_data
                        _LOGGER.debug(
                            "Notification from %s on %s: %s",
                            self.address,
                            uuid,
                            rsp_data.hex(),
                        )

                    return on_notify

                cmd_char = client.services.get_characteristic(cmd_uuid)
                rsp_char = client.services.get_characteristic(rsp_uuid)
                record: dict[str, Any] = {
                    "request": data.hex(),
                    "command_characteristic": cmd_uuid,
                    "command_properties": sorted(cmd_char.properties)
                    if cmd_char
                    else None,
                    "response_characteristic": rsp_uuid,
                    "response_properties": sorted(rsp_char.properties)
                    if rsp_char
                    else None,
                    "subscribed": False,
                    "listening": listening,
                    "write": None,
                    "waited_seconds": 0.0,
                    "notifications": notifications,
                    "response": None,
                    "status_before": None,
                    "status_after": None,
                    "status_changed": None,
                }
                self.last_command = record

                # Subscribe wherever the machine will let us. Listening only on
                # the response characteristic assumes the answer arrives where
                # the app expects it, and a machine that answers somewhere else
                # would look exactly like one that says nothing.
                #
                # A characteristic without notify used to raise here and lose
                # the write with it. The write is the more interesting half:
                # whether it is accepted says something even when nothing can
                # come back.
                targets = [rsp_uuid] if not probe else self._notifiable_chars(client)
                # A persistent connection already listens on the status
                # characteristic, the errors and an Expert's params. Subscribing
                # again would take the handler over and unsubscribing
                # afterwards would leave the poll deaf.
                if not own_client and self.persistent:
                    held = self._held_subscriptions
                    targets = [uuid for uuid in targets if uuid not in held]
                for uuid in targets:
                    char = client.services.get_characteristic(uuid)
                    if char is None or "notify" not in char.properties:
                        continue
                    try:
                        await client.start_notify(uuid, handler(uuid))
                        listening.append(uuid)
                    except Exception as err:  # noqa: BLE001
                        _LOGGER.debug("Cannot listen on %s: %s", uuid, err)
                record["subscribed"] = rsp_uuid in listening
                if not record["subscribed"]:
                    _LOGGER.debug(
                        "%s cannot notify on %s, sending the command anyway",
                        self.address,
                        rsp_uuid,
                    )

                # What the machine was doing before the command, so that a
                # machine which acts on it without answering still says so.
                record["status_before"] = await self._read_hex(client)

                # Written once. The write is a request, so the machine has
                # acknowledged it by the time this returns, and a command that
                # makes coffee must not go out again because the answer was
                # slow. A Pop and a Creatista take the frame and say nothing,
                # and a machine that did the same but acted on it would have
                # been asked three times over.
                started = time.monotonic()
                try:
                    await _write(client, cmd_uuid, data)
                    record["write"] = "accepted"
                except Exception as err:
                    record["write"] = f"refused: {err}"
                    record["waited_seconds"] = round(time.monotonic() - started, 1)
                    _LOGGER.debug("Command write to %s failed: %s", cmd_uuid, err)
                    raise
                _LOGGER.debug("Command written: %s", data.hex())
                if record["subscribed"]:
                    for _ in range(COMMAND_RESPONSE_WAIT):
                        if response is not None:
                            break
                        await asyncio.sleep(1)
                record["waited_seconds"] = round(time.monotonic() - started, 1)

                await _stop_listening(client, listening)
                listening = []

                record["status_after"] = await self._read_hex(client)
                if record["status_before"] and record["status_after"]:
                    record["status_changed"] = (
                        record["status_before"] != record["status_after"]
                    )
                _LOGGER.debug("Command record for %s: %s", self.address, record)

                if response is None:
                    return None
                record["response"] = bytes(response).hex()
                return bytes(response)
            finally:
                if own_client:
                    await _close(client)
                else:
                    await _stop_listening(client, listening)

    async def async_watch(self, seconds: float) -> dict[str, Any]:
        """Record everything the machine says and shows for a while.

        The poll reads the machine once a minute, which is longer than a brew
        or a frothing cycle, so anything interesting is over before the next
        one. This holds the connection open instead and reads every readable
        characteristic in a loop, recording only the values that move, with
        every notification timestamped beside them.

        It is the tool for the characteristics the official app never mentions:
        they all read as zeros while the machine is idle, so the only way to
        learn what they are is to watch them while someone uses the machine.
        """
        async with self._ble_lock:
            client, own_client = await self._acquire_client()
            # Covers the subscriptions too: a cancel during one of them would
            # otherwise leave a link this opened behind.
            listening: list[str] = []
            try:
                started = time.monotonic()
                record: dict[str, Any] = {
                    "seconds": seconds,
                    "samples": 0,
                    "characteristics": {},
                    "changes": [],
                    "notifications": [],
                    "truncated": False,
                }
                self.last_watch = record

                def stamp() -> float:
                    return round(time.monotonic() - started, 1)

                def note(bucket: str, entry: dict[str, Any]) -> None:
                    if len(record[bucket]) >= WATCH_MAX_EVENTS:
                        record["truncated"] = True
                        return
                    record[bucket].append(entry)

                def status_of(uuid: str, raw: bytes) -> dict[str, Any]:
                    """Decoded status to merge into an entry, empty for the rest.

                    Only the status characteristic gets this. Every capture so far
                    has had its status bytes read out by hand before anyone could
                    say what the machine was doing at that second.
                    """
                    if uuid != self._status_uuid:
                        return {}
                    status = self._parse_status(raw)
                    return {"decoded": status} if status is not None else {}

                held = self._notify_handlers()

                def handler(uuid: str) -> Callable[[object, bytearray], None]:
                    def on_notify(_sender: object, data: bytearray) -> None:
                        raw = bytes(data)
                        value = raw.hex()
                        note(
                            "notifications",
                            {"at": stamp(), "uuid": uuid, "value": value}
                            | status_of(uuid, raw),
                        )
                        _LOGGER.debug("Watch %s notified %s", uuid, value)
                        # The poll waits on _ble_lock for the whole watch, so
                        # without this the entities keep the values they had when
                        # it started and whoever is standing at the machine using
                        # it sees nothing move. In persistent mode the poll owns
                        # these subscriptions and is already fed, and the loop
                        # below leaves them alone.
                        on_held = held.get(uuid)
                        if on_held is not None:
                            on_held(_sender, data)

                    return on_notify

                readable: list[str] = []
                for service in client.services:
                    for char in service.characteristics:
                        record["characteristics"][char.uuid] = {
                            "service": service.uuid,
                            "properties": ",".join(sorted(char.properties)),
                        }
                        if (
                            "read" in char.properties
                            and char.uuid.lower() not in AUTH_CHARS
                        ):
                            readable.append(char.uuid)

                for uuid in self._notifiable_chars(client):
                    # The poll owns these subscriptions in persistent mode. Taking
                    # one over and handing it back would leave the poll deaf.
                    if (
                        not own_client
                        and self.persistent
                        and uuid in self._held_subscriptions
                    ):
                        continue
                    try:
                        await client.start_notify(uuid, handler(uuid))
                        listening.append(uuid)
                    except Exception as err:  # noqa: BLE001
                        _LOGGER.debug("Watch cannot listen on %s: %s", uuid, err)
                record["listening"] = listening

                previous: dict[str, str] = {}
                while time.monotonic() - started < seconds:
                    if self._closed:
                        record["ended_early"] = "the integration unloaded"
                        break
                    if not client.is_connected:
                        record["ended_early"] = "the machine dropped the link"
                        _LOGGER.debug("Watch ended early, link gone")
                        break
                    record["samples"] += 1
                    for uuid in readable:
                        try:
                            raw = bytes(await _read(client, uuid))
                        except Exception as err:  # noqa: BLE001
                            _LOGGER.debug("Watch read of %s failed: %s", uuid, err)
                            continue
                        value = raw.hex()
                        was = previous.get(uuid)
                        previous[uuid] = value
                        if was is None:
                            record["characteristics"][uuid]["initial"] = value
                            record["characteristics"][uuid].update(status_of(uuid, raw))
                        elif was != value:
                            note(
                                "changes",
                                {
                                    "at": stamp(),
                                    "uuid": uuid,
                                    "was": was,
                                    "now": value,
                                }
                                | status_of(uuid, raw),
                            )
                            _LOGGER.debug("Watch %s %s -> %s", uuid, was, value)
                        if time.monotonic() - started >= seconds:
                            break
                    # Always yield, even when nothing was readable. Without
                    # this the loop is a spin that never gives the event loop
                    # back, and it would also hammer the machine.
                    await asyncio.sleep(WATCH_SAMPLE_PAUSE)
            finally:
                await _stop_listening(client, listening)
                if own_client:
                    await _close(client)

            record["elapsed_seconds"] = stamp()
            _LOGGER.debug(
                "Watch on %s: %d samples, %d changes, %d notifications",
                self.address,
                record["samples"],
                len(record["changes"]),
                len(record["notifications"]),
            )
            return record

    def keep_connection(self) -> None:
        """Ask the next poll to leave its connection open.

        The brew button sets this before it waits on the machine, so the poll
        that ends the wait leaves a connected, authenticated session behind and
        the command goes out on it, sparing a connect and a pairing request
        while someone stands at the machine. A press with nothing to wait for
        gets a fresh session from _async_connected, authenticated the same way.
        The button releases this in a finally.
        """
        self._keep_connection = True

    @property
    def asleep(self) -> bool:
        """Whether the data says a Vertuo Up is asleep.

        That counts as a successful update, so it is the one state in which a
        machine that comes back would otherwise wait for the next poll.
        """
        return self.data is not None and self.data.machine_state == "asleep"

    @property
    def closed(self) -> bool:
        """Whether the entry this coordinator served has unloaded."""
        return self._closed

    def _unloaded(self) -> bool:
        """The same, as the stop check _authenticate takes."""
        return self._closed

    @property
    def is_connected(self) -> bool:
        """Whether a connection is being held open right now.

        The link is asked, since a persistent client stays set after the
        machine drops it.
        """
        return self._held_link() is not None

    async def async_release_kept_connection(self) -> None:
        """Release the temporary connection kept for brew.

        Under the lock, or a poll reading over that link would lose it
        halfway through.
        """
        self._keep_connection = False
        if not self.persistent:
            async with self._ble_lock:
                await self._disconnect()

    async def async_load_counters(
        self, descaling_capsules: int, descaling_days: int
    ) -> None:
        """Restore brew counters from disk. Call once before the first refresh."""
        self.descaling_capsules = descaling_capsules
        self.descaling_days = descaling_days
        # Raises on a read error other than a corrupt file, and then the
        # defaults must not be written over the counters on disk.
        stored = await self._counter_store.async_load()
        self._counters_loaded = True
        if stored:
            self.brew_total = stored.get("brew_total", 0)
            self.brews_since_descaling = stored.get("brews_since_descaling", 0)
            self.last_descaling = stored.get("last_descaling")
            self._brew_track_baseline = stored.get("machine_state")
            if stored.get("needs_encryption"):
                remember_encryption(self.address)
                self._encryption_saved = True
        if self.last_descaling is None:
            # No reference point yet, so start the clock now. Otherwise the
            # time half of the schedule could never trigger.
            self.last_descaling = time.time()
            self._async_save_counters()

    @property
    def days_since_descaling(self) -> int | None:
        """Whole days since the descaling counter was last reset."""
        if self.last_descaling is None:
            return None
        return max(0, int((time.time() - self.last_descaling) / 86400))

    @property
    def brews_until_descaling(self) -> int:
        """Brews remaining before the capsule half of the schedule is due."""
        return max(0, self.descaling_capsules - self.brews_since_descaling)

    @property
    def days_until_descaling(self) -> int | None:
        """Days remaining before the time half of the schedule is due."""
        days = self.days_since_descaling
        if days is None:
            return None
        return max(0, self.descaling_days - days)

    @callback
    def async_reset_descaling(self) -> None:
        """Clear the descaling counter and restart its clock."""
        self.brews_since_descaling = 0
        self.last_descaling = time.time()
        self._async_save_counters()
        self.async_update_listeners()

    def _asleep_dataset(self) -> NespressoMachineData:
        """Return a dataset marking the machine as asleep.

        A Vertuo Up has no off switch: it stops advertising when it dozes,
        so vanishing from Bluetooth means asleep rather than broken. Entities
        stay available on the last known dataset, or on a bare stub when the
        restart happened while the machine was already asleep.
        """
        if self.data is None:
            return _ASLEEP_STUB
        if self.data.machine_state == "asleep":
            return self.data
        return replace(self.data, machine_state="asleep")

    @callback
    def async_machine_gone(self) -> None:
        """Mark the machine unavailable once Bluetooth stops seeing it.

        The poll would only notice on its next run. A machine that is switched
        off is not an error, so last_update_success is cleared with an info
        line rather than by an UpdateFailed the coordinator logs as an error:
        the failed polls that follow are then not logged, and the coordinator
        logs the recovery at info.

        Skipped while the machine is in use. A live link or a running
        operation proves it is there whatever the advertisements say, and the
        poll marks it the same way if it really went away. The link itself is
        asked, not is_connected: a persistent client stays set after the
        machine drops it.

        A Vertuo Up is the exception to unavailable: it has no off switch and
        stops advertising when it dozes, so it goes to an "asleep" marker
        state with its entities kept available.
        """
        if self._held_link() is not None or self._ble_lock.locked():
            return
        if self.family is MachineFamily.VMINI:
            # A Vertuo Up that stops advertising is asleep, not broken: keep
            # its entities available under an "asleep" marker state.
            if self.data is None or self.data.machine_state != "asleep":
                _LOGGER.info(
                    "%s fell asleep (no longer seen over Bluetooth)", self.address
                )
                self.last_update_success = True
                self._async_publish(self.data, self._asleep_dataset())
            return
        if self._mark_gone():
            self.async_update_listeners()

    def _mark_gone(self) -> bool:
        """Clear last_update_success with one info line per outage.

        Returns whether it was set, so the caller knows the entities need
        telling.
        """
        if not self.last_update_success:
            return False
        _LOGGER.info("%s is no longer seen over Bluetooth", self.address)
        self.last_update_success = False
        return True

    @callback
    def _async_publish(
        self, current: NespressoMachineData | None, updated: NespressoMachineData
    ) -> None:
        """Hand a dataset from a fast path to the entities.

        Not async_set_updated_data: that would set last_update_success, so a
        machine that still advertises but no longer accepts connections would
        keep its entities available with stale connected data and would stop
        triggering the recovery refresh. It would also cancel the pending
        debounced refresh and restart the poll timer on every update, and a
        persistent connection delivers one every few seconds through a whole
        cycle, which pushed the poll back for as long as the machine was busy.
        """
        self._async_note_update(current, updated)
        self.data = updated
        self.async_update_listeners()

    @callback
    def _async_note_update(
        self, old: NespressoMachineData | None, new: NespressoMachineData
    ) -> None:
        """Handle a new dataset arriving on any update path.

        The poll, the notification and the advertisement all produce one, so
        all three come through here. Whichever sees a change first updates the
        data, and the others then see no change.
        """
        if self._closed:
            return
        self._async_track_brew(new.machine_state)
        self._fire_triggers(old, new)

    @callback
    def _async_track_brew(self, current: str) -> None:
        """Count one brew per extraction.

        Three edges count, as counts_as_brew decides. Entry into a pour: a
        Vertuo Up only reports
        "brew/running" while a fresh extraction pours, and everything around
        it stays inside the brew namespace - the barcode read when a capsule
        is loaded ("brew/black reading"), the pause waiting for the button
        ("brew/waiting for top up") and the top-up pour itself ("brew/top
        up", all seen on fw 4.5.3). So a top-up never counts, a barcode read
        that never reaches a pour never counts, and a new capsule started
        from the pause always does. And entry into the brew namespace from
        outside it: a whole pour can fit between two polls, so the pause that
        follows it may be the first sign of the brew. And for the same reason
        a barcode read followed straight by the pause or the top-up, which
        only ever come after a pour.

        The baseline is the last state that was actually read. It is
        persisted with the counters, so a restart or reload keeps it: a
        machine idle at shutdown still counts a brew started right after
        boot, and one brewing at shutdown is not counted twice. "unknown"
        reads - a poll that failed mid-flight, common right after a
        reconnect - are skipped without moving it, so a read gap neither
        counts a brew twice nor loses one. Only a brew started before the
        first ever successful read is missed: there is no baseline to judge
        it by. "asleep" and "standby" are skipped the same way: a machine that
        wakes into another phase of the same brew must not count it again.
        """
        if current in ("unknown", "asleep", "standby"):
            return
        previous = self._brew_track_baseline
        self._brew_track_baseline = current
        if previous is None or previous == current:
            return
        self._async_save_counters()
        _LOGGER.debug(
            "Machine state transition for %s: %s -> %s",
            self.address,
            previous,
            current,
        )
        if not counts_as_brew(previous, current):
            return
        self.brew_total += 1
        self.brews_since_descaling += 1
        _LOGGER.debug(
            "Brew counted for %s: total=%s since_descaling=%s (%s -> %s)",
            self.address,
            self.brew_total,
            self.brews_since_descaling,
            previous,
            current,
        )

    def _counters(self) -> dict[str, Any]:
        """Return the counters as they are stored."""
        return {
            "brew_total": self.brew_total,
            "brews_since_descaling": self.brews_since_descaling,
            "last_descaling": self.last_descaling,
            "machine_state": self._brew_track_baseline,
            "needs_encryption": needs_encryption(self.address),
        }

    @callback
    def _async_save_counters(self) -> None:
        """Write counters with a delay so bursts do not thrash the disk."""
        if self._closed or not self._counters_loaded:
            return
        self._counter_store.async_delay_save(self._counters, COUNTER_SAVE_DELAY)

    @callback
    def async_apply_advertisement(self, raw: bytes | None) -> bool:
        """Apply the passive advertisement as a fast path between polls.

        The Venus advertisement carries the same MachineStatus bytes as the
        connected characteristic, so state, flags and the brewing unit position
        are available without connecting at all - and roughly twice a second
        instead of once per scan interval.

        Deliberately conservative: this only refines data we already have. It
        never creates the first dataset, so a machine whose connection fails
        still surfaces as unavailable instead of silently reporting partial
        data. Other machine families are ignored entirely, and so is an Expert
        beyond its pairing key state.

        Returns True when the machine state itself changed, so the caller can
        pull fresh connected data immediately rather than waiting for the next
        poll.
        """
        if self.family is not MachineFamily.VERTUO_NEXT:
            return False
        parsed = parse_venus_advertisement(raw)
        if parsed is None:
            return False
        self._note_pairing_key_state(parsed)
        if self.is_expert:
            # The Vertuo layout reads its state as unknown and its lever as
            # open. The app takes only the pairing key state from it, which
            # sits in the same bits, and no capture shows the rest.
            return False
        current = self.data
        if current is None:
            return False

        fields = self._status_fields(parsed)
        if all(getattr(current, key) == value for key, value in fields.items()):
            return False

        updated = replace(current, **fields)
        _LOGGER.debug(
            "Passive update for %s: state=%s (was %s)",
            self.address,
            updated.machine_state,
            current.machine_state,
        )
        self._async_publish(current, updated)
        return updated.machine_state != current.machine_state

    async def _async_update_data(self) -> NespressoMachineData:
        """Read all characteristics and parse them."""
        async with self._ble_lock:
            return await self._async_update_data_locked()

    async def _async_update_data_locked(self) -> NespressoMachineData:
        """Actual update logic, must be called under _ble_lock."""
        _LOGGER.debug(
            "Update cycle start: v%s address=%s family=%s persistent=%s",
            _VERSION,
            self.address,
            self.family.value,
            self.persistent,
        )
        self._status_polled = False
        self._lever_notified = False
        raw = await self._async_read_held_link()
        if raw is None:
            if self.family is MachineFamily.VMINI and (
                bluetooth.async_ble_device_from_address(
                    self.hass, self.address, connectable=False
                )
                is None
            ):
                # Asleep, not faulty: the machine stopped advertising
                # entirely. Checked before connecting, which would mark it
                # gone and log it on every poll for as long as it sleeps.
                asleep = self._asleep_dataset()
                self._async_note_update(self.data, asleep)
                return asleep
            try:
                raw = await self._async_connect_and_read()
            except _Unloaded:
                # The data it had is returned, since a failure here would be
                # logged as an error on every reload.
                if self.data is not None:
                    return self.data
                raise

        try:
            result = self._parse(raw)
            if self._status_polled and self.data is not None:
                # Already applied, and anything since is newer.
                keys = _STATUS_FIELDS.get(self.family, _COMMON_STATUS_FIELDS)
                if self.is_expert and not self._lever_notified:
                    # Its lever is not in the status bytes but in the params
                    # read after them, so the one in the data is a poll old,
                    # unless the machine notified it since the poll began. The
                    # app learns of a move only from that notification.
                    keys = tuple(k for k in keys if k != "brewing_unit_closed")
                result = replace(
                    result, **{key: getattr(self.data, key) for key in keys}
                )
            if self.family == MachineFamily.VERTUO_NEXT and self.data is not None:
                # Notified after the poll read it, so newer, or not read at
                # all, and then the last value known is kept.
                keep = self._errors_notified | {
                    key
                    for key in _ERROR_SLOT_FIELDS.values()
                    if getattr(result, key) is None
                }
                result = replace(
                    result, **{key: getattr(self.data, key) for key in keep}
                )
            self._async_note_update(self.data, result)
            _LOGGER.debug(
                "Parsed %s: state=%s error=%s fw=%s hw=%s serial=%s",
                self.family.value,
                result.machine_state,
                result.error_present,
                result.firmware_version,
                result.hardware_version,
                result.serial_number,
            )
            return result
        except (IndexError, ValueError, KeyError) as err:
            _LOGGER.debug("Parse failed: %s (raw=%r)", err, raw)
            raise UpdateFailed(f"Failed to parse machine data: {err}") from err

    async def _async_read_held_link(self) -> RawMachineData | None:
        """Read over the link a persistent connection or a brew holds open.

        The machine's advertisements stop reaching Home Assistant while a link
        to it is open, so after a few minutes it drops the machine from the
        Bluetooth cache and a fresh connect finds nothing to connect to. The
        link was authenticated when it was opened, and commands reuse it the
        same way.

        None when no link is open or the read over it failed, and the caller
        then connects afresh.
        """
        client = self._held_link()
        if client is None:
            return None
        _LOGGER.debug("Reading over the open link to %s", self.address)
        try:
            return await get_protocol(self.family).async_read_all(
                client, self._on_polled_status, self._on_polled_error
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Read over the open link failed, reconnecting: %s", err)
            return None

    async def _async_connect_and_read(self) -> RawMachineData:
        """Connect, authenticate and read, keeping the link if it is wanted.

        Raises _Unloaded at every step that would reach the machine once the
        entry has gone: a poll that waited on the lock, or whose held link
        the shutdown cut, or one that was connecting when it happened, would
        otherwise talk to it from a dead entry, and could even onboard a
        removed entry's token.
        """
        if self._closed:
            raise _Unloaded
        # Disconnect any stale persistent client before reconnecting
        await self._disconnect()

        device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if device is None:
            _LOGGER.debug("Device %s not found in BLE cache", self.address)
            # The unavailable callback stands aside while a poll holds the
            # lock, so the cache can lose the machine with last_update_success
            # still set, and the coordinator would log this as an error. Not
            # on the first refresh, where nothing was seen yet.
            if self.data is not None:
                self._mark_gone()
            raise UpdateFailed("Machine not found; it may be off or out of range")

        _LOGGER.debug(
            "Connecting to %s (name=%r rssi=%s)",
            device.address,
            device.name,
            getattr(device, "rssi", "N/A"),
        )

        try:
            client = await establish_connection(
                BleakClient,
                device,
                self.address,
                max_attempts=3,
            )
        except (BleakError, TimeoutError) as err:
            if "connection abort" not in str(err).lower():
                _LOGGER.debug("Connection failed: %s", err)
                raise UpdateFailed(f"BLE connection failed: {err}") from err
            # Usually a stale bond from a factory-reset machine. Removing one
            # takes a connected client, which is the very thing that just
            # failed, so all that is left is to wait and try again. A bond that
            # really is stale has to be cleared by hand, see the README.
            _LOGGER.info("Connection abort, retrying after a delay")
            await asyncio.sleep(3)
            device = bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            if self._closed:
                raise _Unloaded from err
            if device is None:
                raise UpdateFailed(f"BLE connection failed: {err}") from err
            try:
                client = await establish_connection(
                    BleakClient, device, self.address, max_attempts=3
                )
            except (BleakError, TimeoutError) as err2:
                _LOGGER.debug("Retry after connection abort failed: %s", err2)
                raise UpdateFailed(f"BLE connection failed: {err2}") from err2
            _LOGGER.debug("Connected after abort retry to %s", self.address)

        # On a local adapter bleak warns in the log when the MTU is read, so
        # only read it when the line is going to be shown.
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("Connected to %s, MTU=%s", self.address, client.mtu_size)
        if self._closed:
            await _close(client)
            raise _Unloaded

        # Dump GATT characteristic properties for diagnostics. These say what
        # an attribute supports, not what it demands: ATT permissions are not
        # discoverable, so nothing here reveals whether a read needs an
        # encrypted link.
        if client.services:
            for service in client.services:
                for char in service.characteristics:
                    _LOGGER.debug("GATT %s flags=%s", char.uuid, char.properties)

        try:
            if self.auth_key is None:
                self.auth_key = generate_auth_key()
                _LOGGER.debug("Generated new auth key: %s****", self.auth_key[:4])

            auth_ok = await _authenticate(
                client,
                self.auth_key,
                self.family,
                self.send_tx_level,
                self._unloaded,
            )
            if not auth_ok:
                _LOGGER.info("Auth failed, reconnecting for retry")
                await _close(client)
                if self._closed:
                    raise _Unloaded
                client = await establish_connection(
                    BleakClient, device, self.address, max_attempts=3
                )
                if self._closed:
                    raise _Unloaded
                auth_ok = await _authenticate(
                    client,
                    self.auth_key,
                    self.family,
                    self.send_tx_level,
                    self._unloaded,
                )
                if not auth_ok:
                    _LOGGER.debug("Auth failed on the second attempt")
            if self._closed:
                raise _Unloaded

            # Learnt from a refusal, so save it now rather than repeat that
            # refusal after the next restart.
            if needs_encryption(self.address) and not self._encryption_saved:
                self._encryption_saved = True
                self._async_save_counters()

            # Two pairing requests have failed and nothing here can ask for a
            # third: _pair marks the client either way, so the read below would
            # go out over a plain link, be refused, and report a GATT error
            # that describes none of it. Stop with the reason we already have.
            #
            # Only that one case. Authentication also fails on a write the
            # machine refused or a verify read it would not answer, and a
            # status read can still work through either.
            if not auth_ok and link_is_plain(client):
                raise UpdateFailed(
                    f"Could not encrypt the link to {self.address}, "
                    "so the machine refuses every protected read"
                )

            protocol = get_protocol(self.family)
            raw = await protocol.async_read_all(
                client, self._on_polled_status, self._on_polled_error
            )

            # Keep connection alive for persistent mode or pending brew
            subscribed: set[str] = set()
            if self.persistent and self._status_uuid and not self._closed:
                notifiable = self._notifiable_chars(client)
                for uuid, on_notify in self._notify_handlers().items():
                    if uuid != self._status_uuid and uuid not in notifiable:
                        # No capture shows the Expert's flags yet. Without
                        # notify its lever, like the errors, follows the
                        # poll, which beats losing the persistent link over it.
                        _LOGGER.debug("%s cannot notify on %s", self.address, uuid)
                        continue
                    try:
                        await client.start_notify(uuid, on_notify)
                        subscribed.add(uuid)
                    except Exception as err:
                        if uuid == self._status_uuid or not client.is_connected:
                            raise
                        # A refused subscription is not worth the link either.
                        _LOGGER.debug(
                            "%s refused notify on %s: %s", self.address, uuid, err
                        )
            # After the last await: the entry can unload during any of them,
            # and nothing would ever close a link kept from then on.
            if self._closed:
                await _close(client)
            elif self.persistent and self._status_uuid:
                self._client = client
                self._held_subscriptions = subscribed
            elif self._keep_connection:
                self._client = client
                _LOGGER.debug("Keeping connection for pending brew")
            else:
                await _close(client)
        except UpdateFailed:
            # Already carries its own reason, so drop the link and let it
            # through rather than have the catch-all rewrite it.
            await _close(client)
            raise
        except (BleakError, TimeoutError) as err:
            await _close(client)
            raise UpdateFailed(f"BLE read failed: {err}{read_error_hint(err)}") from err
        except Exception as err:
            await _close(client)
            raise UpdateFailed(f"Unexpected BLE error: {err}") from err
        except BaseException:
            # Cancelled, which an unload does to the interval poll. Nothing
            # else would ever close this link.
            await _close(client)
            raise
        return raw

    def _parse(self, raw: RawMachineData) -> NespressoMachineData:
        """Parse raw BLE data according to the machine family."""
        if self.family == MachineFamily.BARISTA:
            return self._parse_barista(raw)
        if self.family == MachineFamily.VERTUO_NEXT:
            return self._parse_vertuo(raw)
        return self._parse_vmini(raw)

    def _parse_barista(self, raw: RawMachineData) -> NespressoMachineData:
        assert raw.status_bytes is not None
        assert raw.info_bytes is not None

        status = parse_barista_status(raw.status_bytes)
        info = parse_barista_machine_info(raw.info_bytes)
        serial = decode_ble_string(raw.serial_bytes) if raw.serial_bytes else None

        return NespressoMachineData(
            machine_state=str(status["machine_state"]),
            error_present=bool(status["error_present"]),
            firmware_version=info.get("firmware_version"),
            hardware_version=info.get("hardware_version"),
            serial_number=serial,
            profile_version=parse_profile_version(raw.profile_version_bytes)
            if raw.profile_version_bytes
            else None,
            bootloader_version=info.get("bootloader_version"),
            bluetooth_version=info.get("bluetooth_version"),
            motor_running=bool(status.get("motor_running", False)),
            induction_heating=bool(status.get("induction_heating", False)),
            setup_complete=bool(status.get("setup_complete", False)),
            recipe_count=parse_recipe_info(raw.recipe_info_bytes).max_recipes
            if raw.recipe_info_bytes and len(raw.recipe_info_bytes) >= 8
            else None,
            ble_disabled=parse_barista_machine_params(raw.machine_params_bytes).get(
                "ble_disabled", False
            )
            if raw.machine_params_bytes
            else None,
            gatt_dump=raw.gatt_dump,
        )

    def _parse_vertuo(self, raw: RawMachineData) -> NespressoMachineData:
        assert raw.status_bytes is not None
        assert raw.info_bytes is not None

        status = (
            parse_expert_status(raw.status_bytes, raw.machine_params_bytes)
            if self.is_expert
            else parse_vertuonext_status(raw.status_bytes)
        )
        info = parse_vertuonext_machine_info(raw.info_bytes)
        serial = decode_ble_string(raw.serial_bytes) if raw.serial_bytes else None

        water_hardness = None
        if raw.user_settings_bytes:
            settings = parse_general_user_settings(raw.user_settings_bytes)
            water_hardness = settings.get("water_hardness")

        wifi_status = None
        wifi_ssid = None
        if raw.wifi_current_bytes:
            try:
                wifi = parse_vertuo_wifi_status(raw.wifi_current_bytes)
            except ValueError as wifi_err:
                _LOGGER.debug("WiFi status parse failed: %s", wifi_err)
            else:
                wifi_status = wifi.get("wifi_status")
                wifi_ssid = wifi.get("wifi_ssid")

        # Each read goes to the slot it says it is for, which is not always
        # the one selected. A slot no read was for stays None. In the order
        # the poll reads them, so the newer of two for one slot wins.
        errors: dict[str, int] = {}
        for data in (raw.error_list_bytes, raw.error_info_bytes):
            if data and len(data) >= 3:
                err = parse_error_information(data)
                field = _ERROR_SLOT_FIELDS.get(err["error_selection_index"])
                if field is not None:
                    errors[field] = err["error_code"]

        caps_counter = None
        caps_counter_off = False
        if raw.caps_counter_bytes:
            caps_counter = parse_caps_counter(raw.caps_counter_bytes)
            # 0xFFFF is the app's DEACTIVATION_VALUE: stock tracking is off.
            if self.is_expert and caps_counter == 0xFFFF:
                caps_counter = None
                caps_counter_off = True

        return NespressoMachineData(
            machine_state=str(status["machine_state"]),
            error_present=bool(status["error_present"]),
            firmware_version=info.get("firmware_version"),
            hardware_version=info.get("hardware_version"),
            serial_number=serial,
            profile_version=parse_profile_version(raw.profile_version_bytes)
            if raw.profile_version_bytes
            else None,
            bootloader_version=info.get("bootloader_version"),
            recipe_db_version=info.get("recipe_db_version"),
            connectivity_fw_version=info.get("connectivity_fw_version"),
            water_tank_empty=bool(status.get("water_tank_empty", False)),
            descaling_needed=bool(status.get("descaling_needed", False)),
            cleaning_needed=bool(status.get("cleaning_needed", False)),
            capsule_container_full=bool(status.get("capsule_container_full", False)),
            brewing_unit_closed=bool(status.get("brewing_unit_closed", False)),
            milk_frother_running=bool(status.get("milk_frother_running", False)),
            milk_unit_state=str(status["milk_unit_state"])
            if status.get("milk_unit_state")
            else None,
            led_signaling=bool(status.get("led_signaling", False)),
            cup_length_prog=bool(status.get("cup_length_prog", False)),
            water_hardness=water_hardness,
            wifi_status=wifi_status,
            wifi_ssid=wifi_ssid,
            error_code=errors.get("error_code"),
            caps_counter=caps_counter,
            caps_counter_off=caps_counter_off,
            error_list_code=errors.get("error_list_code"),
            iot_market_name=decode_ble_string(raw.iot_market_bytes)
            if raw.iot_market_bytes
            else None,
            gatt_dump=raw.gatt_dump,
        )

    def _parse_vmini(self, raw: RawMachineData) -> NespressoMachineData:
        serial = decode_ble_string(raw.serial_bytes) if raw.serial_bytes else None

        fota_status = None
        fota_progress = None
        if raw.fota_status_bytes:
            fota = parse_vmini_fota_status(raw.fota_status_bytes)
            fota_status = str(fota.get("fota_status", "unknown"))
            raw_progress = fota.get("fota_progress", 0)
            fota_progress = (
                int(raw_progress) if isinstance(raw_progress, (int, float, str)) else 0
            )

        # A Vertuo Up has no standard Device Information service; its
        # versions live in the asset versions string instead, and its live
        # state in the shadow data, zipped against the shadow schema.
        assets = parse_vmini_asset_versions(raw.asset_versions)
        if raw.shadow_header:
            # Cache the schema so shadow notifications can be decoded without
            # reading the header again.
            self._vmini_shadow_schema = raw.shadow_header
        status = parse_vmini_status(
            raw.shadow_header or self._vmini_shadow_schema, raw.shadow_data
        )

        data = NespressoMachineData(
            machine_state="unknown",
            error_present=False,
            firmware_version=assets.get("fmw-main") or raw.firmware_version,
            hardware_version=raw.software_version,
            serial_number=serial,
            recipe_db_version=assets.get("recipe"),
            connectivity_fw_version=assets.get("fmw-connectivity"),
            fota_status=fota_status,
            fota_progress=fota_progress,
            gatt_dump=raw.gatt_dump,
        )
        return replace(data, **self._status_fields(status))
