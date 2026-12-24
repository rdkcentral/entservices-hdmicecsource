"""
/**
 * @file TCID15_Send_Keypress_Event.py
 * @brief L3 HDMI CEC functional testcase.
 *
 * @testcase TCID15_Send_Keypress_Event
 * @details Sends the supported key-code sequence to the TV logical address
 *          while CEC is enabled and verifies API responses and outgoing frames.
 *
 * @precondition
 *  - Required plugin is active and reachable via JSON-RPC endpoint.
 *  - Target environment is ready for HDMI CEC emulation/command execution.
 *
 * @dependencies
 *  - utils.py
 *  - HdmiCECSource_Curl.py
 *  - SuiteManager.py
 *  - vcomponent_configurations/hdmicec/commands/*.yaml (for emulation-based scenarios)
 *
 * @expected_result
 *  - Each sendKeyPressEvent request returns success=true.
 *  - User Control Pressed/Released frames match the requested key sequence.
 *  - The original CEC setting is restored after the test.
 *
 * @pass_criteria
 *  - Expected response equals actual response and testcase returns True.
 *
 * @failure_criteria
 *  - Response mismatch, command failure, JSON parsing error, or testcase returns False.
 */
"""


import time

from helpers.key_press_event_helpers import (
    KEY_CODES,
    LOGICAL_ADDRESS,
    send_key_press_event,
    verify_key_press_frames_since,
)
from helpers.source_vdevice_helpers import get_enabled_state, set_cec_enabled_and_verify
from utils import (
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    report_testcase_result,
)


def run_test():
    start_time = time.perf_counter()
    original_enabled = get_enabled_state()
    if original_enabled is None:
        return False

    test_passed = False
    cleanup_succeeded = True
    try:
        log_info(
            "Scenario: send key codes "
            f"{list(KEY_CODES)} to TV logical address {LOGICAL_ADDRESS}."
        )
        log_info(
            "Verifying the outgoing User Control Pressed/Released frames "
            "against the requested sequence."
        )
        if original_enabled is not True and not set_cec_enabled_and_verify(True):
            return False

        if get_enabled_state() is not True:
            log_error("CEC must be enabled to send key press events")
        else:
            log_since = capture_wpeframework_journal_cursor()
            if log_since is None:
                log_error("Could not mark the journal before sending key presses")
            else:
                for key_code in KEY_CODES:
                    if not send_key_press_event(key_code):
                        break
                else:
                    if (
                        verify_key_press_frames_since(
                            log_since,
                            LOGICAL_ADDRESS,
                            KEY_CODES,
                            expect_transmission=True,
                        )
                        and get_enabled_state() is True
                    ):
                        test_passed = True
                    else:
                        log_error(
                            "Key press frames or CEC-enabled state did not match"
                        )
    finally:
        current_enabled = get_enabled_state()
        if current_enabled is not original_enabled:
            if not set_cec_enabled_and_verify(original_enabled):
                log_error("Failed to restore the original CEC setting")
                cleanup_succeeded = False

    return report_testcase_result(
        "TCID15_Send_Keypress_Event",
        test_passed and cleanup_succeeded,
        start_time,
    )
