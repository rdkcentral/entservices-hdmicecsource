"""
/**
 * @file TCID26_Process_Yaml_Health_Check.py
 * @brief L3 HDMI CEC vComponent testcase.
 *
 * @testcase TCID26_Process_Yaml_Health_Check
 * @details Sweeps the Process_*.yaml fixtures, verifies observable device-list
 *          updates, and checks that the relevant APIs remain healthy.
 *
 * @precondition
 *  - SuiteManager has activated HdmiCecSource and initialized the vComponent network.
 *  - CEC is enabled and logical address 4 is not already in use.
 *
 * @dependencies
 *  - utils.py
 *  - helpers/source_vdevice_helpers.py
 *  - SuiteManager.py
 *  - vcomponent_configurations/commands/Process_*.yaml
 *
 * @expected_result
 *  - All Process_*.yaml fixtures are accepted.
 *  - ReportPhysicalAddress discovers logical address 4; SetOSDName and
 *    DeviceVendorID update that device's visible information.
 *  - Device-list and active-source effects are checked where applicable;
 *    other fixtures display the Source's CEC processing logs when available.
 */
"""


import re
import time
from pathlib import Path

from helpers.active_source_otp_helpers import get_active_source_status
from helpers.source_vdevice_helpers import (
    post_fixture_to_source,
    device_addresses,
    find_device_entry,
    get_device_list_result,
    get_enabled_state,
    parse_vendor_id,
    wait_for_device_list,
)
from utils import (
    LA_DEVICETYPE,
    add_device,
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    log_success,
    log_warning,
    post_hdmicec_fixture,
    read_wpeframework_journal_since,
    remove_device,
    report_testcase_result,
)


TESTCASE_NAME = "TCID26_Process_Yaml_Health_Check"
TEST_DEVICE_LOGICAL_ADDRESS = 4
EXPECTED_OSD_NAME = "BOX"
EXPECTED_VENDOR_ID = 0x0019FB
DEVICE_LIST_TIMEOUT_SECONDS = 8
DEVICE_INFO_TIMEOUT_SECONDS = 5
POLL_INTERVAL_SECONDS = 0.25
PROCESSING_DELAY_SECONDS = 0.2
# vComponent only delivers frames to devices that exist on its network, so a
# Playback device must back logical address 4. Process_Report_Physical_Address
# reports physical address 1.0.0.0, i.e. HDMI port 1.
TEST_DEVICE_NAME = "TCID27PlaybackDevice"
TEST_DEVICE_PORT = 1
CLEANUP_TIMEOUT_SECONDS = 20
PROCESS_ACTIVITY_PATTERN = re.compile(
    r"Received CEC Frame:|Command:\s|\[HdmiCecSource\].*\bopcode:",
    re.IGNORECASE,
)
CEC_VERSION_LOG_PATTERN = re.compile(
    r"Command:\s*CECVersion\s+Version\s*:\s*([^\r\n]+)",
    re.IGNORECASE,
)


def _wait_for_device_list(expected_addresses, expected_count, description):
    result = wait_for_device_list(
        expected_addresses=expected_addresses,
        timeout=DEVICE_LIST_TIMEOUT_SECONDS,
        interval=POLL_INTERVAL_SECONDS,
    )
    if result is None:
        log_error(
            f"{description}: getDeviceList did not stabilize at "
            f"logical addresses {sorted(expected_addresses)}"
        )
        return False
    if result["numberofdevices"] != expected_count:
        log_error(
            f"{description}: expected {expected_count} devices, got "
            f"{result['numberofdevices']}"
        )
        return False
    log_success(
        f"{description}: getDeviceList confirms "
        f"{result['numberofdevices']} devices, "
        f"logical addresses={sorted(device_addresses(result))}"
    )
    return True


