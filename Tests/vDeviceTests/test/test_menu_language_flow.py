import contextlib
import io
import unittest
from unittest.mock import ANY, call, patch

from Testcases import (
    TCID17_Set_Menu_Language_Multilingual as enabled_testcase,
)
from Testcases import (
    TCID18_Set_Menu_Language_Multilingual_CEC_Disabled as disabled_testcase,
)
from helpers import menu_language_helpers


class SetMenuLanguageFlowTests(unittest.TestCase):
    def test_receives_representative_tv_language_broadcasts(self):
        expected_frames = [
            menu_language_helpers.menu_language_frame(code)
            for _, code in menu_language_helpers.MENU_LANGUAGES
        ]
        journals = [
            "Received CEC Frame: : " + menu_language_helpers.frame_text(frame)
            for frame in expected_frames
        ]
        output = io.StringIO()

        with patch.object(
            enabled_testcase,
            "get_enabled_state",
            return_value=True,
        ), patch.object(
            menu_language_helpers,
            "post_hdmicec_fixture",
            return_value=True,
        ) as post_english_fixture, patch.object(
            menu_language_helpers,
            "post_cec_frame",
            return_value=True,
        ) as post_generated_frame, patch.object(
            menu_language_helpers,
            "capture_wpeframework_journal_cursor",
            return_value="test cursor",
        ) as capture_cursor, patch.object(
            menu_language_helpers,
            "read_wpeframework_journal_since",
            side_effect=journals,
        ), patch.object(
            enabled_testcase,
            "report_testcase_result",
            side_effect=lambda name, passed, start_time: passed,
        ) as report_result, contextlib.redirect_stdout(output):
            result = enabled_testcase.run_test()

        self.assertTrue(result)
        self.assertEqual(
            capture_cursor.call_count,
            len(menu_language_helpers.MENU_LANGUAGES),
        )
        post_english_fixture.assert_called_once_with(
            "Device_Set_Menu_Language.yaml"
        )
        post_generated_frame.assert_has_calls(
            [
                call(
                    expected_frames[0],
                    "TV Set Menu Language Chinese (zho)",
                ),
                call(
                    expected_frames[2],
                    "TV Set Menu Language French (fra)",
                ),
                call(
                    expected_frames[3],
                    "TV Set Menu Language Spanish (spa)",
                ),
            ]
        )
        report_result.assert_called_once()
        self.assertIn("Chinese (zho): 0F 32 7A 68 6F", output.getvalue())
        self.assertIn("English (eng): 0F 32 65 6E 67", output.getvalue())
        self.assertIn("French (fra): 0F 32 66 72 61", output.getvalue())
        self.assertIn("Spanish (spa): 0F 32 73 70 61", output.getvalue())
        self.assertIn("Matched Source journal line:", output.getvalue())

    def test_does_not_accept_a_different_language_frame(self):
        expected_chinese = menu_language_helpers.menu_language_frame("zho")
        english_journal = "Received CEC Frame: : 0F 32 65 6E 67"
        output = io.StringIO()

        with patch.object(
            menu_language_helpers,
            "read_wpeframework_journal_since",
            return_value=english_journal,
        ), patch.object(
            menu_language_helpers.time,
            "monotonic",
            side_effect=(0.0, menu_language_helpers.FRAME_TIMEOUT_SECONDS),
        ), contextlib.redirect_stdout(output):
            result = menu_language_helpers.wait_for_menu_language_frame(
                "test timestamp",
                expected_chinese,
                "Chinese",
                "zho",
            )

        self.assertFalse(result)
        self.assertIn("expected frame=0F 32 7A 68 6F", output.getvalue())

    def test_retries_after_a_temporary_journal_read_failure(self):
        expected_chinese = menu_language_helpers.menu_language_frame("zho")
        journal = "Received CEC Frame: : 0F 32 7A 68 6F"
        output = io.StringIO()

        with patch.object(
            menu_language_helpers,
            "read_wpeframework_journal_since",
            side_effect=(None, journal),
        ) as read_journal, patch.object(
            menu_language_helpers.time,
            "monotonic",
            side_effect=(0.0, 0.0),
        ), patch.object(
            menu_language_helpers.time,
            "sleep",
        ) as sleep, contextlib.redirect_stdout(output):
            result = menu_language_helpers.wait_for_menu_language_frame(
                "test timestamp",
                expected_chinese,
                "Chinese",
                "zho",
            )

        self.assertTrue(result)
        self.assertEqual(
            read_journal.call_args_list,
            [
                call("test timestamp"),
                call("test timestamp", log_errors=False),
            ],
        )
        sleep.assert_called_once_with(menu_language_helpers.POLL_INTERVAL_SECONDS)

    def test_does_not_post_when_journal_marker_is_unavailable(self):
        output = io.StringIO()
        with patch.object(
            menu_language_helpers,
            "capture_wpeframework_journal_cursor",
            return_value=None,
        ), patch.object(
            menu_language_helpers,
            "post_cec_frame",
        ) as post_frame, contextlib.redirect_stdout(output):
            result = menu_language_helpers.post_menu_language("Chinese", "zho")

        self.assertIsNone(result)
        post_frame.assert_not_called()
        self.assertIn(
            "Could not mark the WPEFramework journal before posting",
            output.getvalue(),
        )

    def test_disabled_case_posts_all_languages_and_restores_state(self):
        posted_frames = [
            ("test cursor", menu_language_helpers.menu_language_frame(code))
            for _, code in menu_language_helpers.MENU_LANGUAGES
        ]
        output = io.StringIO()

        with patch.object(
            disabled_testcase,
            "get_enabled_state",
            side_effect=(True, False, False),
        ), patch.object(
            disabled_testcase,
            "set_cec_enabled_and_verify",
            return_value=True,
        ) as set_enabled, patch.object(
            disabled_testcase,
            "capture_wpeframework_journal_cursor",
            return_value="test cursor",
        ) as capture_cursor, patch.object(
            disabled_testcase,
            "post_menu_language",
            side_effect=posted_frames,
        ) as post_language, patch.object(
            disabled_testcase,
            "wait_for_no_source_cec_frames",
            return_value=True,
        ) as verify_no_frames, patch.object(
            disabled_testcase,
            "report_testcase_result",
            side_effect=lambda name, passed, start_time: passed,
        ) as report_result, contextlib.redirect_stdout(output):
            result = disabled_testcase.run_test()

        self.assertTrue(result)
        self.assertEqual(post_language.call_count, len(posted_frames))
        capture_cursor.assert_called_once_with()
        post_language.assert_has_calls(
            [
                call(name, code, journal_since="test cursor")
                for name, code in menu_language_helpers.MENU_LANGUAGES
            ]
        )
        verify_no_frames.assert_called_once_with(ANY, 1)
        set_enabled.assert_has_calls([call(False), call(True)])
        report_result.assert_called_once()
        self.assertIn(
            "Confirmed CEC remains disabled after all language broadcasts.",
            output.getvalue(),
        )

    def test_disabled_case_does_not_post_without_journal_marker(self):
        output = io.StringIO()

        with patch.object(
            disabled_testcase,
            "get_enabled_state",
            side_effect=(True, False, False),
        ), patch.object(
            disabled_testcase,
            "set_cec_enabled_and_verify",
            return_value=True,
        ), patch.object(
            disabled_testcase,
            "capture_wpeframework_journal_cursor",
            return_value=None,
        ) as capture_cursor, patch.object(
            disabled_testcase,
            "post_menu_language",
        ) as post_language, patch.object(
            disabled_testcase,
            "report_testcase_result",
            side_effect=lambda _name, passed, _start_time: passed,
        ), contextlib.redirect_stdout(output):
            result = disabled_testcase.run_test()

        self.assertFalse(result)
        capture_cursor.assert_called_once_with()
        post_language.assert_not_called()

    def test_disabled_observation_passes_when_no_source_frame_is_logged(self):
        output = io.StringIO()

        with patch.object(
            menu_language_helpers,
            "read_wpeframework_journal_since",
            return_value="",
        ) as read_journal, patch.object(
            menu_language_helpers.time,
            "sleep",
        ) as sleep, contextlib.redirect_stdout(output):
            result = menu_language_helpers.wait_for_no_source_cec_frames(
                "test timestamp",
                1,
            )

        self.assertTrue(result)
        sleep.assert_called_once_with(1)
        read_journal.assert_called_once_with("test timestamp")
        self.assertIn(
            "No Source CEC receive frames were logged",
            output.getvalue(),
        )

    def test_disabled_observation_fails_when_source_receives_a_frame(self):
        output = io.StringIO()
        journal = (
            "[HdmiCecSourceImplementation.cpp:123] Received CEC Frame: : "
            "0F 32 7A 68 6F"
        )

        with patch.object(
            menu_language_helpers,
            "read_wpeframework_journal_since",
            return_value=journal,
        ), patch.object(
            menu_language_helpers.time,
            "sleep",
        ), contextlib.redirect_stdout(output):
            result = menu_language_helpers.wait_for_no_source_cec_frames(
                "test timestamp",
                1,
            )

        self.assertFalse(result)
        self.assertIn(
            "The Source received a CEC frame while CEC was disabled",
            output.getvalue(),
        )


if __name__ == "__main__":
    unittest.main()
