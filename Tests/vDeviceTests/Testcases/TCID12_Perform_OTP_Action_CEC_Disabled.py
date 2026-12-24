"""
/**
 * @file TCID12_Perform_OTP_Action_CEC_Disabled.py
 * @brief L3 HDMI CEC Source standby/OTP testcase.
 *
 * @testcase TCID12_Perform_OTP_Action_CEC_Disabled
 * @details With CEC disabled and OTP enabled, verifies performOTPAction fails
 *          and emits none of its expected CEC frames.
 */
"""

from helpers.otp_standby_helpers import run_standby_otp_case

def run_test():
    return run_standby_otp_case(
        cec_enabled=False,
        otp_enabled=True,
        expect_success=False,
        testcase_name="TCID12_Perform_OTP_Action_CEC_Disabled",
    )
