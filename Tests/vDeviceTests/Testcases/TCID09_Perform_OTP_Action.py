"""
/**
 * @file TCID09_Perform_OTP_Action.py
 * @brief L3 HDMI CEC functional testcase.
 *
 * @testcase TCID09_Perform_OTP_Action
 * @details Verifies that with CEC and OTP enabled, the sink's Standby frame is
 *          processed and performOTPAction succeeds with the expected CEC frames.
 */
"""

from helpers.otp_standby_helpers import run_standby_otp_case

def run_test():
    return run_standby_otp_case(
        cec_enabled=True,
        otp_enabled=True,
        expect_success=True,
        testcase_name="TCID09_Perform_OTP_Action",
        explicitly_enable_otp=True,
    )
