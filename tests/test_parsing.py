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

"""Unit tests for BLE byte-parsing functions.

Test vectors are derived from the decompiled Java source in the Nespresso
Smart APK v1.2.5. Each test documents the exact byte layout and expected
parsing result.
"""

import sys
from unittest.mock import MagicMock

import pytest

# Stub homeassistant before any nespresso imports
sys.modules.setdefault("homeassistant", MagicMock())
sys.modules.setdefault("homeassistant.components", MagicMock())
sys.modules.setdefault("homeassistant.components.bluetooth", MagicMock())
sys.modules.setdefault("homeassistant.components.sensor", MagicMock())
sys.modules.setdefault("homeassistant.components.binary_sensor", MagicMock())
sys.modules.setdefault("homeassistant.config_entries", MagicMock())
sys.modules.setdefault("homeassistant.const", MagicMock())
sys.modules.setdefault("homeassistant.core", MagicMock())
sys.modules.setdefault("homeassistant.helpers", MagicMock())
sys.modules.setdefault("homeassistant.helpers.device_registry", MagicMock())
sys.modules.setdefault("homeassistant.helpers.entity_platform", MagicMock())
sys.modules.setdefault("homeassistant.helpers.update_coordinator", MagicMock())
sys.modules.setdefault("homeassistant.helpers.storage", MagicMock())
sys.modules.setdefault("homeassistant.data_entry_flow", MagicMock())
sys.modules.setdefault("bleak", MagicMock())
sys.modules.setdefault("bleak_retry_connector", MagicMock())

from custom_components.nespresso.ble.parsing import (
    NESPRESSO_COMPANY_IDS,
    _get_bit,
    build_caps_counter,
    build_water_hardness,
    decode_ble_string,
    nespresso_manufacturer_data,
    parse_barista_machine_info,
    parse_barista_status,
    parse_caps_counter,
    parse_command_response,
    parse_error_information,
    parse_expert_lever,
    parse_expert_status,
    parse_general_user_settings,
    parse_venus_advertisement,
    parse_version_v2,
    parse_version_v3,
    parse_vertuo_wifi_status,
    parse_vertuonext_machine_info,
    parse_vertuonext_status,
)

# ---------------------------------------------------------------------------
# Version parsing (matches Utils.getVersionV2 / getVersionV3)
# ---------------------------------------------------------------------------


class TestVersionParsing:
    def test_version_v2_simple(self) -> None:
        # 305 -> "3.5"
        assert parse_version_v2(305) == "3.5"

    def test_version_v2_zero(self) -> None:
        assert parse_version_v2(0) == "0.0"

    def test_version_v2_leading_zero_minor(self) -> None:
        # 102 -> "1.2"
        assert parse_version_v2(102) == "1.2"

    def test_version_v2_large(self) -> None:
        # 1234 -> "12.34"
        assert parse_version_v2(1234) == "12.34"

    def test_version_v3_simple(self) -> None:
        # 10203 -> "1.2.3"
        assert parse_version_v3(10203) == "1.2.3"

    def test_version_v3_zero(self) -> None:
        assert parse_version_v3(0) == "0.0.0"

    def test_version_v3_large(self) -> None:
        # 20501 -> "2.5.1"
        assert parse_version_v3(20501) == "2.5.1"


# ---------------------------------------------------------------------------
# Serial number parsing
# ---------------------------------------------------------------------------


class TestSerialNumber:
    def test_null_terminated(self) -> None:
        data = b"ABC1234567890\x00\x00\x00\x00\x00\x00"
        assert decode_ble_string(data) == "ABC1234567890"

    def test_no_null(self) -> None:
        data = b"SN12345"
        assert decode_ble_string(data) == "SN12345"

    def test_empty(self) -> None:
        data = b"\x00\x00\x00"
        assert decode_ble_string(data) == ""

    def test_full_19_bytes(self) -> None:
        data = b"1234567890123456789"
        assert decode_ble_string(data) == "1234567890123456789"


# ---------------------------------------------------------------------------
# Barista status parsing
# Verified against: com.sdataway.barista.sdk.models.MachineStatus
#   byte[0] bit0: bootloaderActive
#   byte[0] bit3: errorPresent
#   byte[0] bit4: isMotorRunning
#   byte[1]: machineState = (byte[1] & 0xFC) >> 2
# ---------------------------------------------------------------------------


