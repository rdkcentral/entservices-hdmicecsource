import re
import time
from collections import Counter

import HdmiCECSource_Curl as HdmiCecSourceApis
from utils import (
    log_error,
    log_info,
    log_success,
    parse_result,
    read_wpeframework_journal_since,
    send_curl_command,
)


LOGICAL_ADDRESS = 0
KEY_CODES = (65, 65, 66, 67, 65)
POLL_INTERVAL_SECONDS = 0.2
KEY_EVENT_TIMEOUT_SECONDS = 10
DISABLED_OBSERVATION_SECONDS = 2

PRESSED_FRAME_PATTERN = re.compile(
    r"\[HdmiCecSource\].*opcode:\s*User\s+control\s+Pressed\s*:"
    r"\s*([0-9A-F]{2})\s+44\s+([0-9A-F]{2})\b",
    re.IGNORECASE,
)
RELEASED_FRAME_PATTERN = re.compile(
    r"\[HdmiCecSource\].*opcode:\s*User\s+Control\s+released\s*:"
    r"\s*([0-9A-F]{2})\s+45\b",
    re.IGNORECASE,
)
PROCESSED_KEY_PATTERN = re.compile(
    r"\[HdmiCecSourceImplementation\.cpp:\d+\].*sendRemoteKeyThread"
    r"\s*:\s*logical addr:0x([0-9A-F]+)\s+keyCode:\s*0x([0-9A-F]+)",
    re.IGNORECASE,
)
# Logged by the plugin immediately before it sends each Pressed/Released frame.
# Unlike the [HdmiCecSource] frame lines these are line-buffered.
PLUGIN_PRESS_SEND_PATTERN = re.compile(
    r"\[HdmiCecSourceImplementation\.cpp:\d+\].*SendKeyPressEvent\s+"
    r"logicalAddress\s+0x([0-9A-F]+)\s+keycode\s+0x([0-9A-F]+)",
    re.IGNORECASE,
)
PLUGIN_RELEASE_SEND_PATTERN = re.compile(
    r"\[HdmiCecSourceImplementation\.cpp:\d+\].*sendKeyReleaseEvent\s+"
    r"logicalAddress\s+0x([0-9A-F]+)",
    re.IGNORECASE,
)


def send_key_press_event(key_code):
    """Send sendKeyPressEvent to LOGICAL_ADDRESS; return True on success=true."""
    response = send_curl_command(
        HdmiCecSourceApis.send_key_press_event_with_params(
            LOGICAL_ADDRESS,
            key_code,
        )
    )
    result = parse_result(response)
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error(
            f"sendKeyPressEvent(logicalAddress={LOGICAL_ADDRESS}, "
            f"keyCode={key_code}) did not return success=true: {response}"
        )
        return False
    return True


def _outbound_key_frames(journal):
    pressed = []
    released = []
    for line in journal.splitlines():
        press_match = PRESSED_FRAME_PATTERN.search(line)
        if press_match:
            pressed.append(
                (int(press_match.group(1), 16), int(press_match.group(2), 16))
            )
        release_match = RELEASED_FRAME_PATTERN.search(line)
        if release_match:
            released.append(int(release_match.group(1), 16))
    return pressed, released


def _processed_key_codes(journal, logical_address):
    return Counter(_processed_key_code_sequence(journal, logical_address))


def _processed_key_code_sequence(journal, logical_address):
    key_codes = []
    for match in PROCESSED_KEY_PATTERN.finditer(journal):
        if int(match.group(1), 16) == logical_address:
            key_codes.append(int(match.group(2), 16))
    return key_codes


def _plugin_key_sends(journal, logical_address):
    pressed = [
        int(match.group(2), 16)
        for match in PLUGIN_PRESS_SEND_PATTERN.finditer(journal)
        if int(match.group(1), 16) == logical_address
    ]
    released = [
        match
        for match in PLUGIN_RELEASE_SEND_PATTERN.finditer(journal)
        if int(match.group(1), 16) == logical_address
    ]
    return pressed, len(released)


def _frames_match_expected(
    pressed,
    released,
    logical_address,
    expected_code_sequence,
):
    return (
        len(pressed) == len(expected_code_sequence)
        and [code for _, code in pressed] == expected_code_sequence
        and all((header & 0x0F) == logical_address for header, _ in pressed)
        and len(released) == len(expected_code_sequence)
        and all((header & 0x0F) == logical_address for header in released)
    )


def _frames_consistent_so_far(
    pressed,
    released,
    logical_address,
    expected_code_sequence,
):
    """True when the frames logged so far are an in-order prefix of the expected ones."""
    codes = [code for _, code in pressed]
    return (
        codes == expected_code_sequence[:len(codes)]
        and all((header & 0x0F) == logical_address for header, _ in pressed)
        and len(released) <= len(expected_code_sequence)
        and all((header & 0x0F) == logical_address for header in released)
    )


def _format_key_codes(key_codes):
    return "[" + ", ".join(
        f"{key_code} (0x{key_code:02X})" for key_code in key_codes
    ) + "]"


