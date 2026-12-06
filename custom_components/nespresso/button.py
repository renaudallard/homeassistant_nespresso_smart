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

"""Button entities for Nespresso Smart integration."""

from __future__ import annotations

import asyncio
import logging
import time

from bleak import BleakError
from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .ble.parsing import parse_command_response
from .ble.protocol import build_command_frame
from .const import (
    DOMAIN,
    VERTUO_CHAR_COMMAND_REQ,
    VERTUO_CHAR_COMMAND_RSP,
    VMINI_CHAR_FOTA_COMMAND,
    MachineFamily,
)
from .coordinator import NespressoCoordinator
from .entity import machine_device_info, supports_brewing

_LOGGER = logging.getLogger(__name__)

# The notifications a brew press can leave, one of each per machine.
NOTIFY_BREW_ERROR = "nespresso_brew_error"
NOTIFY_POWER_SAVE = "nespresso_power_save"
NOTIFY_CAPSULE = "nespresso_capsule"
NOTIFICATION_KINDS = (NOTIFY_BREW_ERROR, NOTIFY_POWER_SAVE, NOTIFY_CAPSULE)

# What to tell the user when the machine refuses a brew, keyed by the reason
# from parse_command_response (or the code when there is no reason).
BREW_REFUSAL_TEXT: dict[str, str] = {
    "slider_not_opened": "Open and close the lever (or head) once with a fresh capsule, then try again.",
    "slider_open": "Close the lever (or head), then try again.",
    "capsule_container_full": "Empty the capsule container, then try again.",
    "obstacle_detected": "Something blocks the lever (or head). Check it, then try again.",
    "descaling_on": "The machine is descaling. Brew again once it has finished.",
    "last_action_not_finished": "The machine is still busy with the last action. Try again in a moment.",
    "pump_running": "The machine is still busy with the last action. Try again in a moment.",
    "motor_running": "The machine is still busy with the last action. Try again in a moment.",
    "invalid_state": "The machine is not ready to brew. Wake it up or wait until it is ready.",
    "out_of_range": "The machine rejected the brew settings as out of range.",
    "default": "The machine refused the brew command.",
}

# How long a brew press waits for the machine, once for the wake and once more
# for heating or a capsule change, both of which need a hand on the machine.
# Without a bound the second wait held the connection open, and the Nespresso
# app out, until the machine's own auto power off ended the state, and that
# timer can be set to days.
BREW_WAIT_MINUTES = 5


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Nespresso button entities."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: NespressoCoordinator = data["coordinator"]
    family = MachineFamily(entry.data["family"])

    entities: list[ButtonEntity] = []
    if family == MachineFamily.VMINI:
        entities.append(NespressoFotaCheckButton(coordinator, entry))
    if family == MachineFamily.VERTUO_NEXT and supports_brewing(entry, coordinator):
        entities.append(NespressoVertuoBrewButton(coordinator, entry))
    # Vertuo Next and VMini: the derived counters this button resets are
    # only created for those families.
    if family in (MachineFamily.VERTUO_NEXT, MachineFamily.VMINI):
        entities.append(NespressoResetDescalingButton(coordinator, entry))
    async_add_entities(entities)


class NespressoResetDescalingButton(
    CoordinatorEntity[NespressoCoordinator], ButtonEntity
):
    """Reset the descaling counter after actually descaling the machine."""

    _attr_has_entity_name = True
    _attr_translation_key = "reset_descaling"
    _attr_icon = "mdi:restart"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: NespressoCoordinator, entry: ConfigEntry) -> None:
        super().__init__(coordinator)
        self._address = entry.data["address"]
        self._attr_unique_id = f"{self._address}_reset_descaling"
        self._attr_device_info = machine_device_info(entry, coordinator)

    @property
    def available(self) -> bool:
        """Local counter, so it works even when the machine is unreachable."""
        return True

    async def async_press(self) -> None:
        """Zero the brew count and restart the descaling clock."""
        self.coordinator.async_reset_descaling()


class NespressoFotaCheckButton(CoordinatorEntity[NespressoCoordinator], ButtonEntity):
    """Button to check for firmware updates on VMini."""

    _attr_has_entity_name = True
    _attr_translation_key = "fota_check"
    _attr_icon = "mdi:cellphone-arrow-down"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: NespressoCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self._address = entry.data["address"]
        self._attr_unique_id = f"{self._address}_fota_check"
        self._attr_device_info = machine_device_info(entry, coordinator)

    async def async_press(self) -> None:
        """Send CHECK_FOR_UPDATE command (0x00) to CHAR_FOTA_COMMAND."""
        try:
            await self.coordinator.async_write_char(
                VMINI_CHAR_FOTA_COMMAND, bytes([0x00])
            )
            _LOGGER.info("FOTA check command sent to %s", self._address)
            await self.coordinator.async_request_refresh()
        except (BleakError, TimeoutError) as err:
            raise HomeAssistantError(
                f"Could not ask for an update check: {err}"
            ) from err