class TestBaristaStatus:
    def test_ready_no_error(self) -> None:
        # byte0=0x00, byte1: state READY=1, (1 << 2) = 0x04
        result = parse_barista_status(b"\x00\x04")
        assert result["machine_state"] == "ready"
        assert result["error_present"] is False
        assert result["motor_running"] is False

    def test_standby(self) -> None:
        # state STANDBY=0, byte1=0x00
        result = parse_barista_status(b"\x00\x00")
        assert result["machine_state"] == "standby"

    def test_brewing_with_motor(self) -> None:
        # byte0: bit4=motor -> 0x10
        # byte1: state RECIPE_EXECUTING=2, (2 << 2) = 0x08
        result = parse_barista_status(b"\x10\x08")
        assert result["machine_state"] == "brewing"
        assert result["motor_running"] is True

    def test_induction_heating(self) -> None:
        # byte0: bit5=induction -> 0x20
        result = parse_barista_status(b"\x20\x04")
        assert result["induction_heating"] is True

    def test_pairing_key_state(self) -> None:
        """Bits 5-6 are machineBound, overlaid on the two flags above them.

        The APK reads the same bits twice, once as PairingKeyState and once as
        induction heating and last-CMID-valid, so both decodes are kept.
        """
        assert parse_barista_status(b"\x00\x04")["pairing_key_state"] == "none"
        assert parse_barista_status(b"\x20\x04")["pairing_key_state"] == "temporary"
        assert parse_barista_status(b"\x40\x04")["pairing_key_state"] == "final"
        assert parse_barista_status(b"\x60\x04")["pairing_key_state"] == "undefined"

    def test_setup_complete(self) -> None:
        # byte0: bit7=setup_complete -> 0x80
        result = parse_barista_status(b"\x80\x04")
        assert result["setup_complete"] is True

    def test_last_cmid_valid(self) -> None:
        # byte0: bit6=last_cmid_valid -> 0x40
        result = parse_barista_status(b"\x40\x04")
        assert result["last_cmid_valid"] is True

    def test_error_state(self) -> None:
        # byte0: bit3=error -> 0x08
        # byte1: state ERROR=4, (4 << 2) = 0x10
        result = parse_barista_status(b"\x08\x10")
        assert result["machine_state"] == "error"
        assert result["error_present"] is True

    def test_overheated(self) -> None:
        # byte1: state OVERHEATED=5, (5 << 2) = 0x14
        result = parse_barista_status(b"\x00\x14")
        assert result["machine_state"] == "overheated"

    def test_recipe_paused(self) -> None:
        # byte1: state RECIPE_PAUSED=7, (7 << 2) = 0x1C
        result = parse_barista_status(b"\x00\x1c")
        assert result["machine_state"] == "paused"

    def test_out_of_box(self) -> None:
        # byte1: state OUT_OF_BOX=6, (6 << 2) = 0x18
        result = parse_barista_status(b"\x00\x18")
        assert result["machine_state"] == "setup"

    def test_local_settings(self) -> None:
        # byte1: state LOCAL_SETTINGS=3, (3 << 2) = 0x0C
        result = parse_barista_status(b"\x00\x0c")
        assert result["machine_state"] == "local_settings"

    def test_unknown_state(self) -> None:
        # byte1: an undefined state value, e.g. (63 << 2) = 0xFC
        result = parse_barista_status(b"\x00\xfc")
        assert result["machine_state"] == "unknown"

    def test_too_short_raises(self) -> None:
        with pytest.raises(ValueError, match="2 bytes"):
            parse_barista_status(b"\x00")


# ---------------------------------------------------------------------------
# Vertuo Next status parsing
# Verified against: com.sdataway.vertuonext.sdk.models.MachineStatus
#   byte[0] bit0: waterTankEmpty
#   byte[0] bit1: cleaningNeeded
#   byte[0] bit2: descalingNeeded
#   byte[0] bit4: errorPresent
#   byte[1] bit6: capsuleContainerFull
#   byte[1] bit7: brewingUnitClosed
#   machineState = (byte[1] & 0x0F) + (byte[2] & 0xF0)
# ---------------------------------------------------------------------------


