"""
/**
 * @file SuiteManager.py
 * @brief SuiteManager.py
 *
 * @testcase SuiteManager
 * @details Orchestrates the HDMI CEC Source L3 test suite by dynamically loading and executing
 *          test case modules, activating and initializing the required RDK plugins for each test,
 *          and reporting per-test pass/fail/skip results with summary statistics.
 *
 * @precondition
 *  - WPEFramework is running and reachable at the configured JSON-RPC endpoint.
 *  - The org.rdk.HdmiCecSource plugin is available for activation.
 *  - All test case modules listed in SUITES are present under the Testcases/ directory.
 *
 * @dependencies
 *  - utils.py
 *  - HdmiCECSource_Curl.py
 *  - helpers/*.py
 *  - Testcases/*.py
 *
 * @expected_result
 *  - All selected test cases are executed in order and results are logged.
 *
 * @pass_criteria
 *  - Each test case module's run_test() returns True (PASSED) or utils.SKIPPED
 *    (SKIPPED because an external precondition or harness capability is missing).
 *
 * @failure_criteria
 *  - Any test case returns another value, raises an exception, or suite setup/cleanup fails.
 */
"""

import importlib
import os
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from utils import (
    PLUGIN_INIT_WAIT,
    RDK_PROFILE_SSH_DEFAULT_PORT,
    SKIPPED,
    SshTarget,
    WPEFRAMEWORK_JSONRPC_URL,
    activate_plugin,
    deactivate_plugin,
    get_ssh_target,
    log_error,
    log_info,
    log_success,
    log_warning,
    process_output_text,
    reset_middleware_response_log_cache,
    run_ssh_command,
    should_use_ssh_target,
)


BASE_DIR = Path(__file__).resolve().parent
RDK_PROFILE_SCRIPT = BASE_DIR / "RDKProfile.sh"
DEVICE_PROPERTIES_PATH = Path("/etc/device.properties")
SUITES = {
    "hdmicecsource": {
        "banner": "******************** L3 SUITE - RDK - HDMI CEC SOURCE ****************************",
        "module_dir": BASE_DIR / "Testcases",
        "tests": [
            "TCID01_Send_Standby_Message",
            "TCID02_Send_Standby_Message_CEC_Disabled",
            "TCID03_Standby_Userdef_Busstatus",
            "TCID04_Standby_Then_OTP_Wakeup",
            "TCID05_Get_Devicelist",
            "TCID06_Get_Devicelist_CEC_Disabled",
            "TCID07_Get_Devicelist_Invalid_Port",
            "TCID08_Add_Network_Verify_Discovery",
            "TCID09_Perform_OTP_Action",
            "TCID10_Perform_OTP_Action_Both_Disabled",
            "TCID11_Perform_OTP_Action_OTP_Disabled",
            "TCID12_Perform_OTP_Action_CEC_Disabled",
            "TCID13_Set_Get_Vendor_ID",
            "TCID14_Set_Vendor_ID_Malformed_Parameter_Nochange",
            "TCID15_Send_Keypress_Event",
            "TCID16_Send_Keypress_Event_CEC_Disabled",
            "TCID17_Set_Menu_Language_Multilingual",
            "TCID18_Set_Menu_Language_Multilingual_CEC_Disabled",
            "TCID19_Active_Source_Transition",
            "TCID20_Active_Source_CEC_Disabled",
            "TCID21_Active_Source_Routing_View_ON_Flow",
            "TCID22_Set_Get_OSD_Name",
            "TCID23_Invalid_OSD_Setnochange",
            "TCID24_Invalid_OTP_Setnochange",
            "TCID25_CEC_Disable_Reenable_CEC_Version_Flow",
            "TCID26_Process_Yaml_Health_Check",
            "TCID27_On_Device_Added_Event",
            "TCID28_On_Device_Added_Event_CEC_Disabled",
            "TCID29_On_Device_Added_Event_Invalid_Logical_Address",
            "TCID30_On_Device_Info_Updated",
            "TCID31_On_Device_Info_Updated_CEC_Disabled",
            "TCID32_On_Device_Info_Updated_Unregistered_Address",
            "TCID33_On_Device_Removed_Event",
            "TCID34_On_Device_Removed_Event_CEC_Disabled",
            "TCID35_Standby_Message_Received_Event",
            "TCID36_Standby_Message_Received_Event_CEC_Disabled",
            "TCID37_On_Active_Source_Status_Updated_False_Event",
            "TCID38_On_Active_Source_Status_Updated_True_Event",
            "TCID39_On_Active_Source_Status_Updated_Event_CEC_Disabled",
            "TCID40_On_Key_Press_Event",
            "TCID41_On_Key_Press_Event_CEC_Disabled",
            "TCID42_On_Key_Release_Event",
            "TCID43_On_Key_Release_Event_CEC_Disabled",
            "TCID44_Send_Keypress_Event_Invalid_Parameters",
        ],
    },
}

