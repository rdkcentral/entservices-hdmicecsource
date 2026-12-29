"""
/**
 * @file TCID29_On_Device_Added_Event_Invalid_Logical_Address.py
 * @brief L3 HDMI CEC Source negative event testcase.
 *
 * @testcase TCID29_On_Device_Added_Event_Invalid_Logical_Address
 * @details Injects Report Physical Address from the unregistered logical
 *          address F and verifies it does not add a device or emit onDeviceAdded.
 */
"""

import time
from pathlib import Path

from helpers.source_vdevice_helpers import (
    get_device_addresses,
    get_enabled_state,
    get_stable_device_addresses,
)
from utils import (
    HDMICEC_CMD_BASE,
    log_error,
    log_success,
    open_jsonrpc_event_subscription,
    receive_jsonrpc_event,
    report_testcase_result,
    send_vcomponent_command,
)


INVALID_FRAME_FIXTURE = "Device_Report_Physical_Address_Invalid_Logical_Address.yaml"
EVENT_TIMEOUT_SECONDS = 2


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing invalid logical addresses")
        return False

    initial_addresses = get_stable_device_addresses()
    if initial_addresses is None:
        return False

    connection = open_jsonrpc_event_subscription(
        "onDeviceAdded",
        "ID_onDeviceAdded_InvalidLogicalAddress",
    )
    if connection is None:
        return False

    test_passed = False
    try:
        fixture_path = Path(HDMICEC_CMD_BASE) / INVALID_FRAME_FIXTURE
        http_code, body = send_vcomponent_command(str(fixture_path))
        if http_code != 200:
            log_error(
                f"Failed to inject invalid logical-address frame: "
                f"HTTP {http_code}, {body}"
            )
        else:
            notification, error = receive_jsonrpc_event(
                connection,
                "onDeviceAdded",
                "ID_onDeviceAdded_InvalidLogicalAddress",
                EVENT_TIMEOUT_SECONDS,
            )
            if error:
                log_error(error)
            elif notification is not None:
                log_error(
                    f"Unexpected onDeviceAdded notification for invalid frame: "
                    f"{notification}"
                )
            else:
                addresses_after = get_device_addresses()
                if (
                    addresses_after is not None
                    and addresses_after == initial_addresses
                    and 15 not in addresses_after
                ):
                    log_success(
                        "✔ Unregistered logical address F did not produce "
                        "an onDeviceAdded event or device-list entry"
                    )
                    test_passed = True
                else:
                    log_error(
                        "Device list changed after invalid frame: "
                        f"before={sorted(initial_addresses)}, "
                        f"after={sorted(addresses_after or set())}"
                    )
    finally:
        connection.close()

    return report_testcase_result(
        "TCID29_On_Device_Added_Event_Invalid_Logical_Address",
        test_passed,
        start_time,
    )
