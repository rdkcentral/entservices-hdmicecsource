import json
import re
import time

import HdmiCECSource_Curl as HdmiCecSourceApis
from helpers.source_vdevice_helpers import (
    get_enabled_state,
    get_otp_enabled_state,
    get_source_logical_address,
    post_cec_frame,
    set_cec_enabled,
    set_otp_enabled,
    verify_cec_otp_settings,
)
from utils import (
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    log_success,
    post_hdmicec_fixture,
    read_wpeframework_journal_since,
    report_testcase_result,
    send_curl_command,
)


CEC_FRAME_TIMEOUT = 5
POLL_INTERVAL = 0.5

SINK_STANDBY_LOG_PATTERN = re.compile(
    r"Command:\s*Standby from TV\b",
    re.IGNORECASE,
)


OTP_ACTION_LOG_PATTERNS = {
    "ImageViewOn": re.compile(
        r"Command:\s*sending\s+ImageViewOn\b",
        re.IGNORECASE,
    ),
    "ActiveSource": re.compile(
        r"Command:\s*sending\s+ActiveSource\b",
        re.IGNORECASE,
    ),
    "GiveDevicePowerStatus": re.compile(
        r"Command:\s*sending\s+GiveDevicePowerStatus\b",
        re.IGNORECASE,
    ),
}


def _wait_for_log(log_since, pattern, timeout):
    deadline = time.monotonic() + timeout
    while True:
        journal = read_wpeframework_journal_since(log_since)
        if journal is None:
            return None
        for line in journal.splitlines():
            if pattern.search(line):
                return line.strip()

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(POLL_INTERVAL, remaining))


def _send_sink_standby():
    log_info(
        "Test stimulus: sink-originated Standby broadcast "
        "(Sink_Standby_Broadcast.yaml, 0F 36)."
    )
    log_since = capture_wpeframework_journal_cursor()
    if log_since is None:
        log_error("Could not mark the journal before sending sink Standby")
        return False
    if not post_hdmicec_fixture("Sink_Standby_Broadcast.yaml"):
        log_error("Failed to send the sink-originated Standby broadcast")
        return False
    standby_log = _wait_for_log(
        log_since,
        SINK_STANDBY_LOG_PATTERN,
        CEC_FRAME_TIMEOUT,
    )
    if standby_log is None:
        log_error("The Source did not log a Standby message from the sink")
        return False
    log_success(f"Source observed the Standby input: {standby_log}")
    return True


def perform_otp_action():
    """Call performOTPAction and return the parsed JSON-RPC body, or None."""
    response = send_curl_command(HdmiCecSourceApis.perform_otp_action)
    if not response:
        log_error("performOTPAction returned no response")
        return None

    try:
        body = json.loads(response)
    except json.JSONDecodeError:
        log_error(f"performOTPAction returned invalid JSON: {response}")
        return None
    if not isinstance(body, dict):
        log_error(f"performOTPAction returned an invalid response: {response}")
        return None
    return body


def _perform_otp_action_and_read_journal(log_since):
    body = perform_otp_action()
    if body is None:
        return None, None
    return body, read_wpeframework_journal_since(log_since)


def action_succeeded(response):
    result = response.get("result")
    return isinstance(result, dict) and result.get("success") is True


def action_failed_with_general_error(response):
    error = response.get("error")
    return isinstance(error, dict) and error.get("message") == "ERROR_GENERAL"


def _validate_otp_action_logs(journal, expected):
    if journal is None:
        log_error("Could not read the journal to verify OTP CEC transmissions")
        return False

    valid = True
    observed = []
    journal_lines = journal.splitlines()
    for frame_name, pattern in OTP_ACTION_LOG_PATTERNS.items():
        log_line = next(
            (line.strip() for line in journal_lines if pattern.search(line)),
            None,
        )
        found = log_line is not None
        if found is not expected:
            if expected:
                log_error(f"Missing OTP CEC transmission log: {frame_name}")
            else:
                log_error(
                    f"Unexpected OTP CEC transmission log: {frame_name}: "
                    f"{log_line}"
                )
            valid = False
        elif found:
            observed.append((frame_name, log_line))

    if expected and observed:
        log_info("Observed OTP CEC transmissions:")
        for frame_name, log_line in observed:
            log_info(f"  {frame_name}: {log_line}")
    if valid:
        if expected:
            log_success("All expected OTP CEC transmissions were observed.")
        else:
            log_success("No OTP CEC transmissions were observed, as expected.")
    return valid


def _enabled_label(enabled):
    return "enabled" if enabled else "disabled"


