"""
/**
 * @file TCID28_On_Device_Added_Event_CEC_Disabled.py
 * @brief L3 HDMI CEC Source negative event testcase.
 *
 * @testcase TCID28_On_Device_Added_Event_CEC_Disabled
 * @details Disables CEC, attempts to announce a new Playback device, verifies
 *          no onDeviceAdded notification/device-list entry, then restores CEC.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    TEST_DEVICE_LOGICAL_ADDRESS,
    TEST_DEVICE_NAME,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    get_device_addresses,
    get_enabled_state,
    get_stable_device_addresses,
    set_cec_enabled,
)
from utils import (
    log_error,
    log_info,
    log_success,
    open_jsonrpc_event_subscription,
    receive_jsonrpc_event,
    report_testcase_result,
)


EVENT_TIMEOUT_SECONDS = 2


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before this testcase starts")
        return False

    initial_addresses = get_stable_device_addresses()
    if initial_addresses is None:
        return False
    if TEST_DEVICE_LOGICAL_ADDRESS in initial_addresses:
        log_error(
            f"Logical address {TEST_DEVICE_LOGICAL_ADDRESS} is already in use; "
            "cannot test the disabled-CEC addition"
        )
        return False

    connection = open_jsonrpc_event_subscription(
        "onDeviceAdded",
        "ID_onDeviceAdded_CEC_Disabled",
    )
    if connection is None:
        return False

    device_added = False
    restore_cec = False
    test_passed = False
    cleanup_succeeded = True
    try:
        restore_cec = True
        if not set_cec_enabled(False):
            log_error("Failed to disable CEC")
        elif get_enabled_state() is not False:
            log_error("getEnabled did not report CEC disabled")
        else:
            device_added = add_test_playback_device()
            if not device_added:
                log_error("Failed to add the virtual Playback device")
            elif not announce_test_playback_device():
                log_error("Failed to announce the virtual Playback device")
            else:
                notification, error = receive_jsonrpc_event(
                    connection,
                    "onDeviceAdded",
                    "ID_onDeviceAdded_CEC_Disabled",
                    EVENT_TIMEOUT_SECONDS,
                )
                if error:
                    log_error(error)
                elif notification is not None:
                    log_error(
                        f"Unexpected onDeviceAdded notification while CEC was disabled: "
                        f"{notification}"
                    )
                else:
                    addresses_after = get_device_addresses()
                    if (
                        addresses_after is not None
                        and TEST_DEVICE_LOGICAL_ADDRESS not in addresses_after
                    ):
                        log_success(
                            "✔ No onDeviceAdded notification or LA 4 device-list "
                            "entry while CEC was disabled"
                        )
                        test_passed = True
                    else:
                        log_error(
                            "Unexpected LA 4 entry while CEC was disabled: "
                            f"before={sorted(initial_addresses)}, "
                            f"after={sorted(addresses_after or set())}"
                        )
    finally:
        if device_added and not cleanup_test_playback_device():
            log_error(f"Failed to remove virtual device {TEST_DEVICE_NAME}")
            cleanup_succeeded = False
        if restore_cec:
            log_info("Restoring CEC enabled state")
            if not set_cec_enabled(True) or get_enabled_state() is not True:
                log_error("Failed to restore CEC to enabled")
                cleanup_succeeded = False
        connection.close()

    return report_testcase_result(
        "TCID28_On_Device_Added_Event_CEC_Disabled",
        test_passed and cleanup_succeeded,
        start_time,
    )
