import contextlib
import io
import unittest
from unittest.mock import patch

from Testcases import TCID25_CEC_Disable_Reenable_CEC_Version_Flow as tcid25


class CECVersionDisableFlowTests(unittest.TestCase):
    def test_disabled_request_is_observed_for_five_seconds(self):
        output = io.StringIO()
        with patch.object(
            tcid25.time,
            "monotonic",
            side_effect=[100, 101, 102, 103, 104, 105],
        ) as monotonic, patch.object(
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
        self.assertEqual(monotonic.call_count, 6)
        self.assertEqual(sleep.call_count, 4)
        self.assertEqual(read_journal.call_count, 5)
        self.assertIn("ignored Get CEC Version while CEC was disabled", output.getvalue())


if __name__ == "__main__":
    unittest.main()
