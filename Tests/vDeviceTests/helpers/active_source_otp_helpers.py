import time

import HdmiCECSource_Curl as HdmiCecSourceApis
from helpers.active_source_helpers import (
    ACTIVE_SOURCE_DEVICE_PORTS,
    ACTIVE_SOURCE_STATUS_TIMEOUT,
    POLL_INTERVAL,
    get_active_source_status,
    physical_address_bytes,
    post_competing_active_source,
    read_local_physical_address,
    select_competing_device_port,
    wait_for_active_source_status,
)
from helpers.otp_standby_helpers import (
    OTP_ACTION_LOG_PATTERNS,
    action_failed_with_general_error,
    action_succeeded,
    perform_otp_action,
)
from helpers.source_vdevice_helpers import (
    TEST_DEVICE_LOGICAL_ADDRESS,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    get_device_addresses,
    get_enabled_state,
    get_otp_enabled_state,
    get_stable_device_addresses,
    set_cec_enabled,
    set_otp_enabled,
    verify_cec_otp_settings,
)
from utils import (
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    log_success,
    parse_result,
    read_wpeframework_journal_since,
    report_testcase_result,
    send_curl_command,
)


DEVICE_DISCOVERY_TIMEOUT = 8


def _send_source_standby():
    response = send_curl_command(HdmiCecSourceApis.send_standby_message)
    result = parse_result(response)
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error(f"sendStandbyMessage did not return success=true: {response}")
        return False

    log_success("sendStandbyMessage returned success=true")
    return True


def _validate_otp_action_wakeup_logs(log_since):
    journal = read_wpeframework_journal_since(log_since)
    if journal is None:
        log_error("Could not read the journal to verify OTP wake-up frames")
        return False

    positions = []
    for frame_name, pattern in OTP_ACTION_LOG_PATTERNS.items():
        match = pattern.search(journal)
        if match is None:
            log_error(f"Missing OTP wake-up transmission log: {frame_name}")
            return False
        positions.append(match.start())

    if positions != sorted(positions):
        log_error(
            "OTP wake-up frames were not logged in the expected order "
            "(Image View On, Active Source, Give Device Power Status)"
        )
        return False
    return True


def _wait_for_competing_device():
    deadline = time.monotonic() + DEVICE_DISCOVERY_TIMEOUT
    consecutive_reads = 0

    while True:
        addresses = get_device_addresses()
        if addresses is None:
            return False
        if TEST_DEVICE_LOGICAL_ADDRESS in addresses:
            consecutive_reads += 1
            if consecutive_reads >= 2:
                return True
        else:
            consecutive_reads = 0

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                f"Logical address {TEST_DEVICE_LOGICAL_ADDRESS} did not appear "
                "in getDeviceList"
            )
            return False
        time.sleep(min(POLL_INTERVAL, remaining))


def run_active_source_otp_case(
    cec_enabled,
    otp_enabled,
    expect_success,
    testcase_name,
    send_standby_before_otp=False,
):
    start_time = time.perf_counter()
    original_cec_enabled = get_enabled_state()
    original_otp_enabled = get_otp_enabled_state()
    if original_cec_enabled is None or original_otp_enabled is None:
        log_error(f"{testcase_name} could not read the initial CEC/OTP settings")
        return False

    device_added = False
    test_passed = False
    cleanup_succeeded = True

    try:
        if not set_cec_enabled(True) or not set_otp_enabled(True):
            return False
        if not verify_cec_otp_settings(True, True):
            return False

        initial_addresses = get_stable_device_addresses()
        if initial_addresses is None:
            return False
        if TEST_DEVICE_LOGICAL_ADDRESS in initial_addresses:
            log_error(
                f"Logical address {TEST_DEVICE_LOGICAL_ADDRESS} is already in "
                "use; cannot establish a competing Active Source"
            )
            return False

        log_since = capture_wpeframework_journal_cursor()
        priming_response = perform_otp_action()
        if priming_response is None or not action_succeeded(priming_response):
            log_error(
                "Could not establish the local Source as active before the "
                "competing Active Source frame"
            )
            return False
        if not wait_for_active_source_status(True):
            log_error("The priming OTP action did not make the local Source active")
            return False

        local_physical_address = read_local_physical_address(log_since)
        if local_physical_address is None:
            return False
        competing_port = select_competing_device_port(local_physical_address)
        if competing_port is None:
            return False
        local_address_text = ".".join(
            format(component, "X") for component in local_physical_address
        )
        log_info(
            f"Local Source physical address is {local_address_text}; "
            f"using port {competing_port} for the competing Playback device"
        )

        device_added = add_test_playback_device(competing_port)
        if not device_added:
            log_error("Failed to add the competing Playback device")
            return False
        if not announce_test_playback_device(competing_port):
            log_error("Failed to announce the competing Playback device")
            return False
        if not _wait_for_competing_device():
            return False

        if not post_competing_active_source(competing_port):
            log_error("Failed to inject the competing Active Source frame")
            return False
        if not wait_for_active_source_status(False):
            log_error(
                "The competing Active Source frame did not make the local "
                "Source inactive"
            )
            return False

        if not set_otp_enabled(otp_enabled) or not set_cec_enabled(cec_enabled):
            return False
        if not verify_cec_otp_settings(cec_enabled, otp_enabled):
            return False

        if send_standby_before_otp and not _send_source_standby():
            return False

        action_log_since = capture_wpeframework_journal_cursor()
        action_response = perform_otp_action()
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

        if (
            send_standby_before_otp
            and not _validate_otp_action_wakeup_logs(action_log_since)
        ):
            return False

        expected_active_status = expect_success
        if not wait_for_active_source_status(expected_active_status):
            log_error(
                f"Expected local Active Source status to remain/change to "
                f"{str(expected_active_status).lower()}"
            )
            return False

        test_passed = True
    finally:
        if device_added and not cleanup_test_playback_device():
            log_error("Failed to remove the competing Playback device")
            cleanup_succeeded = False
        if not set_otp_enabled(original_otp_enabled):
            log_error("Failed to restore the initial OTP setting")
            cleanup_succeeded = False
        if not set_cec_enabled(original_cec_enabled):
            log_error("Failed to restore the initial CEC setting")
            cleanup_succeeded = False

    return report_testcase_result(
        testcase_name,
        test_passed and cleanup_succeeded,
        start_time,
    )
