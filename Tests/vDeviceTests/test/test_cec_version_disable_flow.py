import contextlib
import io
import unittest
from unittest.mock import patch

from Testcases import TCID25_CEC_Disable_Reenable_CEC_Version_Flow as tcid25


class CECVersionDisableFlowTests(unittest.TestCase):
    def test_enabled_request_passes_when_handler_log_is_present_without_frame_logs(self):
        journal = (
            "[10345] INFO [HdmiCecSourceImplementation.cpp:163] process: "
            "Command: GetCECVersion sending CECVersion response\n"
        )
        output = io.StringIO()

        with patch.object(
            tcid25,
            "read_wpeframework_journal_since",
            return_value=journal,
        ) as read_journal, contextlib.redirect_stdout(output):
            result = tcid25._verify_request_handled_after_reenable(
                "test cursor",
                source_la=4,
            )

        self.assertTrue(result)
        read_journal.assert_called_once_with("test cursor")
        self.assertIn("the CEC 1.4 response path was logged", output.getvalue())

    def test_disabled_request_is_not_posted_without_journal_marker(self):
        output = io.StringIO()
        with patch.object(
            tcid25,
            "set_cec_enabled_and_verify",
            return_value=True,
        ), patch.object(
            tcid25,
            "capture_wpeframework_journal_cursor",
            return_value=None,
        ), patch.object(
            tcid25,
            "_post_get_cec_version_request",
        ) as post_request, contextlib.redirect_stdout(output):
            result = tcid25._run_emulation_flow(source_la=4)

        self.assertFalse(result)
        post_request.assert_not_called()
        self.assertIn(
            "Could not mark the journal before the disabled Get CEC Version request",
            output.getvalue(),
        )

    def test_enabled_request_is_not_posted_without_journal_marker(self):
        output = io.StringIO()
        with patch.object(
            tcid25,
            "set_cec_enabled_and_verify",
            return_value=True,
        ), patch.object(
            tcid25,
            "capture_wpeframework_journal_cursor",
            side_effect=("disabled cursor", None),
        ), patch.object(
            tcid25,
            "_post_get_cec_version_request",
            return_value=True,
        ) as post_request, patch.object(
            tcid25,
            "_verify_request_ignored_while_disabled",
            return_value=True,
        ), contextlib.redirect_stdout(output):
            result = tcid25._run_emulation_flow(source_la=4)

        self.assertFalse(result)
        post_request.assert_called_once_with(4)
        self.assertIn(
            "Could not mark the journal before the enabled Get CEC Version request",
            output.getvalue(),
        )

    def test_disabled_request_is_observed_for_five_seconds(self):
        output = io.StringIO()
        with patch.object(
            tcid25.time,
            "sleep",
        ) as sleep, patch.object(
            tcid25,
            "read_wpeframework_journal_since",
            return_value="",
        ) as read_journal, contextlib.redirect_stdout(output):
            result = tcid25._verify_request_ignored_while_disabled(
                "2026-12-17T00:00:00+00:00",
                source_la=4,
            )

        self.assertTrue(result)
        sleep.assert_called_once_with(tcid25.NO_ACTIVITY_OBSERVATION_SECONDS)
        read_journal.assert_called_once_with("2026-12-17T00:00:00+00:00")
        self.assertIn("ignored Get CEC Version while CEC was disabled", output.getvalue())


if __name__ == "__main__":
    unittest.main()
