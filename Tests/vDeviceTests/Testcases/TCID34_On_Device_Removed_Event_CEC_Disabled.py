"""
/**
 * @file TCID34_On_Device_Removed_Event_CEC_Disabled.py
 * @brief L3 HDMI CEC Source negative event testcase.
 *
 * @testcase TCID34_On_Device_Removed_Event_CEC_Disabled
 * @details Discovers a Playback device, disables CEC, removes it from the
 *          vComponent network, and verifies no onDeviceRemoved event is emitted
 *          while CEC is disabled.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    TEST_DEVICE_LOGICAL_ADDRESS,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    device_addresses,
    get_enabled_state,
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


EVENT_NAME = "onDeviceRemoved"
SUBSCRIPTION_ID = "ID_onDeviceRemoved_CEC_Disabled"
EVENT_TIMEOUT_SECONDS = 2
DEVICE_LIST_TIMEOUT_SECONDS = 20
POLL_INTERVAL_SECONDS = 0.5
TEST_DEVICE_PORT = 1


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before this testcase starts")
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
    restore_cec = False
    initial_list_restored = False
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
            added = wait_for_device_list(
                expected_addresses,
                timeout=DEVICE_LIST_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if added is None or added["numberofdevices"] != before_count + 1:
                log_error("The Playback device was not discovered as expected")
            else:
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
                        interval=POLL_INTERVAL_SECONDS,
                    )
                    if (
                        disabled_list is None
                        or disabled_list["numberofdevices"] != 0
                    ):
                        log_error(
                            "getDeviceList did not clear while CEC was disabled"
                        )
                    else:
                        connection = open_jsonrpc_event_subscription(
                            EVENT_NAME,
                            SUBSCRIPTION_ID,
                        )
                        if connection is not None:
                            log_info(
                                "Removing the virtual Playback device while "
                                "CEC is disabled"
                            )
                            device_removed_from_network = (
                                cleanup_test_playback_device()
                            )
                            if not device_removed_from_network:
                                log_error(
                                    "Failed to remove the virtual Playback device"
                                )
                            else:
                                notification, error = receive_jsonrpc_event(
                                    connection,
                                    EVENT_NAME,
                                    SUBSCRIPTION_ID,
                                    EVENT_TIMEOUT_SECONDS,
                                )
                                if error:
                                    log_error(error)
                                elif notification is not None:
                                    log_error(
                                        "Unexpected onDeviceRemoved notification "
                                        f"while CEC was disabled: {notification}"
                                    )
                                else:
                                    still_disabled = wait_for_device_list(
                                        set(),
                                        timeout=6,
                                        interval=POLL_INTERVAL_SECONDS,
                                    )
                                    if (
                                        still_disabled is None
                                        or still_disabled["numberofdevices"] != 0
                                    ):
                                        log_error(
                                            "getDeviceList changed while CEC was "
                                            "disabled"
                                        )
                                    else:
                                        log_success(
                                            "No onDeviceRemoved event was emitted "
                                            "while CEC was disabled"
                                        )
                                        connection.close()
                                        connection = None
                                        log_info("Restoring CEC enabled state")
                                        if (
                                            not set_cec_enabled(True)
                                            or get_enabled_state() is not True
                                        ):
                                            log_error(
                                                "Failed to restore CEC to enabled"
                                            )
                                        else:
                                            restore_cec = False
                                            restored = wait_for_device_list(
                                                expected_addresses=before_addresses,
                                                timeout=DEVICE_LIST_TIMEOUT_SECONDS,
                                                interval=POLL_INTERVAL_SECONDS,
                                            )
                                            if (
                                                restored is None
                                                or restored["numberofdevices"]
                                                != before_count
                                            ):
                                                log_error(
                                                    "Initial device list was not "
                                                    "restored after re-enabling CEC"
                                                )
                                            else:
                                                initial_list_restored = True
                                                test_passed = True
    finally:
        if connection is not None:
            connection.close()
        if restore_cec:
            log_info("Restoring CEC enabled state during cleanup")
            if not set_cec_enabled(True) or get_enabled_state() is not True:
                log_error("Failed to restore CEC to enabled during cleanup")
                cleanup_succeeded = False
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
        "TCID34_On_Device_Removed_Event_CEC_Disabled",
        test_passed and cleanup_succeeded,
        start_time,
    )
