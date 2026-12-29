"""
/**
 * @file TCID13_Set_Get_Vendor_ID.py
 * @brief L3 HDMI CEC functional testcase.
 *
 * @testcase TCID13_Set_Get_Vendor_ID
 * @details Validates setVendorId readback and persistence across plugin restart.
 *
 * @precondition
 *  - HdmiCecSource is active and reachable via JSON-RPC.
 *
 * @expected_result
 *  - The configured vendor ID is returned by getVendorId and persists across
 *    plugin restart. The original vendor ID is restored after the test.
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
GET_VENDOR_ID_METHOD = f"{CALLSIGN}.getVendorId"
SET_VENDOR_ID_METHOD = f"{CALLSIGN}.setVendorId"
PLUGIN_RESTART_DELAY_SECONDS = 6


class VendorIdTestError(RuntimeError):
    pass


def _require_success(method, params=None):
    return require_success_result(
        send_jsonrpc_command(method, params=params),
        method,
        VendorIdTestError,
    )


def _read_vendor_id():
    vendor_id = _require_success(GET_VENDOR_ID_METHOD).get("vendorid")
    if not isinstance(vendor_id, str) or not vendor_id:
        raise VendorIdTestError(
            f"{GET_VENDOR_ID_METHOD}: missing or invalid vendorid: {vendor_id!r}"
        )
    try:
        int(vendor_id, 16)
    except ValueError as exc:
        raise VendorIdTestError(
            f"{GET_VENDOR_ID_METHOD}: vendorid is not hexadecimal: {vendor_id!r}"
        ) from exc
    return vendor_id.lower()


def _set_vendor_id(vendor_id, expected_value):
    _require_success(SET_VENDOR_ID_METHOD, {"vendorid": vendor_id})
    actual_vendor_id = _read_vendor_id()
    if actual_vendor_id != expected_value.lower():
        raise VendorIdTestError(
            f"setVendorId({vendor_id!r}) read back {actual_vendor_id!r}, "
            f"expected {expected_value.lower()!r}"
        )


def run_test():
    start_time = time.perf_counter()

    try:
        original_vendor_id = _read_vendor_id()
        original_vendor_id_value = int(original_vendor_id, 16)
    except VendorIdTestError as exc:
        log_error(f"TCID13_Set_Get_Vendor_ID could not read the initial vendor ID: {exc}")
        return False

    plugin_active = True
    test_passed = False
    cleanup_succeeded = True

    try:
        log_info("Setting vendor IDs and validating getVendorId readback")
        _set_vendor_id("0x0018FB", "018fb")
        _set_vendor_id("abc", "0abc")

        if not deactivate_plugin(CALLSIGN):
            raise VendorIdTestError("Failed to deactivate HdmiCecSource")
        plugin_active = False

        if not activate_plugin(CALLSIGN):
            raise VendorIdTestError("Failed to reactivate HdmiCecSource")
        plugin_active = True
        time.sleep(PLUGIN_RESTART_DELAY_SECONDS)

        persisted_vendor_id = _read_vendor_id()
        if persisted_vendor_id != "0abc":
            raise VendorIdTestError(
                "Vendor ID after plugin reactivation was "
                f"{persisted_vendor_id!r}, expected '0abc'"
            )
        test_passed = True
    except VendorIdTestError as exc:
        log_error(f"TCID13_Set_Get_Vendor_ID failed: {exc}")
    finally:
        if not plugin_active:
            if activate_plugin(CALLSIGN):
                plugin_active = True
                time.sleep(PLUGIN_RESTART_DELAY_SECONDS)
            else:
                log_error("Failed to reactivate HdmiCecSource for vendor ID cleanup")
                cleanup_succeeded = False

        if plugin_active:
            try:
                _set_vendor_id(
                    f"0x{original_vendor_id_value:06X}",
                    original_vendor_id,
                )
                if int(_read_vendor_id(), 16) != original_vendor_id_value:
                    raise VendorIdTestError("Vendor ID did not restore to its original value")
            except VendorIdTestError as exc:
                log_error(f"Failed to restore the original vendor ID: {exc}")
                cleanup_succeeded = False
        else:
            log_error("Cannot restore the original vendor ID while HdmiCecSource is inactive")
            cleanup_succeeded = False

    return report_testcase_result(
        "TCID13_Set_Get_Vendor_ID",
        test_passed and cleanup_succeeded,
        start_time,
    )
