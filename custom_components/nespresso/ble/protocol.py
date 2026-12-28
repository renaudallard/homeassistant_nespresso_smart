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

"""BLE protocol implementations for Nespresso machine families.

Each protocol class knows which GATT characteristics to read for its
machine family. All I/O happens here; parsing is delegated to parsing.py.
"""

from __future__ import annotations

import asyncio
import binascii
import logging
import re
import secrets
import weakref
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from functools import partial
from typing import TypeVar

from bleak import BleakClient, BleakError

from ..const import (
    AUTH_CHARS,
    BARISTA_CHAR_AUTH,
    BARISTA_CHAR_INFO,
    BARISTA_CHAR_MACHINE_PARAMS,
    BARISTA_CHAR_ONBOARD_STATUS,
    BARISTA_CHAR_PAIR,
    BARISTA_CHAR_PROFILE_VERSION,
    BARISTA_CHAR_RECIPE_INFO,
    BARISTA_CHAR_SERIAL,
    BARISTA_CHAR_STATUS,
    CMID_TYPE_NAMES,
    CMID_TYPE_NONE,
    CMID_TYPE_UNDEFINED,
    CMID_TYPE_UNPAIRED,
    COMMAND_FRAME_LEN,
    VERTUO_CHAR_AUTH,
    VERTUO_CHAR_CAPS_COUNTER,
    VERTUO_CHAR_ERROR_INFO,
    VERTUO_CHAR_ERROR_SELECTION,
    VERTUO_CHAR_INFO,
    VERTUO_CHAR_IOT_MARKET,
    VERTUO_CHAR_MACHINE_PARAMS,
    VERTUO_CHAR_ONBOARD_STATUS,
    VERTUO_CHAR_PAIR,
    VERTUO_CHAR_PROFILE_VERSION,
    VERTUO_CHAR_SERIAL,
    VERTUO_CHAR_STATUS,
    VERTUO_CHAR_USER_SETTINGS,
    VERTUO_CHAR_WIFI_CURRENT,
    VERTUO_CHAR_WIFI_SCAN_RESULT,
    VERTUO_CHAR_WIFI_SCAN_SELECT,
    VERTUO_CHAR_WIFI_SETUP,
    VMINI_CHAR_ASSET_VERSIONS,
    VMINI_CHAR_FOTA_STATUS,
    VMINI_CHAR_FW_REV,
    VMINI_CHAR_MACHINE_TOKEN,
    VMINI_CHAR_SERIAL,
    VMINI_CHAR_SHADOW_DATA,
    VMINI_CHAR_SHADOW_HEADER,
    VMINI_CHAR_SW_REV,
    MachineFamily,
)
from ..models import RawMachineData
from .parsing import WIFI_SCAN_MAX_ENTRIES, decode_ble_string, parse_wifi_scan_entry

_LOGGER = logging.getLogger(__name__)


# First nibble of every CMID the official app writes.
#
# PairingUtils.getBufferFromByteArray in the APK shifts the pairing key right
# by one nibble and puts 0x8 into the space that frees, so the value handed to
# CHAR_CMID always starts 0x8n. Firmware appears to read it as a format marker:
# a Vertuo Creatista given a key without it acknowledged the write, left NONE
# and settled on UNDEFINED, which is the state the app itself reads as
# unpaired. Older machines take a key with any first nibble, so this went
# unnoticed for a long time.
CMID_MARKER_NIBBLE = "8"


def generate_auth_key() -> str:
    """Generate a random 16-hex-char auth key for machine onboarding.

    The key is written to the machine unchanged, so it has to look like a CMID
    the app would have produced, marker included.

    Keys already in a config entry are deliberately left alone. The machine
    holds whatever was written to it, and rewriting those in the app's shape
    would send a value no existing machine has ever seen.
    """
    return CMID_MARKER_NIBBLE + secrets.token_hex(8)[1:]


def normalize_auth_key(text: str) -> str | None:
    """Return the CMID for a typed auth token or Nespresso pairing key.

    Two shapes are accepted. Sixteen hex characters is a CMID already, the
    value read off a Bluetooth capture of the app. Thirty-two is the pairing
    key the account holds, which never travels over BLE: the machine only ever
    sees a value derived from it.

    PairingUtils derives that value in two steps, prepareHashForPairing cutting
    the key to sixteen hex characters and getBufferFromByteArray shifting those
    eight bytes right by one nibble, with 0x8 filling the space that frees:

        out[0] = (in[0] & 0xF0) >> 4 | 0x80
        out[i] = (in[i - 1] & 0x0F) << 4 | (in[i] & 0xF0) >> 4

    Shifting a hex string right by one nibble is dropping its last character,
    so the two steps together are the slice below. Pairing key
    a1b2c3d4e5f60718293a4b5c6d7e8f90 gives 8a1b2c3d4e5f6071, which is the value
    the account stores beside it as `secret`, base64 encoded.

    Returns None on anything else, so the config flow can say so at the form
    rather than let unhexlify raise on every poll.
    """
    key = text.strip().lower().replace(":", "").replace(" ", "")
    if not key or not set(key) <= set("0123456789abcdef"):
        return None
    if len(key) == 16:
        return key
    if len(key) == 32:
        return CMID_MARKER_NIBBLE + key[:15]
    return None


# Every BLE operation needs an explicit timeout. Neither bleak nor BlueZ
# enforces one: when BlueZ tries to raise link security and the machine does
# not answer, the await hangs forever. Without this, a config entry stayed
# 315 seconds in "initializing" and could not be deleted while it held the
# coordinator lock.
BLE_OP_TIMEOUT = 10.0

# A pairing request needs its own budget, and it is not the same one a GATT
# operation needs.
#
# 10 seconds was fitted to the wrong procedure. All 38 timings we have came
# from a machine the proxy already held a key for, where the request is one
# link layer round trip to switch encryption on: on a Creatista those ran 0.20
# to 0.69 seconds. With no stored key the same call runs a full SMP exchange
# instead, and we have never measured one of those.
#
# 35 seconds puts us behind the one budget below us that is genuinely fixed, so
# that layer expires first and gets to say why. aioesphomeapi arms a single
# 30 second deadline when it sends the request and never re-arms it
# (DEFAULT_BLE_TIMEOUT), and bleak-esphome turns the expiry into a TimeoutError
# carrying the message instead of a bare one.
#
# The ESP32's own SMP timer is not a second bound to clear. SMP_WAIT_FOR_RSP_TOUT
# is also 30 seconds, but it is an inactivity timer, stopped and restarted on
# every SMP packet sent and received, so a machine that answers each one slowly
# can stretch the exchange well past it. It only runs at all when there is no
# stored key, since the stored-key branch starts encryption from the LTK
# without sending SMP at all.
#
# At 10 seconds we cancelled first every time, so a machine that could not
# finish the exchange produced a bare TimeoutError and the reason never reached
# the log. That cost a reporter 92 failures with no code attached to any of
# them.
#
# The cost is real, which is why PAIR_QUIET_AFTER exists. _ble_lock is held
# across a whole poll and the brew and WiFi services queue behind it, and a
# failing poll pairs twice, once per connection. Left unbounded that is 70
# seconds against a 60 second scan interval, and the first refresh runs inside
# async_setup_entry, so a machine stuck here would be slow to delete. The
# backoff keeps the full price to the first couple of polls.
BLE_PAIR_TIMEOUT = 35.0