class TestVertuoNextStatus:
    def test_ready_clean(self) -> None:
        # byte0=0x00, byte1: low nibble=2 -> 0x02, byte2=0x00
        # state = (0x02 & 0x0F) + (0x00 & 0xF0) = 2 = READY
        result = parse_vertuonext_status(b"\x00\x02\x00")
        assert result["machine_state"] == "ready"
        assert result["water_tank_empty"] is False
        assert result["cleaning_needed"] is False
        assert result["descaling_needed"] is False
        assert result["error_present"] is False
        assert result["capsule_container_full"] is False
        assert result["brewing_unit_closed"] is False

    def test_water_tank_empty(self) -> None:
        # byte0 bit0 set -> 0x01
        result = parse_vertuonext_status(b"\x01\x02\x00")
        assert result["water_tank_empty"] is True
        assert result["machine_state"] == "ready"

    def test_cleaning_needed(self) -> None:
        # byte0 bit1 -> 0x02
        result = parse_vertuonext_status(b"\x02\x02\x00")
        assert result["cleaning_needed"] is True

    def test_descaling_needed(self) -> None:
        # byte0 bit2 -> 0x04
        result = parse_vertuonext_status(b"\x04\x02\x00")
        assert result["descaling_needed"] is True

    def test_error_present(self) -> None:
        # byte0 bit4 -> 0x10
        result = parse_vertuonext_status(b"\x10\x02\x00")
        assert result["error_present"] is True

    def test_pairing_key_state(self) -> None:
        """Bits 5-6 of byte0 are MachineStatus.machineBound in the APK."""
        assert parse_vertuonext_status(b"\x00\x02\x00")["pairing_key_state"] == "none"
        assert (
            parse_vertuonext_status(b"\x20\x02\x00")["pairing_key_state"] == "temporary"
        )
        assert parse_vertuonext_status(b"\x40\x02\x00")["pairing_key_state"] == "final"
        assert (
            parse_vertuonext_status(b"\x60\x02\x00")["pairing_key_state"] == "undefined"
        )

    def test_pairing_key_state_does_not_leak_into_the_flags(self) -> None:
        """0x60 in byte0 is a pairing state, not descaling or an error."""
        result = parse_vertuonext_status(b"\x60\x02\x00")
        assert result["descaling_needed"] is False
        assert result["error_present"] is False
        assert result["machine_state"] == "ready"

    def test_capsule_container_full(self) -> None:
        # byte1 bit6 -> 0x42 (bit6 set + low nibble 2 for READY)
        result = parse_vertuonext_status(b"\x00\x42\x00")
        assert result["capsule_container_full"] is True
        assert result["machine_state"] == "ready"

    def test_brewing_unit_closed(self) -> None:
        # byte1 bit7 -> 0x82 (bit7 set + low nibble 2 for READY)
        result = parse_vertuonext_status(b"\x00\x82\x00")
        assert result["brewing_unit_closed"] is True
        assert result["machine_state"] == "ready"

    def test_milk_frother_running(self) -> None:
        # byte1 bit4 -> 0x12 (bit4 set + low nibble 2 for READY)
        result = parse_vertuonext_status(b"\x00\x12\x00")
        assert result["milk_frother_running"] is True
        assert result["machine_state"] == "ready"

    def test_brewing_state(self) -> None:
        # state BREWING=4: (byte1 & 0x0F)=4, (byte2 & 0xF0)=0
        result = parse_vertuonext_status(b"\x00\x04\x00")
        assert result["machine_state"] == "brewing"

    def test_standby_state(self) -> None:
        # state STANDBY=12: (byte1 & 0x0F)=0xC, (byte2 & 0xF0)=0
        result = parse_vertuonext_status(b"\x00\x0c\x00")
        assert result["machine_state"] == "standby"

    def test_power_save_state(self) -> None:
        # state POWER_SAVE=9: (byte1 & 0x0F)=9, (byte2 & 0xF0)=0
        result = parse_vertuonext_status(b"\x00\x09\x00")
        assert result["machine_state"] == "power_save"

    def test_updating_state(self) -> None:
        # state UPDATING=13: (byte1 & 0x0F)=0xD, (byte2 & 0xF0)=0
        result = parse_vertuonext_status(b"\x00\x0d\x00")
        assert result["machine_state"] == "updating"

    def test_capsule_reading_state(self) -> None:
        # state CAPSULE_READING=17: (byte1 & 0x0F)=1, (byte2 & 0xF0)=0x10
        # 17 = 0x11 -> low nibble 1, high nibble 0x10
        result = parse_vertuonext_status(b"\x00\x01\x10")
        assert result["machine_state"] == "capsule_reading"

    def test_emptying_ready_state(self) -> None:
        # state EMPTYING_READY=33: (byte1 & 0x0F)=1, (byte2 & 0xF0)=0x20
        # 33 = 0x21 -> low nibble 1, high nibble 0x20
        result = parse_vertuonext_status(b"\x00\x01\x20")
        assert result["machine_state"] == "emptying_ready"

    def test_rinsing_paused_state(self) -> None:
        # state RINSING_PAUSED=36: (byte1 & 0x0F)=4, (byte2 & 0xF0)=0x20
        # 36 = 0x24 -> low nibble 4, high nibble 0x20
        result = parse_vertuonext_status(b"\x00\x04\x20")
        assert result["machine_state"] == "rinsing_paused"

    def test_all_alerts(self) -> None:
        # byte0: water(0x01) + cleaning(0x02) + descaling(0x04) + error(0x10) = 0x17
        result = parse_vertuonext_status(b"\x17\x02\x00")
        assert result["water_tank_empty"] is True
        assert result["cleaning_needed"] is True
        assert result["descaling_needed"] is True
        assert result["error_present"] is True

    def test_unknown_state(self) -> None:
        # byte1=0x0F, byte2=0xF0 -> state = 15 + 240 = 255
        # 255 is not in VERTUO_STATE_NAMES (UNKNOWN is in enum but not mapped)
        result = parse_vertuonext_status(b"\x00\x0f\xf0")
        assert result["machine_state"] == "unknown"

    def test_too_short_raises(self) -> None:
        with pytest.raises(ValueError, match="3 bytes"):
            parse_vertuonext_status(b"\x00\x00")