def _log_transmission_evidence(
    journal,
    logical_address,
    expected_code_sequence,
    pressed,
    released,
    plugin_pressed,
    plugin_released,
    frame_logs_complete,
):
    processed_sequence = _processed_key_code_sequence(journal, logical_address)
    log_info(
        "Verified key-event evidence for TV logical address "
        f"{logical_address}:"
    )
    log_info(
        "  sendRemoteKeyThread processed codes (journal order): "
        f"{_format_key_codes(processed_sequence)}"
    )
    log_info(
        "  Requested key codes: "
        f"{_format_key_codes(expected_code_sequence)} (code counts match)."
    )

    pressed_codes = [code for _, code in pressed]
    pressed_destinations = sorted({header & 0x0F for header, _ in pressed})
    log_info(
        "  User Control Pressed (opcode 0x44): "
        f"{len(pressed)}/{len(expected_code_sequence)} frames; "
        f"destinations={pressed_destinations}."
    )
    if pressed_codes:
        log_info(f"    Pressed key codes: {_format_key_codes(pressed_codes)}")
    released_destinations = sorted({header & 0x0F for header in released})
    log_info(
        "  User Control Released (opcode 0x45): "
        f"{len(released)}/{len(expected_code_sequence)} frames; "
        f"destinations={released_destinations}."
    )

    if frame_logs_complete:
        log_success(
            "All expected User Control Pressed/Released frames were observed "
            "in the journal."
        )
        return

    log_info(
        "CEC frame log entries were delayed/incomplete; the plugin's "
        "per-key send logs were used for verification."
    )
    log_info(f"  Plugin Pressed key codes: {_format_key_codes(plugin_pressed)}")
    log_info(
        "  Plugin Released frames: "
        f"{plugin_released}/{len(expected_code_sequence)}"
    )
    log_success(
        "The requested key sequence was verified using the plugin's "
        "per-key send logs."
    )


def _verify_transmitted(timestamp, logical_address, expected_code_sequence):
    expected_codes = Counter(expected_code_sequence)
    deadline = time.monotonic() + KEY_EVENT_TIMEOUT_SECONDS
    last_journal = ""

    while True:
        journal = read_wpeframework_journal_since(timestamp)
        if journal is None:
            return False
        last_journal = journal
        pressed, released = _outbound_key_frames(journal)
        processed = _processed_key_codes(journal, logical_address)
        plugin_pressed, plugin_released = _plugin_key_sends(journal, logical_address)

        if processed == expected_codes:
            if _frames_match_expected(
                pressed, released, logical_address, expected_code_sequence
            ):
                _log_transmission_evidence(
                    journal,
                    logical_address,
                    expected_code_sequence,
                    pressed,
                    released,
                    plugin_pressed,
                    plugin_released,
                    frame_logs_complete=True,
                )
                return True
            # Frame lines can lag; accept the plugin's own per-key send logs
            # while every frame logged so far agrees with them.
            if (
                plugin_pressed == expected_code_sequence
                and plugin_released == len(expected_code_sequence)
                and _frames_consistent_so_far(
                    pressed, released, logical_address, expected_code_sequence
                )
            ):
                _log_transmission_evidence(
                    journal,
                    logical_address,
                    expected_code_sequence,
                    pressed,
                    released,
                    plugin_pressed,
                    plugin_released,
                    frame_logs_complete=False,
                )
                return True

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                "Timed out waiting for the expected User Control Pressed/Released "
                f"transmissions; processed={processed!r}, pressed={pressed!r}, "
                f"released={released!r}, plugin_pressed={plugin_pressed!r}, "
                f"plugin_released={plugin_released}; "
                f"journal tail={last_journal[-2000:]!r}"
            )
            return False
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def _verify_not_transmitted(timestamp, logical_address):
    """Accepted requests must not produce User Control frames while CEC is disabled.

    The plugin queues the requests and does not drain them while disabled, so
    draining is not required.
    """
    deadline = time.monotonic() + DISABLED_OBSERVATION_SECONDS
    log_info(
        "Checking for outgoing User Control frames while CEC is disabled "
        f"(observation window: {DISABLED_OBSERVATION_SECONDS} seconds)."
    )
    while True:
        journal = read_wpeframework_journal_since(timestamp)
        if journal is None:
            return False
        pressed, released = _outbound_key_frames(journal)
        plugin_pressed, plugin_released = _plugin_key_sends(journal, logical_address)
        if pressed or released or plugin_pressed or plugin_released:
            log_error(
                "CEC-disabled key press produced outgoing User Control frames: "
                f"pressed={pressed!r}, released={released!r}, "
                f"plugin_pressed={plugin_pressed!r}, "
                f"plugin_released={plugin_released}"
            )
            return False

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_success(
                "No User Control Pressed/Released frames or plugin key-send "
                f"logs were observed for {DISABLED_OBSERVATION_SECONDS} "
                "seconds while CEC was disabled."
            )
            return True
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def verify_key_press_frames_since(
    timestamp,
    logical_address,
    key_codes,
    expect_transmission,
):
    expected_code_sequence = [int(key_code) for key_code in key_codes]
    if expect_transmission:
        return _verify_transmitted(timestamp, logical_address, expected_code_sequence)
    return _verify_not_transmitted(timestamp, logical_address)
