"""
/**
 * @file TCID35_Standby_Message_Received_Event.py
 * @brief L3 HDMI CEC Source standby-message event testcase.
 *
 * @testcase TCID35_Standby_Message_Received_Event
 * @details Subscribes to standbyMessageReceived and injects Standby frames
 *          from a Playback device and the sink.
 *
 * @precondition
 *  - HdmiCecSource is active with CEC enabled.
 *
 * @expected_result
 *  - Playback Device 1 Standby emits logicalAddress 4.
 *  - Sink (TV) Standby emits logicalAddress 0.
 */
"""

import time

from helpers.source_vdevice_helpers import get_enabled_state
from helpers.standby_message_event_helpers import (
    STANDBY_EVENT,
    STANDBY_SUBSCRIPTION_ID,
    post_standby_message_fixture,
    wait_for_standby_message_event,
)
from utils import (
    log_error,
    open_jsonrpc_event_subscription,
    report_testcase_result,
)


SOURCE_STANDBY_FIXTURE = "Process_Standby.yaml"
SINK_STANDBY_FIXTURE = "Sink_Standby_Broadcast.yaml"
SOURCE_LOGICAL_ADDRESS = 4
SINK_LOGICAL_ADDRESS = 0
EVENT_TIMEOUT_SECONDS = 5


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing standby-message events")
        return False

    connection = None
    test_passed = False
    try:
        connection = open_jsonrpc_event_subscription(
            STANDBY_EVENT,
            STANDBY_SUBSCRIPTION_ID,
        )
        if connection is None:
            log_error("Could not subscribe to standbyMessageReceived")
        elif not post_standby_message_fixture(SOURCE_STANDBY_FIXTURE):
            pass
        elif not wait_for_standby_message_event(
            connection,
            SOURCE_LOGICAL_ADDRESS,
            "from Playback Device 1",
            EVENT_TIMEOUT_SECONDS,
        ):
            pass
        elif not post_standby_message_fixture(SINK_STANDBY_FIXTURE):
            pass
        elif not wait_for_standby_message_event(
            connection,
            SINK_LOGICAL_ADDRESS,
            "from the sink (TV)",
            EVENT_TIMEOUT_SECONDS,
        ):
            pass
        else:
            test_passed = True
    finally:
        if connection is not None:
            connection.close()

    return report_testcase_result(
        "TCID35_Standby_Message_Received_Event",
        test_passed,
        start_time,
    )
