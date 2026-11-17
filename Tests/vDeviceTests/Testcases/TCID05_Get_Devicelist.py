"""
/**
 * @file TCID05_Get_Devicelist.py
 * @brief L3 HDMI CEC functional testcase.
 *
 * @testcase TCID05_Get_Devicelist
 * @details Adds four devices with different logical addresses, verifies each
 *          device name in getDeviceList, removes them, and checks that the
 *          initial device list is restored.
 *
 * @precondition
 *  - SuiteManager has initialized the vComponent CEC network.
 *  - CEC is enabled.
 *
 * @expected_result
 *  - Every added device appears in getDeviceList with its expected OSD name.
 *  - All test devices are removed and the initial device list is restored.
 */
"""

import time

from helpers.source_vdevice_helpers import (
    device_addresses,
    find_device_entry,
    get_device_list_result,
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
    report_physical_addr,
    report_testcase_result,
    set_OSD,
)


DEVICES_TO_TEST = (
    ("ROKU", 0, 3),
    ("FireTV", 1, 4),
    ("Stream1", 2, 5),
    ("Stream2", 3, 6),
)
DEVICE_INFO_TIMEOUT_SECONDS = 5
POLL_INTERVAL_SECONDS = 0.25


def _wait_for_device_name(logical_address, expected_name):
    deadline = time.monotonic() + DEVICE_INFO_TIMEOUT_SECONDS
    consecutive_matches = 0
    last_entry = None

    while True:
        result = get_device_list_result()
        if result is None:
            return False

        last_entry = find_device_entry(result, logical_address)
        if last_entry is not None and last_entry.get("osdName") == expected_name:
            consecutive_matches += 1
            if consecutive_matches >= 2:
                return True
        else:
            consecutive_matches = 0

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                "getDeviceList did not report the expected OSD name: "
                f"logical_address={logical_address}, "
                f"expected_name={expected_name!r}, "
                f"actual_entry={last_entry!r}"
            )
            return False
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing getDeviceList")
        return False

    log_info("Step 1: Read the initialized CEC device list")
    before = wait_for_device_list()
    if before is None:
        log_error("Failed to obtain a stable initial device list")
        return False

    before_addresses = device_addresses(before)
    test_addresses = {
        logical_address
        for _, _, logical_address in DEVICES_TO_TEST
    }
    addresses_in_use = sorted(before_addresses & test_addresses)
    if addresses_in_use:
        log_error(
            f"Test logical addresses are already in use: {addresses_in_use}"
        )
        return False
    before_count = before["numberofdevices"]

    added_devices = []
    cleanup_succeeded = True
    test_passed = False
    try:
        all_devices_added = True
        for device_name, port, logical_address in DEVICES_TO_TEST:
            device_info = LA_DEVICETYPE[logical_address]
            logical_address_hex = device_info["LA"]
            device_type = device_info["device_type"]

            log_info(
                f"Adding {device_name} (LA {logical_address_hex}) "
                f"on virtual HDMI port {port}"
            )
            if not add_device(device_name, "VTV", device_type, port):
                log_error(f"Failed to add device {device_name}")
                all_devices_added = False
                break

            device = {
                "name": device_name,
                "logical_address": logical_address,
            }
            added_devices.append(device)

            if not report_physical_addr(logical_address_hex, port):
                log_error(
                    f"Failed to report the physical address for {device_name}"
                )
                all_devices_added = False
                break
            if not set_OSD(logical_address_hex, device_name):
                log_error(f"Failed to set the OSD name for {device_name}")
                all_devices_added = False
                break

            expected_addresses = before_addresses | {
                added["logical_address"] for added in added_devices
            }
            log_info(f"Verifying {device_name} in getDeviceList")
            after_add = wait_for_device_list(expected_addresses)
            if after_add is None:
                log_error(
                    f"getDeviceList did not show device {device_name} "
                    f"at logical address {logical_address}"
                )
                all_devices_added = False
                break
            if after_add["numberofdevices"] != before_count + len(added_devices):
                log_error(
                    "Device count did not increase as expected: "
                    f"before={before_count}, "
                    f"after={after_add['numberofdevices']}"
                )
                all_devices_added = False
                break
            if not _wait_for_device_name(logical_address, device_name):
                all_devices_added = False
                break

            log_success(
                f"{device_name} is reflected in getDeviceList at "
                f"logical address {logical_address}"
            )

        if all_devices_added:
            all_devices_removed = True
            for device in list(added_devices):
                device_name = device["name"]
                log_info(f"Removing {device_name} from the vComponent network")
                if not remove_device(device_name):
                    log_error(f"Failed to remove device {device_name}")
                    all_devices_removed = False
                    break

                expected_addresses = before_addresses | {
                    remaining["logical_address"]
                    for remaining in added_devices
                    if remaining is not device
                }
                after_remove = wait_for_device_list(expected_addresses)
                if after_remove is None:
                    log_error(
                        f"getDeviceList did not remove device {device_name}"
                    )
                    all_devices_removed = False
                    break

                expected_count = before_count + len(added_devices) - 1
                if after_remove["numberofdevices"] != expected_count:
                    log_error(
                        "Device count did not decrease as expected: "
                        f"expected={expected_count}, "
                        f"after={after_remove['numberofdevices']}"
                    )
                    all_devices_removed = False
                    break

                added_devices.remove(device)
                log_success(
                    f"{device_name} is absent from getDeviceList"
                )

            test_passed = all_devices_removed
    finally:
        for device in reversed(added_devices):
            if not remove_device(device["name"]):
                log_error(
                    f"Cleanup failed to remove device {device['name']}"
                )
                cleanup_succeeded = False

        restored = wait_for_device_list(before_addresses)
        if (
            restored is None
            or restored["numberofdevices"] != before_count
        ):
            log_error("getDeviceList did not return to its initial state")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID05_Get_Devicelist",
        test_passed and cleanup_succeeded,
        start_time,
    )
