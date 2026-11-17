import contextlib
import io
import unittest
from unittest.mock import call, patch

from helpers import otp_standby_helpers


class StandbyOtpHelperTests(unittest.TestCase):
    def test_sink_standby_is_not_posted_without_journal_marker(self):
        output = io.StringIO()
        with patch.object(
            otp_standby_helpers,
            "capture_wpeframework_journal_cursor",
            return_value=None,
        ), patch.object(
            otp_standby_helpers,
            "post_hdmicec_fixture",
        ) as post_fixture, contextlib.redirect_stdout(output):
            result = otp_standby_helpers._send_sink_standby()

        self.assertFalse(result)
        post_fixture.assert_not_called()
        self.assertIn(
            "Could not mark the journal before sending sink Standby",
            output.getvalue(),
        )

    def test_positive_case_reuses_enabled_settings_and_prints_transmissions(self):
        journal = "\n".join(
            (
                "Command: sending ImageViewOn",
                "Command: sending ActiveSource physical_addr: 1.0.0.0",
                "Command: sending GiveDevicePowerStatus",
            )
        )
        output = io.StringIO()

        with patch.object(
            otp_standby_helpers,
            "get_enabled_state",
            return_value=True,
        ) as get_cec, patch.object(
            otp_standby_helpers,
            "get_otp_enabled_state",
            return_value=True,
        ) as get_otp, patch.object(
            otp_standby_helpers,
            "get_source_logical_address",
            return_value=1,
        ), patch.object(
            otp_standby_helpers,
            "set_cec_enabled",
        ) as set_cec, patch.object(
            otp_standby_helpers,
            "set_otp_enabled",
            return_value=True,
        ) as set_otp, patch.object(
            otp_standby_helpers,
            "verify_cec_otp_settings",
        ) as verify_settings, patch.object(
            otp_standby_helpers,
            "_send_sink_standby",
            return_value=True,
        ), patch.object(
            otp_standby_helpers,
            "perform_otp_action",
            return_value={"result": {"success": True}},
        ), patch.object(
            otp_standby_helpers,
            "capture_wpeframework_journal_cursor",
            return_value="test cursor",
        ), patch.object(
            otp_standby_helpers,
            "read_wpeframework_journal_since",
            return_value=journal,
        ), contextlib.redirect_stdout(output):
            result = otp_standby_helpers.run_standby_otp_case(
                cec_enabled=True,
                otp_enabled=True,
                expect_success=True,
                testcase_name="TCID09_Perform_OTP_Action",
                explicitly_enable_otp=True,
            )

        self.assertTrue(result)
        get_cec.assert_called_once_with()
        self.assertEqual(get_otp.call_count, 2)
        set_cec.assert_not_called()
        set_otp.assert_called_once_with(True)
        verify_settings.assert_not_called()
        logged = output.getvalue()
        self.assertIn("CEC enabled and OTP enabled", logged)
        self.assertIn("Explicitly enabling OTP with setOTPEnabled(true).", logged)
        self.assertIn("ImageViewOn: Command: sending ImageViewOn", logged)
        self.assertIn(
            "ActiveSource: Command: sending ActiveSource physical_addr: 1.0.0.0",
            logged,
        )
        self.assertIn(
            "GiveDevicePowerStatus: Command: sending GiveDevicePowerStatus",
            logged,
        )

    def test_negative_case_changes_only_otp_and_restores_it(self):
        output = io.StringIO()

        with patch.object(
            otp_standby_helpers,
            "get_enabled_state",
            return_value=True,
        ), patch.object(
            otp_standby_helpers,
            "get_otp_enabled_state",
            side_effect=[True, False],
        ), patch.object(
            otp_standby_helpers,
            "get_source_logical_address",
            return_value=1,
        ), patch.object(
            otp_standby_helpers,
            "set_cec_enabled",
        ) as set_cec, patch.object(
            otp_standby_helpers,
            "set_otp_enabled",
            return_value=True,
        ) as set_otp, patch.object(
            otp_standby_helpers,
            "verify_cec_otp_settings",
            return_value=True,
        ) as verify_settings, patch.object(
            otp_standby_helpers,
            "_send_sink_standby",
            return_value=True,
        ), patch.object(
            otp_standby_helpers,
            "perform_otp_action",
            return_value={"error": {"code": 1, "message": "ERROR_GENERAL"}},
        ), patch.object(
            otp_standby_helpers,
            "capture_wpeframework_journal_cursor",
            return_value="test cursor",
        ), patch.object(
            otp_standby_helpers,
            "read_wpeframework_journal_since",
            return_value="",
        ), contextlib.redirect_stdout(output):
            result = otp_standby_helpers.run_standby_otp_case(
                cec_enabled=True,
                otp_enabled=False,
                expect_success=False,
                testcase_name="TCID11_Perform_OTP_Action_OTP_Disabled",
            )

        self.assertTrue(result)
        set_cec.assert_not_called()
        set_otp.assert_has_calls([call(False), call(True)])
        verify_settings.assert_not_called()
        self.assertIn(
            "No OTP CEC transmissions were observed, as expected.",
            output.getvalue(),
        )


if __name__ == "__main__":
    unittest.main()
