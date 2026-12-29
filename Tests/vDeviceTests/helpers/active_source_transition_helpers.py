import time
from datetime import datetime, timedelta

from helpers.active_source_helpers import (
    get_active_source_status,
    post_competing_active_source,
    post_set_stream_path,
    read_local_physical_address,
    select_competing_device_port,
    wait_for_active_source_status,
)
from helpers.source_vdevice_helpers import (
    SOURCE_LOGICAL_ADDRESS_LOOKBACK_SECONDS,
    SOURCE_RECEIVED_CEC_FRAME_PATTERN,
    TEST_DEVICE_LOGICAL_ADDRESS,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    get_enabled_state,
    get_stable_device_addresses,
    set_cec_enabled_and_verify,
    wait_for_device_list,
)
from utils import (
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    log_success,
    read_wpeframework_journal_since,
    report_testcase_result,
)


DEVICE_DISCOVERY_TIMEOUT_SECONDS = 8
POLL_INTERVAL_SECONDS = 0.25
DISABLED_FRAME_OBSERVATION_SECONDS = 1


def _wait_for_no_source_frame(timestamp):
    time.sleep(DISABLED_FRAME_OBSERVATION_SECONDS)
    journal = read_wpeframework_journal_since(timestamp)
    if journal is None:
        log_error("Could not read the journal while CEC was disabled")
        return False

    received_lines = [
        line.strip()
        for line in journal.splitlines()
        if SOURCE_RECEIVED_CEC_FRAME_PATTERN.search(line)
    ]
    if received_lines:
        log_error(
            "The Source received a CEC frame while CEC was disabled: "
            f"{received_lines!r}; journal tail={journal[-2000:]!r}"
        )
        return False

    log_success(
        "No Source CEC receive frame was logged for "
        f"{DISABLED_FRAME_OBSERVATION_SECONDS} second while CEC was disabled."
    )
    return True