# ATT errors a machine returns when it will not answer over a plain link. It
# sends 5, insufficient authentication, while it holds no key for us, and 15,
# insufficient encryption, once it has one and only wants the link turned on.
# A single pairing request covers both, because the proxy runs the full
# exchange when there is no key and starts encryption from the stored one when
# there is. BlueZ makes the same equivalence in its own escalation path.
ATT_NEEDS_ENCRYPTION = frozenset({5, 15})

# ATT error a machine returns when the auth token we wrote is not the one it
# stores. The code is the same whether the token is wrong or absent.
ATT_READ_NOT_PERMITTED = 2

# What one Vertuo Next answers to every request once the connection uses a large
# MTU, which it accepts all the same. A proxy asks for 517 and nothing on this
# side can lower that. The ESP32 uses the same number when it is out of
# resources, so this is a hint and never a diagnosis.
ATT_APPLICATION_ERROR = 128

# How long to wait for a machine to accept a token, and how often to ask.
#
# The machine does not answer the CMID write with its verdict. It settles some
# time afterwards, and until it does it keeps reporting an unpaired state. The
# app handles that by reading CMID_TYPE straight after the write and then once
# a second until the value leaves NONE/UNDEFINED
# (VertuoNextMachine.j in the APK). The poll is the part that matters: reading
# the state once after a fixed delay is what left a Creatista stuck, because
# the read came back UNDEFINED, which is not NONE, so the machine looked
# onboarded while it held no token at all.
#
# The app then repeats that whole sequence up to four times, because a user is
# waiting on it and it has one connection to get the job done in. Two is enough
# here: the second covers a write that failed outright, and the poll cycle
# supplies the rest of the retries a few seconds later, against the same
# machine state. Four would put the worst case past the default scan interval,
# and the coordinator tries authentication twice per cycle.
ONBOARD_POLL_ATTEMPTS = 10
ONBOARD_POLL_INTERVAL = 1.0
ONBOARD_ATTEMPTS = 2
ONBOARD_RETRY_DELAY = 2.0

# Clients whose link we already asked to encrypt. A machine that keeps
# refusing afterwards must not trigger a pairing request per characteristic.
_ELEVATED: weakref.WeakSet[BleakClient] = weakref.WeakSet()

# Clients whose link the transport actually encrypted. Separate from the set
# above, which only records that we asked: a request that failed leaves the
# client in one and not the other, and that difference is the whole of
# link_is_plain below.
_ENCRYPTED: weakref.WeakSet[BleakClient] = weakref.WeakSet()

# Addresses that have refused an operation over a plain link at least once.
#
# A proxy clears its paired flag on every connection and only encrypts when the
# host asks, so the link has to be raised again each time. Waiting for the
# machine to refuse a read first works, and costs a warning from the ESPHome
# integration on every poll for the rest of the machine's life. Asking up front
# on a machine already known to want it is the same pairing request, one failed
# read earlier.
#
# The coordinator keeps it on disk with the brew counters, through the two
# functions below, so a restart does not go back to learning it the noisy way.
_NEEDS_ENCRYPTION: set[str] = set()

# How many pairing requests may fail for an address before we stop asking on
# every connection, and how sparse the asking becomes afterwards.
#
# Giving up entirely is wrong: a machine can be factory reset and re-onboarded
# at any moment, and the next poll has to notice without a restart. But a proxy
# forgets the bond between connections, so a machine that needs an encrypted
# link needs a request every time, and when those requests stop working that is
# two a minute forever. One reporter's log carried 92 identical warnings and
# was still climbing when he disabled the integration.
#
# Four covers the transient cases, since the counter advances on skipped
# attempts too. After that it is one attempt in twenty, which at two
# connections a poll and a 60 second interval is roughly one every ten minutes.
PAIR_QUIET_AFTER = 4
PAIR_RETRY_EVERY = 20

# Failed pairing requests per address. Keyed on the address and not on the
# client, because establish_connection builds a fresh BleakClient for every
# connection, so anything hanging off the client resets twice a poll and can
# never count. Lost on restart, unlike _NEEDS_ENCRYPTION above.
_PAIR_FAILURES: dict[str, int] = {}

# The pairing failure reasons worth naming, from esp_ble_auth_fail_rsn_t.
#
# The enum starts at ESP_AUTH_SMP_PASSKEY_FAIL = 78, which is HCI_ERR_MAX_ERR
# plus 10 plus the SMP status, so these are NOT the failure codes from the
# Bluetooth spec and must not be read as such. 97 is ENC_FAIL, not the passkey
# failure the old warning here claimed it was.
#
# Only the codes that tell a user something different are listed. Anything else
# prints as a bare number, which is still more than the old text managed.
PAIR_ERROR_REASONS: dict[int, str] = {
    78: "the machine asked for a passkey, which a proxy cannot provide",
    80: "the machine wants an authenticated link, which a proxy cannot provide",
    82: "the machine says it does not support pairing",
    86: "the machine is refusing repeated attempts",
    93: "the proxy could not decide how to pair, so check io_capability on it",
    96: "another security procedure was already running",
    97: "the proxy could not start encryption on the link",
    99: "the machine never answered the pairing request",
    102: "the link dropped during the exchange",
}

# Why the link went away while the pairing request was still outstanding, from
# esp_gatt_conn_reason_t.
#
# aioesphomeapi never sees the proxy's answer in this case. It raises on the
# connection state change that arrives first and prints the number through
# ESPHOME_GATT_ERRORS, a copy of esp_gatt_status_t. That is the wrong table:
# ESPHome fills the field from param->disconnect.reason in
# bluetooth_proxy/bluetooth_connection.cpp, which is esp_gatt_conn_reason_t.
# So 8 is ESP_GATT_CONN_TIMEOUT, a supervision timeout, and not the
# "Insufficient authorization" the message claims. The words are wrong, the
# number is not, which is why this decodes the number and leaves the rest of
# the transport's text alone.
#
# The condition itself is the one the proxy reports as pairing error 102 when
# its answer wins the race, so nothing else needs to change: ESP-IDF still runs
# auth-complete on a link lost during SMP, the stale key is erased, and the
# next connection pairs from scratch.
CONN_DROP_REASONS: dict[int, str] = {
    8: "the machine stopped answering",
    19: "the machine hung up",
    22: "the proxy hung up",
    34: "the machine stopped answering a link-layer request",
    62: "the connection was never established",
}

# bleak-esphome builds both failures as a plain BleakError with the number
# formatted into the message and nothing on the exception carrying it, so the
# string is the only place it exists. Matching a message is normally the
# mistake this file warns about in _is_read_not_permitted, but there is no
# attribute here to prefer over it, and the format is identical in every
# bleak-esphome release currently shipping.
_PAIR_ERROR_RE = re.compile(r"Pairing failed due to error:\s*(\d+)")
_CONN_DROP_RE = re.compile(r"changed connection status while waiting for .*\((\d+)\)")

