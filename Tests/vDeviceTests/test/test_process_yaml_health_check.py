import contextlib
import io
import unittest
from unittest.mock import patch

from Testcases import TCID26_Process_Yaml_Health_Check as tcid26


class ProcessYamlHealthCheckTests(unittest.TestCase):
    def test_cec_version_fixture_reports_the_decoded_version(self):
        journal = "\n".join(
            (
                "[HdmiCecSourceImplementation.cpp:121] "
                "Received CEC Frame: : 40 9E 05",
                "[HdmiCecSourceImplementation.cpp:175] "
                "Command: CECVersion Version : 1.4",
            )
        )
        output = io.StringIO()

        with patch.object(
            tcid26,
            "read_wpeframework_journal_since",
            return_value=journal,
        ), contextlib.redirect_stdout(output):
            tcid26._log_fixture_activity(
                "Process_CEC_Version.yaml",
                "2026-12-17T00:00:00+00:00",
            )

        logged = output.getvalue()
        self.assertIn("Source received CEC version 1.4", logged)
        self.assertIn("Received CEC Frame: : 40 9E 05", logged)
        self.assertIn("Command: CECVersion Version : 1.4", logged)


if __name__ == "__main__":
    unittest.main()
