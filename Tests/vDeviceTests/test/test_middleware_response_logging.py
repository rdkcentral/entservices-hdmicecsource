import contextlib
import io
import json
import unittest
from unittest.mock import patch

import HdmiCECSource_Curl as HdmiCecSourceApis
import utils


class MiddlewareResponseLoggingTests(unittest.TestCase):
    def setUp(self):
        utils.reset_middleware_response_log_cache()

    def _run_command(self, command, response):
        completed = utils.subprocess.CompletedProcess(
            command,
            0,
            stdout=json.dumps(response),
            stderr="",
        )
        output = io.StringIO()
        with patch.object(utils.subprocess, "run", return_value=completed):
            with contextlib.redirect_stdout(output):
                result = utils.send_curl_command(command)
        return result, output.getvalue()

    def test_getter_response_is_pretty_printed_and_duplicate_poll_is_summarized(self):
        response = {
            "jsonrpc": "2.0",
            "id": 42,
            "result": {
                "success": True,
                "numberofdevices": 0,
                "deviceList": [],
            },
        }
        repeated_response = dict(response)
        repeated_response["id"] = 43

        raw_response, first_output = self._run_command(
            HdmiCecSourceApis.get_device_list,
            response,
        )
        _, repeated_output = self._run_command(
            HdmiCecSourceApis.get_device_list,
            repeated_response,
        )

        self.assertEqual(raw_response, json.dumps(response))
        self.assertIn("Middleware response: getDeviceList", first_output)
        self.assertIn('"deviceList": []', first_output)
        json_line = next(
            line for line in first_output.splitlines() if line.startswith("{")
        )
        self.assertEqual(json.loads(json_line), response)
        self.assertIn("identical polling response suppressed", repeated_output)
        self.assertNotIn('"deviceList": []', repeated_output)

    def test_action_response_resets_getter_poll_suppression(self):
        device_list_response = {
            "jsonrpc": "2.0",
            "id": 42,
            "result": {
                "success": True,
                "numberofdevices": 0,
                "deviceList": [],
            },
        }
        action_response = {
            "jsonrpc": "2.0",
            "id": 42,
            "result": {"success": True},
        }

        _, first_output = self._run_command(
            HdmiCecSourceApis.get_device_list,
            device_list_response,
        )
        _, action_output = self._run_command(
            HdmiCecSourceApis.set_enabled_false,
            action_response,
        )
        _, next_output = self._run_command(
            HdmiCecSourceApis.get_device_list,
            device_list_response,
        )

        self.assertIn('"deviceList": []', first_output)
        self.assertIn(
            'Middleware response: setEnabled params={"enabled":false}',
            action_output,
        )
        self.assertIn('"deviceList": []', next_output)

    def test_action_responses_are_logged_each_time(self):
        response = {
            "jsonrpc": "2.0",
            "id": 42,
            "result": {"success": True},
        }

        _, first_output = self._run_command(
            HdmiCecSourceApis.send_standby_message,
            response,
        )
        _, second_output = self._run_command(
            HdmiCecSourceApis.send_standby_message,
            response,
        )

        self.assertIn("Middleware response: sendStandbyMessage", first_output)
        self.assertIn("Middleware response: sendStandbyMessage", second_output)

    def test_failed_getter_responses_are_not_suppressed(self):
        response = {
            "jsonrpc": "2.0",
            "id": 42,
            "result": {"success": False},
        }

        _, first_output = self._run_command(
            HdmiCecSourceApis.get_device_list,
            response,
        )
        _, second_output = self._run_command(
            HdmiCecSourceApis.get_device_list,
            response,
        )

        self.assertIn('"success": false', first_output)
        self.assertIn('"success": false', second_output)
        self.assertNotIn("identical polling response suppressed", second_output)


if __name__ == "__main__":
    unittest.main()