_T = TypeVar("_T")


def _att_error(err: BaseException) -> int | None:
    """Return the ATT error code carried by err, or None.

    bleak-esphome turns the proxy error into a plain BleakError, so the
    numeric status only survives on the cause chain, one level down for a
    direct operation and two when it comes back through establish_connection.
    Read by duck typing on purpose: aioesphomeapi is only installed alongside
    the ESPHome integration, and no bleak exception carries an "error"
    attribute, so this cannot match on a local adapter.
    """
    cause: BaseException | None = err
    while cause is not None:
        code = getattr(getattr(cause, "error", None), "error", None)
        if isinstance(code, int):
            return code
        cause = cause.__cause__
    return None


def _is_read_not_permitted(err: BaseException) -> bool:
    """True when the machine refused a read because our auth token is wrong.

    One condition, three shapes. Through a Bluetooth proxy the numeric ATT code
    survives on the cause chain. On a local adapter bleak raises a typed error
    carrying the same code. Older bleak leaves the raw BlueZ error behind.

    Never match on the BlueZ error name. BlueZ answers org.bluez.Error.NotPermitted
    for ATT 2 and also for ATT 5, 12 and 15, which mean the link is not encrypted
    and are somebody else's problem entirely: only the detail string separates
    them, "Read not permitted" against "Not paired". Matching the name told users
    to factory reset a machine that merely needed pairing.

    _att_error is deliberately left alone. It sees none of these, so _elevate
    never fires on a local adapter, which is correct: BlueZ raises link security
    by itself and has no pairing agent to answer if we asked.
    """
    if _att_error(err) == ATT_READ_NOT_PERMITTED:
        return True
    code = getattr(err, "code", None)
    if isinstance(code, int):
        return code == ATT_READ_NOT_PERMITTED
    return getattr(err, "dbus_error_details", None) == "Read not permitted"


def read_error_hint(err: BaseException) -> str:
    """Return what to add to the message of a failed read, often nothing.

    Only a proxy error can match, since _att_error sees no code on a local
    adapter. client.mtu_size is left out of it because it can still give the old
    value after the proxy's limit was lowered.
    """
    if _att_error(err) != ATT_APPLICATION_ERROR:
        return ""
    return ". The MTU the proxy asks for may be too large for this machine, see GATT error 128 in the README"


def needs_encryption(address: str) -> bool:
    """True when this machine has refused an operation over a plain link."""
    return address in _NEEDS_ENCRYPTION


def _local(client: BleakClient) -> bool:
    """True when the connection goes through a Bluetooth adapter on the host.

    Encrypting the link is ours to ask for only through a proxy. With both a
    proxy and a local adapter, Home Assistant can take the next connection
    through the adapter, where BlueZ raises security by itself, and a pairing
    request from here failed with org.bluez.Error.AuthenticationFailed in a
    reporter's log. bleak names its BlueZ backend "bluez_dbus". Through a proxy
    Home Assistant's client wrapper takes the name of the class the proxy
    registers, which bleak-esphome makes "partial".
    """
    return getattr(client, "backend_id", None) == "bluez_dbus"


def remember_encryption(address: str) -> None:
    """Restore what needs_encryption said before a restart."""
    _NEEDS_ENCRYPTION.add(address)


async def _prepare_link(client: BleakClient) -> bool:
    """Encrypt the link before the first read, on a machine known to want it.

    Only for an address that has answered ATT 5 or 15 through a proxy, in this
    run or one before it, and only on a connection through a proxy.

    Returns True when protected characteristics are worth attempting. False
    means this machine has already refused a plain read at least once and the
    link is still not encrypted, so they are not.
    """
    if client.address not in _NEEDS_ENCRYPTION or client in _ELEVATED:
        return True
    if _local(client):
        return True
    _LOGGER.debug("Encrypting the link to %s up front", client.address)
    return await _pair(client)


async def _elevate(client: BleakClient, err: BleakError) -> bool:
    """Encrypt the link when the machine refuses to answer without it.

    Returns True when the caller should retry the operation. BlueZ raises link
    security on its own and retries the operation transparently, so this only
    ever runs on a connection through a Bluetooth proxy, which forwards the
    error and waits for the host to ask. The bond is then negotiated and
    stored by the proxy itself, not by the Home Assistant host.
    """
    if _att_error(err) not in ATT_NEEDS_ENCRYPTION:
        return False
    _NEEDS_ENCRYPTION.add(client.address)
    if client in _ELEVATED:
        _LOGGER.debug("%s still refuses to answer after pairing", client.address)
        return False
    return await _pair(client)


def _pair_failure_reason(err: BaseException) -> str | None:
    """Say why a pairing request failed, or None when nothing is recognised.

    Two shapes, because two things race to answer. Normally the proxy replies
    and the reason is its own failure code. When the link drops instead, the
    connection state change arrives first and the pairing reply never does, so
    the code has to come out of that message and out of a different enum.
    """
    text = str(err)
    match = _PAIR_ERROR_RE.search(text)
    if match:
        return PAIR_ERROR_REASONS.get(int(match.group(1)))
    match = _CONN_DROP_RE.search(text)
    if not match:
        return None
    named = CONN_DROP_REASONS.get(int(match.group(1)))
    dropped = "the link dropped during the exchange"
    return f"{dropped}, {named}" if named else dropped


