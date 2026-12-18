import json
import os
import re
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

import HdmiCECSource_Curl as HdmiCecSourceApis
from utils import (
    HDMICEC_CMD_BASE,
    LA_DEVICETYPE,
    add_device,
    log_error,
    log_info,
    parse_result,
    post_hdmicec_fixture,
    read_wpeframework_journal_since,
    remove_device,
    report_physical_addr,
    send_curl_command,
    send_vcomponent_command,
    set_OSD,
)


ON_DEVICE_ADDED_EVENT = "onDeviceAdded"
ON_DEVICE_ADDED_SUBSCRIPTION_ID = "ID_onDeviceAdded"
ON_DEVICE_INFO_UPDATED_EVENT = "onDeviceInfoUpdated"
ON_DEVICE_INFO_UPDATED_SUBSCRIPTION_ID = "ID_onDeviceInfoUpdated"
TEST_DEVICE_LOGICAL_ADDRESS = 4
TEST_DEVICE_NAME = "SourceTestPlaybackDevice"
TEST_DEVICE_PORT = 3

SOURCE_LOGICAL_ADDRESS_ENV = "HDMICEC_SOURCE_LOGICAL_ADDRESS"
SOURCE_LOGICAL_ADDRESS_LOOKBACK_SECONDS = 90
# Logged by HdmiCecSourceImplementation::getLogicalAddress() when CEC is enabled.
SOURCE_LOGICAL_ADDRESS_PATTERN = re.compile(
    r"logical address obtained is (\d+)\s*,\s*saved logical address is",
    re.IGNORECASE,
)
SOURCE_LOGICAL_ADDRESS_ATTEMPT_PATTERN = re.compile(
    r"Entered getLogicalAddress|CEC exception caught from getLogicalAddress|"
    r"logical address obtained is",
    re.IGNORECASE,
)
SOURCE_RECEIVED_CEC_FRAME_PATTERN = re.compile(
    r"\[HdmiCecSourceImplementation\.cpp:\d+\].*Received CEC Frame:",
    re.IGNORECASE,
)


def get_device_list_result():
    response = send_curl_command(HdmiCecSourceApis.get_device_list)
    result = parse_result(response)
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error(f"getDeviceList returned an invalid result: {response}")
        return None

    number_of_devices = result.get("numberofdevices")
    if not isinstance(number_of_devices, int) or number_of_devices < 0:
        log_error(f"getDeviceList returned an invalid device count: {response}")
        return None

    device_list = result.get("deviceList")
    if device_list is None and number_of_devices == 0:
        device_list = []
    if not isinstance(device_list, list):
        log_error(f"getDeviceList returned an invalid device list: {response}")
        return None
    if len(device_list) != number_of_devices:
        log_error(f"getDeviceList count does not match its device list: {response}")
        return None

    for entry in device_list:
        if not isinstance(entry, dict):
            log_error(f"getDeviceList contains an invalid entry: {entry!r}")
            return None
        logical_address = entry.get("logicalAddress")
        if not isinstance(logical_address, int):
            log_error(f"getDeviceList contains an invalid logical address: {entry!r}")
            return None

    normalized_result = dict(result)
    normalized_result["deviceList"] = device_list
    return normalized_result


def device_addresses(result):
    return {entry["logicalAddress"] for entry in result["deviceList"]}


def find_device_entry(result, logical_address):
    for entry in result["deviceList"]:
        if entry["logicalAddress"] == logical_address:
            return entry
    return None


def device_info_by_address(result):
    return {
        entry["logicalAddress"]: (
            entry.get("osdName"),
            entry.get("vendorID"),
        )
        for entry in result["deviceList"]
    }


def parse_vendor_id(value):
    """Return a getDeviceList vendorID string as an int, or None if invalid."""
    if not isinstance(value, str):
        return None
    digits = re.sub(r"[^0-9A-Fa-f]", "", value)
    if not digits:
        return None
    try:
        return int(digits, 16)
    except ValueError:
        return None


