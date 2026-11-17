"""
/**
 * @file TCID30_On_Device_Info_Updated.py
 * @brief L3 HDMI CEC device-information testcase.
 *
 * @testcase TCID30_On_Device_Info_Updated
 * @details Subscribes to onDeviceInfoUpdated, then verifies that incoming CEC
 *          Set OSD Name and Device Vendor ID messages update a discovered
 *          Playback device in getDeviceList.
 *
 * @precondition
 *  - HdmiCecSource is active and CEC is enabled.
 *
 * @expected_result
 *  - Each device-info update produces an onDeviceInfoUpdated notification
 *    for logical address 4.
 *  - The discovered Playback device reports the OSD name and vendor ID
 *    delivered by the incoming CEC frames.
 *  - The test device is removed and the initial device list is restored.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    post_fixture_to_source,
    ON_DEVICE_INFO_UPDATED_EVENT,
    ON_DEVICE_INFO_UPDATED_SUBSCRIPTION_ID,
    TEST_DEVICE_LOGICAL_ADDRESS,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    device_addresses,
    device_info_updated_notification_matches,
    find_device_entry,
    get_device_list_result,
    get_enabled_state,
    parse_vendor_id,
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


TEST_DEVICE_PORT = 1
EXPECTED_OSD_NAME = "BOX"
EXPECTED_VENDOR_ID = 0x0019FB
EVENT_TIMEOUT_SECONDS = 8
DEVICE_INFO_TIMEOUT_SECONDS = 5
POLL_INTERVAL_SECONDS = 0.25


def _post_process_frame(yaml_file):
    # Directed frames (Set OSD Name targets the TV) are re-addressed to the Source.
    if not post_fixture_to_source(yaml_file):
        log_error(f"Failed to inject {yaml_file}")
        return False
    return True


def _wait_for_device_info(expected_name, check_vendor_id):
    deadline = time.monotonic() + DEVICE_INFO_TIMEOUT_SECONDS
    consecutive_matches = 0
    last_entry = None

    while True:
        result = get_device_list_result()
        if result is None:
            return False

        last_entry = find_device_entry(result, TEST_DEVICE_LOGICAL_ADDRESS)
        name_matches = (
            last_entry is not None
            and last_entry.get("osdName") == expected_name
        )
        vendor_matches = (
            not check_vendor_id
            or (
                last_entry is not None
                and parse_vendor_id(last_entry.get("vendorID")) == EXPECTED_VENDOR_ID
            )
        )
        if name_matches and vendor_matches:
            consecutive_matches += 1
            if consecutive_matches >= 2:
                return True
        else:
            consecutive_matches = 0

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                "getDeviceList did not reflect the expected CEC device info: "
                f"expected_name={expected_name!r}, "
                f"check_vendor_id={check_vendor_id}, "
                f"actual_entry={last_entry!r}"
            )
            return False
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def _wait_for_device_info_updated_event(connection, updated_field):
    notification, error = receive_jsonrpc_event(
        connection,
        ON_DEVICE_INFO_UPDATED_EVENT,
        ON_DEVICE_INFO_UPDATED_SUBSCRIPTION_ID,
        EVENT_TIMEOUT_SECONDS,
    )
    if error:
        log_error(error)
        return False
    if notification is None:
        log_error(
            "Timed out waiting for onDeviceInfoUpdated after "
            f"updating {updated_field}"
        )
        return False
    if not device_info_updated_notification_matches(notification):
        return False

    log_success(
        f"onDeviceInfoUpdated received for logical address "
        f"{TEST_DEVICE_LOGICAL_ADDRESS} after updating {updated_field}"
    )
    return True


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing incoming device-info frames")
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

    device_added = False
    test_passed = False
    cleanup_succeeded = True
    connection = None
    try:
        log_info("Adding a Playback device on HDMI port 1")
        device_added = add_test_playback_device(port=TEST_DEVICE_PORT)
        if not device_added:
            log_error("Failed to add the test Playback device")
        elif not announce_test_playback_device(port=TEST_DEVICE_PORT):
            log_error("Failed to announce the test Playback device")
        else:
            expected_addresses = before_addresses | {
                TEST_DEVICE_LOGICAL_ADDRESS
            }
            discovered = wait_for_device_list(expected_addresses)
            if discovered is None:
                log_error("The Playback device did not appear in getDeviceList")
            elif discovered["numberofdevices"] != before_count + 1:
                log_error(
                    "Device count did not increase by one: "
                    f"before={before_count}, "
                    f"after={discovered['numberofdevices']}"
                )
            else:
                connection = open_jsonrpc_event_subscription(
                    ON_DEVICE_INFO_UPDATED_EVENT,
                    ON_DEVICE_INFO_UPDATED_SUBSCRIPTION_ID,
                )
                if connection is not None:
                    test_passed = (
                        _post_process_frame("Process_Set_OSD_Name.yaml")
                        and _wait_for_device_info_updated_event(
                            connection,
                            "Set OSD Name",
                        )
                        and _wait_for_device_info(
                            EXPECTED_OSD_NAME,
                            check_vendor_id=False,
                        )
                        and _post_process_frame(
                            "Process_Device_Vendor_ID.yaml"
                        )
                        and _wait_for_device_info_updated_event(
                            connection,
                            "Device Vendor ID",
                        )
                        and _wait_for_device_info(
                            EXPECTED_OSD_NAME,
                            check_vendor_id=True,
                        )
                    )
                    if test_passed:
                        log_success(
                            "Incoming Set OSD Name and Device Vendor ID frames "
                            "updated the Playback device in getDeviceList and "
                            "raised onDeviceInfoUpdated"
                        )
    finally:
        try:
            if device_added:
                if not cleanup_test_playback_device():
                    log_error("Failed to remove the test Playback device")
                    cleanup_succeeded = False
                else:
                    restored = wait_for_device_list(before_addresses)
                    if (
                        restored is None
                        or restored["numberofdevices"] != before_count
                    ):
                        log_error(
                            "getDeviceList did not return to its initial state "
                            "after cleanup"
                        )
                        cleanup_succeeded = False
        finally:
            if connection is not None:
                connection.close()

    return report_testcase_result(
        "TCID30_On_Device_Info_Updated",
        test_passed and cleanup_succeeded,
        start_time,
    )