async def _pair(client: BleakClient) -> bool:
    """Ask the transport to encrypt the link. True when it did.

    One request per connection while they are working, and progressively fewer
    once they are not. The address keeps the count, so the backoff survives the
    fresh client every connection brings, and a request that succeeds clears
    it. The price is that a machine which starts working again is not noticed
    until the next attempt comes round.
    """
    _ELEVATED.add(client)
    address = client.address
    failures = _PAIR_FAILURES.get(address, 0)
    if failures >= PAIR_QUIET_AFTER and failures % PAIR_RETRY_EVERY:
        _PAIR_FAILURES[address] = failures + 1
        _LOGGER.debug(
            "Not asking %s to pair again yet, %d requests have failed",
            address,
            failures,
        )
        return False

    # Loud on the first failure and on the sparse retries after that, quiet in
    # between. Everything a user can act on is in the first warning, and the
    # ninety-second one is what made this look like a runaway.
    level = (
        logging.WARNING
        if failures == 0 or failures >= PAIR_QUIET_AFTER
        else logging.DEBUG
    )
    try:
        await asyncio.wait_for(client.pair(), BLE_PAIR_TIMEOUT)
    except NotImplementedError:
        _PAIR_FAILURES[address] = failures + 1
        _LOGGER.log(
            level,
            "The Bluetooth proxy serving %s cannot pair. Set 'active: true' under "
            "bluetooth_proxy in the proxy configuration, update its ESPHome "
            "firmware, then restart Home Assistant. A reload is not enough, "
            "since only a restart clears the count of failed requests.",
            address,
        )
        return False
    except (BleakError, TimeoutError) as pair_err:
        # Nothing to undo here, and in particular do not ask the proxy to
        # unpair. That was tried and taken straight back out.
        #
        # Error 97 says the proxy started encryption from a key the machine
        # refused, and it is tempting to clear that key from here. By the time
        # the error arrives it is already gone: the same auth-complete that
        # carries the code runs btc_dm_ble_auth_cmpl_evt in ESP-IDF, where any
        # reason other than 80, 81 or 82 falls to a default branch that logs
        # "remove bond in flash" and calls btc_dm_remove_ble_bonding_keys().
        # So an unpair would delete nothing and cost the connection, because
        # bta_dm_remove_device takes the link down before removing anything.
        #
        # A reporter's log settles it. One connection failed with 97 in 252 ms
        # and the very next one paired in 776 ms with nothing done in between,
        # which is the full exchange the erase leaves behind.
        #
        # The failure that does strand a bond is the one carrying no code at
        # all: with no auth-complete, ESP-IDF never erases, and the same dead
        # key comes back every connection. A proxy crashing mid-exchange is one
        # way to get there. That case wants evidence before it wants a fix.
        #
        # A link that simply drops is not that case, even though it also
        # arrives without a pairing code: smp_pair_terminate still raises an
        # auth-complete, carrying SMP_CONN_TOUT, and that reaches the same
        # default branch and the same erase.
        #
        # A timeout carries no message of its own, so fall back to the
        # exception name.
        _PAIR_FAILURES[address] = failures + 1
        reason = _pair_failure_reason(pair_err)
        _LOGGER.log(
            level,
            "Could not encrypt the link to %s: %s%s. The machine will keep "
            "refusing protected reads until the link is encrypted.",
            address,
            str(pair_err) or type(pair_err).__name__,
            f", {reason}" if reason else "",
        )
        return False
    _PAIR_FAILURES.pop(address, None)
    _ENCRYPTED.add(client)
    _LOGGER.info("Encrypted the link to %s", address)
    return True


def link_is_plain(client: BleakClient) -> bool:
    """True when this machine wants an encrypted link and this one is not.

    The answer is only ever yes for a machine that has already refused a plain
    operation through a proxy, and never on a local adapter, where BlueZ
    raises security by itself.
    """
    return (
        client.address in _NEEDS_ENCRYPTION
        and client not in _ENCRYPTED
        and not _local(client)
    )


async def _gatt_op(client: BleakClient, op: Callable[[], Awaitable[_T]]) -> _T:
    """Run one GATT operation, encrypting the link first if the machine asks."""
    try:
        return await asyncio.wait_for(op(), BLE_OP_TIMEOUT)
    except BleakError as err:
        if not await _elevate(client, err):
            raise
    return await asyncio.wait_for(op(), BLE_OP_TIMEOUT)


async def _read(client: BleakClient, char: str) -> bytearray:
    """Read a characteristic, failing fast instead of hanging."""
    return await _gatt_op(client, partial(client.read_gatt_char, char))


async def _write(client: BleakClient, char: str, data: bytes) -> None:
    """Write a characteristic with response, failing fast instead of hanging.

    Always a request: these characteristics carry the write property and not
    write-without-response, and the app never writes any other way.
    """
    await _gatt_op(client, partial(client.write_gatt_char, char, data, response=True))


# "pair" key maps to CHAR_TX_LEVEL_CHANGE_REQUEST in the APK.
# Writing 0x01 (REDUCE_POWER) initiates the pairing/onboarding sequence.
_AUTH_UUIDS: dict[str, dict[str, str]] = {
    MachineFamily.BARISTA: {
        "auth": BARISTA_CHAR_AUTH,
        "onboard": BARISTA_CHAR_ONBOARD_STATUS,
        "pair": BARISTA_CHAR_PAIR,
        "verify": BARISTA_CHAR_STATUS,
    },
    MachineFamily.VERTUO_NEXT: {
        "auth": VERTUO_CHAR_AUTH,
        "onboard": VERTUO_CHAR_ONBOARD_STATUS,
        "pair": VERTUO_CHAR_PAIR,
        "verify": VERTUO_CHAR_STATUS,
    },
}


def _never() -> bool:
    return False


async def _authenticate(
    client: BleakClient,
    auth_key: str,
    family: MachineFamily,
    send_tx_level: bool = True,
    stop: Callable[[], bool] = _never,
) -> bool:
    """Authenticate with the Nespresso machine.

    Matches the APK flow: write CMID with response, verify by reading
    a protected characteristic. This is not BLE pairing, since the APK does
    not call createBond, and it is separate from link encryption: Android
    negotiates that on its own. Neither transport Home Assistant uses does it
    unprompted, which is why the operations below can fail on a machine that
    has no bond. Through a Bluetooth proxy they come back as an ATT error and
    _gatt_op asks the proxy to pair. Through a local adapter BlueZ raises the
    security itself and then waits for a pairing agent nobody registers, so
    the operation hangs instead.

    stop says the entry this runs for has gone. It is asked before every
    write of the token, since a pairing request alone can take
    BLE_PAIR_TIMEOUT, and a removed entry's token written to an unpaired
    machine would lock out the entry that replaces it.
    """
    address = client.address
    if not await _prepare_link(client) or stop():
        # Stop here rather than spend BLE_OP_TIMEOUT apiece finding out.
        #
        # We only get a False from a machine that has already refused a plain
        # read, so an unencrypted link means every operation below is going to
        # fail. What it does not do is fail quickly. A reporter's poll ran 28
        # seconds, of which twenty were spent after the pairing request had
        # already come back with its answer: ten on the onboard status read and
        # ten more on the CMID write, both of which the machine simply never
        # answered.
        #
        # Cost of being wrong is one poll, and the next one re-tests, so this
        # is not a state anything can latch into. The gain is the part that
        # matters: when the proxy erases a stale key on a failed pairing it is
        # the *next* connection that recovers, and this is what gets us there
        # in seconds instead of half a minute.
        _LOGGER.debug("Link to %s is not encrypted, skipping the auth attempt", address)
        return False

    if family == MachineFamily.VMINI:
        return await _authenticate_vmini(client, auth_key)

    uuids = _AUTH_UUIDS[family]
    auth_bytes = binascii.unhexlify(auth_key)

    state = await _read_cmid_type(client, uuids["onboard"], address)

    # Onboard whenever the machine holds no usable token. NONE and UNDEFINED
    # both mean exactly that, and the app makes no distinction between them
    # either. Treating UNDEFINED as onboarded is what latched a Creatista into
    # a state it could never leave: the state is not NONE, so onboarding was
    # skipped from then on, and every protected read was refused.
    #
    # A machine that already holds a token keeps it whatever we write, so
    # onboarding one of those achieves nothing, and some answer GATT 0x0E
    # UNLIKELY_ERROR and drop the connection. When the state cannot be read at
    # all, just write the CMID and let the verify decide.
    if state in CMID_TYPE_UNPAIRED:
        state = await _onboard(
            client, uuids, auth_bytes, address, family, state, send_tx_level, stop
        )
        if not client.is_connected:
            # Everything below would fail with "characteristic not found",
            # which describes bleak's empty service cache rather than anything
            # the machine did. _onboard has already said what happened.
            return False

    if stop():
        return False
    # Write CMID with response (matches APK and bulldog)
    try:
        await _write(client, uuids["auth"], auth_bytes)
    except Exception as err:  # noqa: BLE001
        _LOGGER.debug("CMID write failed for %s: %s", address, err)
        return False

    # Verify auth by reading a protected characteristic
    try:
        await _read(client, uuids["verify"])
    except Exception as err:  # noqa: BLE001
        if _is_read_not_permitted(err):
            _explain_refused_read(address, state)
        else:
            _LOGGER.debug("Auth verify read failed for %s: %s", address, err)
        return False

    _LOGGER.debug("Auth succeeded for %s", address)
    return True