def device_list_is_empty(context):
    result = get_device_list_result()
    if result is None:
        return False
    if result["numberofdevices"] != 0:
        log_error(
            f"Expected an empty device list {context}, got "
            f"{result['deviceList']}"
        )
        return False
    return True


def get_device_addresses():
    result = get_device_list_result()
    return device_addresses(result) if result is not None else None


def wait_for_device_list(
    expected_addresses=None,
    timeout=8,
    interval=1.5,
    stable_reads=2,
):
    deadline = time.monotonic() + timeout
    previous_signature = None
    consecutive_reads = 0

    while True:
        result = get_device_list_result()
        if result is None:
            return None

        addresses = device_addresses(result)
        signature = (
            result["numberofdevices"],
            tuple(sorted(addresses)),
        )
        if expected_addresses is not None and addresses != expected_addresses:
            consecutive_reads = 0
        elif signature == previous_signature:
            consecutive_reads += 1
            if consecutive_reads >= stable_reads:
                return result
        else:
            consecutive_reads = 1

        previous_signature = signature
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                "getDeviceList did not stabilize"
                if expected_addresses is None
                else f"getDeviceList did not reach expected addresses "
                     f"{sorted(expected_addresses)}"
            )
            return None
        time.sleep(min(interval, remaining))


def get_stable_device_addresses(timeout=8, interval=1.5):
    result = wait_for_device_list(timeout=timeout, interval=interval)
    return device_addresses(result) if result is not None else None


def add_test_playback_device(port=TEST_DEVICE_PORT):
    playback = LA_DEVICETYPE[TEST_DEVICE_LOGICAL_ADDRESS]
    return add_device(
        TEST_DEVICE_NAME,
        "VTV",
        playback["device_type"],
        port,
    )


def announce_test_playback_device(port=TEST_DEVICE_PORT):
    logical_address = LA_DEVICETYPE[TEST_DEVICE_LOGICAL_ADDRESS]["LA"]
    return (
        report_physical_addr(logical_address, port)
        and set_OSD(logical_address, TEST_DEVICE_NAME)
    )


def device_added_notification_matches(notification):
    params = notification.get("params", {})
    if params.get("logicalAddress") != TEST_DEVICE_LOGICAL_ADDRESS:
        log_error(
            "onDeviceAdded returned an unexpected logical address: "
            f"{json.dumps(notification, sort_keys=True)}"
        )
        return False
    return True


def device_info_updated_notification_matches(notification):
    params = notification.get("params", {})
    if (
        not isinstance(params, dict)
        or type(params.get("logicalAddress")) is not int
        or params.get("logicalAddress") != TEST_DEVICE_LOGICAL_ADDRESS
    ):
        log_error(
            "onDeviceInfoUpdated returned an unexpected logical address: "
            f"{json.dumps(notification, sort_keys=True)}"
        )
        return False
    return True


def cleanup_test_playback_device():
    return remove_device(TEST_DEVICE_NAME)


def get_enabled_state():
    result = parse_result(send_curl_command(HdmiCecSourceApis.get_enabled))
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error("getEnabled did not return a successful result")
        return None
    enabled = result.get("enabled")
    if not isinstance(enabled, bool):
        log_error(f"getEnabled returned an invalid state: {result}")
        return None
    return enabled


def set_cec_enabled(enabled):
    command = (
        HdmiCecSourceApis.set_enabled_true
        if enabled
        else HdmiCecSourceApis.set_enabled_false
    )
    result = parse_result(send_curl_command(command))
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error(f"setEnabled({str(enabled).lower()}) did not return success=true")
        return False
    return True


def set_cec_enabled_and_verify(enabled):
    if not set_cec_enabled(enabled):
        return False
    if get_enabled_state() is not enabled:
        log_error(f"getEnabled did not report CEC {str(enabled).lower()}")
        return False
    return True


