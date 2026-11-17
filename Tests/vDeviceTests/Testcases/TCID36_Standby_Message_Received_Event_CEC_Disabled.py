"""
/**
 * @file TCID36_Standby_Message_Received_Event_CEC_Disabled.py
 * @brief L3 HDMI CEC Source negative standby-message event testcase.
 *
 * @testcase TCID36_Standby_Message_Received_Event_CEC_Disabled
 * @details Disables CEC, injects Standby from Playback Device 1 and the sink,
 *          and verifies neither frame emits standbyMessageReceived.
 */
"""

import time

from helpers.source_vdevice_helpers import get_enabled_state, set_cec_enabled
from helpers.standby_message_event_helpers import (
    STANDBY_EVENT,
    STANDBY_SUBSCRIPTION_ID,
    expect_no_standby_message_event,
    post_standby_message_fixture,
)
from utils import (
    log_error,
    log_info,
    open_jsonrpc_event_subscription,
    report_testcase_result,
)


STANDBY_FIXTURES = (
    ("Process_Standby.yaml", "after the Playback Device 1 frame"),
    ("Sink_Standby_Broadcast.yaml", "after the sink frame"),
)


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing standby-message events")
        return False

    connection = open_jsonrpc_event_subscription(
        STANDBY_EVENT,
        STANDBY_SUBSCRIPTION_ID,
    )
    if connection is None:
        log_error("Could not subscribe to standbyMessageReceived")
        return False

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
            test_passed = True
            for fixture_name, context in STANDBY_FIXTURES:
                if not post_standby_message_fixture(fixture_name):
                    test_passed = False
                    break
                if not expect_no_standby_message_event(connection, context):
                    test_passed = False
                    break
                enabled_after_fixture = get_enabled_state()
                if enabled_after_fixture is not False:
                    log_error(
                        f"CEC was not disabled {context}: "
                        f"getEnabled returned {enabled_after_fixture!r}"
                    )
                    test_passed = False
                    break
    finally:
        if restore_cec:
            log_info("Restoring CEC enabled state")
            if not set_cec_enabled(True) or get_enabled_state() is not True:
                log_error("Failed to restore CEC to enabled")
                cleanup_succeeded = False
        connection.close()

    return report_testcase_result(
        "TCID36_Standby_Message_Received_Event_CEC_Disabled",
        test_passed and cleanup_succeeded,
        start_time,
    )
