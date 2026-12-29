"""
/**
 * @file TCID14_Set_Vendor_ID_Malformed_Parameter_Nochange.py
 * @brief L3 HDMI CEC functional testcase.
 *
 * @testcase TCID14_Set_Vendor_ID_Malformed_Parameter_Nochange
 * @details Verifies a setVendorId request with a misspelled parameter is rejected without changing the configured vendor ID.
 *
 * @precondition
 *  - Required plugin is active and reachable via JSON-RPC endpoint.
 *
 * @dependencies
 *  - utils.py
 *  - HdmiCECSource_Curl.py
 *  - SuiteManager.py
 *
 * @expected_result
 *  - The malformed request is rejected, and getVendorId returns the original value.
 *  - The original vendor ID is restored after the test.
 *
 * @pass_criteria
 *  - The malformed request is rejected, the vendor ID remains unchanged, and cleanup succeeds.
 *
 * @failure_criteria
 *  - The request is accepted, the vendor ID changes, or cleanup fails.
 */
"""


import time

from helpers.jsonrpc_validation_helpers import (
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
SET_VENDOR_ID_METHOD = f"{CALLSIGN}.setVendorId"


class VendorIdTestError(RuntimeError):
    pass


def _read_vendor_id():
    response_text = send_curl_command(HdmiCecSourceApis.get_vendor_id)
    response = parse_jsonrpc_response(
        response_text, "getVendorId", VendorIdTestError
    )
    if "error" in response:
        raise VendorIdTestError(f"getVendorId returned an error: {response['error']}")

    result = response.get("result")
    if not isinstance(result, dict) or result.get("success") is not True:
        raise VendorIdTestError(f"getVendorId returned an unsuccessful response: {response}")

    vendor_id = result.get("vendorid")
    if not isinstance(vendor_id, str) or not vendor_id:
        raise VendorIdTestError(f"getVendorId returned an invalid vendorid: {vendor_id!r}")
    try:
        return int(vendor_id, 16)
    except ValueError as exc:
        raise VendorIdTestError(
            f"getVendorId returned a non-hexadecimal vendorid: {vendor_id!r}"
        ) from exc


def _require_malformed_request_rejected(response):
    if "error" in response:
        if not isinstance(response["error"], dict):
            raise VendorIdTestError(
                f"setVendorId returned a malformed JSON-RPC error: {response['error']!r}"
            )
        return

    result = response.get("result")
    if isinstance(result, dict) and result.get("success") is False:
        return

    raise VendorIdTestError(
        f"setVendorId accepted the malformed parameter request: {response}"
    )


def _restore_vendor_id(vendor_id):
    response = send_jsonrpc_command(
        SET_VENDOR_ID_METHOD,
        params={"vendorid": f"0x{vendor_id:06X}"},
    )
    require_success_result(response, SET_VENDOR_ID_METHOD, VendorIdTestError)
    if _read_vendor_id() != vendor_id:
        raise VendorIdTestError("Vendor ID did not restore to its original value")


def run_test():
    start_time = time.perf_counter()

    try:
        original_vendor_id = _read_vendor_id()
    except VendorIdTestError as exc:
        log_error(f"TCID14_Set_Vendor_ID_Malformed_Parameter_Nochange could not read the initial vendor ID: {exc}")
        return False

    test_passed = False
    cleanup_succeeded = True
    try:
        log_info("Checking that a misspelled setVendorId parameter is rejected")
        malformed_response_text = send_curl_command(
            HdmiCecSourceApis.set_vendor_id_wrong_param
        )
        malformed_response = parse_jsonrpc_response(
            malformed_response_text, "malformed setVendorId", VendorIdTestError
        )
        _require_malformed_request_rejected(malformed_response)

        current_vendor_id = _read_vendor_id()
        if current_vendor_id != original_vendor_id:
            raise VendorIdTestError(
                f"Vendor ID changed from 0x{original_vendor_id:06X} "
                f"to 0x{current_vendor_id:06X} after the malformed request"
            )
        test_passed = True
    except VendorIdTestError as exc:
        log_error(f"TCID14_Set_Vendor_ID_Malformed_Parameter_Nochange failed: {exc}")
    finally:
        try:
            _restore_vendor_id(original_vendor_id)
        except VendorIdTestError as exc:
            log_error(f"Failed to restore the original vendor ID: {exc}")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID14_Set_Vendor_ID_Malformed_Parameter_Nochange",
        test_passed and cleanup_succeeded,
        start_time,
    )
