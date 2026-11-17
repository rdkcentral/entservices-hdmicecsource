"""
/**
 * @file TCID04_Standby_Then_OTP_Wakeup.py
 * @brief L3 HDMI CEC Standby and One Touch Play flow testcase.
 *
 * @testcase TCID04_Standby_Then_OTP_Wakeup
 * @details Makes a competing Playback device active, verifies the Source
 *          accepts a Standby request, then verifies OTP makes the Source
 *          active again.
 *
 * @expected_result
 *  - sendStandbyMessage returns success.
 *  - performOTPAction succeeds after Standby and the Source becomes Active
 *    Source again.
 *  - The competing device and original CEC/OTP settings are restored.
 */
"""

from helpers.active_source_otp_helpers import run_active_source_otp_case


def run_test():
    return run_active_source_otp_case(
        cec_enabled=True,
        otp_enabled=True,
        expect_success=True,
        testcase_name="TCID04_Standby_Then_OTP_Wakeup",
        send_standby_before_otp=True,
    )
