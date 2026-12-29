import contextlib
import io
import os
import unittest
from unittest.mock import call, patch

from helpers import source_vdevice_helpers
import utils


class SourceVDeviceHelpersTests(unittest.TestCase):
    def test_uses_current_boot_history_when_allocation_log_is_older(self):
        boot_journal = (
            "Entered getLogicalAddress\n"
            "logical address obtained is 1 , saved logical address is 1"
        )
        output = io.StringIO()

        with patch.dict(
            os.environ,
            {source_vdevice_helpers.SOURCE_LOGICAL_ADDRESS_ENV: ""},
        ), patch.object(
            source_vdevice_helpers,
            "read_wpeframework_journal_since",
            side_effect=("", boot_journal),
        ) as read_journal, contextlib.redirect_stdout(output):
            address = source_vdevice_helpers.get_source_logical_address()

        self.assertEqual(address, 1)
        self.assertEqual(read_journal.call_count, 2)
        self.assertEqual(read_journal.call_args_list[1], call("boot"))
        self.assertIn("checking this boot's journal history", output.getvalue())

    def test_rejects_an_unregistered_address_instead_of_reporting_no_log(self):
        journal = (
            "Entered getLogicalAddress\n"
            "logical address obtained is 15 , saved logical address is 15"
        )
        output = io.StringIO()

        with patch.dict(
            os.environ,
            {source_vdevice_helpers.SOURCE_LOGICAL_ADDRESS_ENV: ""},
        ), patch.object(
            source_vdevice_helpers,
            "read_wpeframework_journal_since",
            return_value=journal,
        ) as read_journal, contextlib.redirect_stdout(output):
            address = source_vdevice_helpers.get_source_logical_address()

        self.assertIsNone(address)
        read_journal.assert_called_once()
        self.assertIn("reports 15", output.getvalue())
        self.assertNotIn("no 'logical address obtained' log", output.getvalue())

    def test_does_not_reuse_an_old_address_after_a_failed_recent_lookup(self):
        recent_journal = (
            "logical address obtained is 1 , saved logical address is 1\n"
            "Entered getLogicalAddress\n"
            "CEC exception caught from getLogicalAddress"
        )
        output = io.StringIO()

        with patch.dict(
            os.environ,
            {source_vdevice_helpers.SOURCE_LOGICAL_ADDRESS_ENV: ""},
        ), patch.object(
            source_vdevice_helpers,
            "read_wpeframework_journal_since",
            return_value=recent_journal,
        ) as read_journal, contextlib.redirect_stdout(output):
            address = source_vdevice_helpers.get_source_logical_address()

        self.assertIsNone(address)
        read_journal.assert_called_once()
        self.assertIn("most recent getLogicalAddress attempt", output.getvalue())

    def test_boot_history_query_uses_journalctl_current_boot_filter(self):
        completed = utils.subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="",
            stderr="",
        )

        with patch.object(
            utils,
            "should_use_ssh_target",
            return_value=False,
        ), patch.object(
            utils.subprocess,
            "run",
            return_value=completed,
        ) as run:
            journal = utils.read_wpeframework_journal_since("boot")

        self.assertEqual(journal, "")
        self.assertEqual(
            run.call_args[0][0],
            [
                "journalctl",
                "--unit",
                "wpeframework.service",
                "--no-pager",
                "--output=json",
                "--boot",
            ],
        )


if __name__ == "__main__":
    unittest.main()
