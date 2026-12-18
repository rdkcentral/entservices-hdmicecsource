import contextlib
import io
import unittest

from utils import receive_jsonrpc_event


class EventNotificationLoggingTests(unittest.TestCase):
    def test_receive_jsonrpc_event_logs_full_notification(self):
        notification = {
            "jsonrpc": "2.0",
            "method": "ID_onDeviceAdded.onDeviceAdded",
            "params": {"logicalAddress": 4},
        }

        class FakeConnection:
            def wait_for_event(self, event_name, predicate, timeout):
                self.event_name = event_name
                self.timeout = timeout
                self.notification_matches = predicate(notification)
                return notification

        connection = FakeConnection()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            received, error = receive_jsonrpc_event(
                connection,
                "onDeviceAdded",
                "ID_onDeviceAdded",
                timeout=8,
            )

        self.assertIsNone(error)
        self.assertEqual(received, notification)
        self.assertEqual(connection.event_name, "onDeviceAdded")
        self.assertEqual(connection.timeout, 8)
        self.assertTrue(connection.notification_matches)
        self.assertIn(
            "Received WebSocket event notification for onDeviceAdded:",
            output.getvalue(),
        )
        self.assertIn('"logicalAddress": 4', output.getvalue())


if __name__ == "__main__":
    unittest.main()
