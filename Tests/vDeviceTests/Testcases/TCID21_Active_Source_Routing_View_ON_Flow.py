"""
/**
 * @file TCID21_Active_Source_Routing_View_ON_Flow.py
 * @brief L3 HDMI CEC active-source and routing testcase.
 *
 * @testcase TCID21_Active_Source_Routing_View_ON_Flow
 * @details Establishes the Source as active with Set Stream Path, then verifies
 *          routing-driven active-source status and Request Active Source handling.
 *
 * @expected_result
 *  - Set Stream Path to the local physical address makes the Source active.
 *  - Routing changes to and away from the Source update getActiveSourceStatus.
 *  - The Source answers Request Active Source only while it is active.
 *  - Original CEC setting and active-source status are restored.
 */
"""

from datetime import datetime, timedelta
import os
import re
import tempfile
import time

from helpers.active_source_helpers import (
    get_active_source_status,
    physical_address_bytes,
    post_set_stream_path,
    read_local_physical_address,
    select_competing_device_port,
    wait_for_active_source_status,
)
from helpers.source_vdevice_helpers import (
    SOURCE_LOGICAL_ADDRESS_LOOKBACK_SECONDS,
    get_enabled_state,
    set_cec_enabled_and_verify,
)
from utils import (
    HDMICEC_CMD_BASE,
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    log_success,
    read_wpeframework_journal_since,
    report_testcase_result,
    send_vcomponent_command,
)


POLL_INTERVAL_SECONDS = 0.5
FRAME_TIMEOUT_SECONDS = 5
NO_RESPONSE_OBSERVATION_SECONDS = 1
REQUEST_ACTIVE_SOURCE_FRAME = (0x0F, 0x85)

ACTIVE_SOURCE_TX_PATTERN = re.compile(
    r"\[HdmiCecSource\].*opcode:\s*Active\s+Source\s*:\s*"
    r"([0-9A-F]{2})\s+82\s+([0-9A-F]{2})\s+([0-9A-F]{2})\b",
    re.IGNORECASE,
)
# Line-buffered plugin log for the Request Active Source reply (the frame line
# itself is buffered CEC-library output and can lag).
ACTIVE_SOURCE_REPLY_LOG_PATTERN = re.compile(
    r"\[HdmiCecSourceImplementation\.cpp:\d+\]\s*process:\s*sending\s+ActiveSource\s*$",
    re.IGNORECASE | re.MULTILINE,
)
REQUEST_ACTIVE_SOURCE_LOG_PATTERN = re.compile(
    r"\[HdmiCecSourceImplementation\.cpp:\d+\]\s*process:\s*"
    r"Command:\s*RequestActiveSource\b",
    re.IGNORECASE,
)
ROUTING_CHANGE_LOG_PATTERN = re.compile(
    r"Command:\s*RoutingChange\s+From\s*:\s*([0-9A-F.]+)\s+To\s*:\s*"
    r"([0-9A-F.]+)",
    re.IGNORECASE,
)


def _post_command(command_path, description):
    http_code, body = send_vcomponent_command(command_path)
    log_info(f"{description}: HTTP {http_code}  {body}")
    if http_code != 200:
        log_error(f"{description} failed")
        return False
    return True


def _post_routing_change(from_address, to_address):
    from_bytes = physical_address_bytes(from_address)
    to_bytes = physical_address_bytes(to_address)
    payload = (0x0F, 0x80) + from_bytes + to_bytes
    yaml_content = (
        "HdmiCec:\n"
        "  command: cec_message\n"
        "  description: Inject Routing Change\n"
        "  message:\n"
        "    user_defined: true\n"
        f'    payload: [{", ".join(f"0x{byte:02X}" for byte in payload)}]\n'
    )

    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".yaml",
        prefix="TCID21_Routing_Change_",
        delete=False,
        encoding="utf-8",
    ) as command_file:
        command_file.write(yaml_content)
        command_path = command_file.name

    cleanup_succeeded = True
    try:
        command_succeeded = _post_command(
            command_path,
            f"Routing Change {from_address} -> {to_address}",
        )
    finally:
        try:
            os.unlink(command_path)
        except OSError as exc:
            log_error(f"Could not remove temporary vComponent command: {exc}")
            cleanup_succeeded = False
    return command_succeeded and cleanup_succeeded