def _wait_for_device_info(check_vendor_id):
    deadline = time.monotonic() + DEVICE_INFO_TIMEOUT_SECONDS
    consecutive_matches = 0
    last_entry = None

    while True:
        result = get_device_list_result()
        if result is None:
            return False

        last_entry = find_device_entry(result, TEST_DEVICE_LOGICAL_ADDRESS)
        name_matches = (
            last_entry is not None
            and last_entry.get("osdName") == EXPECTED_OSD_NAME
        )
        vendor_matches = (
            not check_vendor_id
            or (
                last_entry is not None
                and parse_vendor_id(last_entry.get("vendorID")) == EXPECTED_VENDOR_ID
            )
        )
        if name_matches and vendor_matches:
            consecutive_matches += 1
            if consecutive_matches >= 2:
                log_success(
                    "getDeviceList reports LA 4 with "
                    f"osdName={last_entry.get('osdName')!r}, "
                    f"vendorID={last_entry.get('vendorID')!r}"
                )
                return True
        else:
            consecutive_matches = 0

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                "getDeviceList did not report the expected device information: "
                f"check_vendor_id={check_vendor_id}, actual_entry={last_entry!r}"
            )
            return False
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def _log_fixture_activity(fixture_name, timestamp):
    journal = read_wpeframework_journal_since(timestamp)
    if journal is None:
        log_warning(
            f"{fixture_name}: unable to read the Source journal for "
            "CEC processing details"
        )
        return

    activity_lines = list(
        dict.fromkeys(
            line.strip()
            for line in journal.splitlines()
            if PROCESS_ACTIVITY_PATTERN.search(line)
        )
    )

    if fixture_name == "Process_CEC_Version.yaml":
        version_match = CEC_VERSION_LOG_PATTERN.search(journal)
        if version_match is not None:
            log_success(
                "Process_CEC_Version.yaml: Source received CEC version "
                f"{version_match.group(1).strip()}"
            )
        else:
            log_info(
                "Process_CEC_Version.yaml: fixture carries CEC version 1.4 "
                "(payload operand 0x05)"
            )

    if not activity_lines:
        log_info(
            f"{fixture_name}: no Source-side CEC receive, handler, or "
            "response log was observed"
        )
        return

    log_info(f"Source CEC activity for {fixture_name}:")
    for line in activity_lines:
        log_info(f"  {line}")


