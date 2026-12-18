"""
/**
 * @file TCID31_On_Device_Info_Updated_CEC_Disabled.py
 * @brief L3 HDMI CEC Source negative event testcase.
 *
 * @testcase TCID31_On_Device_Info_Updated_CEC_Disabled
 * @details Disables CEC after discovering a Playback device, injects SetOSDName
 *          and DeviceVendorID frames, and verifies they cause no info-update
 *          notification while disabled or expose their values after CEC is
 *          re-enabled.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    CEC_OSD_NAME_MAX_LENGTH,
    post_fixture_to_source,
    ON_DEVICE_INFO_UPDATED_EVENT,
    TEST_DEVICE_LOGICAL_ADDRESS,
    TEST_DEVICE_NAME,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    device_addresses,
    find_device_entry,
    get_device_list_result,
    get_enabled_state,
    parse_vendor_id,
    set_cec_enabled,
    wait_for_device_list,
)
from utils import (
    log_error,
    log_info,
    log_success,
    open_jsonrpc_event_subscription,
    receive_jsonrpc_event,
    report_testcase_result,
)


EXPECTED_OSD_NAME = "BOX"
EXPECTED_VENDOR_ID = 0x0019FB
SUBSCRIPTION_ID = "ID_onDeviceInfoUpdated_CEC_Disabled"
EVENT_TIMEOUT_SECONDS = 2
DEVICE_INFO_TIMEOUT_SECONDS = 15
POLL_INTERVAL_SECONDS = 0.25
TEST_DEVICE_PORT = 1
INFO_UPDATE_FIXTURES = (
    ("Process_Set_OSD_Name.yaml", "Set OSD Name"),
    ("Process_Device_Vendor_ID.yaml", "Device Vendor ID"),
)


def _post_process_frame(yaml_file):
    # Directed frames (Set OSD Name targets the TV) are re-addressed to the Source.
    if not post_fixture_to_source(yaml_file):
        log_error(f"Failed to inject {yaml_file}")
        return False
    return True


def _wait_for_test_device_entry(expected_addresses, expected_osd_name=None):
    deadline = time.monotonic() + DEVICE_INFO_TIMEOUT_SECONDS
    previous_info = None
    consecutive_matches = 0
    last_entry = None

    while True:
        result = get_device_list_result()
        if result is None:
            return None

        entry = find_device_entry(result, TEST_DEVICE_LOGICAL_ADDRESS)
        addresses_match = device_addresses(result) == expected_addresses
        info_matches = (
            entry is not None
            and isinstance(entry.get("osdName"), str)
            and (
                expected_osd_name is None
                or entry.get("osdName") == expected_osd_name
            )
            and isinstance(entry.get("vendorID"), str)
        )
        if addresses_match and info_matches:
            current_info = (entry["osdName"], entry["vendorID"])
            if current_info == previous_info:
                consecutive_matches += 1
            else:
                previous_info = current_info
                consecutive_matches = 1
            if consecutive_matches >= 2:
                return dict(entry)
        else:
            consecutive_matches = 0
            previous_info = None

        last_entry = entry
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            expected_name = (
                repr(expected_osd_name)
                if expected_osd_name is not None
                else "any string"
            )
            log_error(
                "getDeviceList did not stabilize at the expected test-device "
                f"information: expected_name={expected_name}, "
                f"actual_entry={last_entry!r}"
            )
            return None
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def _expect_no_info_updated(connection, yaml_file, updated_field):
    if not _post_process_frame(yaml_file):
        return False

    notification, error = receive_jsonrpc_event(
        connection,
        ON_DEVICE_INFO_UPDATED_EVENT,
        SUBSCRIPTION_ID,
        EVENT_TIMEOUT_SECONDS,
    )
    if error:
        log_error(error)
        return False
    if notification is not None:
        log_error(
            f"Unexpected onDeviceInfoUpdated notification while CEC was "
            f"disabled after {updated_field}: {notification}"
        )
        return False

    disabled_list = wait_for_device_list(
        set(),
        timeout=4,
        interval=0.5,
    )
    if disabled_list is None or disabled_list["numberofdevices"] != 0:
        log_error(
            "getDeviceList was not empty while CEC was disabled after "
            f"{updated_field}: {disabled_list}"
        )
        return False

    log_success(
        f"No onDeviceInfoUpdated event for {updated_field} while CEC was disabled"
    )
    return True


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before this testcase starts")
        return False

    before = wait_for_device_list()
    if before is None:
        log_error("Could not obtain a stable initial device list")
        return False

    before_addresses = device_addresses(before)
    if TEST_DEVICE_LOGICAL_ADDRESS in before_addresses:
        log_error(
            f"Logical address {TEST_DEVICE_LOGICAL_ADDRESS} is already in use"
        )
        return False
    before_count = before["numberofdevices"]
    expected_addresses = before_addresses | {TEST_DEVICE_LOGICAL_ADDRESS}

    device_added = False
    restore_cec = False
    cleanup_succeeded = True
    test_passed = False
    connection = None
    try:
        log_info("Adding and announcing a Playback device before disabling CEC")
        device_added = add_test_playback_device(port=TEST_DEVICE_PORT)
        if not device_added:
            log_error("Failed to add the virtual Playback device")
        elif not announce_test_playback_device(port=TEST_DEVICE_PORT):
            log_error("Failed to announce the virtual Playback device")
        else:
            populated = wait_for_device_list(
                expected_addresses,
                timeout=DEVICE_INFO_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if (
                populated is None
                or populated["numberofdevices"] != before_count + 1
            ):
                log_error("The Playback device was not discovered as expected")
            else:
                baseline_entry = _wait_for_test_device_entry(
                    expected_addresses,
                    TEST_DEVICE_NAME[:CEC_OSD_NAME_MAX_LENGTH],
                )
                if baseline_entry is None:
                    log_error("Could not capture the initial Playback device info")
                else:
                    baseline_vendor_id = parse_vendor_id(
                        baseline_entry.get("vendorID")
                    )
                    if (
                        baseline_entry.get("osdName") == EXPECTED_OSD_NAME
                        or baseline_vendor_id is None
                        or baseline_vendor_id == EXPECTED_VENDOR_ID
                    ):
                        log_error(
                            "Initial device information must differ from the "
                            "incoming test frames"
                        )
                    else:
                        connection = open_jsonrpc_event_subscription(
                            ON_DEVICE_INFO_UPDATED_EVENT,
                            SUBSCRIPTION_ID,
                        )
                        if connection is not None:
                            restore_cec = True
                            log_info("Disabling CEC")
                            if not set_cec_enabled(False):
                                log_error("setEnabled(false) failed")
                            elif get_enabled_state() is not False:
                                log_error("getEnabled did not report CEC disabled")
                            else:
                                disabled_list = wait_for_device_list(
                                    set(),
                                    timeout=6,
                                    interval=0.5,
                                )
                                if (
                                    disabled_list is None
                                    or disabled_list["numberofdevices"] != 0
                                ):
                                    log_error(
                                        "getDeviceList did not clear while CEC "
                                        "was disabled"
                                    )
                                else:
                                    frames_passed = True
                                    for yaml_file, updated_field in INFO_UPDATE_FIXTURES:
                                        if not _expect_no_info_updated(
                                            connection,
                                            yaml_file,
                                            updated_field,
                                        ):
                                            frames_passed = False

                                    connection.close()
                                    connection = None
                                    log_info("Restoring CEC enabled state")
                                    if (
                                        not set_cec_enabled(True)
                                        or get_enabled_state() is not True
                                    ):
                                        log_error("Failed to restore CEC to enabled")
                                    else:
                                        restore_cec = False
                                        # Enabling CEC clears the cached device list,
                                        # so rediscovered metadata need not match baseline.
                                        restored_entry = _wait_for_test_device_entry(
                                            expected_addresses,
                                        )
                                        if restored_entry is None:
                                            log_error(
                                                "The Playback device did not return "
                                                "with stable information after "
                                                "re-enabling CEC"
                                            )
                                        else:
                                            restored_vendor_id = parse_vendor_id(
                                                restored_entry.get("vendorID")
                                            )
                                            if restored_vendor_id is None:
                                                log_error(
                                                    "The Playback device returned "
                                                    "an invalid vendor ID after "
                                                    f"re-enabling CEC: {restored_entry}"
                                                )
                                            elif (
                                                restored_entry.get("osdName")
                                                == EXPECTED_OSD_NAME
                                                or restored_vendor_id
                                                == EXPECTED_VENDOR_ID
                                            ):
                                                log_error(
                                                    "Device information injected "
                                                    "while CEC was disabled appeared "
                                                    "after re-enabling CEC: "
                                                    f"{restored_entry}"
                                                )
                                            else:
                                                log_success(
                                                    "The Playback device returned "
                                                    "without the disabled-CEC frame "
                                                    "values"
                                                )
                                                test_passed = frames_passed
    finally:
        if connection is not None:
            connection.close()
        if restore_cec:
            log_info("Restoring CEC enabled state during cleanup")
            if not set_cec_enabled(True) or get_enabled_state() is not True:
                log_error("Failed to restore CEC to enabled during cleanup")
                cleanup_succeeded = False
        if device_added:
            if not cleanup_test_playback_device():
                log_error(f"Failed to remove virtual device {TEST_DEVICE_NAME}")
                cleanup_succeeded = False
            elif get_enabled_state() is True:
                restored = wait_for_device_list(
                    before_addresses,
                    timeout=DEVICE_INFO_TIMEOUT_SECONDS,
                    interval=POLL_INTERVAL_SECONDS,
                )
                if (
                    restored is None
                    or restored["numberofdevices"] != before_count
                ):
                    log_error("Initial device list was not restored after cleanup")
                    cleanup_succeeded = False

    return report_testcase_result(
        "TCID31_On_Device_Info_Updated_CEC_Disabled",
        test_passed and cleanup_succeeded,
        start_time,
    )