# ---------------------------------------------------------------------------
# Barista machine info parsing
# Verified against: com.sdataway.barista.sdk.characteristics.CharacMachineInfo
#   bytes 0-1: hardwareVersion (MSB, getVersionV2)
#   bytes 4-5: firmwareVersion (MSB, getVersionV2)
# ---------------------------------------------------------------------------


class TestVertuoWifiStatus:
    """Source: CharacWifiCurrentSetup.updateValues in the APK."""

    def _payload(self, ssid: bytes, additional: int, status: int) -> bytes:
        return ssid.ljust(32, b"\x00") + bytes([additional, status])

    def test_connected(self) -> None:
        result = parse_vertuo_wifi_status(self._payload(b"HomeNet", 0, 2))
        assert result["wifi_status"] == "connected"
        assert result["wifi_ssid"] == "HomeNet"

    def test_not_configured_is_the_bluetooth_only_case(self) -> None:
        """A machine that has never been put on WiFi, which is not a fault."""
        result = parse_vertuo_wifi_status(self._payload(b"", 0, 18))
        assert result["wifi_status"] == "not_configured"
        assert result["wifi_ssid"] is None

    def test_additional_info_wins_over_the_status_byte(self) -> None:
        """Byte 32 overrides byte 33 whenever it is non-zero.

        That is how a real reason reaches the user instead of a bare
        not_connected: `if (additionalInfo > 0) status = additionalInfo`.
        """
        result = parse_vertuo_wifi_status(self._payload(b"HomeNet", 26, 0))
        assert result["wifi_status"] == "wrong_password"

    def test_zero_additional_info_leaves_the_status_byte_alone(self) -> None:
        result = parse_vertuo_wifi_status(self._payload(b"HomeNet", 0, 1))
        assert result["wifi_status"] == "connecting"

    def test_unmapped_code_is_unknown(self) -> None:
        result = parse_vertuo_wifi_status(self._payload(b"", 0, 99))
        assert result["wifi_status"] == "unknown"

    def test_short_payload_raises(self) -> None:
        with pytest.raises(ValueError):
            parse_vertuo_wifi_status(b"\x00" * 33)


