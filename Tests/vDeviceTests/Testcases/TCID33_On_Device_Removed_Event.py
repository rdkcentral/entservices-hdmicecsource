"""
/**
 * @file TCID33_On_Device_Removed_Event.py
 * @brief L3 HDMI CEC Source event testcase.
 *
 * @testcase TCID33_On_Device_Removed_Event
 * @details Adds a Playback device to the vComponent network, subscribes to
 *          onDeviceRemoved, removes the virtual device, and verifies the event
 *          and device-list state.
 *
 * @precondition
 *  - HdmiCecSource is active with CEC enabled.
 *  - Logical address 4 is not already in use.
 *
 * @expected_result
 *  - Removing the virtual Playback device emits onDeviceRemoved with
 *    logicalAddress 4, and getDeviceList returns to its initial state.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    TEST_DEVICE_LOGICAL_ADDRESS,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    device_addresses,
    get_device_list_result,
    get_enabled_state,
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


EVENT_NAME = "onDeviceRemoved"
SUBSCRIPTION_ID = "ID_onDeviceRemoved"
EVENT_TIMEOUT_SECONDS = 30
DEVICE_LIST_TIMEOUT_SECONDS = 20
POLL_INTERVAL_SECONDS = 0.5
TEST_DEVICE_PORT = 1


def _removed_notification_matches(notification):
    if not isinstance(notification, dict):
        return False
    params = notification.get("params")
    return (
        notification.get("jsonrpc") == "2.0"
        and notification.get("method")
        == f"{SUBSCRIPTION_ID}.{EVENT_NAME}"
        and isinstance(params, dict)
        and type(params.get("logicalAddress")) is int
        and params["logicalAddress"] == TEST_DEVICE_LOGICAL_ADDRESS
    )


def _wait_for_removed_notification(connection):
    deadline = time.monotonic() + EVENT_TIMEOUT_SECONDS
    while True:
        if get_device_list_result() is None:
            log_error("getDeviceList returned an invalid result while waiting for removal")
            return None

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None

        notification, error = receive_jsonrpc_event(
            connection,
            EVENT_NAME,
            SUBSCRIPTION_ID,
            min(POLL_INTERVAL_SECONDS, remaining),
        )
        if error:
            log_error(error)
            return None
        if notification is not None:
            return notification


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing onDeviceRemoved")
        return False

    before = wait_for_device_list(
        timeout=DEVICE_LIST_TIMEOUT_SECONDS,
        interval=POLL_INTERVAL_SECONDS,
    )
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
    device_removed_from_network = False
    initial_list_restored = False
    cleanup_succeeded = True
    test_passed = False
    connection = None
    try:
        log_info("Adding and announcing a Playback device on HDMI port 1")
        device_added = add_test_playback_device(port=TEST_DEVICE_PORT)
        if not device_added:
            log_error("Failed to add the virtual Playback device")
        elif not announce_test_playback_device(port=TEST_DEVICE_PORT):
            log_error("Failed to announce the virtual Playback device")
        else:
            added = wait_for_device_list(
                expected_addresses,
                timeout=DEVICE_LIST_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if added is None:
                log_error("The Playback device did not appear in getDeviceList")
            elif added["numberofdevices"] != before_count + 1:
                log_error(
                    "Device count did not increase by one: "
                    f"before={before_count}, after={added['numberofdevices']}"
                )
            else:
                connection = open_jsonrpc_event_subscription(
                    EVENT_NAME,
                    SUBSCRIPTION_ID,
                )
                if connection is not None:
                    log_info("Removing the virtual Playback device")
                    device_removed_from_network = cleanup_test_playback_device()
                    if not device_removed_from_network:
                        log_error("Failed to remove the virtual Playback device")
                    else:
                        notification = _wait_for_removed_notification(connection)
                        if notification is None:
                            log_error(
                                "Timed out waiting for onDeviceRemoved for "
                                f"logical address {TEST_DEVICE_LOGICAL_ADDRESS}"
                            )
                        elif not _removed_notification_matches(notification):
                            log_error(
                                "Received an unexpected onDeviceRemoved "
                                f"notification: {notification}"
                            )
                        else:
                            log_success(
                                "Received the expected onDeviceRemoved "
                                "notification for logical address 4"
                            )
                            restored = wait_for_device_list(
                                expected_addresses=before_addresses,
                                timeout=DEVICE_LIST_TIMEOUT_SECONDS,
                                interval=POLL_INTERVAL_SECONDS,
                            )
                            if restored is None:
                                log_error(
                                    "getDeviceList did not return to its initial "
                                    "logical addresses after removal"
                                )
                            elif restored["numberofdevices"] != before_count:
                                log_error(
                                    "Device count was not restored after removal: "
                                    f"expected={before_count}, "
                                    f"actual={restored['numberofdevices']}"
                                )
                            else:
                                initial_list_restored = True
                                test_passed = True
    finally:
        if connection is not None:
            connection.close()
        if device_added and not device_removed_from_network:
            log_info("Removing the Playback device during cleanup")
            if not cleanup_test_playback_device():
                log_error("Failed to remove the Playback device during cleanup")
                cleanup_succeeded = False
            else:
                device_removed_from_network = True
        if device_removed_from_network and not initial_list_restored:
            restored = wait_for_device_list(
                expected_addresses=before_addresses,
                timeout=DEVICE_LIST_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if restored is None or restored["numberofdevices"] != before_count:
                log_error("Initial device list was not restored during cleanup")
                cleanup_succeeded = False

    return report_testcase_result(
        "TCID33_On_Device_Removed_Event",
        test_passed and cleanup_succeeded,
        start_time,
    )