# Widest payload a command frame carries. CCommandReq declares data[16], and
# the frame is three header bytes plus that array whatever the length says.
COMMAND_DATA_LEN = COMMAND_FRAME_LEN - 3


def build_command_frame(cmd_id: int, sub_cmd_id: int, data: bytes) -> bytes:
    """Build a CHAR_COMMAND_REQ frame.

    The frame is a fixed width. CharacCommandReq.setValue allocates 19 bytes
    and the machine answers with 19, so the data array is padded out even when
    dataControl says fewer bytes are meaningful. A Vertuo Next tolerates a
    short write, which is how the 10-byte Nespresso Expert capture became the
    whole command for a while; a Creatista acknowledges one and does nothing.

    dataControl carries the length in bits 0-4, so a payload longer than 31
    could not be described even if it fitted.
    """
    if len(data) > COMMAND_DATA_LEN:
        raise ValueError(
            f"Command payload must be at most {COMMAND_DATA_LEN} bytes, got {len(data)}"
        )
    frame = bytearray(COMMAND_FRAME_LEN)
    frame[0] = cmd_id
    frame[1] = sub_cmd_id
    frame[2] = len(data)
    frame[3 : 3 + len(data)] = data
    return bytes(frame)


# CHAR_WIFI_SETUP is one fixed 119-byte frame, from CharacWifiSetup.setValue.
#
#   0        setup type, DHCP or static
#   1..32    SSID
#   33       security type
#   34..97   passphrase, in clear
#   98..117  IPv4, subnet, gateway, DNS1, DNS2, four bytes each
#   118      connection index
#
# Only DHCP is offered here. The five address fields are written with their
# octets reversed, buf[base + i] = octet[3 - i], which is a detail worth
# nobody's static configuration going wrong over: leave them zero and let the
# machine ask a DHCP server, which is what the app does for DHCP too.
WIFI_SETUP_FRAME_LEN = 119
WIFI_SETUP_DHCP = 0
WIFI_SSID_OFFSET = 1
WIFI_SSID_LEN = 32
WIFI_SECURITY_OFFSET = 33
WIFI_KEY_OFFSET = 34
WIFI_KEY_LEN = 64
WIFI_CONNECTION_INDEX_OFFSET = 118

# Written to byte 118 when the network was typed in rather than picked from a
# scan result. The app echoes back the index the scan gave it.
WIFI_CONNECTION_INDEX_MANUAL = 0xFF

# The machine settles between a scan index write and the matching result. The
# app waits for a notification and sleeps 100 ms per entry; this reads the
# characteristic instead, so the same pause is what keeps a read from returning
# the previous entry.
WIFI_SCAN_SETTLE = 0.2


def build_wifi_setup_frame(
    ssid: str,
    password: str,
    security_type: int,
    connection_index: int = WIFI_CONNECTION_INDEX_MANUAL,
) -> bytes:
    """Build the CHAR_WIFI_SETUP payload for a DHCP network.

    Lengths are checked rather than truncated. The APK copies both strings in
    with a bare System.arraycopy and no clamp, so an over-long SSID would run
    into the security type byte and an over-long passphrase into the address
    block. Refusing is the only safe answer: this write reconfigures a real
    machine's network.
    """
    ssid_bytes = ssid.encode("utf-8")
    key_bytes = password.encode("utf-8")
    if not 1 <= len(ssid_bytes) <= WIFI_SSID_LEN:
        raise ValueError(
            f"SSID must be 1 to {WIFI_SSID_LEN} bytes, got {len(ssid_bytes)}"
        )
    if len(key_bytes) > WIFI_KEY_LEN:
        raise ValueError(
            f"Passphrase must be at most {WIFI_KEY_LEN} bytes, got {len(key_bytes)}"
        )
    if not 0 <= connection_index <= 0xFF:
        raise ValueError(f"Connection index out of range: {connection_index}")

    frame = bytearray(WIFI_SETUP_FRAME_LEN)
    frame[0] = WIFI_SETUP_DHCP
    frame[WIFI_SSID_OFFSET : WIFI_SSID_OFFSET + len(ssid_bytes)] = ssid_bytes
    frame[WIFI_SECURITY_OFFSET] = security_type
    frame[WIFI_KEY_OFFSET : WIFI_KEY_OFFSET + len(key_bytes)] = key_bytes
    frame[WIFI_CONNECTION_INDEX_OFFSET] = connection_index
    return bytes(frame)


async def async_scan_wifi(client: BleakClient) -> list[dict[str, object]]:
    """Ask the machine which networks it can see.

    Writing an index to the selection characteristic is what starts the scan,
    there is no separate start command. The machine ends the list itself with a
    sentinel entry.

    The app stops only once it has collected five networks AND seen the
    sentinel, so a machine reporting fewer than five never lets it out of the
    loop. Stop at the sentinel.
    """
    networks: list[dict[str, object]] = []
    for index in range(WIFI_SCAN_MAX_ENTRIES):
        await _write(
            client,
            VERTUO_CHAR_WIFI_SCAN_SELECT,
            index.to_bytes(2, "little"),
        )
        await asyncio.sleep(WIFI_SCAN_SETTLE)
        raw = await _read(client, VERTUO_CHAR_WIFI_SCAN_RESULT)
        entry = parse_wifi_scan_entry(bytes(raw))
        if entry is None:
            break
        _LOGGER.debug("WiFi scan %d: %s", index, entry)
        networks.append(entry)
    else:
        _LOGGER.warning(
            "%s listed %d networks without ending the list, stopping there",
            client.address,
            len(networks),
        )
    return networks


async def async_configure_wifi(
    client: BleakClient,
    market: str,
    ssid: str,
    password: str,
    security_type: int,
    connection_index: int = WIFI_CONNECTION_INDEX_MANUAL,
) -> None:
    """Put the machine on a WiFi network.

    The market code goes first, which is the order the app uses and which the
    machine's own MQTT_MARKET_NOT_SET status explains: without it the machine
    joins the network and then cannot reach Nespresso at all.

    The passphrase travels in clear, exactly as the official app sends it.
    """
    code = market.strip().upper()
    if len(code) != 2 or not code.isascii() or not code.isalpha():
        raise ValueError(f"Market must be two ASCII letters, got {market!r}")

    frame = build_wifi_setup_frame(ssid, password, security_type, connection_index)

    await _write(client, VERTUO_CHAR_IOT_MARKET, code.encode("ascii"))
    _LOGGER.debug("Market code %s written to %s", code, client.address)
    await _write(client, VERTUO_CHAR_WIFI_SETUP, frame)
    _LOGGER.info(
        "WiFi credentials for %s written to %s, watch the WiFi status sensor",
        ssid,
        client.address,
    )