SUITE_PLUGIN_CALLSIGNS = {
    "hdmicecsource": ["org.rdk.HdmiCecSource"],
}

SUITE_PREREQUISITE_CALLSIGNS = {
    "hdmicecsource": [],
}

SUITE_INIT_MODULES = {
    "hdmicecsource": "Init_Devicelist_Populate",
}

SUITE_LIFECYCLES = {
    "hdmicecsource": "per_test",
}


@dataclass(frozen=True)
class DevicePropertiesSnapshot:
    existed: bool
    contents: bytes
    mode: int
    remote_target: Optional[SshTarget] = None


def normalize_suite_name(raw_name):
    return raw_name.strip().replace("_", "").replace("-", "").lower()


def normalize_test_name(raw_name):
    return raw_name.strip().replace("_", "").replace("-", "").lower()


def resolve_selected_tests(suite_name, requested_tests):
    if not requested_tests:
        return list(SUITES[suite_name]["tests"])

    available_tests = SUITES[suite_name]["tests"]
    resolved = []

    for requested in requested_tests:
        requested_norm = normalize_test_name(requested)
        matches = [
            name
            for name in available_tests
            if normalize_test_name(name) == requested_norm
        ]
        if not matches:
            matches = [
                name
                for name in available_tests
                if normalize_test_name(name.split("_", 1)[0]) == requested_norm
            ]
        if not matches:
            raise ValueError(
                f"Unknown test '{requested}'. Available tests: {available_tests}"
            )
        if len(matches) > 1:
            raise ValueError(
                f"Test selector '{requested}' is ambiguous. "
                f"Use a full module name. Matches: {matches}"
            )
        resolved.append(matches[0])

    return resolved


def load_test_cases(suite_name, selected_tests=None):
    suite_config = SUITES[suite_name]
    module_dir = str(suite_config["module_dir"])

    # BASE_DIR provides utils, HdmiCECSource_Curl, and the helpers package.
    for path in (str(BASE_DIR), module_dir):
        if path not in sys.path:
            sys.path.insert(0, path)

    test_cases = []
    for module_name in resolve_selected_tests(suite_name, selected_tests):
        module = importlib.import_module(module_name)
        run_fn = getattr(module, "run_test", None)
        if not callable(run_fn):
            module_file = getattr(module, "__file__", "<unknown>")
            exported = [name for name in dir(module) if not name.startswith("__")]
            raise AttributeError(
                f"Module '{module_name}' from '{module_file}' does not expose callable run_test(). "
                f"Exported names: {exported}"
            )
        test_cases.append((module_name, run_fn))

    return suite_config["banner"], test_cases


