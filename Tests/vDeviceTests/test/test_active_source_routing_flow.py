import contextlib
import io
import unittest
from unittest.mock import ANY, Mock, call, patch

from Testcases import TCID21_Active_Source_Routing_View_ON_Flow as tcid21


class ActiveSourceRoutingFlowTests(unittest.TestCase):
    def test_request_active_source_uses_plugin_log_without_raw_frame_log(self):
        journal = (
            "[10156] INFO [HdmiCecSourceImplementation.cpp:141] process: "
            "Command: RequestActiveSource\n"
            "[10156] INFO [HdmiCecSourceImplementation.cpp:144] process: "
            "sending  ActiveSource\n"
        )
        output = io.StringIO()

        with patch.object(
            tcid21,
            "read_wpeframework_journal_since",
            return_value=journal,
        ) as read_journal, contextlib.redirect_stdout(output):
            result = tcid21._wait_for_active_source_request(
                "test cursor",
                (1, 0, 0, 0),
                expect_response=True,
            )

        self.assertTrue(result)
        read_journal.assert_called_once_with("test cursor")
        self.assertIn("one Active Source reply", output.getvalue())

    def test_routing_change_uses_plugin_log_without_raw_frame_log(self):
        journal = (
            "[10156] INFO [HdmiCecSourceImplementation.cpp:241] process: "
            "Command: RoutingChange From : 0.0.0.0 To: 1.0.0.0\n"
        )
        output = io.StringIO()

        with patch.object(
            tcid21,
            "read_wpeframework_journal_since",
            return_value=journal,
        ) as read_journal, patch.object(
            tcid21,
            "get_active_source_status",
            return_value=False,
        ) as get_status, patch.object(
            tcid21,
            "wait_for_active_source_status",
            return_value=True,
        ) as wait_for_status, contextlib.redirect_stdout(output):
            result = tcid21._wait_for_routing_change(
                "test cursor",
                (0, 0, 0, 0),
                (1, 0, 0, 0),
                expected_status=False,
            )

        self.assertTrue(result)
        read_journal.assert_called_once_with("test cursor")
        get_status.assert_called_once_with()
        wait_for_status.assert_called_once_with(False)
        self.assertIn("updated active-source status to false", output.getvalue())

    def test_routing_flow_uses_set_stream_path_without_otp(self):
        source_address = (1, 2, 3, 4)
        alternative_address = (2, 0, 0, 0)
        mocks = {
            "capture_wpeframework_journal_cursor": Mock(
                return_value="test cursor"
            ),
            "get_enabled_state": Mock(side_effect=[True, True]),
            "get_active_source_status": Mock(return_value=False),
            "read_local_physical_address": Mock(return_value=source_address),
            "select_competing_device_port": Mock(return_value=2),
            "post_set_stream_path": Mock(return_value=True),
            "wait_for_active_source_status": Mock(return_value=True),
            "_post_command": Mock(return_value=True),
            "_wait_for_active_source_request": Mock(return_value=True),
            "_post_routing_change": Mock(return_value=True),
            "_wait_for_routing_change": Mock(return_value=True),
            "_restore_active_source_status": Mock(return_value=True),
            "set_cec_enabled_and_verify": Mock(return_value=True),
            "report_testcase_result": Mock(
                side_effect=lambda _name, passed, _start_time: passed
            ),
        }
        output = io.StringIO()

        with patch.multiple(tcid21, **mocks), \
             patch.object(tcid21, "_perform_otp_action", create=True) as otp_action, \
             patch.object(
                 tcid21,
                 "_set_otp_enabled_and_verify",
                 create=True,
             ) as set_otp_enabled, \
             patch.object(
                 tcid21,
                 "get_otp_enabled_state",
                 create=True,
             ) as get_otp_enabled, \
             contextlib.redirect_stdout(output):
            result = tcid21.run_test()

        self.assertTrue(result)
        mocks["post_set_stream_path"].assert_called_once_with(source_address)
        mocks["wait_for_active_source_status"].assert_called_once_with(True)
        mocks["_post_routing_change"].assert_has_calls(
            [
                call(source_address, alternative_address),
                call(alternative_address, source_address),
            ]
        )
        mocks["_wait_for_active_source_request"].assert_has_calls(
            [
                call(ANY, source_address, expect_response=True),
                call(ANY, source_address, expect_response=False),
            ]
        )
        mocks["set_cec_enabled_and_verify"].assert_not_called()
        otp_action.assert_not_called()
        set_otp_enabled.assert_not_called()
        get_otp_enabled.assert_not_called()
        self.assertIn("no OTP action is used", output.getvalue())


if __name__ == "__main__":
    unittest.main()
