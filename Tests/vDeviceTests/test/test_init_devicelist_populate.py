import contextlib
import io
import unittest
from unittest.mock import patch

import Init_Devicelist_Populate as initialization


class InitDevicelistPopulateTests(unittest.TestCase):
    def test_cec_enabled_state_is_accepted_without_toggle(self):
        output = io.StringIO()
        with patch.object(
            initialization,
            "_set_enabled_true",
            return_value=True,
        ), patch.object(
            initialization,
            "_get_enabled_state",
            return_value=True,
        ), patch.object(
            initialization,
            "_set_enabled_false",
        ) as disable, patch.object(
            initialization.time,
            "sleep",
        ) as sleep, contextlib.redirect_stdout(output):
            result = initialization._ensure_cec_enabled()

        self.assertTrue(result)
        disable.assert_not_called()
        sleep.assert_not_called()
        self.assertIn("HdmiCecSource enabled=True", output.getvalue())

    def test_cec_disabled_state_is_retried_with_toggle(self):
        output = io.StringIO()
        with patch.object(
            initialization,
            "_set_enabled_true",
            return_value=True,
        ) as enable, patch.object(
            initialization,
            "_get_enabled_state",
            side_effect=(False, True),
        ), patch.object(
            initialization,
            "_set_enabled_false",
            return_value=True,
        ) as disable, patch.object(
            initialization.time,
            "sleep",
        ) as sleep, contextlib.redirect_stdout(output):
            result = initialization._ensure_cec_enabled()

        self.assertTrue(result)
        enable.assert_has_calls([unittest.mock.call(), unittest.mock.call()])
        disable.assert_called_once_with()
        sleep.assert_called_once_with(0.5)
        self.assertIn("retrying with an off/on toggle", output.getvalue())

    def test_init_fails_if_cec_remains_disabled_after_toggle(self):
        output = io.StringIO()
        with patch.object(
            initialization,
            "_set_enabled_true",
            return_value=True,
        ), patch.object(
            initialization,
            "_get_enabled_state",
            side_effect=(False, False),
        ), patch.object(
            initialization,
            "_set_enabled_false",
            return_value=True,
        ), patch.object(
            initialization.time,
            "sleep",
        ), contextlib.redirect_stdout(output):
            result = initialization._ensure_cec_enabled()

        self.assertFalse(result)
        self.assertIn("CEC remained disabled after the enable retry", output.getvalue())


if __name__ == "__main__":
    unittest.main()
