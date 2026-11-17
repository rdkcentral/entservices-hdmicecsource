import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import utils


class VComponentCommandTests(unittest.TestCase):
    def test_post_omits_curl_debug_and_returns_concise_transport_error(self):
        error = "curl: (56) Recv failure: Connection was aborted"
        result = CompletedProcess(
            ["curl"],
            56,
            stdout="\n000",
            stderr=error + "\n",
        )
        output = io.StringIO()

        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory) / "fixture.yaml"
            fixture.write_text("command: test\n", encoding="utf-8")
            with patch.object(
                utils.subprocess,
                "run",
                return_value=result,
            ) as run, contextlib.redirect_stdout(output):
                http_code, body = utils.send_vcomponent_command(str(fixture))

        self.assertEqual(http_code, 0)
        self.assertEqual(body, error)
        command = run.call_args.args[0]
        self.assertNotIn("-vv", command)
        self.assertNotIn("-v", command)
        self.assertEqual(output.getvalue(), "")

    def test_fixture_post_logs_functional_failure_without_curl_trace(self):
        error = "curl: (56) Recv failure: Connection was aborted"
        output = io.StringIO()

        with patch.object(
            utils,
            "send_vcomponent_command",
            return_value=(0, error),
        ), contextlib.redirect_stdout(output):
            posted = utils.post_hdmicec_fixture("fixture.yaml")

        self.assertFalse(posted)
        self.assertIn(
            "vComponent POST fixture.yaml: HTTP 0  " + error,
            output.getvalue(),
        )
        self.assertNotIn("Trying 127.0.0.1", output.getvalue())


if __name__ == "__main__":
    unittest.main()
