import contextlib
import io
import os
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
        ) as run_loaded_suite, mock.patch.object(
            SuiteManager,
            "_use_remote_profile_management",
            return_value=False,
        ), contextlib.redirect_stdout(io.StringIO()):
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

    def test_windows_host_selects_remote_profile_management(self):
        with mock.patch.object(SuiteManager.os, "name", "nt"), mock.patch.dict(
            os.environ,
            {},
            clear=True,
        ):
            self.assertTrue(SuiteManager._use_remote_profile_management())

    def test_posix_host_selects_local_or_remote_profile_management(self):
        with mock.patch.object(SuiteManager.os, "name", "posix"), mock.patch.dict(
            os.environ,
            {"TARGET_HOST": "127.0.0.1"},
            clear=True,
        ):
            self.assertFalse(SuiteManager._use_remote_profile_management())

        with mock.patch.object(SuiteManager.os, "name", "posix"), mock.patch.dict(
            os.environ,
            {
                "TARGET_HOST": "127.0.0.1",
                "RDK_PROFILE_SSH_PORT": "1124",
            },
            clear=True,
        ):
            self.assertTrue(SuiteManager._use_remote_profile_management())

    def test_remote_profile_setup_preserves_original_target_properties(self):
        capture_result = subprocess.CompletedProcess(
            ["ssh"],
            0,
            stdout=b"PRESENT 640\nRDK_PROFILE=TV\n",
            stderr=b"",
        )
        setup_result = subprocess.CompletedProcess(
            ["ssh"],
            0,
            stdout=b"RDK_PROFILE set to STB\n",
            stderr=b"",
        )
        with mock.patch.object(
            SuiteManager,
            "_use_remote_profile_management",
            return_value=True,
        ), mock.patch.object(
            SuiteManager,
            "RDK_PROFILE_SCRIPT",
            self.profile_script,
        ), mock.patch.dict(
            os.environ,
            {
                "RDK_PROFILE_SSH_HOST": "127.0.0.1",
                "RDK_PROFILE_SSH_PORT": "1124",
                "RDK_PROFILE_SSH_USER": "root",
            },
            clear=True,
        ), mock.patch.object(
            SuiteManager,
            "_run_remote_profile_command",
            side_effect=[capture_result, setup_result],
        ) as run_remote, contextlib.redirect_stdout(io.StringIO()):
            snapshot = SuiteManager.set_test_profile()

        self.assertIsNotNone(snapshot)
        self.assertTrue(snapshot.existed)
        self.assertEqual(snapshot.contents, b"RDK_PROFILE=TV\n")
        self.assertEqual(snapshot.mode, 0o640)
        self.assertEqual(snapshot.remote_target.host, "127.0.0.1")
        self.assertEqual(snapshot.remote_target.port, 1124)
        self.assertEqual(run_remote.call_args_list[1][0][1], "sh -s STB")
        self.assertEqual(
            run_remote.call_args_list[1][1]["input_data"],
            self.profile_script.read_bytes(),
        )

    def test_remote_restore_writes_original_contents_and_permissions(self):
        target = SuiteManager.SshTarget("127.0.0.1", "root", 1124)
        snapshot = SuiteManager.DevicePropertiesSnapshot(
            True,
            b"RDK_PROFILE=TV\n",
            0o640,
            target,
        )
        restore_result = subprocess.CompletedProcess(
            ["ssh"],
            0,
            stdout=b"",
            stderr=b"",
        )
        with mock.patch.object(
            SuiteManager,
            "_run_remote_profile_command",
            return_value=restore_result,
        ) as run_remote, contextlib.redirect_stdout(io.StringIO()):
            restored = SuiteManager.restore_device_properties(snapshot)

        self.assertTrue(restored)
        self.assertIn("chmod 0640", run_remote.call_args[0][1])
        self.assertEqual(
            run_remote.call_args[1]["input_data"],
            b"RDK_PROFILE=TV\n",
        )

    def test_remote_restore_removes_file_created_for_suite(self):
        target = SuiteManager.SshTarget("127.0.0.1", "root", 1124)
        snapshot = SuiteManager.DevicePropertiesSnapshot(False, b"", 0, target)
        restore_result = subprocess.CompletedProcess(
            ["ssh"],
            0,
            stdout=b"",
            stderr=b"",
        )
        with mock.patch.object(
            SuiteManager,
            "_run_remote_profile_command",
            return_value=restore_result,
        ) as run_remote, contextlib.redirect_stdout(io.StringIO()):
            restored = SuiteManager.restore_device_properties(snapshot)

        self.assertTrue(restored)
        self.assertEqual(
            run_remote.call_args[0][1],
            "rm -f /etc/device.properties",
        )
        self.assertIsNone(run_remote.call_args[1]["input_data"])

    def test_remote_profile_setup_failure_restores_target_properties(self):
        capture_result = subprocess.CompletedProcess(
            ["ssh"],
            0,
            stdout=b"PRESENT 644\nRDK_PROFILE=TV\n",
            stderr=b"",
        )
        setup_result = subprocess.CompletedProcess(
            ["ssh"],
            1,
            stdout=b"",
            stderr=b"profile setup failed",
        )
        restore_result = subprocess.CompletedProcess(
            ["ssh"],
            0,
            stdout=b"",
            stderr=b"",
        )
        with mock.patch.object(
            SuiteManager,
            "_use_remote_profile_management",
            return_value=True,
        ), mock.patch.dict(
            os.environ,
            {"RDK_PROFILE_SSH_HOST": "127.0.0.1"},
            clear=True,
        ), mock.patch.object(
            SuiteManager,
            "_run_remote_profile_command",
            side_effect=[capture_result, setup_result, restore_result],
        ) as run_remote, contextlib.redirect_stdout(io.StringIO()):
            snapshot = SuiteManager.set_test_profile()

        self.assertIsNone(snapshot)
        self.assertEqual(run_remote.call_count, 3)
        self.assertEqual(
            run_remote.call_args_list[2][1]["input_data"],
            b"RDK_PROFILE=TV\n",
        )

    def test_remote_suite_restarts_wpeframework_before_loading_cases(self):
        target = SuiteManager.SshTarget("127.0.0.1", "root", 1124)
        snapshot = SuiteManager.DevicePropertiesSnapshot(
            True,
            b"RDK_PROFILE=TV\n",
            0o640,
            target,
        )
        events = []

        def load_cases(_suite_name, _selected_test_names):
            events.append("load")
            return "banner", [("case", lambda: True)]

        def run_loaded(*_args):
            events.append("run")
            return True

        with mock.patch.dict(
            os.environ,
            {"AUTO_ACTIVATE_PLUGINS": "1"},
        ), mock.patch.object(
            SuiteManager,
            "resolve_selected_tests",
            return_value=["TCID01"],
        ), mock.patch.object(
            SuiteManager,
            "set_test_profile",
            return_value=snapshot,
        ), mock.patch.object(
            SuiteManager,
            "_restart_remote_wpeframework_service",
            side_effect=lambda _target: events.append("restart") or True,
        ), mock.patch.object(
            SuiteManager,
            "load_test_cases",
            side_effect=load_cases,
        ), mock.patch.object(
            SuiteManager,
            "run_loaded_suite",
            side_effect=run_loaded,
        ), mock.patch.object(
            SuiteManager,
            "restore_device_properties",
            side_effect=lambda _snapshot: events.append("restore") or True,
        ), contextlib.redirect_stdout(io.StringIO()):
            succeeded = SuiteManager.run_suite("hdmicecsource", ["TCID01"])

        self.assertTrue(succeeded)
        self.assertEqual(events, ["restart", "load", "run", "restore"])

    def test_remote_wpeframework_restart_failure_skips_cases_and_restores_profile(self):
        target = SuiteManager.SshTarget("127.0.0.1", "root", 1124)
        snapshot = SuiteManager.DevicePropertiesSnapshot(
            True,
            b"RDK_PROFILE=TV\n",
            0o640,
            target,
        )
        with mock.patch.dict(
            os.environ,
            {"AUTO_ACTIVATE_PLUGINS": "1"},
        ), mock.patch.object(
            SuiteManager,
            "resolve_selected_tests",
            return_value=["TCID01"],
        ), mock.patch.object(
            SuiteManager,
            "set_test_profile",
            return_value=snapshot,
        ), mock.patch.object(
            SuiteManager,
            "_restart_remote_wpeframework_service",
            return_value=False,
        ), mock.patch.object(
            SuiteManager,
            "load_test_cases",
        ) as load_test_cases, mock.patch.object(
            SuiteManager,
            "run_loaded_suite",
        ) as run_loaded_suite, mock.patch.object(
            SuiteManager,
            "restore_device_properties",
            return_value=True,
        ) as restore_device_properties, contextlib.redirect_stdout(
            io.StringIO()
        ):
            succeeded = SuiteManager.run_suite("hdmicecsource", ["TCID01"])

        self.assertFalse(succeeded)
        load_test_cases.assert_not_called()
        run_loaded_suite.assert_not_called()
        restore_device_properties.assert_called_once_with(snapshot)

    def test_remote_wpeframework_restart_checks_active_state(self):
        target = SuiteManager.SshTarget("127.0.0.1", "root", 1124)
        result = subprocess.CompletedProcess(
            ["ssh"],
            0,
            stdout=b"",
            stderr=b"",
        )
        with mock.patch.object(
            SuiteManager,
            "_run_remote_profile_command",
            return_value=result,
        ) as run_remote, contextlib.redirect_stdout(io.StringIO()):
            restarted = SuiteManager._restart_remote_wpeframework_service(target)

        self.assertTrue(restarted)
        self.assertEqual(
            run_remote.call_args[0][1],
            "systemctl restart wpeframework.service && "
            "systemctl is-active --quiet wpeframework.service",
        )


if __name__ == "__main__":
    unittest.main()
