import re
import time

import HdmiCECSource_Curl as HdmiCecSourceApis
from helpers.source_vdevice_helpers import (
    TEST_DEVICE_LOGICAL_ADDRESS,
    post_cec_frame,
)
from utils import (
    log_error,
    parse_result,
    read_wpeframework_journal_since,
    send_curl_command,
)


ACTIVE_SOURCE_DEVICE_PORTS = (1, 2, 3, 4)
ACTIVE_SOURCE_STATUS_TIMEOUT = 5
POLL_INTERVAL = 0.25


def get_active_source_status():
    response = send_curl_command(HdmiCecSourceApis.get_active_source_status)
    result = parse_result(response)
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error(f"getActiveSourceStatus returned an invalid result: {response}")
        return None

    status = result.get("status")
    if not isinstance(status, bool):
        log_error(f"getActiveSourceStatus returned an invalid status: {response}")
        return None
    return status


def wait_for_active_source_status(
    expected,
    timeout=ACTIVE_SOURCE_STATUS_TIMEOUT,
):
    deadline = time.monotonic() + timeout
    consecutive_reads = 0

    while True:
        status = get_active_source_status()
        if status is None:
            return False
        if status is expected:
            consecutive_reads += 1
            if consecutive_reads >= 2:
                return True
        else:
            consecutive_reads = 0

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                f"getActiveSourceStatus did not stabilize at {str(expected).lower()}"
            )
            return False
        time.sleep(min(POLL_INTERVAL, remaining))


def read_local_physical_address(log_since):
    journal = read_wpeframework_journal_since(log_since)
    if journal is None:
        return None

    pattern = re.compile(
        r"(?:physical_addr|physicalAddress)\s*:\s*"
        r"((?:[0-9a-f]{1,2}\.){3}[0-9a-f]{1,2}|0x[0-9a-f]{4})",
        re.IGNORECASE,
    )
    for line in reversed(journal.splitlines()):
        match = pattern.search(line)
        if match is None:
            continue

        address = match.group(1)
        if address.lower().startswith("0x"):
            value = int(address, 16)
            return (
                (value >> 12) & 0xF,
                (value >> 8) & 0xF,
                (value >> 4) & 0xF,
                value & 0xF,
            )

        components = tuple(int(component, 16) for component in address.split("."))
        if all(component <= 0xF for component in components):
            return components

    log_error("Could not read the local Source physical address from its CEC log")
    return None


def physical_address_bytes(address):
    return (
        (address[0] << 4) | address[1],
        (address[2] << 4) | address[3],
    )


def post_set_stream_path(physical_address):
    address_text = ".".join(f"{component:X}" for component in physical_address)
    frame = (0x0F, 0x86) + physical_address_bytes(physical_address)
    return post_cec_frame(
        frame,
        f"TV Set Stream Path to local Source {address_text}",
    )


def select_competing_device_port(local_physical_address):
    for port in ACTIVE_SOURCE_DEVICE_PORTS:
        if local_physical_address[0] != port:
            return port
    log_error("No distinct physical address is available for the competing device")
    return None


def post_competing_active_source(port):
    header = (TEST_DEVICE_LOGICAL_ADDRESS << 4) | 0x0F
    return post_cec_frame(
        (header, 0x82, port << 4, 0x00),
        f"competing Active Source on port {port}",
    )
