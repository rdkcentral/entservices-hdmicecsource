"""
/**
 * @file TCID27_On_Device_Added_Event.py
 * @brief L3 HDMI CEC Source event testcase.
 *
 * @testcase TCID27_On_Device_Added_Event
 * @details Subscribes to onDeviceAdded, adds a Playback device to the virtual
 *          CEC network, and validates the notification and device-list entry.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    TEST_DEVICE_LOGICAL_ADDRESS,
    TEST_DEVICE_NAME,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    device_added_notification_matches,
    get_device_addresses,
    get_enabled_state,
    get_stable_device_addresses,
)
from utils import (
    log_error,
    log_info,
    log_success,
    open_jsonrpc_event_subscription,
    receive_jsonrpc_event,
    report_testcase_result,
)


EVENT_TIMEOUT_SECONDS = 8


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing onDeviceAdded")
        return False

    initial_addresses = get_stable_device_addresses()
    if initial_addresses is None:
        return False
    if TEST_DEVICE_LOGICAL_ADDRESS in initial_addresses:
        log_error(
            f"Logical address {TEST_DEVICE_LOGICAL_ADDRESS} is already in use; "
            "cannot test the device-added transition"
        )
        return False

    connection = open_jsonrpc_event_subscription(
        "onDeviceAdded",
        "ID_onDeviceAdded",
    )
    if connection is None:
        return False

    device_added = False
    test_passed = False
    cleanup_succeeded = True
    try:
        log_info(f"Adding Playback device {TEST_DEVICE_NAME} at LA 4")
        device_added = add_test_playback_device()
        if not device_added:
            log_error("Failed to add the virtual Playback device")
        elif not announce_test_playback_device():
            log_error("Failed to announce the virtual Playback device")
        else:
            notification, error = receive_jsonrpc_event(
                connection,
                "onDeviceAdded",
                "ID_onDeviceAdded",
                EVENT_TIMEOUT_SECONDS,
            )
            if error:
                log_error(error)
            elif notification is None:
                log_error("Timed out waiting for onDeviceAdded")
            elif not device_added_notification_matches(notification):
                pass
            else:
                addresses_after = get_device_addresses()
                if addresses_after is not None and TEST_DEVICE_LOGICAL_ADDRESS in addresses_after:
                    log_success(
                        f"✔ onDeviceAdded received for LA "
                        f"{TEST_DEVICE_LOGICAL_ADDRESS}; device appears in getDeviceList"
                    )
                    test_passed = True
                else:
                    log_error(
                        f"onDeviceAdded was received, but LA "
                        f"{TEST_DEVICE_LOGICAL_ADDRESS} is absent from getDeviceList"
                    )
    finally:
        if device_added and not cleanup_test_playback_device():
            log_error(f"Failed to remove virtual device {TEST_DEVICE_NAME}")
            cleanup_succeeded = False
        connection.close()

    return report_testcase_result(
        "TCID27_On_Device_Added_Event",
        test_passed and cleanup_succeeded,
        start_time,
    )