def _describe_cmid_type(state: int | None) -> str:
    """Render a pairing key state for a log line."""
    if state is None:
        return "unreadable"
    name = CMID_TYPE_NAMES.get(state)
    return f"0x{state:02x} {name.upper()}" if name else f"0x{state:02x}"


async def _read_cmid_type(client: BleakClient, char: str, address: str) -> int | None:
    """Read the machine's pairing key state, or None when it will not say.

    Only byte 0 carries the state, which is all CharacCMIDType.updateValues
    reads in the APK.
    """
    try:
        data = await _read(client, char)
    except TimeoutError:
        # A hang here is the signature of an unencrypted link on a local
        # adapter, which no other symptom makes obvious, so spell out the fix.
        #
        # A proxy was assumed never to reach this, on the grounds that it
        # answers with an ATT error _gatt_op has already handled. Not true: a
        # machine can leave a read on an unencrypted link unanswered and the
        # proxy has nothing to report, so this timed out on one for a full ten
        # seconds. _prepare_link now returns early in that case, which is the
        # real remedy, and the text below still applies to the local adapter
        # this warning was written for.
        _LOGGER.warning(
            "Reading onboard status from %s timed out, so the link is not encrypted. Pair the machine once from a terminal on the Home Assistant host: bluetoothctl / agent off / agent NoInputNoOutput / default-agent / scan on / pair %s. Note that the default 'agent on' does NOT work: it requests MITM protection with a passkey, which a coffee machine cannot provide. Through an ESPHome Bluetooth proxy this is not the right remedy, the proxy pairs by itself and only needs 'active: true' under bluetooth_proxy.",
            address,
            address,
        )
        return None
    except Exception as err:  # noqa: BLE001
        # UNKNOWN, not "not onboarded". This read fails on a link the machine
        # will not answer over, even when it is already onboarded.
        _LOGGER.debug("Could not read onboard status from %s: %s", address, err)
        return None

    if not data:
        _LOGGER.debug("Onboard status read from %s came back empty", address)
        return None

    _LOGGER.debug("Onboard status for %s: %s", address, _describe_cmid_type(data[0]))
    return data[0]


def _report_lost_link(address: str, tx_acknowledged: bool) -> None:
    """Say why the machine went away in the middle of onboarding.

    A link that dies immediately after the TX level request dies for a reason
    we can name. That request asks the machine to reduce its radio power, and a
    machine that has just gone quiet is one a distant receiver stops hearing.
    The official app leans on the same request and tells the user to stay
    within a metre of the machine while it pairs, which is affordable advice
    for a phone in your hand and not for a proxy on a shelf.
    """
    if tx_acknowledged:
        _LOGGER.warning(
            "%s acknowledged the TX level request and then dropped the link before onboarding finished. That request tells the machine to reduce its radio power for the rest of the exchange, and a Bluetooth adapter or proxy that is not close enough stops hearing it the moment it does. Move the proxy next to the machine, within a metre, and reload. It can go back where it was afterwards, since the machine only goes quiet while it is being paired.",
            address,
        )
        return
    _LOGGER.warning(
        "%s dropped the connection before onboarding finished. The next poll will connect again and try once more.",
        address,
    )


def _explain_refused_read(address: str, state: int | None) -> None:
    """Say why the machine refused a protected read, given its pairing state."""
    if state == CMID_TYPE_UNDEFINED:
        _LOGGER.warning(
            "%s recorded an auth token it could not make sense of (CMID_TYPE=%s) and refuses every protected read. Every token the official app writes begins with the nibble 8, and tokens this integration generated in the past did not, which is the likeliest cause. The app treats a machine in this state as claimed and sends you to a factory reset, and that is what it needs: delete this entry first, since it would write the same token again, then factory reset the machine and add it again with the auth token field left empty, so a token in the shape the machine expects is generated.",
            address,
            _describe_cmid_type(state),
        )
        return
    if state == CMID_TYPE_NONE:
        _LOGGER.warning(
            "%s never accepted an auth token (CMID_TYPE=%s) and so refuses to answer. This is not a machine paired to somebody else, it is a pairing that did not complete. Leave the machine powered on and within range of the Bluetooth adapter or proxy and let the integration keep trying. If it never gets past this, please report it with a debug log.",
            address,
            _describe_cmid_type(state),
        )
        return
    if state is None:
        _LOGGER.warning(
            "%s refuses to answer and would not say whether it holds an auth token. Check that the machine is powered on and in range, then look for the onboard status line in a debug log.",
            address,
        )
        return
    # There is no way back from here over BLE. A machine only stores a token
    # while it holds none, so it acknowledges the write above, keeps the one it
    # has and refuses every protected read. Re-onboarding it was tried until
    # v0.3.3 and never once worked, on any machine. The Nespresso app has no
    # command for it either and tells the user to factory reset.
    _LOGGER.warning(
        "%s is onboarded with a different auth token (CMID_TYPE=%s) and refuses to answer. If the Nespresso app paired it, recover the pairing key from your Nespresso account as the README explains and paste it into Reconfigure on this entry. Otherwise factory reset the machine to clear the stored token; the integration then writes the token this entry holds again.",
        address,
        _describe_cmid_type(state),
    )


async def _onboard(
    client: BleakClient,
    uuids: dict[str, str],
    auth_bytes: bytes,
    address: str,
    family: MachineFamily,
    state: int | None,
    send_tx_level: bool = True,
    stop: Callable[[], bool] = _never,
) -> int | None:
    """Give the machine our auth token and wait until it accepts it.

    Matches VertuoNextMachine.setPairingKey in the APK: run the write and its
    poll, and repeat the whole thing on failure. Returns the pairing key state
    the machine last reported, so the caller can tell a token that took from
    one that did not.

    The caller must only reach here with the machine unpaired, which is the
    only condition in which it stores a token. That guarantee is what lets a
    paired state coming back out of here be read as proof that our write took,
    rather than as proof that somebody else's token is still there.
    """
    _LOGGER.info("Onboarding %s (%s) with new auth key", address, family.value)

    for attempt in range(1, ONBOARD_ATTEMPTS + 1):
        if stop():
            return state
        state, tx_acknowledged = await _onboard_once(
            client, uuids, auth_bytes, address, state, send_tx_level
        )
        if not client.is_connected:
            # Retrying on this connection is pointless: bleak has no services
            # left and every call would come back "characteristic not found".
            # Whether the token landed first is unknown, so the next poll
            # reads the state again before deciding anything.
            _report_lost_link(address, tx_acknowledged)
            return state
        if state is None:
            _LOGGER.debug("Onboarding %s: machine stopped answering", address)
            return None
        if state not in CMID_TYPE_UNPAIRED:
            _LOGGER.info(
                "Onboarded %s on attempt %d, CMID_TYPE is %s",
                address,
                attempt,
                _describe_cmid_type(state),
            )
            return state
        _LOGGER.debug(
            "Onboarding %s attempt %d of %d left CMID_TYPE at %s",
            address,
            attempt,
            ONBOARD_ATTEMPTS,
            _describe_cmid_type(state),
        )
        if attempt < ONBOARD_ATTEMPTS:
            await asyncio.sleep(ONBOARD_RETRY_DELAY)

    _LOGGER.warning(
        "Onboarding %s did not take after %d attempts, CMID_TYPE is still %s",
        address,
        ONBOARD_ATTEMPTS,
        _describe_cmid_type(state),
    )
    return state


