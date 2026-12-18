"""
/**
 * @file TCID03_Standby_Userdef_Busstatus.py
 * @brief L3 HDMI CEC standby and busy-bus testcase.
 *
 * @testcase TCID03_Standby_Userdef_Busstatus
 * @details Verifies that an incoming Standby event is delivered while the
 *          emulated bus is busy, and an outgoing Standby request reports
 *          success both while busy and after the bus is restored to idle.
 *
 * @precondition
 *  - HdmiCecSource is active with CEC enabled.
 *
 * @expected_result
 *  - Incoming Standby from TV (logical address 0) raises
 *    standbyMessageReceived with logicalAddress 0 while the bus is idle and
 *    busy.
 *  - sendStandbyMessage reports success while the bus is busy and after it is
 *    restored to idle.
 *  - The bus is restored to idle and the original CEC state is restored.
 */
"""

import json
import time

import HdmiCECSource_Curl as HdmiCecSourceApis
from helpers.source_vdevice_helpers import (
    get_enabled_state,
    set_cec_enabled,
    wait_for_cec_enabled_state,
)
from helpers.standby_message_event_helpers import (
    STANDBY_EVENT,
    STANDBY_SUBSCRIPTION_ID,
    wait_for_standby_message_event,
)
from utils import (
    log_error,
    log_info,
    log_success,
    open_jsonrpc_event_subscription,
    post_hdmicec_fixture,
    report_testcase_result,
    send_curl_command,
)


TV_LOGICAL_ADDRESS = 0
BUS_IDLE_FIXTURE = "Device_Bus_Status.yaml"
BUS_BUSY_FIXTURE = "Device_Bus_Status_Busy.yaml"
INCOMING_STANDBY_FIXTURE = "Sink_Standby_Broadcast.yaml"
EVENT_TIMEOUT_SECONDS = 3
POLL_INTERVAL_SECONDS = 0.25


def _post_fixture(yaml_file):
    return post_hdmicec_fixture(
        yaml_file,
        f"Failed to apply vComponent fixture {yaml_file}",
    )


def _wait_for_enabled(expected):
    return wait_for_cec_enabled_state(
        expected,
        EVENT_TIMEOUT_SECONDS,
        POLL_INTERVAL_SECONDS,
    )


def _wait_for_standby_event(connection, context):
    return wait_for_standby_message_event(
        connection,
        TV_LOGICAL_ADDRESS,
        context,
        EVENT_TIMEOUT_SECONDS,
    )


def _send_standby_message_response():
    response = send_curl_command(HdmiCecSourceApis.send_standby_message)
    if not response or response.startswith("< No response"):
        log_error("No response from sendStandbyMessage")
        return None

    try:
        body = json.loads(response)
    except json.JSONDecodeError as exc:
        log_error(f"Invalid sendStandbyMessage JSON response: {exc}")
        return None

    if not isinstance(body, dict):
        log_error(f"Invalid sendStandbyMessage JSON-RPC response: {response}")
        return None

    return body


def _send_and_verify_standby_request(bus_status):
    body = _send_standby_message_response()
    if body is None:
        return False

    result = body.get("result")
    if not isinstance(result, dict) or result.get("success") is not True:
        log_error(
            f"sendStandbyMessage did not succeed with the bus {bus_status}: "
            f"{body}"
        )
        return False

    log_success(f"sendStandbyMessage succeeded with the bus {bus_status}")
    return True


def run_test():
    start_time = time.perf_counter()
    original_enabled = get_enabled_state()
    if original_enabled is None:
        log_error("Could not read the initial CEC enabled state")
        return False

    connection = None
    test_passed = False
    cleanup_succeeded = True

    try:
        if not _post_fixture(BUS_IDLE_FIXTURE):
            log_error("Could not establish an idle CEC bus before the test")
        elif (
            original_enabled is not True
            and not set_cec_enabled(True)
        ):
            log_error("Could not enable CEC for the Standby scenario")
        elif not _wait_for_enabled(True):
            log_error("CEC is not enabled for the Standby scenario")
        else:
            connection = open_jsonrpc_event_subscription(
                STANDBY_EVENT,
                STANDBY_SUBSCRIPTION_ID,
            )
            if connection is None:
                log_error("Could not subscribe to standbyMessageReceived")
            elif not _post_fixture(INCOMING_STANDBY_FIXTURE):
                log_error("Could not inject the idle-bus Standby control frame")
            elif not _wait_for_standby_event(connection, "with an idle bus"):
                pass
            elif not _post_fixture(BUS_BUSY_FIXTURE):
                log_error("Could not set the emulated CEC bus to busy")
            elif not _post_fixture(INCOMING_STANDBY_FIXTURE):
                log_error("Could not inject Standby while the bus was busy")
            elif not _wait_for_standby_event(
                connection,
                "while the bus was busy",
            ):
                pass
            elif not _send_and_verify_standby_request("busy"):
                pass
            elif not _post_fixture(BUS_IDLE_FIXTURE):
                log_error(
                    "Could not restore the CEC bus to idle after the "
                    "incoming Standby checks"
                )
            else:
                log_info(
                    "Requesting outgoing Standby after restoring the bus "
                    "to idle"
                )
                test_passed = _send_and_verify_standby_request("idle")
    finally:
        log_info("Restoring the CEC bus and enabled state")
        if not _post_fixture(BUS_IDLE_FIXTURE):
            log_error("Failed to restore the CEC bus to idle")
            cleanup_succeeded = False

        if connection is not None:
            connection.close()

        if not set_cec_enabled(original_enabled):
            log_error("Failed to restore the original CEC enabled state")
            cleanup_succeeded = False
        if not _wait_for_enabled(original_enabled):
            log_error("CEC did not return to its original enabled state")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID03_Standby_Userdef_Busstatus",
        test_passed and cleanup_succeeded,
        start_time,
    )