def request_cec_enabled(enabled):
    """Send setEnabled and return its boolean success value, or None if invalid.

    Unlike set_cec_enabled(), success=false is a valid outcome here.
    """
    command = (
        HdmiCecSourceApis.set_enabled_true
        if enabled
        else HdmiCecSourceApis.set_enabled_false
    )
    response = send_curl_command(command)
    result = parse_result(response)
    if not isinstance(result, dict) or type(result.get("success")) is not bool:
        log_error(
            f"setEnabled({str(enabled).lower()}) returned an invalid response: "
            f"{response}"
        )
        return None
    return result["success"]


def wait_for_cec_enabled_state(expected, timeout, interval=0.25):
    deadline = time.monotonic() + timeout
    while True:
        enabled = get_enabled_state()
        if enabled is None:
            return False
        if enabled is expected:
            return True

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                f"getEnabled did not reach {expected}; last state was {enabled}"
            )
            return False
        time.sleep(min(interval, remaining))


def get_otp_enabled_state():
    response = send_curl_command(HdmiCecSourceApis.get_otp_enabled)
    result = parse_result(response)
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error(f"getOTPEnabled returned an invalid result: {response}")
        return None

    enabled = result.get("enabled")
    if not isinstance(enabled, bool):
        log_error(f"getOTPEnabled returned an invalid state: {response}")
        return None
    return enabled


def set_otp_enabled(enabled):
    command = (
        HdmiCecSourceApis.set_otp_enabled_true
        if enabled
        else HdmiCecSourceApis.set_otp_enabled_false
    )
    response = send_curl_command(command)
    result = parse_result(response)
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error(
            f"setOTPEnabled({str(enabled).lower()}) did not return "
            f"success=true: {response}"
        )
        return False
    return True


def verify_cec_otp_settings(expected_cec_enabled, expected_otp_enabled):
    actual_cec_enabled = get_enabled_state()
    actual_otp_enabled = get_otp_enabled_state()
    if actual_cec_enabled is not expected_cec_enabled:
        log_error(
            f"Expected CEC enabled={expected_cec_enabled}, "
            f"got {actual_cec_enabled}"
        )
        return False
    if actual_otp_enabled is not expected_otp_enabled:
        log_error(
            f"Expected OTP enabled={expected_otp_enabled}, "
            f"got {actual_otp_enabled}"
        )
        return False
    return True


def post_cec_frame(payload, description):
    yaml_content = (
        "HdmiCec:\n"
        "  command: cec_message\n"
        f"  description: {description}\n"
        "  message:\n"
        "    user_defined: true\n"
        f'    payload: [{", ".join(f"0x{byte:02X}" for byte in payload)}]\n'
    )
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".yaml",
        prefix="Process_CEC_Frame_",
        delete=False,
        encoding="utf-8",
    ) as command_file:
        command_file.write(yaml_content)
        command_path = command_file.name

    command_succeeded = False
    cleanup_succeeded = True
    try:
        http_code, body = send_vcomponent_command(command_path)
        log_info(
            f"vComponent POST {description}: "
            f"HTTP {http_code}  {body}"
        )
        if http_code == 200:
            command_succeeded = True
        else:
            log_error(f"Failed to post vComponent CEC frame: {description}")
    finally:
        try:
            os.unlink(command_path)
        except FileNotFoundError:
            pass
        except OSError as exc:
            log_error(f"Could not remove temporary vComponent command: {exc}")
            cleanup_succeeded = False

    return command_succeeded and cleanup_succeeded