class TestBaristaMachineInfo:
    def test_normal(self) -> None:
        # HW version: 0x01 0x31 = 305 -> "3.5"
        # BL version: 0x00 0x64 = 100 (unused)
        # FW version: 0x00 0xC8 = 200 -> "2.0"
        # BT version: 0x00 0x01 = 1 (unused)
        data = b"\x01\x31\x00\x64\x00\xc8\x00\x01\x00\x00\x00\x00\x00\x00"
        result = parse_barista_machine_info(data)
        assert result["hardware_version"] == "3.5"
        assert result["firmware_version"] == "2.0"

    def test_too_short_raises(self) -> None:
        with pytest.raises(ValueError, match="8 bytes"):
            parse_barista_machine_info(b"\x00\x00\x00")


# ---------------------------------------------------------------------------
# Vertuo Next machine info parsing
# Verified against: com.sdataway.vertuonext.sdk.characteristics.CharacMachineInfo
#   bytes 0-1: hardwareVersion (MSB, getVersionV2)
#   bytes 4-5: firmwareVersion (MSB, getVersionV2)
# ---------------------------------------------------------------------------


class TestVertuoNextMachineInfo:
    def test_normal(self) -> None:
        # HW: 0x02 0x00 = 512 -> "5.12"
        # BL: 0x00 0x01
        # FW: 0x01 0x00 = 256 -> "2.56"
        # Recipe: 0x00 0x01
        # Conn FW: 0x00 0x01
        data = b"\x02\x00\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\x00\x00\x00\x00"
        result = parse_vertuonext_machine_info(data)
        assert result["hardware_version"] == "5.12"
        assert result["firmware_version"] == "2.56"

    def test_too_short_raises(self) -> None:
        with pytest.raises(ValueError, match="10 bytes"):
            parse_vertuonext_machine_info(b"\x00\x00\x00")


# ---------------------------------------------------------------------------
# General user settings parsing
# Verified against: CharacGeneralUserSettings
#   bytes 0-1: machineAPOTime (2-byte unsigned LSB)
#   byte 2: waterHardness (unsigned)
# ---------------------------------------------------------------------------


class TestGeneralUserSettings:
    def test_normal(self) -> None:
        # APO time: 0xE8 0x03, not reported
        # Water hardness: 0x02
        # Active time: 0x0F
        data = b"\xe8\x03\x02\x0f"
        result = parse_general_user_settings(data)
        assert result == {"water_hardness": 2}

    def test_zero_values(self) -> None:
        data = b"\x00\x00\x00\x00"
        result = parse_general_user_settings(data)
        assert result["water_hardness"] == 0

    def test_write_is_the_app_frame(self) -> None:
        assert build_water_hardness(0) == b"\xff\xff\x00\xff"
        assert build_water_hardness(4) == b"\xff\xff\x04\xff"

    def test_write_round_trips_the_level(self) -> None:
        for level in range(5):
            data = build_water_hardness(level)
            assert parse_general_user_settings(data)["water_hardness"] == level

    def test_write_rejects_levels_the_app_never_offers(self) -> None:
        for level in (-1, 5, 6, 255):
            with pytest.raises(ValueError):
                build_water_hardness(level)

    def test_max_water_hardness(self) -> None:
        data = b"\x00\x00\xff\x00"
        result = parse_general_user_settings(data)
        assert result["water_hardness"] == 255

    def test_too_short_raises(self) -> None:
        with pytest.raises(ValueError, match="4 bytes"):
            parse_general_user_settings(b"\x00\x00")


# ---------------------------------------------------------------------------
# Error information parsing
# Verified against: CharacErrorInformation
#   byte 0: errorSelectionIndex
#   bytes 1-2: errorCode (2-byte unsigned LSB)
# ---------------------------------------------------------------------------


class TestErrorInformation:
    def test_no_error(self) -> None:
        # errorSelectionIndex=0, errorCode=0x0000
        data = b"\x00\x00\x00"
        result = parse_error_information(data)
        assert result["error_code"] == 0

    def test_error_code_lsb(self) -> None:
        # errorSelectionIndex=0, errorCode: low=0x15, high=0x05 -> 0x0515 = 1301
        data = b"\x00\x15\x05"
        result = parse_error_information(data)
        assert result["error_code"] == 1301

    def test_selection_index(self) -> None:
        # Slot 1, the error log, holding 219
        result = parse_error_information(b"\x01\xdb\x00" + bytes(16))
        assert result == {"error_selection_index": 1, "error_code": 219}

    def test_too_short_raises(self) -> None:
        with pytest.raises(ValueError, match="3 bytes"):
            parse_error_information(b"\x00\x00")


