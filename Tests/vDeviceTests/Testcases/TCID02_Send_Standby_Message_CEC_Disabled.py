"""
/**
 * @file TCID02_Send_Standby_Message_CEC_Disabled.py
 * @brief L3 HDMI CEC negative testcase.
 *
 * @testcase TCID02_Send_Standby_Message_CEC_Disabled
 * @details Disables CEC, verifies sendStandbyMessage is rejected without
 *          transmitting a Standby broadcast, and restores CEC afterward.
 *
 * @precondition
 *  - The plugin is active and the target WPEFramework journal is accessible.
 *
 * @expected_result
 *  - getEnabled reports disabled, sendStandbyMessage returns ERROR_GENERAL,
 *    no Standby broadcast is logged, and CEC is re-enabled during cleanup.
 */
"""

import json
import time

import HdmiCECSource_Curl as HdmiCecSourceApis
from helpers.source_vdevice_helpers import get_enabled_state, set_cec_enabled
from utils import (
    capture_wpeframework_journal_cursor,
    find_cec_standby_broadcast_log,
    log_error,
    log_info,
    log_success,
    read_wpeframework_journal_since,
    report_testcase_result,
    send_curl_command,
)


def _parse_response(response, label):
    if not response or response.startswith("< No response"):
        log_error(f"✖ No response from {label}")
        return None

    try:
        body = json.loads(response)
    except json.JSONDecodeError as exc:
        log_error(f"✖ Invalid JSON response from {label}: {exc}")
        return None

    if not isinstance(body, dict):
        log_error(f"✖ Invalid JSON-RPC response from {label}: {response}")
        return None
    return body


def run_test():
    start_time = time.perf_counter()
    test_passed = False
    cleanup_succeeded = False

    try:
        log_info("Disabling CEC before calling sendStandbyMessage")
        if set_cec_enabled(False):
            enabled = get_enabled_state()
            if enabled is False:
                log_since = capture_wpeframework_journal_cursor()
                response = send_curl_command(
                    HdmiCecSourceApis.send_standby_message
                )
                body = _parse_response(response, "sendStandbyMessage")

                error = body.get("error") if isinstance(body, dict) else None
                if not isinstance(error, dict) or error.get("message") != "ERROR_GENERAL":
                    log_error(
                        f"✖ Expected ERROR_GENERAL while CEC is disabled: {response}"
                    )
                else:
                    journal = read_wpeframework_journal_since(log_since)
                    if journal is not None:
                        standby_log = find_cec_standby_broadcast_log(journal)
                        if standby_log is not None:
                            log_error(
                                "✖ Standby broadcast was logged while CEC was disabled: "
                                f"{standby_log}"
                            )
                        elif "cecEnableStatus=false" not in journal:
                            log_error(
                                "✖ The disabled-CEC branch was not found in "
                                "the WPEFramework journal"
                            )
                        else:
                            log_success(
                                "✔ sendStandbyMessage was rejected and no "
                                "Standby broadcast was transmitted"
                            )
                            test_passed = True
            elif enabled is not None:
                log_error("✖ CEC remained enabled after setEnabled(false)")
    finally:
        log_info("Restoring CEC enabled state")
        cleanup_succeeded = set_cec_enabled(True)
        enabled_after_cleanup = get_enabled_state()
        if enabled_after_cleanup is not True:
            log_error("✖ CEC was not enabled after testcase cleanup")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID02_Send_Standby_Message_CEC_Disabled",
        test_passed and cleanup_succeeded,
        start_time,
    )
