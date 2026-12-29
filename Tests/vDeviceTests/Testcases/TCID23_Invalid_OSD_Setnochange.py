"""
/**
 * @file TCID23_Invalid_OSD_Setnochange.py
 * @brief L3 HDMI CEC API testcase.
 *
 * @testcase TCID23_Invalid_OSD_Setnochange
 * @details Checks handling of a setOSDName request with a misspelled
 *          parameter while validating the resulting OSD name.
 *
 * @precondition
 *  - Required plugin is active and reachable via JSON-RPC endpoint.
 *
 * @expected_result
 *  - The malformed request is rejected or accepted according to target
 *    behavior. A rejected request leaves the known baseline unchanged.
 *  - An accepted request leaves the name unchanged or normalizes it to empty.
 *  - The original OSD name is restored after the test.
 *
 * @pass_criteria
 *  - The response and final name are valid, the observed result is expected,
 *    and cleanup succeeds.
 *
 * @failure_criteria
 *  - A command fails, the name changes unexpectedly, or cleanup fails.
 */
"""


import time

from helpers.jsonrpc_validation_helpers import (
    malformed_set_request_accepted,
    parse_jsonrpc_response,
    require_success_result,
)
from utils import (
    log_error,
    log_info,
    report_testcase_result,
    send_curl_command,
    send_jsonrpc_command,
)
import HdmiCECSource_Curl as HdmiCecSourceApis


CALLSIGN = "org.rdk.HdmiCecSource"
GET_OSD_NAME_METHOD = f"{CALLSIGN}.getOSDName"
SET_OSD_NAME_METHOD = f"{CALLSIGN}.setOSDName"
BASELINE_OSD_NAME = "Sky TV"


class OsdNameTestError(RuntimeError):
    pass


def _get_osd_name():
    response = send_jsonrpc_command(GET_OSD_NAME_METHOD)
    result = require_success_result(response, "getOSDName", OsdNameTestError)
    name = result.get("name")
    if not isinstance(name, str):
        raise OsdNameTestError(f"getOSDName returned an invalid name: {name!r}")
    return name


def _set_osd_name(name):
    response = send_jsonrpc_command(
        SET_OSD_NAME_METHOD,
        params={"name": name},
    )
    require_success_result(response, "setOSDName", OsdNameTestError)


def _restore_osd_name(name):
    _set_osd_name(name)
    if _get_osd_name() != name:
        raise OsdNameTestError("OSD name did not restore to its original value")


def run_test():
    start_time = time.perf_counter()

    try:
        original_name = _get_osd_name()
    except OsdNameTestError as exc:
        log_error(f"TCID23_Invalid_OSD_Setnochange could not read the initial OSD name: {exc}")
        return False

    test_passed = False
    cleanup_succeeded = True
    try:
        log_info(f"Setting OSD name to the known baseline {BASELINE_OSD_NAME!r}")
        _set_osd_name(BASELINE_OSD_NAME)
        baseline_name = _get_osd_name()
        if baseline_name != BASELINE_OSD_NAME:
            raise OsdNameTestError(
                f"Expected baseline name {BASELINE_OSD_NAME!r}, got {baseline_name!r}"
            )

        invalid_response_text = send_curl_command(
            HdmiCecSourceApis.set_osd_name_invalid
        )
        invalid_response = parse_jsonrpc_response(
            invalid_response_text, "malformed setOSDName", OsdNameTestError
        )
        malformed_request_accepted = malformed_set_request_accepted(
            invalid_response, "setOSDName", "name", OsdNameTestError
        )

        final_name = _get_osd_name()
        if not malformed_request_accepted and final_name != baseline_name:
            raise OsdNameTestError(
                f"Rejected malformed request changed OSD name from "
                f"{baseline_name!r} to {final_name!r}"
            )
        if malformed_request_accepted and final_name not in (baseline_name, ""):
            raise OsdNameTestError(
                f"Accepted malformed request produced unexpected OSD name: "
                f"{final_name!r}"
            )
        if final_name != baseline_name:
            log_info(
                f"Accepted malformed request normalized the OSD name to "
                f"{final_name!r} on this target"
            )
        test_passed = True
    except OsdNameTestError as exc:
        log_error(f"TCID23_Invalid_OSD_Setnochange failed: {exc}")
    finally:
        try:
            _restore_osd_name(original_name)
        except OsdNameTestError as exc:
            log_error(f"Failed to restore the original OSD name: {exc}")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID23_Invalid_OSD_Setnochange",
        test_passed and cleanup_succeeded,
        start_time,
    )