# ---------------------------------------------------------------------------
# Venus BLE advertisement
#
# Unlike the rest of this file, these vectors are not from the APK: they were
# captured live from a Vertuo Pop (CV2) while the connected integration was
# reporting state over GATT. Every state matched the connected reading, which
# is what establishes that the advertisement carries the same MachineStatus
# bytes as CHAR_MACHINE_STATUS.
# ---------------------------------------------------------------------------


class TestVenusAdvertisement:
    def test_company_id_matches_real_captures(self) -> None:
        """Real machines advertise under 0x2502, not the registered 0x0225.

        Every advertisement captured from hardware and pasted into issue #1
        reaches Home Assistant as manufacturer_data={9474: ...}, and 9474 is
        0x2502. The Bluetooth SIG assigns 0x0225 to Nestle Nespresso S.A., but
        the firmware emits the octets the wrong way round, and the dict key is
        whatever was decoded off the wire. Match the capture, not the registry.
        """
        assert NESPRESSO_COMPANY_IDS[0] == 0x2502
        assert NESPRESSO_COMPANY_IDS[0] == 9474
        assert 0x0225 in NESPRESSO_COMPANY_IDS

    def test_payload_is_found_under_the_captured_company_id(self) -> None:
        """A capture straight out of issue #1 must be picked up."""
        captured = {9474: bytes.fromhex("408900000000")}
        assert nespresso_manufacturer_data(captured) == bytes.fromhex("408900000000")

    def test_payload_is_found_under_the_registered_company_id(self) -> None:
        assert nespresso_manufacturer_data(
            {0x0225: bytes.fromhex("408900000000")}
        ) == bytes.fromhex("408900000000")

    def test_other_manufacturers_are_ignored(self) -> None:
        assert nespresso_manufacturer_data({0x004C: b"\x01\x02"}) is None
        assert nespresso_manufacturer_data({}) is None

    def test_power_save_head_open(self) -> None:
        result = parse_venus_advertisement(bytes.fromhex("400900000000"))
        assert result["machine_state"] == "power_save"
        assert result["brewing_unit_closed"] is False

    def test_ready_head_closed(self) -> None:
        result = parse_venus_advertisement(bytes.fromhex("408200000000"))
        assert result["machine_state"] == "ready"
        assert result["brewing_unit_closed"] is True

    def test_heatup(self) -> None:
        result = parse_venus_advertisement(bytes.fromhex("408100000000"))
        assert result["machine_state"] == "heating"

    def test_standby(self) -> None:
        result = parse_venus_advertisement(bytes.fromhex("400c00000000"))
        assert result["machine_state"] == "standby"

    def test_capsule_reading_uses_high_nibble(self) -> None:
        """state 17 needs byte2 bits 4-7, not a flag in byte2."""
        result = parse_venus_advertisement(bytes.fromhex("408110000000"))
        assert result["machine_state"] == "capsule_reading"
        assert result["brewing_unit_closed"] is True

    def test_captured_advertisements_report_a_final_pairing_key(self) -> None:
        """Every issue #1 capture starts 0x40, which is bits 5-6 = FINAL.

        That machine was onboarded, which is what the connected reads showed
        at the same time.
        """
        result = parse_venus_advertisement(bytes.fromhex("408200000000"))
        assert result["pairing_key_state"] == "final"

    def test_undefined_pairing_key_is_readable_without_connecting(self) -> None:
        """The state a Creatista sat in after onboarding failed to take.

        A machine reporting this refuses every connected read, so the
        advertisement is the only place its pairing state stays visible.
        """
        result = parse_venus_advertisement(bytes.fromhex("608200000000"))
        assert result["pairing_key_state"] == "undefined"
        assert result["machine_state"] == "ready"

    def test_brewing(self) -> None:
        """Observed live: CAPSULE_READING -> BREWING -> READY."""
        result = parse_venus_advertisement(bytes.fromhex("408400000000"))
        assert result["machine_state"] == "brewing"

    def test_no_alarm_flags_when_idle(self) -> None:
        result = parse_venus_advertisement(bytes.fromhex("400900000000"))
        assert result["water_tank_empty"] is False
        assert result["descaling_needed"] is False
        assert result["cleaning_needed"] is False
        assert result["capsule_container_full"] is False
        assert result["error_present"] is False

    def test_alarm_flags_decode_from_byte0(self) -> None:
        """byte0 bit0 water, bit1 cleaning, bit2 descaling, bit4 error."""
        result = parse_venus_advertisement(bytes.fromhex("571200000000"))
        assert result["water_tank_empty"] is True
        assert result["cleaning_needed"] is True
        assert result["descaling_needed"] is True
        assert result["error_present"] is True

    def test_capsule_container_full_is_byte1_bit6(self) -> None:
        result = parse_venus_advertisement(bytes.fromhex("404200000000"))
        assert result["capsule_container_full"] is True
        assert result["machine_state"] == "ready"

    def test_returns_none_for_short_payload(self) -> None:
        assert parse_venus_advertisement(b"@	") is None

    def test_returns_none_for_missing_payload(self) -> None:
        assert parse_venus_advertisement(None) is None


