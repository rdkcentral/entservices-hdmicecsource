"""
/**
 * @file TCID44_Send_Keypress_Event_Invalid_Parameters.py
 * @brief L3 HDMI CEC Source negative API testcase.
 *
 * @testcase TCID44_Send_Keypress_Event_Invalid_Parameters
 * @details Verifies sendKeyPressEvent rejects an invalid logical address and
 *          an unsupported key code with the expected JSON-RPC errors.
 */
"""

import time

from helpers.source_vdevice_helpers import get_enabled_state
from utils import log_error, report_testcase_result, send_jsonrpc_command


CALLSIGN = "org.rdk.HdmiCecSource"
METHOD = f"{CALLSIGN}.sendKeyPressEvent"
INVALID_REQUESTS = (
    (
        "logicalAddress=255",
        {"logicalAddress": 255, "keyCode": 65},
        "ERROR_GENERAL",
    ),
    (
        "keyCode=255",
        {"logicalAddress": 0, "keyCode": 255},
        "ERROR_NOT_SUPPORTED",
    ),
)


def _response_has_expected_error(response, request_id, label, expected_message):
    if not isinstance(response, dict):
        log_error(f"{label} returned no valid JSON-RPC response: {response!r}")
        return False
    if response.get("jsonrpc") != "2.0" or response.get("id") != request_id:
        log_error(f"{label} returned an invalid JSON-RPC envelope: {response}")
        return False
    if "result" in response:
        log_error(f"{label} was not rejected: {response}")
        return False

    error = response.get("error")
    if not isinstance(error, dict) or error.get("message") != expected_message:
        log_error(
            f"{label} should return {expected_message}, got {response}"
        )
        return False

    return True


def run_test():
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing invalid keypress parameters")
        return False

    test_passed = True
    for request_id, (label, params, expected_message) in enumerate(
        INVALID_REQUESTS,
        start=4901,
    ):
        response = send_jsonrpc_command(
            METHOD,
            params=params,
            request_id=request_id,
        )
        if not _response_has_expected_error(
            response,
            request_id,
            label,
            expected_message,
        ):
            test_passed = False
        elif get_enabled_state() is not True:
            log_error(f"CEC state changed after invalid {label} request")
            test_passed = False

    return report_testcase_result(
        "TCID44_Send_Keypress_Event_Invalid_Parameters",
        test_passed,
        start_time,
    )
