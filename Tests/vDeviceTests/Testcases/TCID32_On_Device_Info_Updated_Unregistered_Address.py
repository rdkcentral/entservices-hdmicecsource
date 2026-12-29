"""
/**
 * @file TCID32_On_Device_Info_Updated_Unregistered_Address.py
 * @brief L3 HDMI CEC Source unregistered-address event testcase.
 *
 * @testcase TCID32_On_Device_Info_Updated_Unregistered_Address
 * @details Injects a broadcast DeviceVendorID frame from unregistered logical
 *          address 15 and verifies the info-update event does not expose that
 *          address as a discovered device.
 *
 * @precondition
 *  - HdmiCecSource is active with CEC enabled.
 *  - The plugin has not already processed a DeviceVendorID update from
 *    unregistered logical address 15 in this activation.
 *
 * @expected_result
 *  - onDeviceInfoUpdated is emitted with logicalAddress 15.
 *  - Logical address 15 remains absent from getDeviceList, and the visible
 *    device list and registered-device information remain unchanged.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    ON_DEVICE_INFO_UPDATED_EVENT,
    device_addresses,
    device_info_by_address,
    get_enabled_state,
    post_fixture_to_source,
    wait_for_device_list,
)
from utils import (
    log_error,
    log_success,
    open_jsonrpc_event_subscription,
    receive_jsonrpc_event,
    report_testcase_result,
)


VENDOR_ID_FIXTURE = "Device_Device_Vendor_ID_Unregistered_Address.yaml"
SUBSCRIPTION_ID = "ID_onDeviceInfoUpdated_UnregisteredAddress"
UNREGISTERED_LOGICAL_ADDRESS = 15
EVENT_TIMEOUT_SECONDS = 8
DEVICE_LIST_TIMEOUT_SECONDS = 6
POLL_INTERVAL_SECONDS = 0.5


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing unregistered addresses")
        return False

    initial = wait_for_device_list(
        timeout=DEVICE_LIST_TIMEOUT_SECONDS,
        interval=POLL_INTERVAL_SECONDS,
    )
    if initial is None:
        log_error("Could not obtain a stable initial device list")
        return False

    initial_addresses = device_addresses(initial)
    if len(initial_addresses) != initial["numberofdevices"]:
        log_error("Initial device list contains duplicate logical addresses")
        return False
    if UNREGISTERED_LOGICAL_ADDRESS in initial_addresses:
        log_error(
            "Unregistered logical address 15 unexpectedly appears in "
            "getDeviceList"
        )
        return False

    initial_device_info = device_info_by_address(initial)
    connection = open_jsonrpc_event_subscription(
        ON_DEVICE_INFO_UPDATED_EVENT,
        SUBSCRIPTION_ID,
    )
    if connection is None:
        return False

    test_passed = False
    try:
        if not post_fixture_to_source(VENDOR_ID_FIXTURE):
            log_error(f"Failed to inject {VENDOR_ID_FIXTURE}")
        else:
            notification, error = receive_jsonrpc_event(
                connection,
                ON_DEVICE_INFO_UPDATED_EVENT,
                SUBSCRIPTION_ID,
                EVENT_TIMEOUT_SECONDS,
            )
            if error:
                log_error(error)
            elif notification is None:
                log_error(
                    "Timed out waiting for onDeviceInfoUpdated from the "
                    "unregistered DeviceVendorID frame"
                )
            elif (
                type(notification["params"].get("logicalAddress")) is not int
                or notification["params"]["logicalAddress"]
                != UNREGISTERED_LOGICAL_ADDRESS
            ):
                log_error(
                    "Unexpected logicalAddress in onDeviceInfoUpdated: "
                    f"{notification['params'].get('logicalAddress')!r}; "
                    f"expected {UNREGISTERED_LOGICAL_ADDRESS}"
                )
            else:
                after = wait_for_device_list(
                    expected_addresses=initial_addresses,
                    timeout=DEVICE_LIST_TIMEOUT_SECONDS,
                    interval=POLL_INTERVAL_SECONDS,
                )
                if after is None:
                    log_error(
                        "getDeviceList did not retain its initial logical "
                        "addresses after the unregistered DeviceVendorID frame"
                    )
                elif (
                    after["numberofdevices"] != initial["numberofdevices"]
                    or device_addresses(after) != initial_addresses
                    or UNREGISTERED_LOGICAL_ADDRESS in device_addresses(after)
                    or device_info_by_address(after) != initial_device_info
                ):
                    log_error(
                        "Visible device list changed after the unregistered "
                        "DeviceVendorID frame: "
                        f"before={initial_device_info}, "
                        f"after={device_info_by_address(after)}"
                    )
                else:
                    log_success(
                        "onDeviceInfoUpdated received with logicalAddress=15; "
                        "address 15 remains absent from getDeviceList and "
                        "registered-device information is unchanged"
                    )
                    test_passed = True
    finally:
        connection.close()

    return report_testcase_result(
        "TCID32_On_Device_Info_Updated_Unregistered_Address",
        test_passed,
        start_time,
    )