def run_test():
    start_time = time.perf_counter()

    commands_dir = Path(__file__).resolve().parent.parent / "vcomponent_configurations" / "commands"
    yaml_files = sorted(
        p.relative_to(commands_dir).as_posix()
        for p in commands_dir.rglob("Process_*.yaml")
    )
    if not yaml_files:
        log_error(
            "TCID26_Process_Yaml_Health_Check Failed: "
            "no Process_*.yaml files found"
        )
        return False

    required_state_fixtures = {
        "Process_Report_Physical_Address.yaml",
        "Process_Set_OSD_Name.yaml",
        "Process_Device_Vendor_ID.yaml",
    }
    available_fixtures = {Path(yaml_name).name for yaml_name in yaml_files}
    missing_fixtures = required_state_fixtures - available_fixtures
    if missing_fixtures:
        log_error(
            "TCID26_Process_Yaml_Health_Check Failed: missing fixtures "
            f"required for observable state checks: {sorted(missing_fixtures)}"
        )
        return False

    if get_enabled_state() is not True:
        log_error(
            "TCID26_Process_Yaml_Health_Check Failed: "
            "CEC must be enabled before processing incoming frames"
        )
        return False

    pre_snapshot = wait_for_device_list(
        timeout=DEVICE_LIST_TIMEOUT_SECONDS,
        interval=POLL_INTERVAL_SECONDS,
    )
    if pre_snapshot is None:
        log_error(
            "TCID26_Process_Yaml_Health_Check Failed: "
            "unable to capture a stable initial device list"
        )
        return False
    pre_addresses = device_addresses(pre_snapshot)
    pre_count = pre_snapshot["numberofdevices"]
    if len(pre_addresses) != pre_count:
        log_error(
            "TCID26_Process_Yaml_Health_Check Failed: initial device list "
            "contains duplicate logical addresses"
        )
        return False
    if TEST_DEVICE_LOGICAL_ADDRESS in pre_addresses:
        log_error(
            "TCID26_Process_Yaml_Health_Check Failed: logical address 4 "
            "is already in use"
        )
        return False

    ordered_state_fixtures = (
        "Process_Report_Physical_Address.yaml",
        "Process_Set_OSD_Name.yaml",
        "Process_Device_Vendor_ID.yaml",
    )
    ordered_state_yaml_files = [
        next(
            yaml_name
            for yaml_name in yaml_files
            if Path(yaml_name).name == fixture_name
        )
        for fixture_name in ordered_state_fixtures
    ]
    ordered_yaml_files = ordered_state_yaml_files + [
        yaml_name
        for yaml_name in yaml_files
        if yaml_name not in ordered_state_yaml_files
    ]
    expected_addresses = pre_addresses | {TEST_DEVICE_LOGICAL_ADDRESS}
    expected_count = pre_count + 1

    device_type = LA_DEVICETYPE[TEST_DEVICE_LOGICAL_ADDRESS]["device_type"]
    log_info(
        f"Adding {device_type} {TEST_DEVICE_NAME} on HDMI port "
        f"{TEST_DEVICE_PORT} to back logical address {TEST_DEVICE_LOGICAL_ADDRESS}"
    )
    if not add_device(TEST_DEVICE_NAME, "VTV", device_type, TEST_DEVICE_PORT):
        log_error(f"Failed to add {TEST_DEVICE_NAME} to the vComponent network")
        remove_device(TEST_DEVICE_NAME)
        return report_testcase_result(TESTCASE_NAME, False, start_time)

    cleanup_succeeded = True
    try:
        failed_posts = []
        state_check_failures = []

        active_source_health_fixtures = {
            "Process_Routing_Change.yaml",
            "Process_Routing_Information.yaml",
            "Process_Set_Stream_Path.yaml",
            "Process_Request_Active_Source.yaml",
        }

        for index, yaml_name in enumerate(ordered_yaml_files, start=1):
            fixture_name = Path(yaml_name).name
            log_info(
                f"Processing fixture {index}/{len(ordered_yaml_files)}: "
                f"{fixture_name}"
            )
            fixture_timestamp = capture_wpeframework_journal_cursor()
            # Set OSD Name targets the TV; re-address it so the Source receives it.
            posted = (
                post_fixture_to_source(yaml_name)
                if fixture_name == "Process_Set_OSD_Name.yaml"
                else post_hdmicec_fixture(yaml_name)
            )
            if not posted:
                failed_posts.append(yaml_name)
                continue

            if fixture_name == "Process_Report_Physical_Address.yaml":
                if not _wait_for_device_list(
                    expected_addresses,
                    expected_count,
                    fixture_name,
                ):
                    state_check_failures.append(
                        f"{yaml_name}: expected logical address 4 to be discovered"
                    )
            elif fixture_name == "Process_Set_OSD_Name.yaml":
                if not _wait_for_device_info(check_vendor_id=False):
                    state_check_failures.append(
                        f"{yaml_name}: expected OSD name {EXPECTED_OSD_NAME!r}"
                    )
            elif fixture_name == "Process_Device_Vendor_ID.yaml":
                if not _wait_for_device_info(check_vendor_id=True):
                    state_check_failures.append(
                        f"{yaml_name}: expected vendor ID "
                        f"0x{EXPECTED_VENDOR_ID:06X}"
                    )
            else:
                time.sleep(PROCESSING_DELAY_SECONDS)

            if fixture_name in active_source_health_fixtures:
                active_status = get_active_source_status()
                if active_status is None:
                    state_check_failures.append(
                        f"{yaml_name}: getActiveSourceStatus returned an invalid result"
                    )
                else:
                    log_info(
                        f"{fixture_name}: getActiveSourceStatus="
                        f"{str(active_status).lower()}"
                    )

            _log_fixture_activity(fixture_name, fixture_timestamp)

        post_snapshot = wait_for_device_list(
            expected_addresses=expected_addresses,
            timeout=DEVICE_LIST_TIMEOUT_SECONDS,
            interval=POLL_INTERVAL_SECONDS,
        )
        if post_snapshot is None:
            state_check_failures.append(
                "final getDeviceList did not stabilize at the expected logical addresses"
            )
        elif post_snapshot["numberofdevices"] != expected_count:
            state_check_failures.append(
                "final getDeviceList device count mismatch: "
                f"expected={expected_count}, "
                f"actual={post_snapshot['numberofdevices']}"
            )
        elif not _wait_for_device_info(check_vendor_id=True):
            state_check_failures.append(
                "final getDeviceList did not retain the expected OSD name and vendor ID"
            )

    finally:
        if not remove_device(TEST_DEVICE_NAME):
            log_error(f"Failed to remove {TEST_DEVICE_NAME} during cleanup")
            cleanup_succeeded = False
        else:
            restored = wait_for_device_list(
                expected_addresses=pre_addresses,
                timeout=CLEANUP_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if restored is None or restored["numberofdevices"] != pre_count:
                log_error(
                    "getDeviceList did not return to its initial state after "
                    f"removing {TEST_DEVICE_NAME}"
                )
                cleanup_succeeded = False

    if failed_posts:
        log_warning(f"Failed Process YAML posts: {failed_posts}")
        return report_testcase_result(TESTCASE_NAME, False, start_time)

    if state_check_failures:
        log_warning(f"Process YAML checks failed: {state_check_failures}")
        return report_testcase_result(TESTCASE_NAME, False, start_time)

    if not cleanup_succeeded:
        return report_testcase_result(TESTCASE_NAME, False, start_time)

    log_info(
        "getDeviceList was checked for device-visible fixtures and final "
        "state; other fixtures report Source-side CEC processing logs."
    )
    log_success(
        f"{len(yaml_files)} Process YAMLs accepted; device discovery and "
        "device-info updates verified"
    )
    return report_testcase_result(TESTCASE_NAME, True, start_time)
