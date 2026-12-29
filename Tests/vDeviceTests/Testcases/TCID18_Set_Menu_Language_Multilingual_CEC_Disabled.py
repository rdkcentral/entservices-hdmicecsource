"""
/**
 * @file TCID18_Set_Menu_Language_Multilingual_CEC_Disabled.py
 * @brief L3 HDMI CEC Set Menu Language disabled-state testcase.
 *
 * @testcase TCID18_Set_Menu_Language_Multilingual_CEC_Disabled
 * @details Emulates the TV sending representative language broadcasts while
 *          CEC is disabled and verifies that the Source receives no frames.
 *
 * @expected_result
 *  - getEnabled remains disabled while the language broadcasts are posted.
 *  - No CEC frame is received by the Source.
 *  - The original CEC setting is restored after the test.
 */
"""

import time

from helpers.menu_language_helpers import (
    MENU_LANGUAGES,
    post_menu_language,
    wait_for_no_source_cec_frames,
)
from helpers.source_vdevice_helpers import (
    get_enabled_state,
    set_cec_enabled_and_verify,
)
from utils import (
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    log_success,
    report_testcase_result,
)


NO_FRAME_OBSERVATION_SECONDS = 1


def run_test():
    start_time = time.perf_counter()
    original_enabled = get_enabled_state()
    if original_enabled is None:
        log_error("Could not read the initial CEC enabled state")
        return False

    test_passed = False
    cleanup_succeeded = True
    try:
        if original_enabled is not True and not set_cec_enabled_and_verify(True):
            log_error("Could not enable CEC before the disabled-state check")
        else:
            log_info(
                "Scenario: while CEC is disabled, emulate TV Set Menu Language "
                "broadcasts using Chinese, English, French, and Spanish."
            )
            log_info("Disabling CEC before posting the language broadcasts.")
            if not set_cec_enabled_and_verify(False):
                log_error("Failed to disable CEC for the language scenario")
            else:
                log_since = capture_wpeframework_journal_cursor()
                all_frames_posted = log_since is not None
                if all_frames_posted:
                    for language_name, code in MENU_LANGUAGES:
                        if post_menu_language(
                            language_name,
                            code,
                            journal_since=log_since,
                        ) is None:
                            all_frames_posted = False
                            break

                if all_frames_posted:
                    if get_enabled_state() is not False:
                        log_error(
                            "CEC did not remain disabled after the language "
                            "broadcasts"
                        )
                    else:
                        log_success(
                            "Confirmed CEC remains disabled after all "
                            "language broadcasts."
                        )
                        test_passed = wait_for_no_source_cec_frames(
                            log_since,
                            NO_FRAME_OBSERVATION_SECONDS,
                        )
    finally:
        current_enabled = get_enabled_state()
        if current_enabled is not original_enabled:
            if not set_cec_enabled_and_verify(original_enabled):
                log_error("Failed to restore the original CEC setting")
                cleanup_succeeded = False

    return report_testcase_result(
        "TCID18_Set_Menu_Language_Multilingual_CEC_Disabled",
        test_passed and cleanup_succeeded,
        start_time,
    )
