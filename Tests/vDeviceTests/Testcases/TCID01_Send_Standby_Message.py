"""
/**
 * @file TCID01_Send_Standby_Message.py
 * @brief L3 HDMI CEC functional testcase.
 *
 * @testcase TCID01_Send_Standby_Message
 * @details Sends the standby API request and verifies its JSON-RPC success
 *          response. WPEFramework transmission logs are diagnostic only.
 *
 * @precondition
 *  - The plugin is active with CEC enabled.
 *  - The SuiteManager initializer has configured the vComponent Sink.
 *
 * @dependencies
 *  - utils.py
 *  - HdmiCECSource_Curl.py
 *  - SuiteManager.py
 *
 * @expected_result
 *  - The existing JSON-RPC response is exactly success=true.
 *  - Transmission details may be inspected separately in the WPEFramework
 *    journal, but journal output is not required for this testcase to pass.
 *
 * @pass_criteria
 *  - CEC is enabled and the JSON-RPC response is exactly success=true.
 *
 * @failure_criteria
 *  - CEC is disabled or the JSON-RPC response is missing or differs.
 */
"""


import json
import time

import HdmiCECSource_Curl as HdmiCecSourceApis
from helpers.source_vdevice_helpers import get_enabled_state
from utils import (
    capture_wpeframework_journal_cursor,
    find_cec_standby_broadcast_log,
    log_error,
    log_info,
    log_success,
    log_warning,
    read_wpeframework_journal_since,
    report_testcase_result,
    send_curl_command,
)


TESTCASE_NAME = "TCID01_Send_Standby_Message"
EXPECTED_OUTPUT_RESPONSE = {
    "jsonrpc": "2.0",
    "id": 42,
    "result": {
        "success": True
    }
}
STANDBY_LOG_OBSERVATION_SECONDS = 1.0
JOURNAL_POLL_INTERVAL_SECONDS = 0.2


def _observe_standby_transmission(log_since):
    deadline = time.monotonic() + STANDBY_LOG_OBSERVATION_SECONDS

    while True:
        journal = read_wpeframework_journal_since(log_since, log_errors=False)
        if journal is None:
            return None, False

        standby_log = find_cec_standby_broadcast_log(journal)
        if standby_log is not None:
            return standby_log, True

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None, True
        time.sleep(min(JOURNAL_POLL_INTERVAL_SECONDS, remaining))


def _send_and_verify_standby():
    log_info("Checking that CEC is enabled before sending Standby")
    if get_enabled_state() is not True:
        log_error("✖ CEC must be enabled before sending Standby")
        return False

    log_info("Executing the curl command send standby message")
    log_since = capture_wpeframework_journal_cursor(log_errors=False)
    curl_response = send_curl_command(HdmiCecSourceApis.send_standby_message)

    if not curl_response or curl_response.startswith("< No response"):
        log_error("✖ curl command not sent")
        return False

    log_success("✔ curl command sent")
    log_warning(f"Response: {curl_response}")

    try:
        if json.loads(curl_response) != EXPECTED_OUTPUT_RESPONSE:
            log_error("✖ sendStandbyMessage response did not match the expected response")
            return False
    except json.JSONDecodeError as exc:
        log_error(f"Invalid JSON response: {exc}")
        return False

    log_success("✔ sendStandbyMessage returned success=true")
    standby_log, journal_read_succeeded = _observe_standby_transmission(log_since)
    if standby_log is not None:
        log_success(f"✔ Observed CEC transmission: {standby_log}")
    elif journal_read_succeeded:
        log_warning(
            "Standby transmission log not seen in the WPEFramework journal "
            f"within {STANDBY_LOG_OBSERVATION_SECONDS:.1f}s; diagnostic only, "
            "testcase remains passed."
        )
    else:
        log_warning(
            "WPEFramework journal could not be read; Standby transmission log "
            "not seen (diagnostic only), testcase remains passed."
        )
    return True


def run_test():
    start_time = time.perf_counter()
    return report_testcase_result(
        TESTCASE_NAME,
        _send_and_verify_standby(),
        start_time,
    )
