"""
/**
 * @file TCID08_Add_Network_Verify_Discovery.py
 * @brief L3 HDMI CEC network-discovery testcase.
 *
 * @testcase TCID08_Add_Network_Verify_Discovery
 * @details Adds an AudioSystem device to the vComponent network and verifies
 *          that getDeviceList polling discovers it at logical address 5.
 *
 * @precondition
 *  - SuiteManager has initialized the vComponent network.
 *  - HdmiCecSource is active with CEC enabled.
 *
 * @expected_result
 *  - Logical address 5 is absent before the test device is added.
 *  - getDeviceList discovers logical address 5 and the device count increases
 *    by one.
 *  - The test device is removed and the initial device list is restored.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    device_addresses,
    get_enabled_state,
    wait_for_device_list,
)
from utils import (
    LA_DEVICETYPE,
    add_device,
    log_error,
    log_info,
    log_success,
    remove_device,
    report_testcase_result,
)


TEST_DEVICE_NAME = "TCID23NetworkAudioSystem"
TEST_DEVICE_LOGICAL_ADDRESS = 5
TEST_DEVICE_PORT = 1
DISCOVERY_TIMEOUT_SECONDS = 20
POLL_INTERVAL_SECONDS = 0.5


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing network discovery")
        return False

    before = wait_for_device_list(
        timeout=DISCOVERY_TIMEOUT_SECONDS,
        interval=POLL_INTERVAL_SECONDS,
    )
    if before is None:
        log_error("Could not obtain a stable initial device list")
        return False

    before_addresses = device_addresses(before)
    if TEST_DEVICE_LOGICAL_ADDRESS in before_addresses:
        log_error(
            f"Logical address {TEST_DEVICE_LOGICAL_ADDRESS} is already in use; "
            "cannot test discovery"
        )
        return False
    before_count = before["numberofdevices"]

    add_attempted = False
    test_passed = False
    cleanup_succeeded = True
    try:
        device_type = LA_DEVICETYPE[TEST_DEVICE_LOGICAL_ADDRESS]["device_type"]
        log_info(
            f"Adding {device_type} device {TEST_DEVICE_NAME} to the "
            "vComponent network without sending an announcement frame"
        )
        add_attempted = True
        if not add_device(
            TEST_DEVICE_NAME,
            "VTV",
            device_type,
            TEST_DEVICE_PORT,
        ):
            log_error(f"Failed to add {TEST_DEVICE_NAME} to the vComponent network")
        else:
            expected_addresses = before_addresses | {
                TEST_DEVICE_LOGICAL_ADDRESS
            }
            log_info(
                "Waiting for getDeviceList polling to discover logical "
                f"address {TEST_DEVICE_LOGICAL_ADDRESS}"
            )
            discovered = wait_for_device_list(
                expected_addresses=expected_addresses,
                timeout=DISCOVERY_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if discovered is None:
                log_error(
                    f"getDeviceList did not discover logical address "
                    f"{TEST_DEVICE_LOGICAL_ADDRESS}"
                )
            elif discovered["numberofdevices"] != before_count + 1:
                log_error(
                    "Device count did not increase by one after discovery: "
                    f"before={before_count}, "
                    f"after={discovered['numberofdevices']}"
                )
            else:
                log_success(
                    f"getDeviceList discovered {TEST_DEVICE_NAME} at "
                    f"logical address {TEST_DEVICE_LOGICAL_ADDRESS}"
                )
                test_passed = True
    finally:
        if add_attempted:
            if not remove_device(TEST_DEVICE_NAME):
                log_error(f"Failed to remove {TEST_DEVICE_NAME} during cleanup")
                cleanup_succeeded = False
            else:
                restored = wait_for_device_list(
                    expected_addresses=before_addresses,
                    timeout=DISCOVERY_TIMEOUT_SECONDS,
                    interval=POLL_INTERVAL_SECONDS,
                )
                if (
                    restored is None
                    or restored["numberofdevices"] != before_count
                ):
                    log_error(
                        "getDeviceList did not return to its initial state "
                        "after removing the test device"
                    )
                    cleanup_succeeded = False
                else:
                    log_success("Initial device list was restored")

    return report_testcase_result(
        "TCID08_Add_Network_Verify_Discovery",
        test_passed and cleanup_succeeded,
        start_time,
    )
