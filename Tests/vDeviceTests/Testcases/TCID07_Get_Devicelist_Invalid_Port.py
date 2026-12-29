"""
/**
 * @file TCID07_Get_Devicelist_Invalid_Port.py
 * @brief L3 HDMI CEC negative testcase.
 *
 * @testcase TCID07_Get_Devicelist_Invalid_Port
 * @details Attempts to add a device to port 4 of a four-port virtual CEC
 *          network and verifies that getDeviceList is unchanged.
 */
"""

import time
from pathlib import Path

from helpers.source_vdevice_helpers import (
    TEST_DEVICE_LOGICAL_ADDRESS,
    device_addresses,
    get_enabled_state,
    get_device_list_result,
    wait_for_device_list,
)
from utils import (
    HDMICEC_CMD_BASE,
    log_error,
    log_info,
    log_success,
    remove_device,
    report_testcase_result,
    send_vcomponent_command,
)


INVALID_PORT_FIXTURE = "Device_Add_Invalid_Port.yaml"
INVALID_DEVICE_NAME = "GetDeviceListInvalidPortSource"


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

    fixture_path = Path(HDMICEC_CMD_BASE) / INVALID_PORT_FIXTURE

    cleanup_needed = True
    cleanup_succeeded = True
    test_passed = False
    try:
        log_info("Attempting to add a device on invalid port 4 (valid ports: 0-3)")
        http_code, body = send_vcomponent_command(str(fixture_path))
        if 200 <= http_code < 300:
            log_info(f"vComponent accepted the request: HTTP {http_code} {body}")
        elif 400 <= http_code < 500:
            cleanup_needed = False
            log_info(f"vComponent rejected the invalid port: HTTP {http_code} {body}")
        else:
            log_error(
                f"Invalid-port request failed unexpectedly: HTTP {http_code} {body}"
            )

        if 200 <= http_code < 300 or 400 <= http_code < 500:
            log_info("Checking that getDeviceList remains unchanged")
            after = wait_for_device_list(
                before_addresses,
                timeout=8,
                interval=1.5,
                stable_reads=4,
            )
            if after is None:
                latest = get_device_list_result()
                log_error(
                    "getDeviceList changed or failed to stabilize after the "
                    f"invalid-port request: {latest}"
                )
            elif after["numberofdevices"] != before["numberofdevices"]:
                log_error(
                    "getDeviceList device count changed after the invalid-port request: "
                    f"before={before['numberofdevices']}, "
                    f"after={after['numberofdevices']}"
                )
            else:
                log_success("getDeviceList is unchanged after the invalid-port request")
                test_passed = True
    finally:
        if cleanup_needed and not remove_device(INVALID_DEVICE_NAME):
            log_error("Failed to remove the invalid-port vComponent device")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID07_Get_Devicelist_Invalid_Port",
        test_passed and cleanup_succeeded,
        start_time,
    )
