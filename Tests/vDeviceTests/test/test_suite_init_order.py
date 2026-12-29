import contextlib
import io
import os
import unittest
from unittest.mock import Mock, patch

import SuiteManager


class SuiteInitializationOrderTests(unittest.TestCase):
    def test_plugin_activation_precedes_suite_initialization(self):
        events = []

        def activate(_suite_name, activated):
            events.append("plugin-activation")
            activated.append("org.rdk.HdmiCecSource")
            return True, activated

        def initialize(_suite_name):
            events.append("initialization")
            return True

        def run_test():
            events.append("testcase")
            return True

        def deactivate(_callsigns):
            events.append("plugin-deactivation")
            return True

        with contextlib.ExitStack() as stack:
            stack.enter_context(
                patch.dict(os.environ, {"AUTO_ACTIVATE_PLUGINS": "1"})
            )
            stack.enter_context(
                patch.object(
                    SuiteManager, "reset_middleware_response_log_cache"
                )
            )
            stack.enter_context(
                patch.object(
                    SuiteManager,
                    "activate_test_plugins",
                    side_effect=activate,
                )
            )
            stack.enter_context(
                patch.object(
                    SuiteManager, "run_suite_init", side_effect=initialize
                )
            )
            stack.enter_context(
                patch.object(
                    SuiteManager,
                    "deactivate_test_plugins",
                    side_effect=deactivate,
                )
            )
            stack.enter_context(patch.object(SuiteManager.time, "sleep"))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            succeeded = SuiteManager.run_loaded_suite(
                "hdmicecsource",
                "per_test",
                "test suite",
                [("test_case", run_test)],
            )

        self.assertTrue(succeeded)
        self.assertEqual(
            events,
            [
                "plugin-activation",
                "initialization",
                "testcase",
                "plugin-deactivation",
            ],
        )

    def test_keyboard_interrupt_during_plugin_wait_still_deactivates_plugin(self):
        deactivated = []
        run_test = Mock(return_value=True)

        with contextlib.ExitStack() as stack:
            stack.enter_context(
                patch.dict(os.environ, {"AUTO_ACTIVATE_PLUGINS": "1"})
            )
            stack.enter_context(
                patch.object(
                    SuiteManager, "reset_middleware_response_log_cache"
                )
            )
            stack.enter_context(
                patch.object(SuiteManager, "activate_plugin", return_value=True)
            )
            stack.enter_context(
                patch.object(
                    SuiteManager,
                    "deactivate_test_plugins",
                    side_effect=lambda callsigns: (
                        deactivated.extend(callsigns) or True
                    ),
                )
            )
            stack.enter_context(
                patch.object(SuiteManager, "run_suite_init", return_value=True)
            )
            stack.enter_context(
                patch.object(SuiteManager.time, "sleep", side_effect=KeyboardInterrupt)
            )
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))

            with self.assertRaises(KeyboardInterrupt):
                SuiteManager.run_loaded_suite(
                    "hdmicecsource",
                    "per_test",
                    "test suite",
                    [("test_case", run_test)],
                )

        self.assertEqual(deactivated, ["org.rdk.HdmiCecSource"])
        run_test.assert_not_called()

    def test_failed_suite_initialization_stops_testcase(self):
        activate = Mock(return_value=(True, ["org.rdk.HdmiCecSource"]))
        initialize = Mock(return_value=False)
        run_test = Mock(return_value=True)

        with contextlib.ExitStack() as stack:
            stack.enter_context(
                patch.dict(os.environ, {"AUTO_ACTIVATE_PLUGINS": "1"})
            )
            stack.enter_context(
                patch.object(
                    SuiteManager, "reset_middleware_response_log_cache"
                )
            )
            stack.enter_context(
                patch.object(SuiteManager, "activate_test_plugins", activate)
            )
            stack.enter_context(
                patch.object(SuiteManager, "run_suite_init", initialize)
            )
            stack.enter_context(
                patch.object(SuiteManager, "deactivate_test_plugins")
            )
            stack.enter_context(patch.object(SuiteManager.time, "sleep"))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            succeeded = SuiteManager.run_loaded_suite(
                "hdmicecsource",
                "per_test",
                "test suite",
                [("test_case", run_test)],
            )

        self.assertFalse(succeeded)
        activate.assert_called_once_with("hdmicecsource", [])
        initialize.assert_called_once_with("hdmicecsource")
        run_test.assert_not_called()


if __name__ == "__main__":
    unittest.main()
