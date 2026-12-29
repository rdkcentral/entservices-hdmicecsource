import contextlib
import io
import json
import unittest
from unittest.mock import patch

from Testcases import TCID01_Send_Standby_Message as tcid01


class TCID01StandbyMessageTests(unittest.TestCase):
    def _run_with_journal(self, journal, monotonic_values):
        response = {
            "jsonrpc": "2.0",
            "id": 42,
            "result": {"success": True},
        }
        output = io.StringIO()

        with patch.object(tcid01, "get_enabled_state", return_value=True):
            with patch.object(
                tcid01,
                "send_curl_command",
                return_value=json.dumps(response),
            ):
                with patch.object(
                    tcid01,
                    "capture_wpeframework_journal_cursor",
                    return_value="test cursor",
                ):
                    with patch.object(
                        tcid01,
                        "read_wpeframework_journal_since",
                        return_value=journal,
                    ) as read_journal:
                        with patch.object(
                            tcid01.time,
                            "monotonic",
                            side_effect=monotonic_values,
                        ):
                            with patch.object(tcid01.time, "sleep"):
                                with contextlib.redirect_stdout(output):
                                    passed = tcid01._send_and_verify_standby()

        return passed, output.getvalue(), read_journal

    def test_missing_transmission_log_warns_but_passes(self):
        passed, output, read_journal = self._run_with_journal("", [0, 1])

        self.assertTrue(passed)
        self.assertIn("sendStandbyMessage returned success=true", output)
        self.assertIn("Standby transmission log not seen", output)
        read_journal.assert_called()
        self.assertFalse(read_journal.call_args.kwargs["log_errors"])

    def test_transmission_log_is_displayed_when_present(self):
        standby_log = (
            "[HdmiCecSource]Recording Device 1 to Broadcast/Unregistered : "
            "opcode: Stand by :1F 36"
        )
        passed, output, _ = self._run_with_journal(standby_log, [0])

        self.assertTrue(passed)
        self.assertIn(f"✔ Observed CEC transmission: {standby_log}", output)

    def test_unavailable_journal_warns_but_passes(self):
        passed, output, _ = self._run_with_journal(None, [0])

        self.assertTrue(passed)
        self.assertIn("journal could not be read", output)


if __name__ == "__main__":
    unittest.main()