class TestCapsCounter:
    """The machine keeps this count, and it is two bytes MSB first."""

    def test_round_trip(self) -> None:
        for value in (0, 1, 255, 256, 300, 4242, 65535):
            assert parse_caps_counter(build_caps_counter(value)) == value

    def test_byte_order_is_msb_first(self) -> None:
        assert build_caps_counter(0x0102) == b"\x01\x02"

    def test_rejects_what_two_bytes_cannot_hold(self) -> None:
        for value in (-1, 65536, 100000):
            with pytest.raises(ValueError):
                build_caps_counter(value)


class TestMilkUnitState:
    """The low nibble of status byte 2, which the vendor SDK never reads.

    Every payload here is from a Vertuo Creatista, captured by watching the
    machine while a coffee and then a milk froth were made by hand.
    """

    def test_the_frother_run(self) -> None:
        """1 while warm, 2 for exactly as long as the frother ran."""
        assert _milk("4083210001003f00") == "ready"
        assert _milk("4083220001003f00") == "frothing"
        assert _milk("4083210001003f00") == "ready"

    def test_the_coffee_run(self) -> None:
        """Offline from cold, and still not frothing through a whole brew."""
        for payload in (
            "4002000001003f00",  # ready, head open
            "4081100001003f00",  # reading the capsule
            "4084000001003f00",  # brewing
            "4082000001003f00",  # ready again
        ):
            assert _milk(payload) == "offline"
        assert _milk("4082010001003f00") == "ready"

    def test_the_documented_bit_stayed_clear(self) -> None:
        """Byte 1 bit 4 is what the SDK calls milkFrotherRunning.

        It never fired on this machine, so the frother flag has to come from
        the nibble or it would have read False for the whole 68 seconds.
        """
        frothing = bytes.fromhex("4083220001003f00")
        assert not _get_bit(frothing[1], 4)
        assert parse_vertuonext_status(frothing)["milk_frother_running"] is True

    def test_the_whole_nibble_is_named(self) -> None:
        for value in range(16):
            payload = bytes([0x40, 0x83, 0x20 | value, 0, 1, 0, 0x3F, 0])
            assert parse_vertuonext_status(payload)["milk_unit_state"] != "unknown"


class TestBrewingUnit:
    """Byte 1 bit 7, from the same Vertuo Creatista captures.

    The machine cleared it 14 seconds into a milk cleaning that nobody had
    touched the head for, so a reader of this bit has to expect it to move
    with no one at the machine.
    """

    def test_it_follows_the_head_when_someone_moves_it(self) -> None:
        """Open while a capsule went in, closed once the machine read it."""
        assert not _closed("4002000001003f00")
        assert _closed("4081100001003f00")

    def test_the_machine_can_clear_it_alone(self) -> None:
        """Ready with a milk cleaning wanted, 18 seconds apart.

        The two payloads differ in nothing but this bit.
        """
        assert _closed("4082040001003f00")
        assert not _closed("4002040001003f00")


def _milk(payload: str) -> str:
    return str(parse_vertuonext_status(bytes.fromhex(payload))["milk_unit_state"])


def _closed(payload: str) -> bool:
    return bool(parse_vertuonext_status(bytes.fromhex(payload))["brewing_unit_closed"])


