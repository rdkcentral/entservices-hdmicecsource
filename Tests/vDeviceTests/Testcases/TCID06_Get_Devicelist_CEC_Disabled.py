"""
/**
 * @file TCID06_Get_Devicelist_CEC_Disabled.py
 * @brief L3 HDMI CEC negative testcase.
 *
 * @testcase TCID06_Get_Devicelist_CEC_Disabled
 * @details Adds a known CEC device, disables CEC, and verifies that
 *          getDeviceList succeeds with the cleared device cache.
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
from utils import log_error, log_info, log_success, report_testcase_result


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before this testcase starts")
        return False

    before = wait_for_device_list()
    if before is None:
        log_error("Failed to obtain a stable initial device list")
        return False

    before_addresses = device_addresses(before)
    if TEST_DEVICE_LOGICAL_ADDRESS in before_addresses:
        log_error(
            f"Logical address {TEST_DEVICE_LOGICAL_ADDRESS} is already in use"
        )
        return False

    device_added = False
    restore_cec = False
    cleanup_succeeded = True
    test_passed = False
    try:
        log_info("Adding a Playback device before disabling CEC")
        device_added = add_test_playback_device()
        if not device_added:
            log_error("Failed to add the virtual Playback device")
        elif not announce_test_playback_device():
            log_error("Failed to announce the virtual Playback device")
        else:
            expected_enabled_addresses = before_addresses | {
                TEST_DEVICE_LOGICAL_ADDRESS
            }
            populated = wait_for_device_list(expected_enabled_addresses)
            if populated is None:
                log_error("The Playback device was not reflected before disable")
            elif populated["numberofdevices"] != before["numberofdevices"] + 1:
                log_error("getDeviceList count did not increase after adding the device")
            else:
                restore_cec = True
                log_info("Disabling CEC")
                if not set_cec_enabled(False):
                    log_error("setEnabled(false) failed")
                elif get_enabled_state() is not False:
                    log_error("getEnabled did not report CEC disabled")
                else:
                    log_info("Calling getDeviceList while CEC is disabled")
                    disabled_list = wait_for_device_list(
                        set(),
                        timeout=6,
                        interval=0.5,
                    )
                    if disabled_list is None:
                        log_error("getDeviceList did not return an empty list")
                    elif disabled_list["numberofdevices"] != 0:
                        log_error(
                            "getDeviceList returned devices while CEC was disabled: "
                            f"{disabled_list}"
                        )
                    else:
                        log_success(
                            "getDeviceList succeeded with an empty list while CEC was disabled"
                        )
                        test_passed = True
    finally:
        if device_added and not cleanup_test_playback_device():
            log_error("Failed to remove the virtual Playback device")
            cleanup_succeeded = False
        if restore_cec:
            log_info("Restoring CEC enabled state")
            if not set_cec_enabled(True) or get_enabled_state() is not True:
                log_error("Failed to restore CEC to enabled")
                cleanup_succeeded = False

    return report_testcase_result(
        "TCID06_Get_Devicelist_CEC_Disabled",
        test_passed and cleanup_succeeded,
        start_time,
    )
