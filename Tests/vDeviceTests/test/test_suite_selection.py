import contextlib
import io
import unittest
from unittest import mock

import SuiteManager


class SuiteSelectionTests(unittest.TestCase):
    suite_name = "hdmicecsource"

    def test_testcase_ids_resolve_to_modules_in_requested_order(self):
        selected = SuiteManager.resolve_selected_tests(
            self.suite_name,
            ["TCID09", "TCID12"],
        )

        self.assertEqual(
            selected,
            [
                "TCID09_Perform_OTP_Action",
                "TCID12_Perform_OTP_Action_CEC_Disabled",
            ],
        )

    def test_full_module_name_remains_supported(self):
        selected = SuiteManager.resolve_selected_tests(
            self.suite_name,
            ["TCID09_Perform_OTP_Action"],
        )

        self.assertEqual(selected, ["TCID09_Perform_OTP_Action"])

    def test_unknown_testcase_id_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unknown test 'TCID99'"):
            SuiteManager.resolve_selected_tests(self.suite_name, ["TCID99"])

    def test_plural_cli_option_passes_all_selected_ids(self):
        with mock.patch.object(
            SuiteManager, "run_suite", return_value=True
        ) as run_suite, contextlib.redirect_stdout(io.StringIO()):
            status = SuiteManager.main(
                ["hdmicecsource", "--tests", "TCID09", "TCID12"]
            )

        self.assertEqual(status, 0)
        run_suite.assert_called_once_with(
            self.suite_name,
            ["TCID09", "TCID12"],
        )

    def test_singular_cli_option_accepts_a_testcase_id(self):
        with mock.patch.object(
            SuiteManager, "run_suite", return_value=True
        ) as run_suite, contextlib.redirect_stdout(io.StringIO()):
            status = SuiteManager.main(["hdmicecsource", "--test", "TCID09"])

        self.assertEqual(status, 0)
        run_suite.assert_called_once_with(self.suite_name, ["TCID09"])

    def test_repeated_singular_option_remains_supported(self):
        with mock.patch.object(
            SuiteManager, "run_suite", return_value=True
        ) as run_suite, contextlib.redirect_stdout(io.StringIO()):
            status = SuiteManager.main(
                [
                    "hdmicecsource",
                    "--test",
                    "TCID09",
                    "--test",
                    "TCID12",
                ]
            )

        self.assertEqual(status, 0)
        run_suite.assert_called_once_with(
            self.suite_name,
            ["TCID09", "TCID12"],
        )


if __name__ == "__main__":
    unittest.main()
