import contextlib
import io
import unittest
from unittest.mock import patch

from Testcases import TCID15_Send_Keypress_Event as tcid15
from helpers import key_press_event_helpers


class KeyPressEventHelperTests(unittest.TestCase):
    def test_keypress_case_does_not_send_without_journal_marker(self):
        output = io.StringIO()

        with patch.object(
            tcid15,
            "get_enabled_state",
            side_effect=(True, True, True),
        ), patch.object(
            tcid15,
            "capture_wpeframework_journal_cursor",
            return_value=None,
        ), patch.object(
            tcid15,
            "send_key_press_event",
        ) as send_key, patch.object(
            tcid15,
            "report_testcase_result",
            side_effect=lambda _name, passed, _start_time: passed,
        ), contextlib.redirect_stdout(output):
            result = tcid15.run_test()

        self.assertFalse(result)
        send_key.assert_not_called()
        self.assertIn(
            "Could not mark the journal before sending key presses",
            output.getvalue(),
        )

    def test_transmitted_frames_are_reported_with_codes_and_destinations(self):
        codes = key_press_event_helpers.KEY_CODES
        journal_lines = []
        for key_code in codes:
            journal_lines.append(
                "[HdmiCecSourceImplementation.cpp:123] sendRemoteKeyThread: "
                f"logical addr:0x0 keyCode: 0x{key_code:02X}"
            )
        for key_code in codes:
            journal_lines.append(
                "[HdmiCecSource] Recording Device 1 to TV : "
                f"opcode: User control Pressed : 10 44 {key_code:02X}"
            )
            journal_lines.append(
                "[HdmiCecSource] Recording Device 1 to TV : "
                "opcode: User Control released : 10 45"
            )
        output = io.StringIO()

        with patch.object(
            key_press_event_helpers,
            "read_wpeframework_journal_since",
            return_value="\n".join(journal_lines),
        ), contextlib.redirect_stdout(output):
            result = key_press_event_helpers.verify_key_press_frames_since(
                "test timestamp",
                logical_address=0,
                key_codes=codes,
                expect_transmission=True,
            )

        self.assertTrue(result)
        logged = output.getvalue()
        self.assertIn("sendRemoteKeyThread processed codes", logged)
        self.assertIn("65 (0x41)", logged)
        self.assertIn("User Control Pressed (opcode 0x44): 5/5 frames", logged)
        self.assertIn("destinations=[0]", logged)
        self.assertIn("Pressed key codes:", logged)
        self.assertIn("User Control Released (opcode 0x45): 5/5 frames", logged)
        self.assertIn(
            "All expected User Control Pressed/Released frames were observed",
            logged,
        )

    def test_delayed_frame_logs_report_plugin_send_log_fallback(self):
        codes = key_press_event_helpers.KEY_CODES
        journal_lines = []
        for key_code in codes:
            journal_lines.extend(
                (
                    "[HdmiCecSourceImplementation.cpp:123] "
                    "sendRemoteKeyThread: logical addr:0x0 "
                    f"keyCode: 0x{key_code:02X}",
                    "[HdmiCecSourceImplementation.cpp:123] SendKeyPressEvent "
                    f"logicalAddress 0x0 keycode 0x{key_code:02X}",
                    "[HdmiCecSourceImplementation.cpp:123] "
                    "sendKeyReleaseEvent logicalAddress 0x0",
                )
            )
        output = io.StringIO()

        with patch.object(
            key_press_event_helpers,
            "read_wpeframework_journal_since",
            return_value="\n".join(journal_lines),
        ), contextlib.redirect_stdout(output):
            result = key_press_event_helpers.verify_key_press_frames_since(
                "test timestamp",
                logical_address=0,
                key_codes=codes,
                expect_transmission=True,
            )

        self.assertTrue(result)
        logged = output.getvalue()
        self.assertIn(
            "CEC frame log entries were delayed/incomplete",
            logged,
        )
        self.assertIn("Plugin Pressed key codes:", logged)
        self.assertIn("Plugin Released frames: 5/5", logged)
        self.assertIn(
            "verified using the plugin's per-key send logs",
            logged,
        )

    def test_disabled_case_reports_no_transmissions_after_observation_window(self):
        output = io.StringIO()

        with patch.object(
            key_press_event_helpers,
            "read_wpeframework_journal_since",
            return_value="",
        ) as read_journal, patch.object(
            key_press_event_helpers.time,
            "sleep",
        ) as sleep, contextlib.redirect_stdout(output):
            result = key_press_event_helpers.verify_key_press_frames_since(
                "test timestamp",
                logical_address=0,
                key_codes=key_press_event_helpers.KEY_CODES,
                expect_transmission=False,
            )

        self.assertTrue(result)
        sleep.assert_called_once_with(
            key_press_event_helpers.DISABLED_OBSERVATION_SECONDS
        )
        read_journal.assert_called_once_with("test timestamp")
        self.assertIn(
            "No User Control Pressed/Released frames or plugin key-send logs",
            output.getvalue(),
        )


if __name__ == "__main__":
    unittest.main()
