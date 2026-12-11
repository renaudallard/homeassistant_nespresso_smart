# BLE Protocol Documentation

The Nespresso Smart app communicates with coffee machines over Bluetooth Low Energy (BLE). Three distinct protocol families exist, one per hardware generation.

## Table of Contents

- [Barista (Original Line)](#barista-original-line)
- [Vertuo Next (Venus Line)](#vertuo-next-venus-line)
- [VMini (Vertuo Up)](#vmini-vertuo-up)
- [Command Protocol](#command-protocol)
- [Byte Sequence Transfer (BST) Protocol](#byte-sequence-transfer-bst-protocol)
- [Machine Status Byte Format](#machine-status-byte-format)
- [Machine Info Format](#machine-info-format)
- [Encryption](#encryption)
- [Connection Management](#connection-management)

---

## Barista (Original Line)

Source: `com.sdataway.barista.sdk.GATTattributes.DeviceGATTAttributes`

### Services

| Service | UUID |
|---------|------|
| BASIC_SERVICE | `65241910-0253-11E7-93AE-92361F002671` |
| MACHINE_SERVICE | `65241920-0253-11E7-93AE-92361F002671` |
| ERROR_INFORMATION_SERVICE | `65241930-0253-11E7-93AE-92361F002671` |
| MILK_RECIPE_SERVICE | `65241990-0253-11E7-93AE-92361F002671` |
| HMI_SERVICE | `652419A0-0253-11E7-93AE-92361F002671` |

### Characteristics

| Characteristic | UUID | Access |
|---------------|------|--------|
| CHAR_PROFILE_VERSION | `65243A11-0253-11E7-93AE-92361F002671` | Read |
| CHAR_MACHINE_STATUS | `65243A12-0253-11E7-93AE-92361F002671` | Read/Notify |
| CHAR_ERROR_SELECTION | `65243A13-0253-11E7-93AE-92361F002671` | Write |
| CHAR_RECIPE_SELECTION | `65243A19-0253-11E7-93AE-92361F002671` | Write |
| CHAR_LANGUAGE | `65243A1A-0253-11E7-93AE-92361F002671` | Write |
| CHAR_MACHINE_INFO | `65243A21-0253-11E7-93AE-92361F002671` | Read |
| CHAR_MACHINE_SPECIFIC_PARAMS | `65243A22-0253-11E7-93AE-92361F002671` | Read/Write |
| CHAR_ERROR_INFORMATION | `65243A23-0253-11E7-93AE-92361F002671` | Read |
| CHAR_RECIPE_COMMAND | `65243A29-0253-11E7-93AE-92361F002671` | Write |
| CHAR_SERIAL_NUMBER | `65243A31-0253-11E7-93AE-92361F002671` | Read |
| CHAR_RECIPE_RESPONSE | `65243A39-0253-11E7-93AE-92361F002671` | Read/Notify |
| CHAR_CMID | `65243A41-0253-11E7-93AE-92361F002671` | Read/Write |
| CHAR_COMMAND_REQ | `65243A42-0253-11E7-93AE-92361F002671` | Write |
| CHAR_RECIPE_INFORMATION | `65243A49-0253-11E7-93AE-92361F002671` | Read |
| CHAR_CMID_TYPE | `65243A51-0253-11E7-93AE-92361F002671` | Read |
| CHAR_COMMAND_RSP | `65243A52-0253-11E7-93AE-92361F002671` | Read/Notify |
| CHAR_TX_LEVEL_CHANGE_REQUEST | `65243A61-0253-11E7-93AE-92361F002671` | Write |

---

## Vertuo Next (Venus Line)

Source: `com.sdataway.vertuonext.sdk.GATTattributes.DeviceGATTAttributes`

### Services

| Service | UUID |
|---------|------|
| BASIC_SERVICE | `06AA1910-F22A-11E3-9DAA-0002A5D5C51B` |
| MACHINE_SERVICE | `06AA1920-F22A-11E3-9DAA-0002A5D5C51B` |
| ERROR_INFORMATION_SERVICE | `06AA1930-F22A-11E3-9DAA-0002A5D5C51B` |
| USER_SETTINGS_SERVICE | `06AA1940-F22A-11E3-9DAA-0002A5D5C51B` |
| WIFI_CONFIGURATION_SERVICE | `06AA1990-F22A-11E3-9DAA-0002A5D5C51B` |

### Characteristics

| Characteristic | UUID | Access |
|---------------|------|--------|
| CHAR_PROFILE_VERSION | `06AA3A11-F22A-11E3-9DAA-0002A5D5C51B` | Read |
| CHAR_MACHINE_STATUS | `06AA3A12-F22A-11E3-9DAA-0002A5D5C51B` | Read/Notify |
| CHAR_ERROR_SELECTION | `06AA3A13-F22A-11E3-9DAA-0002A5D5C51B` | Write |
| CHAR_WIFI_SETUP | `06AA3A19-F22A-11E3-9DAA-0002A5D5C51B` | Write |
| CHAR_MACHINE_INFO | `06AA3A21-F22A-11E3-9DAA-0002A5D5C51B` | Read |
| CHAR_MACHINE_SPECIFIC_PARAMS | `06AA3A22-F22A-11E3-9DAA-0002A5D5C51B` | Read/Write |
| CHAR_ERROR_INFORMATION | `06AA3A23-F22A-11E3-9DAA-0002A5D5C51B` | Read |
| CHAR_WIFI_CURRENT_SETUP | `06AA3A29-F22A-11E3-9DAA-0002A5D5C51B` | Read |
| CHAR_SERIAL_NUMBER | `06AA3A31-F22A-11E3-9DAA-0002A5D5C51B` | Read |
| CHAR_WIFISCANSELECTION | `06AA3A39-F22A-11E3-9DAA-0002A5D5C51B` | Write |
| CHAR_CMID | `06AA3A41-F22A-11E3-9DAA-0002A5D5C51B` | Read/Write |
| CHAR_COMMAND_REQ | `06AA3A42-F22A-11E3-9DAA-0002A5D5C51B` | Write |
| CHAR_GENERAL_USER_SETTINGS | `06AA3A44-F22A-11E3-9DAA-0002A5D5C51B` | Read/Write |
| CHAR_WIFISCANRESULT | `06AA3A49-F22A-11E3-9DAA-0002A5D5C51B` | Read/Notify |
| CHAR_CMID_TYPE | `06AA3A51-F22A-11E3-9DAA-0002A5D5C51B` | Read |
| CHAR_COMMAND_RSP | `06AA3A52-F22A-11E3-9DAA-0002A5D5C51B` | Read/Notify |
| CHAR_TX_LEVEL_CHANGE_REQUEST | `06AA3A61-F22A-11E3-9DAA-0002A5D5C51B` | Write |
| CHAR_IOTMARKETNAME | `06AA3A79-F22A-11E3-9DAA-0002A5D5C51B` | Read |

### General User Settings

Source: `CharacGeneralUserSettings`, 4 bytes.

| Bytes | Field | Notes |
|-------|-------|-------|
| 0-1 | machineAPOTime (unsigned LSB) | Never read by the app, unit unknown |
| 2 | waterHardness | Hardness level |
| 3 | activeTime2StandBy | Never read by the app |

The app only writes this characteristic to set the water hardness, and then
sends `0xFFFF` in bytes 0-1 and `0xFF` in byte 3. A Vertuo Next and a
Creatista both read back 255 in bytes 0-1 with no auto power off setting in
the app, so that value is most likely "not set" rather than a delay. The
integration writes the water hardness with the same frame, `FF FF <level> FF`,
and offers the same levels as the app, 0 to 4.

---

## VMini (Vertuo Up)

Source: `com.sdataway.vmini.sdk.GATTattributes.DeviceGATTAttributes`

### Services

| Service | UUID |
|---------|------|
| BASIC_SERVICE | `96600100-526E-4676-A11A-AF1EB848165B` |
| DEVICE_INFO (Standard BLE) | `0000180A-0000-1000-8000-00805F9B34FB` |
| MACHINE_CONTROL_POINT_SERVICE | `E0F00100-5C88-455F-98BA-CFE7DB1A7D1D` |
| WIFI_CONFIGURATION_SERVICE | `E0F00200-5C88-455F-98BA-CFE7DB1A7D1D` |
| FOTA_SERVICE | `E0F00300-5C88-455F-98BA-CFE7DB1A7D1D` |
| SHADOW_SERVICE | `E0F00500-5C88-455F-98BA-CFE7DB1A7D1D` |

### Characteristics - Basic Service

| Characteristic | UUID | Access |
|---------------|------|--------|
| CHAR_PROFILE_VERSION | `96600101-526E-4676-A11A-AF1EB848165B` | Read |
| CHAR_SERIAL_NUMBER | `96600102-526E-4676-A11A-AF1EB848165B` | Read |
| CHAR_PAIRING_STATUS | `96600103-526E-4676-A11A-AF1EB848165B` | Read/Notify |
| CHAR_ASSET_VERSIONS | `96600104-526E-4676-A11A-AF1EB848165B` | Read |
| CHAR_MACHINETOKEN | `96600105-526E-4676-A11A-AF1EB848165B` | Read/Write |

### Characteristics - Device Info (Standard BLE SIG)

| Characteristic | UUID | Access |
|---------------|------|--------|
| CHAR_MODEL_NUMBER | `00002A24-0000-1000-8000-00805F9B34FB` | Read |
| CHAR_FIRMWARE_REVISION | `00002A26-0000-1000-8000-00805F9B34FB` | Read |
| CHAR_SOFTWARE_REVISION | `00002A28-0000-1000-8000-00805F9B34FB` | Read |
| CHAR_MANUFACTURER_NAME | `00002A29-0000-1000-8000-00805F9B34FB` | Read |

### Characteristics - Machine Control Point

| Characteristic | UUID | Access |
|---------------|------|--------|
| CHAR_REQUEST | `E0F00101-5C88-455F-98BA-CFE7DB1A7D1D` | Write |
| CHAR_RESPONSE | `E0F00102-5C88-455F-98BA-CFE7DB1A7D1D` | Read/Notify |

### Characteristics - WiFi Configuration

| Characteristic | UUID | Access |
|---------------|------|--------|
| CHAR_WIFISETTINGSSETUP | `E0F00201-5C88-455F-98BA-CFE7DB1A7D1D` | Write |
| CHAR_WIFICURRENTSETTING | `E0F00202-5C88-455F-98BA-CFE7DB1A7D1D` | Read |
| CHAR_WIFISCANSELECTION | `E0F00203-5C88-455F-98BA-CFE7DB1A7D1D` | Write |
| CHAR_WIFISCANSSIDSELECTED | `E0F00204-5C88-455F-98BA-CFE7DB1A7D1D` | Read/Notify |
| CHAR_WIFIMACADDRESS | `E0F00205-5C88-455F-98BA-CFE7DB1A7D1D` | Read |
| CHAR_WIFIIOTMARKET | `E0F00206-5C88-455F-98BA-CFE7DB1A7D1D` | Read |

### Characteristics - FOTA (Firmware Over The Air)

| Characteristic | UUID | Access |
|---------------|------|--------|
| CHAR_FOTACOMMAND | `E0F00301-5C88-455F-98BA-CFE7DB1A7D1D` | Write |
| CHAR_FOTASTATUS | `E0F00302-5C88-455F-98BA-CFE7DB1A7D1D` | Read/Notify |

### Characteristics - Shadow (Device Twin)

| Characteristic | UUID | Access |
|---------------|------|--------|
| CHAR_SHADOWHEADER | `E0F00501-5C88-455F-98BA-CFE7DB1A7D1D` | Read/Write |
| CHAR_SHADOWUPDATE | `E0F00502-5C88-455F-98BA-CFE7DB1A7D1D` | Read/Notify |

### What a Vertuo Up returns

Read off a Vertuo Up on firmware 4.5.3 (PR 18). It has no Device Information
service, so the 2A2x characteristics above cannot be read.

- **CHAR_ASSET_VERSIONS**: assets separated by `;`, each `name,version,required`,
  e.g. `fmw-main,4.5.3,1.1.0;recipe,4.5.0,1.1.0;hmi,1.2.2,1.0.0;fmw-connectivity,3.18.0,2.0.0`.
  The firmware version is the `fmw-main` one.
- **CHAR_SHADOWHEADER**: the schema, `name,type` pairs separated by `;`:
  `machineStatus,str;descalingAlert,bool;lastCoffeeFamilyID,int;volumeCustomization,str;temperatureCustomization,str;waterHardness,int;errorCode,str;firstCoffee,bool;firstRinsing,bool;recipeTag,str;customizationType,str`.
- **CHAR_SHADOWUPDATE**: one value per schema field, separated by `,`. A list
  value separates its items with `;`. The value ends at the first NUL, and the
  bytes after it are not part of it: one read returned `vol and temp` followed
  by `\0 temp\0temp`. Booleans are `0` or `1`.
- `machineStatus` seen so far: `ready`, `standby`, `brew/black reading`,
  `brew/running`, `brew/waiting for top up`, `brew/top up`. `errorCode` reads
  `no error` when there is none.
- One coffee with a top-up went `brew/black reading`, `brew/running`,
  `brew/waiting for top up`, `brew/top up` when the button was pressed, back
  to `brew/waiting for top up`, and `ready` once the capsule was ejected.
- In that coffee `CHAR_SHADOWUPDATE` notified only `brew/waiting for top up`,
  `brew/top up` and `ready` (fw 4.5.3). `brew/black reading` and
  `brew/running` were only seen by reading it, so the start of a pour is only
  known from a poll. `lastCoffeeFamilyID` changed from 4 to 1 between the
  read that saw `brew/black reading` and the one that saw `brew/running`.

---

## Command Protocol

Source: `com.sdataway.barista.sdk.models.CCommandReq`, `CCommandRsp`

Used by Barista and Vertuo Next machines for structured command/response communication.

### CCommandReq (Request)

Written to `CHAR_COMMAND_REQ`. Wire format (19 bytes total):

```
Offset  Size    Field
0       1       cmdID (unsigned byte)
1       1       subCmdID (unsigned byte)
2       1       dataControl (bitfield, see below)
3-18    0-16    data payload
```

Note: The CCommandReq model class uses `short` for cmdID/subCmdID, but the
characteristic handler (`CharacCommandReq.java`) writes them as single bytes
via `setByteUnsigned()` at offsets 0, 1, 2. Verified for both Barista and Vertuo Next.

### CCommandRsp (Response)

Read from `CHAR_COMMAND_RSP` (via notification). Same wire format as request:

```
Offset  Size    Field
0       1       cmdID (unsigned byte)
1       1       subCmdID (unsigned byte)
2       1       dataControl (unsigned byte)
3-18    0-16    data payload
```

### Brew Response Codes

Source: `com.nestle.connecteddevices.nespresso.internal.prodigio.CommandResponseBuilder`
in the Original line app (`com.nespresso.activities`), checked in 3.43.0

Byte 3 of the answer to a brew command is the code, and byte 4 the reason
when the machine refused:

| Byte 3 | Meaning |
|--------|---------|
| 0x20 | ACK |
| 0x24 | Conditions not fulfilled, reason in byte 4 |
| 0x36 | Out of range |
| 0xFF | Invalid |

| Byte 4 | Reason |
|--------|--------|
| 1, 2 | Invalid state |
| 3 | Capsule container full |
| 4 | Obstacle detected |
| 5 | Descaling on |
| 6 | Last action not finished |
| 7 | Not abortable action |
| 8 | Slider open |
| 9 | No programmed brew active |
| 16 | Pump running |
| 17 | Motor running |
| 18 | Slider not opened since the last brew |

`BrewOperations.completeIfValid` fails a brew only on out of range or a named
reason. Anything else, 0xFF and an unnamed reason included, decodes as
`UNDEFINED` and counts as success. The app reads the answer into 20 bytes, and
an Expert that brewed answered with 20, `83 05 01 20` and zeros, the only
answer seen so far.

### DataControl Bitfield

```
Bit 0-4  (mask 0x1F): dataLength    - payload byte count (0-31)
Bit 6    (mask 0x40): toggleFlag    - packet sequence toggle
Bit 7    (mask 0x80): hasNextPackage - more packets follow
```

### Recipe Commands

Source: `com.sdataway.barista.sdk.models.RecipeCommand`

| Command | Value | Description |
|---------|-------|-------------|
| INSERT | 0 | Insert recipe at position |
| APPEND | 1 | Append recipe to list |
| REPLACE | 2 | Replace recipe at position |
| DELETE | 3 | Delete recipe at position |
| MOVE | 4 | Move recipe to new position |
| SET_TEMPORARY | 5 | Set as temporary recipe |
| CLEAR | 6 | Clear all recipes |
| GET | 7 | Get recipe at position |
| COUNT | 8 | Get recipe count |
| GET_CRCS | 9 | Get CRC checksums |
| GET_ID | 10 | Get recipe ID |

### Recipe Phase Structure

Source: `com.sdataway.barista.sdk.models.Phase`

Each recipe phase serializes to 6 bytes (MSB format):

```
Offset  Size  Field           Range
0-1     2     motorSpeed      300-4000 RPM
2-3     2     acceleration    50-2000
4       1     temperature     0-70 C
5       1     durationSeconds 0-240 s
```

---

## Byte Sequence Transfer (BST) Protocol

**Nothing in the app uses this.** `ByteSequenceTransfer` and `BSTProtocol` are
referenced by 15 files and every one of them is inside `com/sdataway/ble2`. No
machine SDK drives them: `VertuoNextDevice` has no recipe or BST method at all,
and `VertuoNextMachine`'s only `BSTProtocol` reference borrows a constant as a
magic byte. It is dead code in v1.2.5, kept here because the format is
documented and may become useful, not because it was ever observed on the wire.

The integration had a BST fallback for Vertuo brewing. It was removed once a
Creatista proved the point: `CMD_INIT` gets no `RSP_INIT`, which is what a
machine that does not implement BST on the command characteristic would do.


Source: `com.sdataway.ble2.BSTProtocol`

Used for transferring large data payloads (recipes, firmware) that exceed the 20-byte BLE MTU.

### Constants

| Constant | Value | Description |
|----------|-------|-------------|
| PACKET_SIZE | 20 | Total BLE packet size |
| CMD_PAYLOAD_SIZE | 19 | Payload per command packet |
| SND_PAYLOAD_SIZE | 18 | Send data payload |
| RCV_PAYLOAD_SIZE | 18 | Receive data payload |
| MAX_GET_MISSING_SN | 9 | Max missing packet retries |

### Protocol Commands

| Command | Value | Description |
|---------|-------|-------------|
| PROTOCOL_CMD_INIT | 0x01 | Initialize transfer session |
| PROTOCOL_CMD_NEXT | 0x02 | Request/send next packet |
| PROTOCOL_CMD_GET | 0x04 | Request specific packet by sequence number |
| PROTOCOL_CMD_DONE | 0x05 | Transfer complete |

### Protocol Responses

| Response | Value | Description |
|----------|-------|-------------|
| PROTOCOL_RSP_INIT | 0x11 | Init acknowledged |
| PROTOCOL_RSP_NEXT | 0x12 | Next packet data |
| PROTOCOL_RSP_NONE | 0x13 | No data ready |

### Packet Flags

| Flag | Mask | Description |
|------|------|-------------|
| FLAG_MASK_END_SN | 0x01 | Last packet in sequence |
| FLAG_MASK_ALTERNATE_FLAG | 0x02 | Alternating toggle for sequencing |
| FLAG_MASK_PADDING_FLAG | 0x04 | Packet contains padding bytes |

### BST Packet Structure

```
Byte 0:      Protocol command/response byte
Byte 1:      Flags + sequence info
Bytes 2-19:  Data payload (18 bytes)
```

### Transfer Flow

1. Sender sends `PROTOCOL_CMD_INIT` with total data length
2. Receiver responds with `PROTOCOL_RSP_INIT`
3. Sender sends data packets with `PROTOCOL_CMD_NEXT`, each containing 18 bytes of payload
4. Last packet has `FLAG_MASK_END_SN` set
5. If receiver detects missing packets, it requests them with `PROTOCOL_CMD_GET`
6. Transfer completes with `PROTOCOL_CMD_DONE`

### BST Data Model

- **BSTBuffer**: Manages the full data payload, split into BSTBatch groups (max 4590 bytes per batch)
- **BSTBatch**: Contains ordered list of BSTSnData packets for one batch
- **BSTSnData**: Individual packet with sequence number, flags, and 18-byte payload
- **BSTInterval**: Represents a range of missing packet sequence numbers

---

## Machine Status Byte Format

### Barista Machine Status

Source: `com.sdataway.barista.sdk.models.MachineStatus`

Read from `CHAR_MACHINE_STATUS`. Byte layout:

```
Byte 0:
  Bit 0:     bootloaderActive
  Bit 3:     errorPresent
  Bit 4:     isMotorRunning
  Bit 5:     isInductionHeatingActive
  Bits 5-6:  pairingKeyState = (byte[0] & 0x60) >> 5
             (dual interpretation: bits 5-6 are read BOTH individually
              AND as a combined 2-bit pairingKeyState field)
  Bit 6:     isLastCmidValid
  Bit 7:     isSetupComplete

Byte 1:
  machineState = (byte[1] & 0xFC) >> 2
```

### Vertuo Next Machine Status

Source: `com.sdataway.vertuonext.sdk.models.MachineStatus`

```
Byte 0:
  Bit 0:   waterTankEmpty
  Bit 1:   cleaningNeeded (brewing side only, see the milk nibble below)
  Bit 2:   descalingNeeded
  Bit 3:   ledSignalingActive
  Bit 4:   errorPresent
  Bits 5-6: pairingKeyState (PairingKeyState enum)
  Bit 7:   bootloaderActive

Byte 1:
  Bits 0-3: machineStateVenus low nibble
  Bit 4:    milkFrotherRunning
  Bit 5:    manualProgCupLengthInProgress
  Bit 6:    capsuleContainerFull
  Bit 7:    brewingUnitClosed

Byte 2:
  Bits 4-7: machineStateVenus high nibble

machineStateVenus = (byte[1] & 0x0F) + (byte[2] & 0xF0)
```

Bit 7 of byte 1 is the only one of these the machine has been seen to change on
its own. It does follow the head when someone moves it: on a Vertuo Creatista
it set at the instant the machine went to capsule reading after a capsule was
loaded, and read clear while the machine heated with the head open. On the same
machine it went clear 14 seconds into the milk cleaning the machine had asked
for and stayed clear for the remaining 167 seconds, and the owner confirmed
they never touched the head. That has been seen once, so it is not a rule, but
anything reading the bit has to expect it to move with nobody at the machine.

### Expert Machine Status

Source: the Nespresso app for Original line machines (`com.nespresso.activities`
3.43.0), `com.nestle.connecteddevices.nespresso.operations.coffeemachine.MachineMonitoringOperations.fromByteToBuilder`

The Expert advertises the Venus service UUID, so it is set up as a Vertuo Next,
but the app gives it the default Original line layout. `ExpertModule` takes any
machine whose Bluetooth name contains "Expert", ignoring case. The app reads the
status (`06AA3A12`) and byte 0 of the machine params (`06AA3A22`) and joins
them, status bytes 0 to 4 then that one byte, before decoding. It subscribes to
both, and so does a persistent connection here. Of the params, only the slider
is used here, so a params notification on its own updates it. Bits are counted
from the most significant bit of byte 0 (`ByteConversion.selectBit`):

```
Bit 0:      bootloaderActive
Bits 1-2:   pairingKeyState (the same bits as byte 0 & 0x60 on a Vertuo)
Bit 3:      errorPresent
Bit 5:      descalingNeeded
Bit 7:      waterTankEmpty
Bit 9:      capsuleContainerFull
Bits 12-15: machine state (low nibble of byte 1 only)
Bit 16:     capsuleStockLow
Bits 17-26: capsule stock, tracking off above 1000
Bit 27:     programmedBrewingActive
Bits 28-29: programmed brew event counter
Bits 30-31: capsule stock event counter
Bits 32-33: blocked machine event counter
Bit 46:     slider (brewing unit) closed, byte 0 of 06AA3A22 & 0x02
Bit 47:     obstacleDetected
```

States, from `MachineStateBuilder.defaultMachineStateFrom`, with the names used
here:

| Value | App | Here |
|-------|-----|------|
| 0 | RESET | reset |
| 1 | HEAT_UP | heating |
| 2 | READY | ready |
| 3 | DESCALING_READY | descaling_ready |
| 4 | BREWING | brewing |
| 5 | ADVANCED_SELECTION_MENU | advanced_menu |
| 6 | DESCALING | descaling |
| 7 | STEAM_OUT | emptying |
| 8 | ERROR | error |
| 9 | POWER_SAVE | power_save |
| 10 | OVER_HEAT | overheated |
| 11 | DIAGNOSTIC_MODE | service_mode |
| 12 | BLE_SETTINGS | ble_settings |
| 13 | FACTORY_RESET | factory_reset |
| 14 | WATER_HARDNESS_SETTINGS | water_hardness_settings |
| 15 | STAND_BY_DELAY_SETTINGS | standby_delay_settings |

The app reports STEAM_OUT as emptying, and the Expert's help screen says the
espresso light in its advanced menu means emptying the system. The capsule
counter (`06AA3A15`) reads `FF FF` while stock tracking is off
(`StockOperations.DEACTIVATION_VALUE`). Water hardness is written as three bytes,
`FF FF level`, to `06AA3A44` (`GeneralUserOperations.writeLevel`), levels 0 to 4.

A capture from an Expert on firmware 5.0, `44 02 7f ec 80 00 00 00`, reads as
ready, pairing key final, descaling needed and tracking off. Read with the
Vertuo layout it is state 114, which is not a Vertuo state. The app takes only
the pairing key state from an Expert's advertisement.

### VMini Pairing Status

Source: `com.sdataway.vmini.sdk.models.PairingStatus`

Read from `CHAR_PAIRING_STATUS`:

| Value | State |
|-------|-------|
| 0 | NOT_PAIRED |
| 1 | PAIRED |
| 2 | PAIRING_PROCESS_ONGOING |
| 255 | UNKNOWN |

---

### Milk unit status, byte 2 bits 0-3

Not in the APK. `MachineStatus` takes `(byte[1] & 0x0F) + (byte[2] & 0xF0)` for
the machine state and never touches the low nibble of byte 2.

Found by watching a Vertuo Creatista through a coffee and a frothing cycle. It
read 0 from cold, 1 once the machine was warm, and held 2 for exactly as long
as the frother ran, which are positions 0, 1 and 2 of the `milkUnitStatus` enum
the cloud reports for the same machine. That enum runs 0 to 15, and a nibble
holds 0 to 15.

Later captures on the same machine added 4 and 10, so five positions are
measured and every one of them lands where the cloud enum puts it. The names
for the other eleven are still the cloud's, applied to values nobody has seen
over Bluetooth yet.

| Value | Meaning | Seen over BLE |
|-------|---------|---------------|
| 0 | offline | yes |
| 1 | ready | yes |
| 2 | frothing | yes |
| 4 | cleaning | yes |
| 5 | heating | no |
| 6, 7, 14 | descaling ready, active, paused | no |
| 8, 9, 15 | rinsing ready, active, paused | no |
| 10 | blocked: menu | yes |
| 11, 12 | blocked: cleaning needed, descaling needed | no |
| 13 | waiting | no |

Value 10 held for the whole of a full cleaning cycle and cleared the instant
the machine went back to heating, which is what a machine sitting in its own
menu should look like.

On that same machine `byte[1]` bit 4, which the SDK calls
`milkFrotherRunning`, stayed clear through 68 seconds of frothing. The bit may
work on machines we have not seen, so the integration keeps it and ORs the
nibble in.

### Bytes 3 to 7, unread

The characteristic is eight bytes and nothing reads past byte 2, not this
integration and not `MachineStatus` in the APK.

Across the seventeen distinct payloads captured on a Vertuo Creatista, through
a coffee cycle, a frothing cycle, a full cleaning cycle, the machine's own menu,
an open brewing unit, standby and power save, byte 6 held `0x3F` and bytes 3, 5
and 7 held zero.

Byte 4 is not a constant. It read `0x00` in every power save sample and `0x01`
everywhere else, going to `0x01` when the machine woke and back to `0x00` when
it returned to power save. Standby keeps it at `0x01`, so it is not simply
awake or asleep, and it is the only one of these five bytes seen to move.

One machine is not enough to name byte 4, let alone the four that have not
moved. They are recorded here because the milk unit turned out to be hiding in
an ignored nibble of byte 2, and these are the next ignored bytes. A `nespresso.watch`
capture across a descaling or cleaning cycle would be the way to find out.

## Machine Info Format

Source: `com.sdataway.barista.sdk.characteristics.CharacMachineInfo`

Read from `CHAR_MACHINE_INFO`:

```
Offset  Size  Field
0-1     2     Hardware Version (MSB, parsed with getVersionV2())
2-3     2     Bootloader Version (MSB)
4-5     2     Firmware Version (MSB)
6-7     2     Bluetooth Version (MSB)
8-13    6     Device MAC Address
```

Version format (getVersionV2): `major.minor` from 2-byte MSB value.

---

## Authentication

Source: `com.sdataway.vertuonext.sdk.characteristics.CharacCMID`, `CharacCMIDType`, `CharacTXLevelChangeRequest`

Nespresso machines require **application-level authentication** after BLE pairing. Without writing a valid auth key (CMID), GATT characteristic reads are denied with `org.bluez.Error.NotPermitted`.

### Authentication Characteristics

| Characteristic | UUID | Access | Description |
|---------------|------|--------|-------------|
| CHAR_CMID (Auth Key) | `06AA3A41-F22A-11E3-9DAA-0002A5D5C51B` | Write | 8-byte auth key |
| CHAR_CMID_TYPE (Onboard Status) | `06AA3A51-F22A-11E3-9DAA-0002A5D5C51B` | Read/Notify | Pairing state enum |
| CHAR_TX_LEVEL_CHANGE_REQUEST | `06AA3A61-F22A-11E3-9DAA-0002A5D5C51B` | Write | 1-byte TX power level |

### CMID Type (Onboard Status) Values

Source: `com.sdataway.vertuonext.sdk.models.CCMIDType.CMIDTypeEnum`

| Value | State | Description |
|-------|-------|-------------|
| 0 | NONE | No auth key registered, ready to accept one |
| 1 | TEMPORARY | Auth key registered |
| 2 | FINAL | Auth key registered |
| 3 | UNDEFINED | A key was written and the machine did not accept it |
| 255 | UNKNOWN | Could not determine state |

`NONE` and `UNDEFINED` are the same condition as far as the app is concerned:
no usable key. `VertuoNextMachine.j` polls until the value is neither of them
and treats anything else as paired. A machine sitting on `UNDEFINED` holds a
key it cannot use and takes no other, and a factory reset is what clears it:
the one seen in that state went to `NONE` after the reset and to `FINAL` on the
next onboarding.

The same enum appears as `MachineStatus.machineBound`, decoded from bits 5-6 of
the first status byte, in both the Vertuo and the Barista SDK. Those bytes also
ride in the advertisement, so the pairing state can be read without connecting,
which is the only way to see it on a machine that refuses every read.

### WiFi Current Setup (06AA3A29)

Source: `CharacWifiCurrentSetup.updateValues`

A 60-byte record.

| Offset | Size | Field |
|--------|------|-------|
| 0 | 32 | SSID, null terminated |
| 32 | 1 | additional info |
| 33 | 1 | WiFi status |
| 34 | 4 | IPv4 address |
| 38 | 4 | subnet mask |
| 42 | 4 | gateway |
| 46 | 4 | DNS 1 |
| 50 | 4 | DNS 2 |
| 54 | 6 | BSSID |

The status the app displays is not simply byte 33. When byte 32 is non-zero it
takes precedence, which is how a specific reason such as `wrong_password` or
`no_internet` surfaces instead of a bare `not_connected`:

```java
status = getByteUnsigned(data, 0x21);
if (wifiAdditionalInfo > 0) status = wifiAdditionalInfo;
wifiStatus = WifiStatusEnum.valueOf(status);
```

`updateValues` decodes only the first 34 bytes. The address block is filled by
a separate method on the same class, `b([B)V`, which is easy to overlook: read
`updateValues` alone and you would conclude the machine never sends an address.
The integration decodes only the first 34 bytes, which is all the status needs.

### Auth Key Format

Source: `com.sdataway.vertuonext.sdk.models.CCMID`,
`com.nestle.us.nespresso.iot.PairingUtils`,
`IoTDataSourceVertuoNextImpl.h`

- **Size:** 8 bytes (`byte[] cMID = new byte[8]`)
- **Persistence:** Must be stored and reused on subsequent connections
- **Generation:** not random. The app derives it:

```
seed   = SHA-1(random UUID) as hex, first 32 chars     PairingUtils.generatePairingKey
bytes  = first 16 hex chars of seed, as 8 bytes        PairingUtils.prepareHashForPairing
cmid   = bytes shifted right one nibble, top nibble 8  PairingUtils.getBufferFromByteArray
```

`getBufferFromByteArray` ORs `0x80` into the first byte, so **every CMID the
app writes begins with the nibble 8**:

```
in   0123456789abcdef
out  80123456789abcde
```

The seed is what reaches the Nespresso cloud as `pairingKey`, and the derived
value reaches it as `secret`, base64 encoded. Only the derived value goes over
BLE, as `PairingKey.secret` in `VertuoNextMachine.j`.

Firmware appears to read that first nibble as a format marker. A Vertuo
Creatista on firmware 17.3 given a token without it acknowledged the write,
left `NONE` and settled on `UNDEFINED`, then refused every protected read.
Older machines accept a token with any first nibble, which is why this went
unnoticed. A generated key therefore carries the marker from the start: the
integration builds it as `8` plus 15 random nibbles, which is the same value the
derivation would have produced from a random seed.

The derivation still matters for a machine the app has already claimed, whose
seed the account holds. Shifting a hex string right by one nibble drops its last
character, so the two APK steps together are `8` followed by the seed's first 15
characters, and the integration accepts a 32 character seed at setup on that
basis. Seed `a1b2c3d4e5f60718293a4b5c6d7e8f90` gives CMID `8a1b2c3d4e5f6071`,
whose base64 is `ihssPU5fYHE=`, the value the account carries as `secret`.

### Onboarding Flow (First Connection)

Note: No BLE-level pairing (`createBond`/`pair()`) is needed. The APK does not
call `BluetoothDevice.createBond()`. Authentication is purely application-level.

Source: `VertuoNextMachine.j` and `VertuoNextMachine.setPairingKey` in the APK.

1. **Check Status**: Read `CHAR_CMID_TYPE`. `NONE` or `UNDEFINED` means the
   machine holds no usable key
2. **Set TX Level**: Write `0x01` (REDUCE_POWER) to
   `CHAR_TX_LEVEL_CHANGE_REQUEST`, as a Write Request. The machine really does
   lower its transmit power on this, and a receiver that is not within a metre
   or so loses it: on a Vertuo Creatista over an ESPHome proxy the link died
   280 ms after the acknowledgement, every time, and stayed up for minutes when
   the request was skipped. That is what the app's "stay within 3 ft" pairing
   instruction is about.

   It is a radio power hint and nothing more. The app skips it entirely when
   the advertisement already reports FINAL and writes the CMID anyway, and
   nothing in the app ever writes STANDARD_POWER back. A machine kept in range
   through the power drop still refused the CMID write on the Creatista, so it
   is not a precondition for pairing. That characteristic and
   `CHAR_CMID` both carry the write property and not write-without-response,
   and `AbstractCharacteristicHelper.writeToMachine` never sets a write type
   before blocking on the write callback, so every write the app makes is a
   request. The app skips this only for a machine
   already at `FINAL`, and abandons the attempt when the write fails
3. **Write Auth Key**: Write 8-byte random key to `CHAR_CMID`
4. **Poll**: Read `CHAR_CMID_TYPE` straight away and then once a second until it
   is neither `NONE` nor `UNDEFINED`, for up to 10 seconds. The write is
   acknowledged well before the machine decides what to do with it
5. **Retry**: The app repeats steps 2 to 4 up to four times, pausing 2 seconds
   between attempts. The integration uses two, and lets its own poll cycle
   supply the rest

### Subsequent Connection Flow

1. **Authenticate**: Write stored 8-byte auth key to `CHAR_CMID`
2. **Read**: All GATT characteristics are now accessible

### VMini Authentication

Source: `com.sdataway.vmini.sdk`

VMini uses a different authentication mechanism. Instead of an 8-byte CMID, it
writes a 36-byte MachineToken to `CHAR_MACHINE_TOKEN` (`96600102-526E-4676-A11A-AF1EB848165B`).

The token is the auth key encoded as UTF-8 and zero-padded to 36 bytes.

### A machine only takes a token once

A machine stores a CMID while it holds none, `CMID_TYPE` `0` (NONE), and never
again once one has taken. The app and the integration also write one at `3`
(UNDEFINED), but no machine has been seen to take it there: the one seen in that
state only left it through a factory reset. Write a
different key to a machine already at `FINAL` and it acknowledges the write, keeps
the key it has, and then refuses every protected read with ATT `0x02`, which
reaches a local adapter as `org.bluez.Error.NotPermitted`. This is confirmed on a
Vertuo Pop in issue #1: the same read of `06AA3A12` was refused for two days while
the machine held a foreign key, and returned data on the first attempt once the key
was cleared and the integration onboarded its own.

Nothing over BLE replaces a stored token. The official app has no such command
either and sends the user to a factory reset, which is also what the integration
now advises. Earlier versions tried to force a re-onboard on a `FINAL` machine.
It never worked on any machine and was removed.

---

## Brew Command Protocol

Source: `github.com/fsalomon/nespresso-expert-ble` (the original capture),
`github.com/bulldog5046/ha_nespresso_integration`, decompiled APK

**Where the command actually comes from.** Not from a Vertuo. It is the
Nespresso Expert's brew command, an Original line machine from 2017 that shares
this entire GATT profile: the same `06AA1910` and `06AA1920` services, the same
`06AA3A41` auth characteristic, and a token beginning `0x8` like every other.
`fsalomon/nespresso-expert-ble` builds it in one line, from a sniffer capture:

```js
var command = "0305070400000000";   // + temperature + volume
// temperature: low 01, medium 00, high 02
// volume: ristretto 00, espresso 01, lungo 02, hotwater 04, americano 05, recipe 07
```

That is byte for byte what this integration sends, values included, and it is
where bulldog's table came from too, which is why bulldog keys brewing to
`EXPERT`, `PRODIGIO` and `BLUE` rather than to any Vertuo.

So the command brews on an Expert, which has been seen with a log, and a
Vertuo brewing with it would be the anomaly: its firmware would have to keep a
handler from the Original line. One Vertuo Next was reported to brew, without
a log. Another on firmware 17.3 and a Vertuo Creatista on 17.3 accept the
write and do nothing, which is what a machine without that handler looks like.
Expect newer machines to behave the same way, which is why neither model gets
a brew button unless the option asks for it.

**Frame width.** `CharacCommandReq.setValue` allocates `0x13` = 19 bytes: three
header bytes and a fixed 16-byte data array, padded regardless of what
`dataControl` says is meaningful. This integration sent 10 bytes for a long time,
the width of the Expert capture above. An Expert also brews with the 19 byte
frame and answers `83 05 01 20` in 20 bytes. A Creatista and a Vertuo Next
acknowledge either width and do nothing. Reading `CHAR_COMMAND_RSP` back after the write gives 19
zero bytes, which an earlier version of the integration logged as the answer,
but with a subscription on it the Creatista sent nothing in three tries.

**The Vertuo app does not brew, over Bluetooth or otherwise.** `VertuoNextMachine`
never asks for a recipe, `configure()` is an empty stub, and the cloud has no
brew either: the seven remote operations the ECAPI exposes are descaling,
rinsing, emptying, FOTA, water hardness, keep-alive and cup customization. An
earlier version of this section claimed the app brews through AWS IoT, and
nothing supports that.

**It does write this characteristic, though.** `performFactoryReset` builds a
`CCommandReq` with `cmdID=3, subCmdID=7` and sends it, so the command channel is
live on a Vertuo and the machine parses what arrives on it. That matters for the
Creatista: it is not that the characteristic is dead, it is that no handler
answers `subCmdID=5`.

That single call is also the whole command vocabulary the APK gives us. Every
other `VertuoNextMachine` coroutine was decompiled and none of them constructs a
`CCommandReq`.

**An older app does not help, checked rather than assumed.** v0.3.10 bundles
only the `vertuonext` SDK, before the Barista and VMini ones existed, and its
`VertuoNextMachine` has the same coroutines as v1.2.5: pair, set the key,
factory reset, post pairing, status, firmware, water hardness, wifi, market,
disconnect. No brew, no recipe, no `CCommandReq` beyond the reset.

The brew vocabulary it does contain, `BrewAction`, `BREW_ACTION_NAME` and a
`BrewingOptions` carrying volume, recipe, temperature and customer, lives
entirely in `com.nestle.mse.iot.msl.mock.machine`, the simulator the developers
test against. `MockMachineInternal.executeSimulatedAction` drives it and no
radio is involved.

`EventConstants` is telemetry, not commands. Its `Action` type is a pair of
`actionName` and `shouldSendTelemetry`, and the list mixes `StartRecipe`,
`Rinsing` and `Descaling` with `NTC Broken`, `No water` and `Coffee left
blocked`. The machine does report those faults, so it plausibly reports a
recipe starting too, but that is an inference about a telemetry label rather
than a characteristic anyone has read.

### Simple Brew (Predefined Recipes)

Brew commands use the `CCommandReq` wire format written to `CHAR_COMMAND_REQ`
(`06AA3A42`). The Expert capture, and bulldog after it, use a 10-byte subset:

```
Offset  Value   CCommandReq Field   Description
0       3       cmdID               Brew command
1       5       subCmdID            Start brew
2       7       dataControl         Data length = 7 bytes
3       4       data[0]             Brew subtype
4-7     0       data[1-4]           Reserved
8       temp    data[5]             Temperature
9       brew    data[6]             Brew type
```

### Temperature Values

Source: the Expert capture, matched by bulldog

| Value | Level |
|-------|-------|
| 0 | Medium (default) |
| 1 | Low |
| 2 | High |

### Known Command IDs (cmdID=3 family)

| cmdID | subCmdID | Source | Description |
|-------|----------|--------|-------------|
| 3 | 5 | Expert capture, via bulldog | Start brew |
| 3 | 7 | APK (smali) | Factory reset |

### Brew Types

Source: the Expert capture, matched by bulldog

| Value | Type |
|-------|------|
| 0 | Ristretto |
| 1 | Espresso |
| 2 | Lungo |
| 4 | Hot Water |
| 5 | Americano |
| 7 | Custom |

Note: These values do NOT match the `VertuoNextRecipeType` enum ordinals from the
APK (ESPRESSO=0, LUNGO=1, EXTRALUNGO=2, CAPPUCCINO=3, LATTEMACCHIATO=4, CUSTOM=5).
The brew type byte uses a different encoding than the enum.

### APK Recipe Types

Source: `com.sdataway.vertuonext.machine.machine.actions.model.VertuoNextRecipeType`

| Ordinal | Type | String |
|---------|------|--------|
| 0 | ESPRESSO | "espresso" |
| 1 | LUNGO | "lungo" |
| 2 | EXTRALUNGO | "extralungo" |
| 3 | CAPPUCCINO | "cappuccino" |
| 4 | LATTEMACCHIATO | "lattemacchiato" |
| 5 | CUSTOM | "custom" |

### Custom Brew (SendRecipe via BST)

Source: `com.sdataway.vertuonext.machine.machine.actions.model.VertuoNextSendRecipeOptions`

The APK contains a recipe mechanism using BST (Byte Sequence Transfer)
protocol for custom recipes with exact volumes:

```
Fields:
  store      (boolean)  Whether to store the recipe on the machine
  run        (boolean)  Whether to immediately execute the recipe
  recipeData (String)   Slash-separated recipe parameters
  sig        (String)   Recipe signature (empty by default)
```

Default recipeData: `"3/0/1000/0/500/0/0/2/94/85/155/498/0/50/0/0/0"` (17 fields)

The meaning of each field in the recipeData string is not documented in the
decompiled code. Likely encodes: recipe version, volume (ml), temperature,
motor parameters, timing, and other machine-specific settings.

The bulldog integration also supports custom brew with explicit ml values:

```
Preparation buffer (10 bytes):
  [1, 16, 8, 0, 0, COFFEE_INGREDIENT, coffee_ml(2 bytes), WATER_INGREDIENT, water_ml(2 bytes)]

Followed by the standard brew command with brew_type = CUSTOM (7)
```

Where COFFEE_INGREDIENT and WATER_INGREDIENT are ingredient type identifiers.

### Recipe Options

Source: `com.sdataway.vertuonext.machine.machine.actions.model.VertuoNextRecipeOptions`

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| volume | int | 3 | Volume setting |
| venusRecipe | VertuoNextRecipeType | CUSTOM | Recipe type |
| temperature | int | 80 | Temperature setting |
| customer | String | "anonymous" | Customer identifier |

### Command Response

Responses are received via notification on `CHAR_COMMAND_RSP` (`06AA3A52`).
The machine requires an active notification subscription on `CHAR_COMMAND_RSP`
before it processes commands written to `CHAR_COMMAND_REQ`.

### BST (Byte Sequence Transfer) Recipe Sending

Source: `com.sdataway.ble2.BSTProtocol`

The APK sends recipes via BST, a multi-packet protocol over `CHAR_COMMAND_REQ` /
`CHAR_COMMAND_RSP`. This is used for the `SendRecipe` action instead of a simple
CCommandReq write.

**BST Constants:**
- Packet size: 20 bytes
- Payload per packet: 18 bytes (send/receive)
- CMD_INIT=0x01, CMD_NEXT=0x02, CMD_GET=0x04, CMD_DONE=0x05
- RSP_INIT=0x11, RSP_NEXT=0x12, RSP_NONE=0x13

**BST Send Flow:**
1. Write CMD_INIT (byte[0]=0x01, byte[19]=timestamp%255) to COMMAND_REQ
2. Wait for RSP_INIT (0x11) notification with max batch sizes
3. Write CMD_NEXT (byte[0]=0x02) to COMMAND_REQ
4. Wait for RSP_NEXT (0x12) notification with maxSN
5. Write data packets: byte[0]=SN index, byte[1]=flags, bytes[2-19]=payload
6. Write CMD_DONE (byte[0]=0x05, byte[19]=timestamp%255)

**Data packet flags:**
- 0x00: normal data
- 0x01 (FLAG_END_SN): last packet in sequence
- 0x04 (FLAG_PADDING): packet has padding bytes (value = pad count)

**Connection requirement:** Both simple brew commands and BST must be sent on
the same BLE connection that performed authentication and status reads. A
separate connection is ignored by the machine.

---

## Encryption

Source: `com.sdataway.barista.machine.utils.crypto.impl.CryptoImpl`

- **Algorithm:** AES/ECB/PKCS5Padding, with a hardcoded 16 byte key, so AES-128
  with no IV and nothing per device. The same constant appears in all three
  SDKs
- **Usage:** firmware update files, decrypted on the phone before the machine
  ever sees them. See [Firmware Updates](firmware-updates.md)
- BLE characteristic data is protected by application-level auth (CMID), not
  application-layer encryption. Nothing on the wire between Home Assistant and
  the machine is encrypted at the application layer

---

## Connection Management

Source: `com.sdataway.ble2.AbstractCharacteristicHelper`, `ScanService`

### Timeouts

| Operation | Timeout |
|-----------|---------|
| Characteristic Read | 30,000 ms |
| Characteristic Write | 30,000 ms |
| BLE Scan Duration | 10,000 ms (default) |

### Full Connection Flow (APK)

The official Nespresso app follows this sequence. Note: the APK does NOT call
Android's `BluetoothDevice.createBond()` (BLE pairing). Authentication is
entirely application-level via CMID.

1. **Scan**: `ScanService` scans for devices advertising the expected service UUIDs
2. **Connect**: Establish GATT connection to selected device
3. **Discover Services**: Enumerate all GATT services and characteristics
4. **Check Onboard**: Read `CHAR_CMID_TYPE` for auth state
5. **Onboard** (if CMID_TYPE is NONE or UNDEFINED):
   a. Write `0x01` (REDUCE_POWER) to `CHAR_TX_LEVEL_CHANGE_REQUEST`
   b. Write 8-byte auth key to `CHAR_CMID`
   c. Read `CHAR_CMID_TYPE` once a second for up to 10 seconds, until it leaves
      NONE and UNDEFINED
   d. Retry from (a) if it never did
6. **Authenticate**: Write stored 8-byte auth key to `CHAR_CMID`
7. **Read Status**: Read `CHAR_MACHINE_STATUS` to get current state
8. **Read Info**: Read `CHAR_MACHINE_INFO` for hardware/firmware versions
9. **Read Serial**: Read `CHAR_SERIAL_NUMBER` for device identification
10. **Enable Notifications**: Subscribe to status and response characteristics
11. **Operate**: Send commands via `CHAR_COMMAND_REQ`, receive responses via `CHAR_COMMAND_RSP`

### HA Integration Connection Flow

The integration matches the APK flow, so no BLE-level pairing is needed for
authentication itself. Link encryption is a separate matter: some machines
refuse every operation until the link is encrypted, and characteristic flags
cannot tell you in advance, because they describe what an attribute supports
rather than what it requires. The auth key is generated once, persisted in the
config entry, and reused across restarts.

1. **Acquire BLE lock**: Prevent concurrent connections (machine supports one client)
2. **Reuse an open link**: If a persistent connection or a pending brew
   still holds a live link, read over it and skip to step 10. The machine's
   advertisements do not reach Home Assistant while it is linked, so it
   drops out of the Bluetooth cache and a reconnect would find nothing.
   If the read fails, disconnect that client and go on with step 3
3. **Connect**: `establish_connection()` with 3 retry attempts
4. **Authenticate**: `_authenticate()` checks onboard status, onboards if needed, writes CMID with response
5. **Verify**: Read a protected characteristic to confirm auth succeeded
6. **Retry** (on failure): Disconnect, reconnect, re-authenticate once (steps 4-5 again)
7. **Read all characteristics**: status, info, serial, profile, params, settings, errors.
   The status is applied as soon as it is read, the same way a notification
   is, since a notification arriving during the reads after it is newer
8. **Persistent mode** (optional): Subscribe to `CHAR_MACHINE_STATUS` notifications,
   and on an Expert to `CHAR_MACHINE_SPECIFIC_PARAMS` as well, which holds its slider
9. **Disconnect** (or keep alive in persistent mode)
10. **Parse**: Convert raw bytes to `NespressoMachineData`, keeping the
    status fields applied in step 7 or by anything after it, and an Expert's
    slider if it was notified during the poll
11. **Fire triggers**: Compare old/new state, fire bus events

Any operation in steps 4 to 7 that comes back with ATT error 5, insufficient
authentication, or 15, insufficient encryption, triggers one pairing request on
whichever transport is in use and is then retried once. A machine sends 5 while
it holds no key for the peer and 15 once it does, and the same request serves
both, since the proxy runs a full exchange when there is no key and starts
encryption from the stored one when there is. Through an ESPHome Bluetooth proxy that is what
encrypts the link, and the bond ends up in the proxy's flash. Through a local
adapter BlueZ has already raised the security itself before the integration
sees anything, so the request never happens there. A machine that has asked
once gets the request before the first read of every later connection, again
only through a proxy: Home Assistant picks the transport per connection, and
one through a local adapter is left to BlueZ.

### Write Operation Flow

All write operations (recipe, language, water hardness, capsule counter, FOTA)
use the same pattern:

1. **Acquire BLE lock**: Same lock as read, prevents concurrent access
2. **Reuse or connect**: a link held open by a persistent connection or a brew
   is used as it stands; otherwise `establish_connection()` with 2 retry
   attempts
3. **Authenticate**: `_authenticate()` writes CMID with response, on a fresh
   connection only
4. **Write**: `_write()`, a write with response bounded by `BLE_OP_TIMEOUT`,
   which encrypts the link and retries once if the machine asks for it
5. **Disconnect**: a fresh connection always, even on error; a held link stays
   open
6. **Refresh**: `async_request_refresh()` to update sensors, except after the
   language, which no poll reads back

### Thread Safety

All characteristic operations use `StaticBusyLocker` (APK) or `asyncio.Lock` (HA integration) to prevent concurrent reads/writes on the same characteristic.