def _received_frames(journal):
    frames = []
    for line in journal.splitlines():
        if "Received CEC Frame:" not in line:
            continue
        frame_text = line.split("Received CEC Frame:", 1)[1]
        frames.append(
            tuple(int(byte, 16) for byte in re.findall(r"\b[0-9A-F]{2}\b", frame_text))
        )
    return frames


def _wait_for_routing_change(timestamp, from_address, to_address, expected_status):
    from_bytes = physical_address_bytes(from_address)
    to_bytes = physical_address_bytes(to_address)
    expected_frame = (0x0F, 0x80) + from_bytes + to_bytes
    from_text = ".".join(f"{component:X}" for component in from_address)
    to_text = ".".join(f"{component:X}" for component in to_address)
    deadline = time.monotonic() + FRAME_TIMEOUT_SECONDS

    while True:
        journal = read_wpeframework_journal_since(timestamp)
        if journal is None:
            return False
        frame_seen = expected_frame in _received_frames(journal)
        log_match = ROUTING_CHANGE_LOG_PATTERN.search(journal)
        route_logged = (
            log_match is not None
            and log_match.group(1).upper() == from_text
            and log_match.group(2).upper() == to_text
        )
        if (
            route_logged
            and get_active_source_status() is expected_status
            and wait_for_active_source_status(expected_status)
        ):
            log_success(
                f"Routing Change to {to_text} updated active-source status "
                f"to {str(expected_status).lower()}"
            )
            return True

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                f"Routing Change {from_text} -> {to_text} did not produce "
                f"active-source status {str(expected_status).lower()}; "
                f"frame_seen={frame_seen}, route_logged={route_logged}; "
                f"journal tail={journal[-2000:]!r}"
            )
            return False
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def _wait_for_active_source_request(timestamp, physical_address, expect_response):
    expected_address_bytes = physical_address_bytes(physical_address)
    deadline = time.monotonic() + (
        FRAME_TIMEOUT_SECONDS if expect_response else NO_RESPONSE_OBSERVATION_SECONDS
    )
    last_journal = ""

    while True:
        journal = read_wpeframework_journal_since(timestamp)
        if journal is None:
            return False
        last_journal = journal
        # The plugin command log is line-buffered while raw receive logs may lag.
        request_seen = (
            REQUEST_ACTIVE_SOURCE_FRAME in _received_frames(journal)
            or REQUEST_ACTIVE_SOURCE_LOG_PATTERN.search(journal) is not None
        )

        active_source_frames = []
        for match in ACTIVE_SOURCE_TX_PATTERN.finditer(journal):
            frame = tuple(int(value, 16) for value in match.groups())
            if frame[0] & 0x0F == 0x0F:
                active_source_frames.append(frame)

        expected_responses = [
            frame
            for frame in active_source_frames
            if frame[1:] == expected_address_bytes
        ]
        plugin_replies = len(ACTIVE_SOURCE_REPLY_LOG_PATTERN.findall(journal))
        if (
            expect_response
            and request_seen
            and len(active_source_frames) == 1
            and len(expected_responses) == 1
        ):
            log_success(
                "Request Active Source received one matching Active Source "
                "broadcast"
            )
            return True
        if (
            expect_response
            and request_seen
            and plugin_replies == 1
            and len(active_source_frames) == len(expected_responses) <= 1
        ):
            log_success(
                "Request Active Source received; the Source logged one Active "
                "Source reply"
            )
            return True

        if not expect_response and request_seen and (
            active_source_frames or plugin_replies
        ):
            log_error(
                "Inactive Source unexpectedly announced itself as Active Source: "
                f"frames={active_source_frames!r}, plugin_replies={plugin_replies}"
            )
            return False

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if request_seen and not expect_response and not active_source_frames:
                log_success(
                    "Request Active Source received while inactive; no Active "
                    "Source frame was sent"
                )
                return True
            log_error(
                "Request Active Source behavior did not match expectation; "
                f"request_seen={request_seen}, responses={active_source_frames!r}, "
                f"plugin_replies={plugin_replies}, "
                f"expected_response={expect_response}; "
                f"journal tail={last_journal[-2000:]!r}"
            )
            return False
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def _restore_active_source_status(
    original_status,
    source_address,
    alternative_address,
):
    current_status = get_active_source_status()
    if current_status is original_status:
        return True
    if source_address is None or alternative_address is None:
        log_error("Cannot restore active-source status without the Source address")
        return False

    if get_enabled_state() is not True and not set_cec_enabled_and_verify(True):
        log_error("Could not enable CEC to restore active-source status")
        return False

    if original_status:
        from_address, to_address = alternative_address, source_address
    else:
        from_address, to_address = source_address, alternative_address
    timestamp = capture_wpeframework_journal_cursor()
    if not _post_routing_change(from_address, to_address):
        return False
    return _wait_for_routing_change(
        timestamp,
        from_address,
        to_address,
        original_status,
    )