def run_suite_init(suite_name):
    module_name = SUITE_INIT_MODULES.get(suite_name)
    if not module_name:
        return True

    base_dir = str(BASE_DIR)
    if base_dir not in sys.path:
        sys.path.insert(0, base_dir)

    try:
        module = importlib.import_module(module_name)
    except Exception as exc:
        log_error(f"Init module import failed: {module_name} ({exc})")
        return False

    run_fn = getattr(module, "run_test", None)
    if not callable(run_fn):
        log_error(f"Init module missing run_test(): {module_name}")
        return False

    log_info(f"Running suite initialization: {module_name}.run_test()")
    try:
        ok = run_fn() is True
    except Exception as exc:
        log_error(f"Suite initialization threw exception: {exc}")
        return False

    if ok:
        log_success("Suite initialization completed successfully")
    else:
        log_error("Suite initialization failed")
    return ok


def activate_test_plugins(suite_name, activated=None):
    callsigns = list(SUITE_PREREQUISITE_CALLSIGNS.get(suite_name, []))
    callsigns.extend(SUITE_PLUGIN_CALLSIGNS.get(suite_name, []))

    if activated is None:
        activated = []
    for callsign in callsigns:
        log_info(
            f"Auto-activating plugin '{callsign}' "
            f"via curl JSON-RPC at {WPEFRAMEWORK_JSONRPC_URL}"
        )
        if not activate_plugin(callsign):
            log_error(f"Plugin activation failed: {callsign}")
            return False, activated
        activated.append(callsign)
        log_success(f"Plugin activated: {callsign}")
        log_info(
            f"Waiting {PLUGIN_INIT_WAIT}s for plugin to fully initialise..."
        )
        time.sleep(PLUGIN_INIT_WAIT)

    return True, activated


def deactivate_test_plugins(callsigns):
    success = True
    for callsign in reversed(callsigns):
        log_info(f"Auto-deactivating plugin '{callsign}'")
        if deactivate_plugin(callsign):
            log_success(f"Plugin deactivated: {callsign}")
        else:
            log_error(f"Plugin deactivation failed: {callsign}")
            success = False
    return success


def capture_device_properties():
    try:
        metadata = DEVICE_PROPERTIES_PATH.stat()
        contents = DEVICE_PROPERTIES_PATH.read_bytes()
    except FileNotFoundError:
        return DevicePropertiesSnapshot(False, b"", 0)
    except OSError as exc:
        log_error(f"Could not read {DEVICE_PROPERTIES_PATH}: {exc}")
        return None

    return DevicePropertiesSnapshot(
        True,
        contents,
        stat.S_IMODE(metadata.st_mode),
    )


def _use_remote_profile_management():
    return should_use_ssh_target()


def _get_remote_profile_target():
    try:
        return get_ssh_target()
    except ValueError as exc:
        log_error(f"Invalid SSH settings for target profile management: {exc}")
        return None


def _run_remote_profile_command(target, remote_command, input_data=None):
    return run_ssh_command(target, remote_command, input_data=input_data)


def _remote_command_error(result):
    return process_output_text(result.stderr).strip() or (
        f"exit code {result.returncode}"
    )