def run_standby_otp_case(
    cec_enabled,
    otp_enabled,
    expect_success,
    testcase_name,
    explicitly_enable_otp=False,
):
    start_time = time.perf_counter()
    log_info(
        f"Scenario: send sink Standby, then call performOTPAction with "
        f"CEC {_enabled_label(cec_enabled)} and OTP "
        f"{_enabled_label(otp_enabled)}."
    )
    expected_commands = (
        ", ".join(OTP_ACTION_LOG_PATTERNS) if expect_success else "none"
    )
    log_info(f"Expected outgoing CEC commands: {expected_commands}.")

    original_cec_enabled = get_enabled_state()
    original_otp_enabled = get_otp_enabled_state()
    if original_cec_enabled is None or original_otp_enabled is None:
        log_error(f"{testcase_name} could not read the initial CEC/OTP settings")
        return False
    if get_source_logical_address() is None:
        return report_testcase_result(testcase_name, False, start_time)

    current_cec_enabled = original_cec_enabled
    current_otp_enabled = original_otp_enabled
    restore_cec_setting = False
    restore_otp_setting = False

    def apply_settings(
        target_cec_enabled,
        target_otp_enabled,
        cec_first=False,
        force_otp_enable=False,
    ):
        nonlocal current_cec_enabled
        nonlocal current_otp_enabled
        nonlocal restore_cec_setting
        nonlocal restore_otp_setting

        settings = [
            (
                "otp",
                target_otp_enabled,
                current_otp_enabled,
                force_otp_enable and target_otp_enabled,
            ),
            ("cec", target_cec_enabled, current_cec_enabled, False),
        ]
        if cec_first:
            settings.reverse()

        changed_cec = False
        changed_otp = False
        for setting, target, current, force_update in settings:
            if current is target and not force_update:
                continue
            if setting == "otp":
                restore_otp_setting = True
                if not set_otp_enabled(target):
                    current_otp_enabled = None
                    return False
                current_otp_enabled = target
                restore_otp_setting = target is not original_otp_enabled
                changed_otp = True
            else:
                restore_cec_setting = True
                if not set_cec_enabled(target):
                    current_cec_enabled = None
                    return False
                current_cec_enabled = target
                restore_cec_setting = target is not original_cec_enabled
                changed_cec = True

        settings_verified = True
        if changed_cec and changed_otp:
            settings_verified = verify_cec_otp_settings(
                target_cec_enabled,
                target_otp_enabled,
            )
        elif changed_cec:
            actual_cec_enabled = get_enabled_state()
            settings_verified = actual_cec_enabled is target_cec_enabled
            if not settings_verified:
                log_error(
                    f"Expected CEC enabled={target_cec_enabled}, "
                    f"got {actual_cec_enabled}"
                )
        elif changed_otp:
            actual_otp_enabled = get_otp_enabled_state()
            settings_verified = actual_otp_enabled is target_otp_enabled
            if not settings_verified:
                log_error(
                    f"Expected OTP enabled={target_otp_enabled}, "
                    f"got {actual_otp_enabled}"
                )

        if not settings_verified:
            restore_cec_setting = True
            restore_otp_setting = True
            current_cec_enabled = None
            current_otp_enabled = None
            return False
        return True

    test_passed = False
    cleanup_succeeded = True
    try:
        if explicitly_enable_otp:
            log_info("Explicitly enabling OTP with setOTPEnabled(true).")
        elif original_cec_enabled and original_otp_enabled:
            log_info(
                "CEC and OTP are already enabled; no precondition "
                "setting changes are needed."
            )
        else:
            log_info("Enabling CEC and OTP for the Standby input.")
        if not apply_settings(
            True,
            True,
            cec_first=True,
            force_otp_enable=explicitly_enable_otp,
        ):
            return False

        if not _send_sink_standby():
            return False

        if cec_enabled is not True or otp_enabled is not True:
            log_info(
                "Applying testcase settings before performOTPAction: "
                f"CEC {_enabled_label(cec_enabled)}, "
                f"OTP {_enabled_label(otp_enabled)}."
            )
        if not apply_settings(cec_enabled, otp_enabled):
            return False

        expected_result = "success=true" if expect_success else "ERROR_GENERAL"
        log_info(
            "Calling performOTPAction with "
            f"CEC {_enabled_label(cec_enabled)} and "
            f"OTP {_enabled_label(otp_enabled)}; "
            f"expected {expected_result}."
        )
        action_log_since = capture_wpeframework_journal_cursor()
        action_response, action_journal = _perform_otp_action_and_read_journal(
            action_log_since
        )
        if action_response is None:
            return False

        if expect_success:
            if not action_succeeded(action_response):
                log_error(f"Expected performOTPAction success: {action_response}")
                return False
        elif not action_failed_with_general_error(action_response):
            log_error(
                "Expected performOTPAction to return ERROR_GENERAL when CEC or "
                f"OTP is disabled: {action_response}"
            )
            return False

        if not _validate_otp_action_logs(action_journal, expect_success):
            return False

        test_passed = True
    finally:
        if restore_otp_setting and not set_otp_enabled(original_otp_enabled):
            log_error("Failed to restore the initial OTP setting")
            cleanup_succeeded = False
        if restore_cec_setting and not set_cec_enabled(original_cec_enabled):
            log_error("Failed to restore the initial CEC setting")
            cleanup_succeeded = False

    return report_testcase_result(
        testcase_name,
        test_passed and cleanup_succeeded,
        start_time,
    )