async def _onboard_once(
    client: BleakClient,
    uuids: dict[str, str],
    auth_bytes: bytes,
    address: str,
    state: int | None,
    send_tx_level: bool = True,
) -> tuple[int | None, bool]:
    """Write the auth token once and read back what the machine makes of it.

    Also reports whether the TX level request was acknowledged, because a link
    that dies right after one died for a knowable reason.
    """
    tx_acknowledged = False
    # The APK sends the TX level request for every state but a final token,
    # and only an unpaired machine gets here. It abandons the attempt when the
    # write fails rather than writing a token the machine will ignore.
    #
    # With a response, because that is the only kind of write these
    # characteristics accept: they carry the write property and not
    # write-without-response, and AbstractCharacteristicHelper.writeToMachine
    # in the APK never sets a write type and then blocks on the write callback,
    # so every write the app makes is a request. Sending a command instead was
    # a spec violation that no error could report, since a command is answered
    # by nothing at all.
    #
    # Abandoning the attempt here is not the end of it. The caller writes the
    # CMID once more after onboarding, so a machine that refuses this request
    # still gets its token, exactly as it did before.
    if send_tx_level:
        try:
            await _write(client, uuids["pair"], bytes([1]))
            tx_acknowledged = True
            _LOGGER.debug("TX level write acknowledged")
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("TX level write failed for %s: %s", address, err)
            return state, False

    try:
        await _write(client, uuids["auth"], auth_bytes)
        _LOGGER.debug("Onboarding CMID write sent")
    except Exception as err:  # noqa: BLE001
        _LOGGER.warning("Onboarding CMID write failed for %s: %s", address, err)
        return state, tx_acknowledged

    # The write is acknowledged long before the machine decides what to do
    # with it, so read the state back until it settles on something other than
    # unpaired, or the budget runs out.
    state = await _read_cmid_type(client, uuids["onboard"], address)
    for _ in range(ONBOARD_POLL_ATTEMPTS):
        if state is None or state not in CMID_TYPE_UNPAIRED:
            break
        await asyncio.sleep(ONBOARD_POLL_INTERVAL)
        state = await _read_cmid_type(client, uuids["onboard"], address)
    return state, tx_acknowledged


async def _authenticate_vmini(client: BleakClient, auth_key: str) -> bool:
    """Authenticate VMini using 36-byte MachineToken."""
    address = client.address
    try:
        token = auth_key.encode("utf-8").ljust(36, b"\x00")
        _LOGGER.debug(
            "Writing VMini machine token for %s: %s****", address, auth_key[:4]
        )
        await _write(client, VMINI_CHAR_MACHINE_TOKEN, token)
        _LOGGER.debug("VMini machine token written successfully")
        return True
    except Exception as err:  # noqa: BLE001
        _LOGGER.error("VMini authentication failed for %s: %s", address, err)
        return False


async def _dump_all_characteristics(client: BleakClient) -> dict[str, dict[str, str]]:
    """Describe and read every characteristic on the device.

    This is the primary debugging tool for reverse engineering unknown
    command IDs, WiFi byte formats, and other undocumented protocol data.
    Results are included in diagnostics downloads.

    The properties are recorded for every characteristic, not only the ones
    that refuse a read. Whether a machine offers `notify` on its command
    response decides what silence after a command write means, and that
    question cannot be answered from the value alone.

    Auth characteristics are redacted. A diagnostics download is something
    people paste into an issue, and the token is the credential that controls
    the machine. The serial number is not redacted: it is printed on the
    machine, and it carries the platform code that names the model.
    """
    dump: dict[str, dict[str, str]] = {}
    for service in client.services:
        for char in service.characteristics:
            entry = {"properties": ",".join(sorted(char.properties))}
            dump[char.uuid] = entry
            if char.uuid.lower() in AUTH_CHARS:
                entry["value"] = "**REDACTED**"
                continue
            if "read" not in char.properties:
                entry["value"] = "<not readable>"
                continue
            try:
                value = await _read(client, char.uuid)
                raw_hex = bytes(value).hex()
                text = bytes(value).decode("utf-8", errors="replace")
                entry["value"] = raw_hex
                _LOGGER.debug(
                    "GATT %s [%s] props=%s = %s (text=%r)",
                    service.uuid,
                    char.uuid,
                    entry["properties"],
                    raw_hex,
                    text,
                )
            except Exception as err:  # noqa: BLE001
                entry["value"] = f"<read error: {err}>"
                _LOGGER.debug(
                    "GATT %s [%s] read error: %s",
                    service.uuid,
                    char.uuid,
                    err,
                )
    return dump


async def _read_optional(
    client: BleakClient, char_uuid: str, name: str
) -> bytearray | None:
    """Read a characteristic some machines lack, or None when it fails."""
    try:
        value = await _read(client, char_uuid)
    except Exception:  # noqa: BLE001
        _LOGGER.debug("%s not available", name)
        return None
    _LOGGER.debug("Read %s [%s]: %s", name, char_uuid, value.hex())
    return value


async def _debug_dump(client: BleakClient) -> dict[str, dict[str, str]] | None:
    """Every characteristic, but only when debug logging would show it."""
    if not _LOGGER.isEnabledFor(logging.DEBUG):
        return None
    return await _dump_all_characteristics(client)


async def _read_char(client: BleakClient, char_uuid: str, name: str) -> bytearray:
    """Read a characteristic the poll cannot do without, naming it in the log."""
    try:
        value = await _read(client, char_uuid)
        _LOGGER.debug("Read %s [%s]: %s", name, char_uuid, value.hex())
        return value
    except Exception as err:
        # Debug, because this is re-raised: the coordinator turns it into an
        # UpdateFailed carrying the same message, and Home Assistant logs that
        # one. An error here only meant the user read the same failure twice,
        # once with the characteristic named and once without.
        _LOGGER.debug("Failed to read %s [%s]: %s", name, char_uuid, err)
        raise


class AbstractNespressoProtocol(ABC):
    """Base class for BLE protocol implementations."""

    @abstractmethod
    async def async_read_all(
        self,
        client: BleakClient,
        on_status: Callable[[bytes], object],
        on_error_read: Callable[[int], object] = lambda _: None,
    ) -> RawMachineData:
        """Read all relevant characteristics in a single session.

        on_status gets the status as soon as it is read. The reads after it
        take a while, and a notification arriving meanwhile is newer.
        on_error_read gets the slot index each error read answered with, on
        the family that has them, for the same reason. That is not always the
        slot selected, see parse_error_information.
        """