def _restart_remote_wpeframework_service(target):
    service = "wpeframework.service"
    log_info(f"Restarting target {service} to refresh the CEC HAL connection")
    try:
        result = _run_remote_profile_command(
            target,
            f"systemctl restart {service} && systemctl is-active --quiet {service}",
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log_error(f"Could not restart target {service} over SSH: {exc}")
        return False

    if result.returncode != 0:
        log_error(
            f"Could not restart target {service} over SSH: "
            f"{_remote_command_error(result)}"
        )
        return False

    log_success(f"Target {service} restarted and active")
    return True


def _capture_remote_device_properties(target):
    capture_script = (
        "set -eu\n"
        'file="/etc/device.properties"\n'
        'if [ -f "$file" ]; then\n'
        '  mode=$(stat -c "%a" "$file")\n'
        "  printf 'PRESENT %s\\n' \"$mode\"\n"
        '  cat "$file"\n'
        "else\n"
        "  printf 'MISSING\\n'\n"
        "fi\n"
    )
    try:
        result = _run_remote_profile_command(
            target,
            "sh -s",
            input_data=capture_script.encode("utf-8"),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log_error(
            "Could not read target /etc/device.properties over SSH: "
            f"{exc}"
        )
        return None

    if result.returncode != 0:
        log_error(
            "Could not read target /etc/device.properties over SSH: "
            f"{_remote_command_error(result)}"
        )
        return None

    header, separator, contents = result.stdout.partition(b"\n")
    if header == b"MISSING":
        return DevicePropertiesSnapshot(False, b"", 0, target)
    if header.startswith(b"PRESENT ") and separator:
        try:
            mode = int(header[len(b"PRESENT ") :], 8)
        except ValueError:
            log_error("Target returned an invalid device.properties file mode")
            return None
        return DevicePropertiesSnapshot(True, contents, mode, target)

    log_error(
        "Target returned an unexpected response while reading "
        "/etc/device.properties"
    )
    return None


def _restore_remote_device_properties(snapshot):
    target = snapshot.remote_target
    if snapshot.existed:
        remote_command = (
            "umask 077; "
            "tmp=/etc/.device.properties.restore.$$; "
            "trap 'rm -f \"$tmp\"' 0; "
            'cat > "$tmp" && '
            f'chmod {snapshot.mode:04o} "$tmp" && '
            'mv "$tmp" /etc/device.properties'
        )
        input_data = snapshot.contents
    else:
        remote_command = "rm -f /etc/device.properties"
        input_data = None

    try:
        result = _run_remote_profile_command(
            target,
            remote_command,
            input_data=input_data,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log_error(
            "Could not restore target /etc/device.properties over SSH: "
            f"{exc}"
        )
        return False

    if result.returncode != 0:
        log_error(
            "Could not restore target /etc/device.properties over SSH: "
            f"{_remote_command_error(result)}"
        )
        return False

    log_success("Restored the original target device.properties after the suite")
    return True


def restore_device_properties(snapshot):
    if snapshot.remote_target is not None:
        return _restore_remote_device_properties(snapshot)

    try:
        if snapshot.existed:
            DEVICE_PROPERTIES_PATH.write_bytes(snapshot.contents)
            os.chmod(DEVICE_PROPERTIES_PATH, snapshot.mode)
        else:
            try:
                DEVICE_PROPERTIES_PATH.unlink()
            except FileNotFoundError:
                pass
    except OSError as exc:
        log_error(f"Could not restore {DEVICE_PROPERTIES_PATH}: {exc}")
        return False

    log_success("Restored the original device.properties after the suite")
    return True


def _set_remote_test_profile():
    target = _get_remote_profile_target()
    if target is None:
        return None

    log_info(
        "Setting RDK_PROFILE=STB on remote target "
        f"{target.user}@{target.host}:{target.port}"
    )
    snapshot = _capture_remote_device_properties(target)
    if snapshot is None:
        return None

    try:
        result = _run_remote_profile_command(
            target,
            "sh -s STB",
            input_data=RDK_PROFILE_SCRIPT.read_bytes(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log_error(f"Could not set target RDK_PROFILE=STB over SSH: {exc}")
        restore_device_properties(snapshot)
        return None

    output = process_output_text(result.stdout).strip()
    if output:
        log_info(output)
    if result.returncode != 0:
        log_error(
            "Could not set target RDK_PROFILE=STB over SSH: "
            f"{_remote_command_error(result)}"
        )
        restore_device_properties(snapshot)
        return None

    return snapshot


def _set_local_test_profile():
    snapshot = capture_device_properties()
    if snapshot is None:
        return None

    try:
        result = subprocess.run(
            ["sh", str(RDK_PROFILE_SCRIPT), "STB"],
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        log_error(f"Could not set RDK_PROFILE=STB: {exc}")
        restore_device_properties(snapshot)
        return None

    if result.stdout.strip():
        log_info(result.stdout.strip())
    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        log_error(f"Could not set RDK_PROFILE=STB: {detail}")
        restore_device_properties(snapshot)
        return None

    return snapshot


def set_test_profile():
    if not RDK_PROFILE_SCRIPT.is_file():
        log_error(f"RDK profile script not found: {RDK_PROFILE_SCRIPT}")
        return None

    if _use_remote_profile_management():
        return _set_remote_test_profile()
    return _set_local_test_profile()


def _auto_activate_plugins_enabled():
    return (
        os.environ.get("AUTO_ACTIVATE_PLUGINS", "1").lower()
        not in ("0", "false", "no")
    )


def run_suite(suite_name, selected_tests=None):
    lifecycle = SUITE_LIFECYCLES.get(suite_name)
    if lifecycle != "per_test":
        raise ValueError(
            f"Unsupported lifecycle '{lifecycle}' for suite '{suite_name}'"
        )

    selected_test_names = resolve_selected_tests(suite_name, selected_tests)
    profile_snapshot = set_test_profile()
    if profile_snapshot is None:
        return False

    suite_succeeded = False
    try:
        framework_ready = True
        if (
            profile_snapshot.remote_target is not None
            and _auto_activate_plugins_enabled()
        ):
            framework_ready = _restart_remote_wpeframework_service(
                profile_snapshot.remote_target
            )
            if not framework_ready:
                log_error(
                    "Test setup failed because WPEFramework did not restart."
                )

        if framework_ready:
            banner, test_cases = load_test_cases(
                suite_name,
                selected_test_names,
            )
            suite_succeeded = run_loaded_suite(
                suite_name,
                lifecycle,
                banner,
                test_cases,
            )
    finally:
        profile_restored = restore_device_properties(profile_snapshot)

    return suite_succeeded and profile_restored


def run_loaded_suite(suite_name, lifecycle, banner, test_cases):
    print(banner)
    log_info(f"Plugin lifecycle: {lifecycle}")

    auto_activate = _auto_activate_plugins_enabled()

    passed = 0
    failed = 0
    skipped = 0
    skipped_cases = []
    failed_cases = []
    original_stdout = sys.stdout

    for tc_name, tc_fn in test_cases:
        reset_middleware_response_log_cache()
        log_info(f"\n{'='*60}")
        log_info(f"Running: {tc_name}")
        log_info(f"{'='*60}")
        activated_callsigns = []
        result = False
        try:
            plugins_ready = True
            if auto_activate:
                plugins_ready, _ = activate_test_plugins(
                    suite_name,
                    activated_callsigns,
                )

            if not plugins_ready:
                log_error(
                    "Test setup failed because plugin activation did not complete."
                )
            elif not run_suite_init(suite_name):
                log_error(
                    "Test setup failed because initialization did not complete."
                )
            else:
                try:
                    result = tc_fn()
                except Exception as exc:
                    result = False
                    print(f"EXCEPTION in {tc_name}: {exc}")
        finally:
            try:
                if (
                    auto_activate
                    and not deactivate_test_plugins(activated_callsigns)
                ):
                    log_error("Test cleanup failed")
                    result = False
            finally:
                sys.stdout = original_stdout

        if result == SKIPPED:
            skipped += 1
            skipped_cases.append(tc_name)
            log_warning(f"[SKIP] {tc_name}")
        elif result is True:
            passed += 1
            log_success(f"[PASS] {tc_name}")
        else:
            failed += 1
            failed_cases.append(tc_name)
            log_error(f"[FAIL] {tc_name}")

        time.sleep(1)

    log_info(f"\n{'='*60}")
    log_info(
        f"Suite Summary: {passed} passed, {failed} failed, {skipped} skipped"
    )
    if skipped_cases:
        log_warning(f"Skipped cases: {skipped_cases}")
    if failed_cases:
        log_error(f"Failed cases: {failed_cases}")
    log_info(f"{'='*60}")

    return failed == 0


def build_argument_parser():
    import argparse

    test_case_help = "\n".join(
        f"  {suite_name}:\n"
        + "\n".join(f"    {module_name}" for module_name in config["tests"])
        for suite_name, config in SUITES.items()
    )
    parser = argparse.ArgumentParser(
        description="Run HDMI CEC Source L3 test suites",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 %(prog)s --help\n"
            "  python3 %(prog)s hdmicecsource       Run all tests\n"
            "  python3 %(prog)s -t hdmicecsource    Run all tests with timing\n"
            "  python3 %(prog)s hdmicecsource --test TCID09\n"
            "  python3 %(prog)s hdmicecsource --tests TCID09 TCID12\n"
            "  python3 %(prog)s hdmicecsource --test TCID01 --test TCID02\n"
            "\n"
            "Testcase IDs / module names (execution order):\n"
            f"{test_case_help}\n"
            "\n"
            "Test selection:\n"
            "  Without --test/--tests, all registered tests run in order.\n"
            "  Select a testcase by its ID (for example TCID09) or full module name.\n"
            "  Use --tests with multiple selectors, or repeat --test.\n"
            "\n"
            "Execution / prompts:\n"
            "  No interactive prompts. Help exits without running tests or contacting services.\n"
            "  For each test, HdmiCecSource is activated, Init_Devicelist_Populate runs,\n"
            "  then the test runs and the plugin is deactivated.\n"
            "  AUTO_ACTIVATE_PLUGINS=0 skips activation/deactivation, not initialization.\n"
            "  A run with only passes and skips succeeds; failures return exit status 1.\n"
            "\n"
            "Environment settings:\n"
            "  TARGET_HOST                  Endpoint host (default: 127.0.0.1)\n"
            "  JSONRPC_PORT                 JSON-RPC port (default: 9998)\n"
            "  WPEFRAMEWORK_JSONRPC_URL      Full JSON-RPC URL (highest priority)\n"
            "  JSONRPC_URL                  Fallback full JSON-RPC URL\n"
            "  VCOMPONENT_PORT              vComponent port (default: 8080)\n"
            "  VCOMPONENT_API_URL           Full vComponent postKVP URL override\n"
            "  RDK_PROFILE_SSH_HOST         SSH profile target host (default: TARGET_HOST)\n"
            f"  RDK_PROFILE_SSH_PORT         SSH port (default: {RDK_PROFILE_SSH_DEFAULT_PORT}; QEMU forwarding)\n"
            "  RDK_PROFILE_SSH_USER         SSH user (default: root)\n"
            "  RDK_PROFILE_SSH_KEY          Optional SSH identity file\n"
            "  Windows always manages the target profile over SSH. POSIX uses local profile management for loopback targets unless an RDK_PROFILE_SSH_* setting is supplied.\n"
            "  HDMICEC_PLUGIN_INIT_WAIT      Activation wait in seconds (default: 6)\n"
            "  PLUGIN_INIT_WAIT              Shared fallback for the activation wait\n"
        ),
    )
    parser.add_argument(
        "suite",
        help=f"Test suite name. Available: {list(SUITES.keys())}",
    )
    parser.add_argument(
        "-t",
        "--timing",
        action="store_true",
        help="Enable timing output for passed test cases",
    )
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument(
        "--test",
        dest="test",
        action="append",
        metavar="TEST",
        help="Run one testcase by ID or full module name. Repeat to select multiple.",
    )
    selection.add_argument(
        "--tests",
        dest="tests",
        nargs="+",
        metavar="TEST",
        help="Run multiple testcases by ID or full module name.",
    )
    return parser


def main(argv=None):
    parser = build_argument_parser()
    args = parser.parse_args(argv)

    if args.timing:
        os.environ["HDMICEC_TIMING_ENABLED"] = "1"

    suite_arg = normalize_suite_name(args.suite)
    matching = [
        key for key in SUITES if normalize_suite_name(key) == suite_arg
    ]
    if not matching:
        log_error(
            f"Unknown suite '{args.suite}'. Available: {list(SUITES.keys())}"
        )
        return 1

    try:
        selected_tests = args.tests if args.tests is not None else args.test
        ok = run_suite(matching[0], selected_tests)
    except (ValueError, AttributeError) as exc:
        log_error(str(exc))
        return 1
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