def get_source_logical_address():
    """Return the Source's own CEC logical address (0-14), or None.

    HDMICEC_SOURCE_LOGICAL_ADDRESS overrides detection. Otherwise, use a recent
    address-allocation log, falling back to the latest allocation in this boot
    when the plugin has not logged a new allocation during the last 90 seconds.
    """
    override = os.environ.get(SOURCE_LOGICAL_ADDRESS_ENV)
    if override:
        try:
            logical_address = int(override, 0)
        except ValueError:
            logical_address = -1
        if not 0 <= logical_address <= 14:
            log_error(f"{SOURCE_LOGICAL_ADDRESS_ENV} is not a valid logical address: {override!r}")
            return None
        log_info(f"Source logical address is {logical_address} ({SOURCE_LOGICAL_ADDRESS_ENV})")
        return logical_address

    recent_since = (
        datetime.now().astimezone()
        - timedelta(seconds=SOURCE_LOGICAL_ADDRESS_LOOKBACK_SECONDS)
    ).isoformat()
    recent_journal = read_wpeframework_journal_since(recent_since)
    if recent_journal is None:
        return None

    logical_address, lookup_status = _source_logical_address_from_journal(
        recent_journal
    )
    if logical_address is not None:
        log_info(f"Source logical address is {logical_address}")
        return logical_address
    if lookup_status != "not_found":
        _log_source_logical_address_lookup_failure(
            lookup_status,
            f"in the last {SOURCE_LOGICAL_ADDRESS_LOOKBACK_SECONDS}s",
        )
        return None

    log_info(
        "No recent Source logical-address allocation found; checking this "
        "boot's journal history"
    )
    journal = read_wpeframework_journal_since("boot")
    if journal is None:
        return None

    logical_address, lookup_status = _source_logical_address_from_journal(journal)
    if logical_address is not None:
        log_info(f"Source logical address is {logical_address}")
        return logical_address
    if lookup_status == "not_found":
        log_error(
            "Could not determine the Source logical address: no "
            f"'logical address obtained' log since boot. Set "
            f"{SOURCE_LOGICAL_ADDRESS_ENV} if the Source address is configured "
            "outside the current boot's journal."
        )
    else:
        _log_source_logical_address_lookup_failure(
            lookup_status,
            "in the current boot's journal",
        )
    return None


def _source_logical_address_from_journal(journal):
    address_matches = list(SOURCE_LOGICAL_ADDRESS_PATTERN.finditer(journal))
    attempts = list(SOURCE_LOGICAL_ADDRESS_ATTEMPT_PATTERN.finditer(journal))
    if not address_matches:
        return None, "lookup_failed" if attempts else "not_found"

    latest_address_match = address_matches[-1]
    if attempts and attempts[-1].start() > latest_address_match.start():
        return None, "lookup_failed"

    logical_address = int(latest_address_match.group(1))
    if not 0 <= logical_address <= 14:
        return None, f"invalid_address:{logical_address}"
    return logical_address, None


def _log_source_logical_address_lookup_failure(status, context):
    if status == "lookup_failed":
        log_error(
            "Could not determine the Source logical address: the most recent "
            f"getLogicalAddress attempt did not return an address {context}."
        )
        return

    logical_address = int(status.split(":", 1)[1])
    log_error(
        "Could not determine a usable Source logical address: the latest "
        f"allocation log reports {logical_address} (unregistered/invalid for "
        f"directed CEC frames) {context}."
    )


CEC_OSD_NAME_MAX_LENGTH = 14
_FIXTURE_PAYLOAD_PATTERN = re.compile(r"payload:\s*\[([^\]]*)\]")


def post_fixture_to_source(fixture_name, source_la=None):
    """Post a user-defined fixture, re-addressing a directed frame to the Source.

    vComponent only delivers injected frames whose destination is the Source's
    own logical address or broadcast, so fixtures written for another address
    (for example 0x0 or 0x3) are re-addressed. Broadcast frames are posted as-is.
    """
    text = (Path(HDMICEC_CMD_BASE) / fixture_name).read_text(encoding="utf-8")
    match = _FIXTURE_PAYLOAD_PATTERN.search(text)
    if match is None:
        log_error(f"{fixture_name} has no user-defined payload")
        return False
    payload = [int(byte.strip().strip("\"'"), 16) for byte in match.group(1).split(",")]
    if (payload[0] & 0x0F) == 0x0F:
        return post_hdmicec_fixture(fixture_name)

    if source_la is None:
        source_la = get_source_logical_address()
        if source_la is None:
            return False
    payload[0] = (payload[0] & 0xF0) | source_la
    return post_cec_frame(tuple(payload), f"{fixture_name} to Source LA {source_la:X}")
