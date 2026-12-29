import json
import subprocess
import unittest
from unittest import mock

import utils


class RemoteJournalAccessTests(unittest.TestCase):
    def test_local_cursor_captures_and_reads_the_wpeframework_unit(self):
        entry = json.dumps({"MESSAGE": "CEC frame", "_PID": "42"})
        run = mock.Mock(
            side_effect=[
                subprocess.CompletedProcess(
                    ["journalctl"],
                    0,
                    stdout="-- cursor: local-cursor\n",
                    stderr="",
                ),
                subprocess.CompletedProcess(
                    ["journalctl"],
                    0,
                    stdout=entry + "\n",
                    stderr="",
                ),
            ]
        )
        with mock.patch.object(
            utils,
            "should_use_ssh_target",
            return_value=False,
        ), mock.patch.object(utils.subprocess, "run", run):
            cursor = utils.capture_wpeframework_journal_cursor()
            journal = utils.read_wpeframework_journal_since(cursor)

        self.assertEqual(cursor, utils.JournalCursor("local-cursor"))
        self.assertEqual(journal, "CEC frame\n")
        self.assertEqual(
            run.call_args_list[0].args[0],
            [
                "journalctl",
                "--unit",
                utils.WPEFRAMEWORK_JOURNAL_UNIT,
                "-n",
                "0",
                "--show-cursor",
                "--no-pager",
                "-o",
                "cat",
            ],
        )
        self.assertEqual(
            run.call_args_list[1].args[0],
            [
                "journalctl",
                "--unit",
                "wpeframework.service",
                "--no-pager",
                "--output=json",
                "--after-cursor",
                "local-cursor",
            ],
        )

    def test_remote_cursor_uses_shared_ssh_target(self):
        target = utils.SshTarget("127.0.0.1", "root", 1124)
        ssh = mock.Mock(
            return_value=subprocess.CompletedProcess(
                ["ssh"],
                0,
                stdout=b"-- cursor: s=journal-cursor\n",
                stderr=b"",
            )
        )
        with mock.patch.object(
            utils,
            "should_use_ssh_target",
            return_value=True,
        ), mock.patch.object(
            utils,
            "get_ssh_target",
            return_value=target,
        ), mock.patch.object(
            utils,
            "run_ssh_command",
            ssh,
        ):
            cursor = utils.capture_wpeframework_journal_cursor()

        self.assertEqual(
            cursor,
            utils.JournalCursor("s=journal-cursor", target),
        )
        self.assertEqual(
            ssh.call_args.args,
            (
                target,
                "journalctl --unit wpeframework.service -n 0 "
                "--show-cursor --no-pager -o cat",
            ),
        )

    def test_remote_cursor_retries_once_after_timeout(self):
        target = utils.SshTarget("127.0.0.1", "root", 1124)
        ssh = mock.Mock(
            side_effect=[
                subprocess.TimeoutExpired(
                    cmd=["ssh"],
                    timeout=utils.JOURNAL_SSH_TIMEOUT_SECONDS,
                ),
                subprocess.CompletedProcess(
                    ["ssh"],
                    0,
                    stdout=b"-- cursor: s=journal-cursor\n",
                    stderr=b"",
                ),
            ]
        )
        with mock.patch.object(
            utils,
            "should_use_ssh_target",
            return_value=True,
        ), mock.patch.object(
            utils,
            "get_ssh_target",
            return_value=target,
        ), mock.patch.object(
            utils,
            "run_ssh_command",
            ssh,
        ), mock.patch.object(utils, "log_warning") as log_warning, mock.patch.object(
            utils.time,
            "sleep",
        ) as sleep:
            cursor = utils.capture_wpeframework_journal_cursor()

        self.assertEqual(
            cursor,
            utils.JournalCursor("s=journal-cursor", target),
        )
        self.assertEqual(ssh.call_count, 2)
        self.assertEqual(
            [call.kwargs["timeout"] for call in ssh.call_args_list],
            [
                utils.JOURNAL_SSH_TIMEOUT_SECONDS,
                utils.JOURNAL_SSH_RETRY_TIMEOUT_SECONDS,
            ],
        )
        self.assertGreater(
            utils.JOURNAL_SSH_RETRY_TIMEOUT_SECONDS,
            utils.JOURNAL_SSH_TIMEOUT_SECONDS,
        )
        log_warning.assert_called_once()
        sleep.assert_called_once_with(utils.JOURNAL_SSH_RETRY_DELAY_SECONDS)

    def test_remote_cursor_read_filters_to_wpeframework_unit(self):
        target = utils.SshTarget("127.0.0.1", "root", 1124)
        cursor = utils.JournalCursor(
            "s=abc;i=123;b=def;m=456;t=789;x=012",
            target,
        )
        entry = json.dumps({"MESSAGE": "CEC frame", "_PID": "42"}).encode()
        ssh = mock.Mock(
            return_value=subprocess.CompletedProcess(
                ["ssh"],
                0,
                stdout=entry + b"\n",
                stderr=b"",
            )
        )

        with mock.patch.object(utils, "run_ssh_command", ssh):
            journal = utils.read_wpeframework_journal_since(cursor)

        self.assertEqual(journal, "CEC frame\n")
        self.assertEqual(
            ssh.call_args.args,
            (
                target,
                "journalctl --unit wpeframework.service --no-pager "
                "--output=json --after-cursor "
                "'s=abc;i=123;b=def;m=456;t=789;x=012'",
            ),
        )
        self.assertEqual(
            ssh.call_args.kwargs["timeout"],
            utils.JOURNAL_SSH_TIMEOUT_SECONDS,
        )

    def test_remote_cursor_read_retries_once_after_timeout(self):
        target = utils.SshTarget("127.0.0.1", "root", 1124)
        cursor = utils.JournalCursor("s=journal-cursor", target)
        entry = json.dumps({"MESSAGE": "CEC frame", "_PID": "42"}).encode()
        ssh = mock.Mock(
            side_effect=[
                subprocess.TimeoutExpired(
                    cmd=["ssh"],
                    timeout=utils.JOURNAL_SSH_TIMEOUT_SECONDS,
                ),
                subprocess.CompletedProcess(
                    ["ssh"],
                    0,
                    stdout=entry + b"\n",
                    stderr=b"",
                ),
            ]
        )

        with mock.patch.object(
            utils,
            "run_ssh_command",
            ssh,
        ), mock.patch.object(utils, "log_warning") as log_warning, mock.patch.object(
            utils.time,
            "sleep",
        ) as sleep:
            journal = utils.read_wpeframework_journal_since(cursor)

        self.assertEqual(journal, "CEC frame\n")
        self.assertEqual(ssh.call_count, 2)
        self.assertEqual(
            [call.kwargs["timeout"] for call in ssh.call_args_list],
            [
                utils.JOURNAL_SSH_TIMEOUT_SECONDS,
                utils.JOURNAL_SSH_RETRY_TIMEOUT_SECONDS,
            ],
        )
        log_warning.assert_called_once()
        sleep.assert_called_once_with(utils.JOURNAL_SSH_RETRY_DELAY_SECONDS)

    def test_remote_timestamp_is_converted_to_utc_and_unit_filtered(self):
        target = utils.SshTarget("127.0.0.1", "root", 1124)
        entry = json.dumps({"MESSAGE": "CEC frame", "_PID": "42"}).encode()
        ssh = mock.Mock(
            return_value=subprocess.CompletedProcess(
                ["ssh"],
                0,
                stdout=entry + b"\n",
                stderr=b"",
            )
        )
        with mock.patch.object(
            utils,
            "should_use_ssh_target",
            return_value=True,
        ), mock.patch.object(
            utils,
            "get_ssh_target",
            return_value=target,
        ), mock.patch.object(
            utils,
            "run_ssh_command",
            ssh,
        ):
            journal = utils.read_wpeframework_journal_since(
                "2026-12-18T05:45:16.377697+00:00"
            )

        self.assertEqual(journal, "CEC frame\n")
        self.assertIn(
            "journalctl --unit wpeframework.service --no-pager "
            "--output=json --since '2026-12-18 05:45:16.377697 UTC'",
            ssh.call_args.args[1],
        )

    def test_unavailable_cursor_can_remain_diagnostic_only(self):
        with mock.patch.object(
            utils,
            "should_use_ssh_target",
            return_value=True,
        ), mock.patch.object(
            utils,
            "get_ssh_target",
            side_effect=ValueError("invalid SSH host"),
        ), mock.patch.object(utils, "log_error") as log_error:
            cursor = utils.capture_wpeframework_journal_cursor(
                log_errors=False
            )

        self.assertIsNone(cursor)
        log_error.assert_not_called()


if __name__ == "__main__":
    unittest.main()