def run_test():
    start_time = time.perf_counter()
    original_cec_enabled = get_enabled_state()
    original_active_status = get_active_source_status()
    if original_cec_enabled is None or original_active_status is None:
        log_error("Could not read the initial CEC and active-source states")
        return False

    source_address = None
    alternative_address = None
    test_passed = False
    cleanup_succeeded = True
    try:
        if original_cec_enabled is not True and not set_cec_enabled_and_verify(True):
            return False

        address_log_since = (
            datetime.now().astimezone()
            - timedelta(seconds=SOURCE_LOGICAL_ADDRESS_LOOKBACK_SECONDS)
        ).isoformat()
        source_address = read_local_physical_address(address_log_since)
        if source_address is None:
            return False
        competing_port = select_competing_device_port(source_address)
        if competing_port is None:
            return False

        alternative_address = (competing_port, 0, 0, 0)
        source_address_text = ".".join(
            f"{component:X}" for component in source_address
        )
        log_info(
            "Establishing the active-source baseline with TV Set Stream Path "
            f"to {source_address_text}; no OTP action is used."
        )
        if not post_set_stream_path(source_address):
            return False
        if not wait_for_active_source_status(True):
            log_error("Set Stream Path did not make the local Source active")
            return False
        log_success("Set Stream Path established getActiveSourceStatus=true")

        log_since = capture_wpeframework_journal_cursor()
        request_path = f"{HDMICEC_CMD_BASE}/Device_Request_Active_Source.yaml"
        if not _post_command(request_path, "Request Active Source while active"):
            return False
        if not _wait_for_active_source_request(
            log_since,
            source_address,
            expect_response=True,
        ):
            return False

        from_address, to_address = source_address, alternative_address
        log_since = capture_wpeframework_journal_cursor()
        if not _post_routing_change(from_address, to_address):
            return False
        if not _wait_for_routing_change(
            log_since,
            from_address,
            to_address,
            expected_status=False,
        ):
            return False

        log_since = capture_wpeframework_journal_cursor()
        if not _post_command(request_path, "Request Active Source while inactive"):
            return False
        if not _wait_for_active_source_request(
            log_since,
            source_address,
            expect_response=False,
        ):
            return False

        from_address, to_address = alternative_address, source_address
        log_since = capture_wpeframework_journal_cursor()
        if not _post_routing_change(from_address, to_address):
            return False
        if not _wait_for_routing_change(
            log_since,
            from_address,
            to_address,
            expected_status=True,
        ):
            return False
        test_passed = True
    finally:
        if not _restore_active_source_status(
            original_active_status,
            source_address,
            alternative_address,
        ):
            cleanup_succeeded = False
        current_cec_enabled = get_enabled_state()
        if current_cec_enabled is not original_cec_enabled:
            if not set_cec_enabled_and_verify(original_cec_enabled):
                log_error("Failed to restore the original CEC setting")
                cleanup_succeeded = False

    return report_testcase_result(
        "TCID21_Active_Source_Routing_View_ON_Flow",
        test_passed and cleanup_succeeded,
        start_time,
    )
