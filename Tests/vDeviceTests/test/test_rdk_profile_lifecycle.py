import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import SuiteManager


class RdkProfileLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        self.device_properties = self.root / "device.properties"
        self.profile_script = self.root / "RDKProfile.sh"
        self.profile_script.write_text("# test script\n", encoding="utf-8")

    def _run_suite(self, script_result=0, suite_result=True):
        def run_profile_script(command, **kwargs):
            self.assertEqual(
                command,
                ["sh", str(self.profile_script), "STB"],
            )
            self.device_properties.write_bytes(b"RDK_PROFILE=STB\n")
            return subprocess.CompletedProcess(
                command,
                script_result,
                stdout="RDK_PROFILE set to STB\n",
                stderr="profile setup failed" if script_result else "",
            )

        with mock.patch.object(
            SuiteManager, "DEVICE_PROPERTIES_PATH", self.device_properties
        ), mock.patch.object(
            SuiteManager, "RDK_PROFILE_SCRIPT", self.profile_script
        ), mock.patch.object(
            SuiteManager.subprocess, "run", side_effect=run_profile_script
        ), mock.patch.object(
            SuiteManager, "load_test_cases", return_value=("banner", [])
        ), mock.patch.object(
            SuiteManager, "run_loaded_suite", return_value=suite_result
        ) as run_loaded_suite, contextlib.redirect_stdout(io.StringIO()):
            result = SuiteManager.run_suite(
                "hdmicecsource",
                ["TCID09", "TCID12"],
            )

        return result, run_loaded_suite

    def test_bundled_profile_script_uses_unix_line_endings(self):
        script = SuiteManager.RDK_PROFILE_SCRIPT.read_bytes()

        self.assertIn(b"#!/bin/sh\n", script)
        self.assertNotIn(b"\r", script)

    def test_restores_existing_properties_after_suite_failure(self):
        original = b"DEVICE_TYPE=STB\nRDK_PROFILE=TV\n"
        self.device_properties.write_bytes(original)

        result, run_loaded_suite = self._run_suite(suite_result=False)

        self.assertFalse(result)
        self.assertEqual(self.device_properties.read_bytes(), original)
        run_loaded_suite.assert_called_once()

    def test_removes_profile_file_created_for_suite(self):
        result, _ = self._run_suite()

        self.assertTrue(result)
        self.assertFalse(self.device_properties.exists())

    def test_profile_setup_failure_restores_state_and_skips_tests(self):
        original = b"RDK_PROFILE=TV\n"
        self.device_properties.write_bytes(original)

        result, run_loaded_suite = self._run_suite(script_result=1)

        self.assertFalse(result)
        self.assertEqual(self.device_properties.read_bytes(), original)
        run_loaded_suite.assert_not_called()


if __name__ == "__main__":
    unittest.main()