# ---------------------------------------------------------------------------
# Expert status (MachineMonitoringOperations.fromByteToBuilder, bits MSB first,
# bits 40-47 from byte 0 of CHAR_MACHINE_PARAMS)
# ---------------------------------------------------------------------------


class TestExpertStatus:
    # Captured from a Nespresso Expert, firmware 5.0, after onboarding.
    REAL = bytes.fromhex("44027fec80000000")

    def test_real_capture(self) -> None:
        result = parse_expert_status(self.REAL, b"\x02")
        assert result["machine_state"] == "ready"
        assert result["pairing_key_state"] == "final"
        assert result["descaling_needed"] is True
        assert result["water_tank_empty"] is False
        assert result["error_present"] is False
        assert result["capsule_container_full"] is False
        assert result["brewing_unit_closed"] is True

    def test_vertuo_parser_misreads_expert(self) -> None:
        assert parse_vertuonext_status(self.REAL)["machine_state"] == "unknown"

    def test_lever_open(self) -> None:
        assert parse_expert_status(self.REAL, bytes(1))["brewing_unit_closed"] is False

    def test_lever_unknown_without_params(self) -> None:
        assert "brewing_unit_closed" not in parse_expert_status(self.REAL)

    def test_lever_from_params_alone(self) -> None:
        """A params notification carries the lever without the status."""
        assert parse_expert_lever(b"\x02") is True
        assert parse_expert_lever(b"\x02\x00\x00") is True
        assert parse_expert_lever(b"\x00") is False
        # Only bit 1 of byte 0 counts.
        assert parse_expert_lever(b"\xfd\xff") is False

    def test_lever_needs_params(self) -> None:
        with pytest.raises(ValueError):
            parse_expert_lever(b"")

    def test_brewing_with_stock(self) -> None:
        # tank empty, container full, state 4, 42 capsules, which is not read
        data = bytes((0x01, 0x44, 42 >> 3, (42 & 0x07) << 5, 0, 0, 0, 0))
        result = parse_expert_status(data, b"\x02")
        assert result["machine_state"] == "brewing"
        assert result["water_tank_empty"] is True
        assert result["capsule_container_full"] is True
        assert "capsule_stock" not in result


# ---------------------------------------------------------------------------
# Command response (CommandResponseBuilder: byte 3 code, byte 4 reason)
# ---------------------------------------------------------------------------


class TestCommandResponse:
    def test_expert_brew_ack(self) -> None:
        # Captured from a Nespresso Expert that brewed a lungo.
        rsp = bytes.fromhex("8305012000000000000000000000000000000000")
        assert parse_command_response(rsp) == ("ack", None)

    def test_refused_slider_not_opened(self) -> None:
        assert parse_command_response(bytes((0x83, 0x05, 0x02, 0x24, 18))) == (
            "conditions_not_fulfilled",
            "slider_not_opened",
        )

    def test_refused_capsule_container_full(self) -> None:
        assert parse_command_response(bytes((0x83, 0x05, 0x02, 0x24, 3)))[1] == (
            "capsule_container_full"
        )

    # The app takes an unnamed reason, a missing one and 0xFF as success
    # (BrewOperations.completeIfValid accepts DONE and UNDEFINED).
    def test_unnamed_reason_is_not_a_refusal(self) -> None:
        assert parse_command_response(bytes((0x83, 0x05, 0x02, 0x24, 0x7F))) == (
            "unknown",
            None,
        )
        assert parse_command_response(bytes((0x83, 0x05, 0x02, 0x24, 0))) == (
            "unknown",
            None,
        )

    def test_missing_reason_is_not_a_refusal(self) -> None:
        assert parse_command_response(bytes((0x83, 0x05, 0x01, 0x24))) == (
            "unknown",
            None,
        )

    def test_out_of_range(self) -> None:
        assert parse_command_response(bytes((0x83, 0x05, 0x01, 0x36))) == (
            "out_of_range",
            None,
        )

    def test_invalid_is_not_a_refusal(self) -> None:
        assert parse_command_response(bytes((0x83, 0x05, 0x01, 0xFF))) == (
            "unknown",
            None,
        )

    def test_unknown_or_short(self) -> None:
        assert parse_command_response(bytes((0x83, 0x05, 0x01, 0x11))) == (
            "unknown",
            None,
        )
        assert parse_command_response(bytes((0x83, 0x05))) == ("unknown", None)
