"""
/**
 * @file TCID22_Set_Get_OSD_Name.py
 * @brief L3 HDMI CEC functional testcase.
 *
 * @testcase TCID22_Set_Get_OSD_Name
 * @details Verifies setOSDName readback and persistence across plugin restart.
 *
 * @expected_result
 *  - The configured OSD name is returned by getOSDName and persists across
 *    plugin restart. The original OSD name is restored afterward.
 */
"""

import time

from helpers.jsonrpc_validation_helpers import require_success_result
from utils import (
    activate_plugin,
    deactivate_plugin,
    log_error,
    log_info,
    report_testcase_result,
    send_jsonrpc_command,
)


CALLSIGN = "org.rdk.HdmiCecSource"
GET_OSD_NAME_METHOD = f"{CALLSIGN}.getOSDName"
SET_OSD_NAME_METHOD = f"{CALLSIGN}.setOSDName"
TEST_OSD_NAME = "ElementTV"
PLUGIN_RESTART_DELAY_SECONDS = 6


class OsdNameTestError(RuntimeError):
    pass


def _require_success(method, params=None):
    return require_success_result(
        send_jsonrpc_command(method, params=params),
        method,
        OsdNameTestError,
    )


def _read_osd_name():
    name = _require_success(GET_OSD_NAME_METHOD).get("name")
    if not isinstance(name, str):
        raise OsdNameTestError(
            f"{GET_OSD_NAME_METHOD}: missing or invalid name: {name!r}"
        )
    return name


def _set_osd_name(name):
    _require_success(SET_OSD_NAME_METHOD, {"name": name})
    actual_name = _read_osd_name()
    if actual_name != name:
        raise OsdNameTestError(
            f"setOSDName({name!r}) read back {actual_name!r}"
        )


def run_test():
    start_time = time.perf_counter()

    try:
        original_name = _read_osd_name()
    except OsdNameTestError as exc:
        log_error(f"TCID22_Set_Get_OSD_Name could not read the initial OSD name: {exc}")
        return False

    plugin_active = True
    test_passed = False
    cleanup_succeeded = True

    try:
        log_info("Setting OSD name and verifying readback")
        _set_osd_name(TEST_OSD_NAME)

        if not deactivate_plugin(CALLSIGN):
            raise OsdNameTestError("Failed to deactivate HdmiCecSource")
        plugin_active = False

        if not activate_plugin(CALLSIGN):
            raise OsdNameTestError("Failed to reactivate HdmiCecSource")
        plugin_active = True
        time.sleep(PLUGIN_RESTART_DELAY_SECONDS)

        persisted_name = _read_osd_name()
        if persisted_name != TEST_OSD_NAME:
            raise OsdNameTestError(
                f"OSD name after plugin reactivation was {persisted_name!r}, "
                f"expected {TEST_OSD_NAME!r}"
            )
        test_passed = True
    except OsdNameTestError as exc:
        log_error(f"TCID22_Set_Get_OSD_Name failed: {exc}")
    finally:
        if not plugin_active:
            if activate_plugin(CALLSIGN):
                plugin_active = True
                time.sleep(PLUGIN_RESTART_DELAY_SECONDS)
            else:
                log_error("Failed to reactivate HdmiCecSource for OSD name cleanup")
                cleanup_succeeded = False

        if plugin_active:
            try:
                _set_osd_name(original_name)
            except OsdNameTestError as exc:
                log_error(f"Failed to restore the original OSD name: {exc}")
                cleanup_succeeded = False
        else:
            log_error("Cannot restore the original OSD name while HdmiCecSource is inactive")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID22_Set_Get_OSD_Name",
        test_passed and cleanup_succeeded,
        start_time,
    )