class NespressoVertuoBrewButton(CoordinatorEntity[NespressoCoordinator], ButtonEntity):
    """Button to start brewing on a machine of the Vertuo Next family.

    Uses the brew type and temperature from the corresponding select entities.
    Command format: [cmdID=3, subCmdID=5, dataControl=7, 4, 0, 0, 0, 0, temp, brew_type]
    Written to CHAR_COMMAND_REQ (06AA3A42).
    """

    _attr_has_entity_name = True
    _attr_translation_key = "brew"
    _attr_icon = "mdi:coffee"

    def __init__(
        self,
        coordinator: NespressoCoordinator,
        entry: ConfigEntry,
    ) -> None:
        super().__init__(coordinator)
        self._brew_pending = False
        self._removed = False
        self._address = entry.data["address"]
        self._attr_unique_id = f"{self._address}_vertuo_brew"
        self._attr_device_info = machine_device_info(entry, coordinator)

    async def async_press(self) -> None:
        """Send brew command to the machine.

        Only one brew at a time. If pressed multiple times while waiting,
        subsequent presses are ignored.
        """
        if self._brew_pending:
            _LOGGER.debug("Brew already pending, ignoring duplicate press")
            return
        self._brew_pending = True

        try:
            # What went wrong last time no longer applies to this press.
            await self._dismiss(NOTIFY_BREW_ERROR)
            await self._do_brew()
        finally:
            self._brew_pending = False
            await self.coordinator.async_release_kept_connection()

    async def async_will_remove_from_hass(self) -> None:
        """Take this machine's notifications down on a reload or a removal.

        A press still running can outlive the entity, since the coordinator
        only closes after the platforms unload, so it must not put one back.
        """
        self._removed = True
        for kind in NOTIFICATION_KINDS:
            await self._dismiss(kind)
        await super().async_will_remove_from_hass()

    def _state(self) -> str | None:
        return self.coordinator.data.machine_state if self.coordinator.data else None

    def _notification_id(self, kind: str) -> str:
        """One notification of each kind per machine, so machines keep apart."""
        return f"{kind}_{self._address}"

    def _machine_name(self) -> str:
        """The device's name as the user sees it, renamed or not."""
        device = self.device_entry
        if device is None:
            return self._address
        return device.name_by_user or device.name or self._address

    async def _notify(self, kind: str, title: str, message: str) -> None:
        if self._removed:
            return
        await self.hass.services.async_call(
            "persistent_notification",
            "create",
            {
                "notification_id": self._notification_id(kind),
                "title": f"{title} ({self._machine_name()})",
                "message": message,
            },
        )

    async def _dismiss(self, kind: str) -> None:
        await self.hass.services.async_call(
            "persistent_notification",
            "dismiss",
            {"notification_id": self._notification_id(kind)},
        )

    async def _wait_to_leave(self, states: set[str]) -> str | None:
        """Refresh until the machine leaves one of the states, or time runs out.

        Each refresh keeps the connection open for the brew that follows, so
        the machine is held, and the Nespresso app kept out, for as long as
        this runs. That is what the deadline is for.
        """
        deadline = time.monotonic() + BREW_WAIT_MINUTES * 60
        state = self._state()
        # A reload leaves this coordinator for good, and its refreshes do
        # nothing, so waiting on would only end in a false give up.
        while (
            state in states
            and time.monotonic() < deadline
            and not self.coordinator.closed
        ):
            await asyncio.sleep(5)
            await self.coordinator.async_request_refresh()
            state = self._state()
        return state

    async def _give_up(self, state: str | None) -> None:
        """Stop waiting, and say so where the person who pressed the button looks."""
        _LOGGER.error(
            "Gave up waiting for %s after %d min, it is still %s",
            self._address,
            BREW_WAIT_MINUTES,
            state,
        )
        await self._notify(
            NOTIFY_BREW_ERROR,
            "Nespresso: cannot brew",
            f"Gave up waiting for the machine after {BREW_WAIT_MINUTES} minutes. "
            f"It is still '{state}'. Press Brew again once it is ready.",
        )

    async def _do_brew(self) -> None:
        """Internal brew logic."""
        from .select import VERTUO_BREW_TYPE_VALUES, VERTUO_TEMPERATURE_VALUES

        # If a wait follows, the poll that ends it leaves its session open and
        # the command rides on it. With nothing to wait for the command opens
        # its own, authenticated the same way.
        self.coordinator.keep_connection()

        waiting = {"heating", "initializing", "ready_old_capsule"}
        waking = {"power_save", "standby"}

        state = self._state()
        if state in waking:
            await self._notify(
                NOTIFY_POWER_SAVE,
                "Nespresso: machine asleep",
                "The machine is in power save mode. "
                "Press the button on the machine to wake it up. "
                "Brewing will start automatically when the machine is ready.",
            )
            _LOGGER.info(
                "Machine is %s, waiting up to %d min for wake...",
                state,
                BREW_WAIT_MINUTES,
            )
            state = await self._wait_to_leave(waking)
            await self._dismiss(NOTIFY_POWER_SAVE)
            if self.coordinator.closed:
                return
            if state in waking:
                await self._give_up(state)
                return
        if state == "ready_old_capsule":
            await self._notify(
                NOTIFY_CAPSULE,
                "Nespresso: replace capsule",
                "Please eject the used capsule and insert a fresh one. "
                "Brewing will start automatically when the machine is ready.",
            )
        if state in waiting:
            _LOGGER.info(
                "Machine is %s, waiting up to %d min for ready...",
                state,
                BREW_WAIT_MINUTES,
            )
            state = await self._wait_to_leave(waiting)
        await self._dismiss(NOTIFY_CAPSULE)
        if self.coordinator.closed:
            return
        if state in waiting:
            await self._give_up(state)
            return

        if state != "ready":
            _LOGGER.error("Machine is in state '%s', cannot brew (need: ready)", state)
            await self._notify(
                NOTIFY_BREW_ERROR,
                "Nespresso: cannot brew",
                f"The machine is in state '{state}' and cannot brew. "
                "It needs to be in 'ready' state.",
            )
            return

        brew_type = VERTUO_BREW_TYPE_VALUES.get(self.coordinator.brew_type, 1)
        temp = VERTUO_TEMPERATURE_VALUES.get(self.coordinator.brew_temperature, 0)

        # This is the Nespresso Expert's brew command, and an Expert is the
        # only machine known to brew with it.
        #
        # CharacCommandReq.setValue in the Vertuo APK allocates 19 bytes and
        # so does its response: three header bytes and a fixed 16-byte data
        # array. An Expert answers with 20. The frame used to be 10 bytes, the
        # length of the Expert capture it came from, and an Expert brews with
        # 19 too. A Creatista brews with neither: it acknowledges the write and
        # stays idle.
        buf = build_command_frame(
            3,  # cmdID: machine command
            5,  # subCmdID: start brew
            bytes([4, 0, 0, 0, 0, temp, brew_type]),
        )

        _LOGGER.info(
            "Brewing on %s: type=%d temp=%d cmd=%s",
            self._address,
            brew_type,
            temp,
            buf.hex(),
        )

        try:
            rsp = await self.coordinator.async_send_command(
                VERTUO_CHAR_COMMAND_REQ, VERTUO_CHAR_COMMAND_RSP, buf
            )
            if rsp:
                _LOGGER.info("Brew response from %s: %s", self._address, rsp.hex())
                code, reason = parse_command_response(bytes(rsp))
                if code in ("conditions_not_fulfilled", "out_of_range"):
                    _LOGGER.warning(
                        "%s refused the brew command: %s (%s)",
                        self._address,
                        code,
                        reason or "-",
                    )
                    await self._notify(
                        NOTIFY_BREW_ERROR,
                        "Nespresso: brew refused",
                        BREW_REFUSAL_TEXT.get(
                            reason or code, BREW_REFUSAL_TEXT["default"]
                        ),
                    )
            else:
                # Only an Expert has been seen to answer this. One Vertuo
                # Next, a Pop and a Creatista take the write and do nothing,
                # and the Vertuo app has no BLE brew command for any model, so
                # there is nothing else to try.
                _LOGGER.warning(
                    "%s did not answer the brew command. Brewing over Bluetooth is "
                    "only known to work on a Nespresso Expert.",
                    self._address,
                )
            await self.coordinator.async_request_refresh()
        except (BleakError, TimeoutError) as err:
            raise HomeAssistantError(f"Could not send the brew command: {err}") from err
