import contextlib
import io
import unittest
from unittest.mock import ANY, Mock, call, patch

from helpers import active_source_helpers, active_source_transition_helpers


class ActiveSourceTransitionHelperTests(unittest.TestCase):
    def _run_case(
        self,
        cec_enabled,
        enabled_states,
        active_status_results,
        journal_cursor="test cursor",
    ):
        mocks = {
            "capture_wpeframework_journal_cursor": Mock(
                return_value=journal_cursor
            ),
            "get_enabled_state": Mock(side_effect=enabled_states),
            "read_local_physical_address": Mock(return_value=(0, 0, 0, 0)),
            "get_stable_device_addresses": Mock(return_value=set()),
            "get_active_source_status": Mock(return_value=False),
            "post_set_stream_path": Mock(return_value=True),
            "wait_for_active_source_status": Mock(
                side_effect=active_status_results
            ),
            "select_competing_device_port": Mock(return_value=1),
            "add_test_playback_device": Mock(return_value=True),
            "announce_test_playback_device": Mock(return_value=True),
            "wait_for_device_list": Mock(
                return_value={"numberofdevices": 1}
            ),
            "post_competing_active_source": Mock(return_value=True),
            "_wait_for_no_source_frame": Mock(return_value=True),
            "cleanup_test_playback_device": Mock(return_value=True),
            "set_cec_enabled_and_verify": Mock(return_value=True),
            "report_testcase_result": Mock(
                side_effect=lambda _name, passed, _start_time: passed
            ),
        }
        output = io.StringIO()

        with patch.multiple(active_source_transition_helpers, **mocks), \
             patch.object(
                 active_source_transition_helpers,
                 "perform_otp_action",
                 create=True,
             ) as perform_otp_action, \
             patch.object(
                 active_source_transition_helpers,
                 "get_otp_enabled_state",
                 create=True,
             ) as get_otp_enabled_state, \
             patch.object(
                 active_source_transition_helpers,
                 "set_otp_enabled",
                 create=True,
             ) as set_otp_enabled, \
             contextlib.redirect_stdout(output):
            result = active_source_transition_helpers.run_active_source_transition_case(
                cec_enabled=cec_enabled,
                testcase_name="ActiveSourceTransitionUnitTest",
            )

        return (
            result,
            output.getvalue(),
            mocks,
            (perform_otp_action, get_otp_enabled_state, set_otp_enabled),
        )

    def test_set_stream_path_posts_source_address_broadcast(self):
        with patch.object(
            active_source_helpers,
            "post_cec_frame",
            return_value=True,
        ) as post_frame:
            result = active_source_helpers.post_set_stream_path((1, 2, 3, 4))

        self.assertTrue(result)
        post_frame.assert_called_once_with(
            (0x0F, 0x86, 0x12, 0x34),
            "TV Set Stream Path to local Source 1.2.3.4",
        )

    def test_cec_enabled_competing_source_changes_status_without_otp(self):
        result, output, mocks, otp_calls = self._run_case(
            cec_enabled=True,
            enabled_states=[True, True, True],
            active_status_results=[True, True],
        )

        self.assertTrue(result)
        mocks["capture_wpeframework_journal_cursor"].assert_not_called()
        mocks["post_set_stream_path"].assert_called_once_with((0, 0, 0, 0))
        mocks["post_competing_active_source"].assert_called_once_with(1)
        mocks["wait_for_active_source_status"].assert_has_calls(
            [call(True), call(False)]
        )
        mocks["set_cec_enabled_and_verify"].assert_not_called()
        for otp_call in otp_calls:
            otp_call.assert_not_called()
        self.assertIn(
            "changed getActiveSourceStatus from true to false",
            output,
        )

    def test_cec_disabled_competing_source_is_ignored_without_otp(self):
        result, output, mocks, otp_calls = self._run_case(
            cec_enabled=False,
            enabled_states=[True, False, False],
            active_status_results=[True, True],
        )

        self.assertTrue(result)
        mocks["set_cec_enabled_and_verify"].assert_has_calls(
            [call(False), call(True)]
        )
        mocks["post_competing_active_source"].assert_called_once_with(1)
        mocks["_wait_for_no_source_frame"].assert_called_once_with(ANY)
        mocks["wait_for_active_source_status"].assert_has_calls(
            [call(True), call(True, timeout=2)]
        )
        for otp_call in otp_calls:
            otp_call.assert_not_called()
        self.assertIn(
            "getActiveSourceStatus remained true",
            output,
        )

    def test_cec_disabled_does_not_inject_without_journal_marker(self):
        result, output, mocks, _ = self._run_case(
            cec_enabled=False,
            enabled_states=[True, False],
            active_status_results=[True],
            journal_cursor=None,
        )

        self.assertFalse(result)
        mocks["capture_wpeframework_journal_cursor"].assert_called_once_with()
        mocks["post_competing_active_source"].assert_not_called()
        mocks["_wait_for_no_source_frame"].assert_not_called()
        self.assertIn(
            "Could not mark the journal before the competing Active Source frame",
            output,
        )

    def test_local_physical_address_parser_reads_initialization_log(self):
        with patch.object(
            active_source_helpers,
            "read_wpeframework_journal_since",
            return_value=(
                "getPhysicalAddress: physicalAddress: 1.2.3.4"
            ),
        ):
            address = active_source_helpers.read_local_physical_address(
                "2024-01-01T00:00:00+00:00"
            )

        self.assertEqual(address, (1, 2, 3, 4))

    def test_disabled_frame_observation_rejects_received_source_frame(self):
        journal = (
            "[HdmiCecSourceImplementation.cpp:123] Received CEC Frame: "
            ": 4F 82 10 00"
        )
        with patch.object(
            active_source_transition_helpers,
            "read_wpeframework_journal_since",
            return_value=journal,
        ) as read_journal, patch.object(
            active_source_transition_helpers.time,
            "sleep",
        ) as sleep, contextlib.redirect_stdout(io.StringIO()):
            result = active_source_transition_helpers._wait_for_no_source_frame(
                "2024-01-01T00:00:00+00:00"
            )

        self.assertFalse(result)
        sleep.assert_called_once_with(
            active_source_transition_helpers.DISABLED_FRAME_OBSERVATION_SECONDS
        )
        read_journal.assert_called_once_with("2024-01-01T00:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