class BaristaProtocol(AbstractNespressoProtocol):
    """BLE protocol for Barista (Original Line) machines."""

    async def async_read_all(
        self,
        client: BleakClient,
        on_status: Callable[[bytes], object],
        on_error_read: Callable[[int], object] = lambda _: None,
    ) -> RawMachineData:
        status = await _read_char(client, BARISTA_CHAR_STATUS, "status")
        on_status(bytes(status))
        info = await _read_char(client, BARISTA_CHAR_INFO, "machine_info")
        serial = await _read_char(client, BARISTA_CHAR_SERIAL, "serial")
        profile = await _read_char(
            client, BARISTA_CHAR_PROFILE_VERSION, "profile_version"
        )
        params = await _read_char(client, BARISTA_CHAR_MACHINE_PARAMS, "machine_params")
        recipe_info = await _read_optional(
            client, BARISTA_CHAR_RECIPE_INFO, "recipe_info"
        )
        gatt_dump = await _debug_dump(client)

        return RawMachineData(
            status_bytes=bytes(status),
            info_bytes=bytes(info),
            serial_bytes=bytes(serial),
            profile_version_bytes=bytes(profile),
            machine_params_bytes=bytes(params),
            recipe_info_bytes=bytes(recipe_info) if recipe_info else None,
            gatt_dump=gatt_dump,
        )


class VertuoNextProtocol(AbstractNespressoProtocol):
    """BLE protocol for Vertuo Next (Venus Line) machines."""

    async def async_read_all(
        self,
        client: BleakClient,
        on_status: Callable[[bytes], object],
        on_error_read: Callable[[int], object] = lambda _: None,
    ) -> RawMachineData:
        status = await _read_char(client, VERTUO_CHAR_STATUS, "status")
        on_status(bytes(status))
        info = await _read_char(client, VERTUO_CHAR_INFO, "machine_info")
        serial = await _read_char(client, VERTUO_CHAR_SERIAL, "serial")
        profile = await _read_char(
            client, VERTUO_CHAR_PROFILE_VERSION, "profile_version"
        )
        params = await _read_char(client, VERTUO_CHAR_MACHINE_PARAMS, "machine_params")
        settings = await _read_char(client, VERTUO_CHAR_USER_SETTINGS, "user_settings")
        # The error log (index 1), which feeds the error log code sensor,
        # then the current active error (index 0). This order leaves the
        # current error selected between polls, in case the machine only
        # notifies the slot selected.
        error_list_entry = None
        try:
            await _write(client, VERTUO_CHAR_ERROR_SELECTION, bytes([1]))
            error_list_entry = await _read(client, VERTUO_CHAR_ERROR_INFO)
            _LOGGER.debug("Error list entry raw: %s", error_list_entry.hex())
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Error list entry not available")
        if error_list_entry:
            on_error_read(error_list_entry[0])

        try:
            await _write(client, VERTUO_CHAR_ERROR_SELECTION, bytes([0]))
            _LOGGER.debug("Error selection set to index 0 (current active)")
        except Exception:  # noqa: BLE001
            _LOGGER.debug("Error selection write not available")
        error_info = await _read_char(client, VERTUO_CHAR_ERROR_INFO, "error_info")
        if error_info:
            on_error_read(error_info[0])

        # Not on every model. WiFi only matters on a machine that might reach
        # Nespresso's cloud, and models without WiFi lack it.
        caps_counter = await _read_optional(
            client, VERTUO_CHAR_CAPS_COUNTER, "caps_counter"
        )
        wifi_current = await _read_optional(
            client, VERTUO_CHAR_WIFI_CURRENT, "wifi_current"
        )
        iot_market = await _read_optional(client, VERTUO_CHAR_IOT_MARKET, "iot_market")

        # With debug logging on, this also logs any unsolicited data on the
        # command response, which is readable.
        gatt_dump = await _debug_dump(client)

        return RawMachineData(
            status_bytes=bytes(status),
            info_bytes=bytes(info),
            serial_bytes=bytes(serial),
            profile_version_bytes=bytes(profile),
            machine_params_bytes=bytes(params),
            user_settings_bytes=bytes(settings),
            error_info_bytes=bytes(error_info),
            caps_counter_bytes=bytes(caps_counter) if caps_counter else None,
            error_list_bytes=bytes(error_list_entry) if error_list_entry else None,
            iot_market_bytes=bytes(iot_market) if iot_market else None,
            wifi_current_bytes=bytes(wifi_current) if wifi_current else None,
            gatt_dump=gatt_dump,
        )


class VMiniProtocol(AbstractNespressoProtocol):
    """BLE protocol for VMini (Vertuo Up) machines."""

    async def async_read_all(
        self,
        client: BleakClient,
        on_status: Callable[[bytes], object],
        on_error_read: Callable[[int], object] = lambda _: None,
    ) -> RawMachineData:
        # Only the shadow data is mandatory. This characteristic list comes
        # from the APK's VMini SDK, never from hardware, and the first
        # VMini-family machine seen in the wild (a Vertuo Up) exposes no
        # standard Device Information service at all: a read the machine
        # cannot answer must not keep the whole entry from setting up. The
        # shadow data is the machine's state, though, and a poll without it
        # would publish "unknown", which fires brewing_finished in the middle
        # of a brew and brewing_started again on the next poll.
        serial = await _read_optional(client, VMINI_CHAR_SERIAL, "serial")
        fw = await _read_optional(client, VMINI_CHAR_FW_REV, "firmware_rev")
        sw = await _read_optional(client, VMINI_CHAR_SW_REV, "software_rev")
        asset_versions = await _read_optional(
            client, VMINI_CHAR_ASSET_VERSIONS, "asset_versions"
        )
        shadow = await _read_optional(client, VMINI_CHAR_SHADOW_HEADER, "shadow_header")
        shadow_data = await _read_char(client, VMINI_CHAR_SHADOW_DATA, "shadow_data")
        on_status(bytes(shadow_data))
        fota_status = await _read_optional(
            client, VMINI_CHAR_FOTA_STATUS, "fota_status"
        )
        gatt_dump_result = await _debug_dump(client)

        return RawMachineData(
            serial_bytes=bytes(serial) if serial else None,
            firmware_version=decode_ble_string(bytes(fw)) if fw else None,
            software_version=decode_ble_string(bytes(sw)) if sw else None,
            asset_versions=decode_ble_string(bytes(asset_versions))
            if asset_versions
            else None,
            shadow_header=decode_ble_string(bytes(shadow)) if shadow else None,
            shadow_data=decode_ble_string(bytes(shadow_data)),
            fota_status_bytes=bytes(fota_status) if fota_status else None,
            gatt_dump=gatt_dump_result,
        )


_PROTOCOL_MAP: dict[MachineFamily, type[AbstractNespressoProtocol]] = {
    MachineFamily.BARISTA: BaristaProtocol,
    MachineFamily.VERTUO_NEXT: VertuoNextProtocol,
    MachineFamily.VMINI: VMiniProtocol,
}


def get_protocol(family: MachineFamily) -> AbstractNespressoProtocol:
    """Return the protocol instance for a given machine family."""
    return _PROTOCOL_MAP[family]()