def run_active_source_transition_case(cec_enabled, testcase_name):
    if type(cec_enabled) is not bool:
        log_error("The expected CEC state must be a boolean")
        return False

    start_time = time.perf_counter()
    original_cec_enabled = get_enabled_state()
    if original_cec_enabled is None:
        log_error(f"{testcase_name} could not read the initial CEC state")
        return report_testcase_result(testcase_name, False, start_time)

    test_passed = False
    cleanup_succeeded = True
    device_added = False
    setup_ready = True
    source_address = None
    competing_port = None
    frame_timestamp = None

    try:
        if original_cec_enabled is not True:
            log_info("Enabling CEC to prepare the active-source transition.")
            if not set_cec_enabled_and_verify(True):
                log_error("Could not enable CEC for active-source setup")
                setup_ready = False

        if setup_ready:
            log_info(
                "Scenario: establish the local Source as active with SetStreamPath, "
                "add a Playback device, then check its Active Source frame."
                if cec_enabled
                else "Scenario: establish the local Source as active, disable CEC, "
                "then verify a competing Active Source frame is ignored."
            )
            physical_log_since = (
                datetime.now().astimezone()
                - timedelta(seconds=SOURCE_LOGICAL_ADDRESS_LOOKBACK_SECONDS)
            ).isoformat()
            source_address = read_local_physical_address(physical_log_since)
            if source_address is None:
                setup_ready = False

        initial_addresses = None
        if setup_ready:
            initial_addresses = get_stable_device_addresses(
                timeout=DEVICE_DISCOVERY_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if initial_addresses is None:
                log_error("Could not obtain a stable initial device list")
                setup_ready = False
            elif TEST_DEVICE_LOGICAL_ADDRESS in initial_addresses:
                log_error(
                    f"Logical address {TEST_DEVICE_LOGICAL_ADDRESS} is already "
                    "in use; cannot add the competing Playback device"
                )
                setup_ready = False

        if setup_ready:
            initial_status = get_active_source_status()
            if initial_status is None:
                setup_ready = False
            else:
                log_info(
                    "Initial getActiveSourceStatus: "
                    f"{str(initial_status).lower()}"
                )
                address_text = ".".join(
                    f"{component:X}" for component in source_address
                )
                log_info(
                    "Emulating TV Set Stream Path to the local Source at "
                    f"{address_text} to establish getActiveSourceStatus=true."
                )
                if not post_set_stream_path(source_address):
                    log_error("Failed to post Set Stream Path to the local Source")
                    setup_ready = False
                elif not wait_for_active_source_status(True):
                    log_error(
                        "Set Stream Path did not make the local Source active"
                    )
                    setup_ready = False
                else:
                    log_success(
                        "Confirmed getActiveSourceStatus=true before adding "
                        "the competing Playback device."
                    )

        if setup_ready:
            competing_port = select_competing_device_port(source_address)
            if competing_port is None:
                setup_ready = False

        if setup_ready:
            log_info(
                "Adding and announcing the competing Playback device on "
                f"physical port {competing_port}."
            )
            if not add_test_playback_device(port=competing_port):
                log_error("Failed to add the competing Playback device")
                setup_ready = False
            else:
                device_added = True
                if not announce_test_playback_device(port=competing_port):
                    log_error("Failed to announce the competing Playback device")
                    setup_ready = False

        if setup_ready:
            expected_addresses = initial_addresses | {
                TEST_DEVICE_LOGICAL_ADDRESS
            }
            device_list = wait_for_device_list(
                expected_addresses=expected_addresses,
                timeout=DEVICE_DISCOVERY_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if device_list is None:
                log_error("The competing Playback device did not appear in getDeviceList")
                setup_ready = False
            else:
                log_success(
                    "getDeviceList discovered the competing Playback device: "
                    f"numberofdevices={device_list['numberofdevices']}, "
                    f"logicalAddress={TEST_DEVICE_LOGICAL_ADDRESS}."
                )

        if setup_ready and not cec_enabled:
            log_info("Disabling CEC before the competing Active Source frame.")
            if not set_cec_enabled_and_verify(False):
                log_error("Could not disable CEC before the competing frame")
                setup_ready = False

        if setup_ready and not cec_enabled:
            frame_timestamp = capture_wpeframework_journal_cursor()
            if frame_timestamp is None:
                log_error(
                    "Could not mark the journal before the competing "
                    "Active Source frame"
                )
                setup_ready = False

        if setup_ready:
            log_info(
                "Posting the competing Playback device's Active Source frame "
                f"on port {competing_port}."
            )
            if not post_competing_active_source(competing_port):
                log_error("Failed to post the competing Active Source frame")
                setup_ready = False

        if setup_ready and cec_enabled:
            if get_enabled_state() is not True:
                log_error("CEC did not remain enabled during the Active Source check")
            elif not wait_for_active_source_status(False):
                log_error(
                    "The competing Active Source frame did not make the local "
                    "Source inactive"
                )
            else:
                log_success(
                    "The competing Active Source frame changed "
                    "getActiveSourceStatus from true to false."
                )
                test_passed = True

        if setup_ready and not cec_enabled:
            if get_enabled_state() is not False:
                log_error("CEC did not remain disabled after the competing frame")
            elif _wait_for_no_source_frame(frame_timestamp):
                if not wait_for_active_source_status(
                    True,
                    timeout=DISABLED_FRAME_OBSERVATION_SECONDS + 1,
                ):
                    log_error(
                        "getActiveSourceStatus changed while CEC was disabled"
                    )
                else:
                    log_success(
                        "CEC ignored the competing Active Source frame; "
                        "getActiveSourceStatus remained true."
                    )
                    test_passed = True
    finally:
        if device_added and not cleanup_test_playback_device():
            log_error("Failed to remove the competing Playback device")
            cleanup_succeeded = False

        current_cec_enabled = get_enabled_state()
        if current_cec_enabled is not original_cec_enabled:
            if not set_cec_enabled_and_verify(original_cec_enabled):
                log_error("Failed to restore the original CEC setting")
                cleanup_succeeded = False

    return report_testcase_result(
        testcase_name,
        test_passed and cleanup_succeeded,
        start_time,
    )
