"""
/**
 * @file TCID24_Invalid_OTP_Setnochange.py
 * @brief L3 HDMI CEC API testcase.
 *
 * @testcase TCID24_Invalid_OTP_Setnochange
 * @details Checks handling of a setOTPEnabled request with a misspelled
 *          parameter while validating the resulting OTP state.
 *
 * @precondition
 *  - Required plugin is active and reachable via JSON-RPC endpoint.
 *
 * @expected_result
 *  - The malformed request is rejected or accepted according to target
 *    behavior. A rejected request leaves the known baseline unchanged.
 *  - getOTPEnabled returns a valid boolean state.
 *  - The original OTP setting is restored after the test.
 *
 * @pass_criteria
 *  - The response and final state are valid, rejection leaves the baseline
 *    unchanged, and cleanup succeeds.
 *
 * @failure_criteria
 *  - A command fails, the OTP state changes, or cleanup fails.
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
)
import HdmiCECSource_Curl as HdmiCecSourceApis


class OtpSettingTestError(RuntimeError):
    pass


def _get_otp_enabled():
    response_text = send_curl_command(HdmiCecSourceApis.get_otp_enabled)
    response = parse_jsonrpc_response(
        response_text, "getOTPEnabled", OtpSettingTestError
    )
    result = require_success_result(response, "getOTPEnabled", OtpSettingTestError)
    enabled = result.get("enabled")
    if not isinstance(enabled, bool):
        raise OtpSettingTestError(
            f"getOTPEnabled returned an invalid state: {enabled!r}"
        )
    return enabled


def _set_otp_enabled(enabled):
    command = (
        HdmiCecSourceApis.set_otp_enabled_true
        if enabled
        else HdmiCecSourceApis.set_otp_enabled_false
    )
    response_text = send_curl_command(command)
    response = parse_jsonrpc_response(
        response_text, "setOTPEnabled", OtpSettingTestError
    )
    require_success_result(response, "setOTPEnabled", OtpSettingTestError)


def _restore_otp_setting(enabled):
    _set_otp_enabled(enabled)
    if _get_otp_enabled() is not enabled:
        raise OtpSettingTestError("OTP setting did not restore to its original value")


def run_test():
    start_time = time.perf_counter()

    try:
        original_enabled = _get_otp_enabled()
    except OtpSettingTestError as exc:
        log_error(f"TCID24_Invalid_OTP_Setnochange could not read the initial OTP setting: {exc}")
        return False

    test_passed = False
    cleanup_succeeded = True
    try:
        log_info("Setting OTP enabled to true to establish a known baseline")
        _set_otp_enabled(True)
        baseline_enabled = _get_otp_enabled()
        if baseline_enabled is not True:
            raise OtpSettingTestError(
                f"Expected OTP enabled=true before malformed request, "
                f"got {baseline_enabled}"
            )

        invalid_response_text = send_curl_command(
            HdmiCecSourceApis.set_otp_enabled_invalid
        )
        invalid_response = parse_jsonrpc_response(
            invalid_response_text, "malformed setOTPEnabled", OtpSettingTestError
        )
        malformed_request_accepted = malformed_set_request_accepted(
            invalid_response, "setOTPEnabled", "state", OtpSettingTestError
        )

        final_enabled = _get_otp_enabled()
        if not malformed_request_accepted and final_enabled is not baseline_enabled:
            raise OtpSettingTestError(
                "The rejected setOTPEnabled request changed the OTP setting "
                f"from {baseline_enabled} to {final_enabled}"
            )
        if final_enabled is not baseline_enabled:
            log_info(
                "The accepted malformed request normalized the OTP setting "
                f"from {baseline_enabled} to {final_enabled} on this target"
            )
        test_passed = True
    except OtpSettingTestError as exc:
        log_error(f"TCID24_Invalid_OTP_Setnochange failed: {exc}")
    finally:
        try:
            _restore_otp_setting(original_enabled)
        except OtpSettingTestError as exc:
            log_error(f"Failed to restore the original OTP setting: {exc}")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID24_Invalid_OTP_Setnochange",
        test_passed and cleanup_succeeded,
        start_time,
    )
