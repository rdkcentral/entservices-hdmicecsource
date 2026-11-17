"""
/**
 * @file TCID16_Send_Keypress_Event_CEC_Disabled.py
 * @brief L3 HDMI CEC disabled-state testcase.
 *
 * @testcase TCID16_Send_Keypress_Event_CEC_Disabled
 * @details Calls sendKeyPressEvent while CEC is disabled and restores the
 *          original CEC setting afterward. The Source API currently accepts
 *          valid key requests in this state, matching the Sink test behavior.
 *          The test verifies no User Control Pressed/Released frames are sent.
 *
 * @expected_result
 *  - getEnabled reports disabled during the key requests.
 *  - Each valid sendKeyPressEvent request returns success=true.
 *  - No outgoing User Control Pressed/Released frames are logged.
 *  - The original CEC setting is restored after the test.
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
        if original_enabled is not True and not set_cec_enabled_and_verify(True):
            return False

        log_info(
            "Scenario: submit key codes "
            f"{list(KEY_CODES)} to TV logical address {LOGICAL_ADDRESS} "
            "with CEC disabled."
        )
        log_info(
            "Expected: each API call succeeds without transmitting "
            "User Control frames."
        )
        log_info("Disabling CEC before sending key press events.")
        if not set_cec_enabled_and_verify(False):
            log_error("Failed to disable CEC for the key press scenario")
        else:
            log_since = capture_wpeframework_journal_cursor()
            for key_code in KEY_CODES:
                if not send_key_press_event(key_code):
                    break
            else:
                if (
                    verify_key_press_frames_since(
                        log_since,
                        LOGICAL_ADDRESS,
                        KEY_CODES,
                        expect_transmission=False,
                    )
                    and get_enabled_state() is False
                ):
                    test_passed = True
                else:
                    log_error("CEC state or disabled key press output did not match")
    finally:
        current_enabled = get_enabled_state()
        if current_enabled is not original_enabled:
            if not set_cec_enabled_and_verify(original_enabled):
                log_error("Failed to restore the original CEC setting")
                cleanup_succeeded = False

    return report_testcase_result(
        "TCID16_Send_Keypress_Event_CEC_Disabled",
        test_passed and cleanup_succeeded,
        start_time,
    )
