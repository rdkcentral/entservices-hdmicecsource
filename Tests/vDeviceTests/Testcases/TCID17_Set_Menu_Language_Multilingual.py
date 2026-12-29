"""
/**
 * @file TCID17_Set_Menu_Language_Multilingual.py
 * @brief L3 HDMI CEC Set Menu Language receive-path testcase.
 *
 * @testcase TCID17_Set_Menu_Language_Multilingual
 * @details Emulates TV broadcasts with representative ISO 639-2/T language
 *          codes and verifies that the Source receives each exact CEC frame.
 *
 * @expected_result
 *  - The Source journal contains each injected Set Menu Language frame.
 *  - The original CEC state is unchanged.
 */
"""

import time

from helpers.menu_language_helpers import (
    MENU_LANGUAGES,
    frame_text,
    post_menu_language,
    wait_for_menu_language_frame,
)
from helpers.source_vdevice_helpers import get_enabled_state
from utils import (
    log_error,
    log_info,
    log_success,
    report_testcase_result,
)


def run_test():
    start_time = time.perf_counter()
    test_passed = False

    log_info(
        "Scenario: emulate TV Set Menu Language broadcasts using Chinese, "
        "English, French, and Spanish."
    )
    enabled = get_enabled_state()
    if enabled is not True:
        log_error(f"CEC must be enabled for this receive-path test; got {enabled}")
    else:
        for language_name, code in MENU_LANGUAGES:
            posted = post_menu_language(language_name, code)
            if posted is None:
                break
            journal_since, frame = posted
            if not wait_for_menu_language_frame(
                journal_since,
                frame,
                language_name,
                code,
            ):
                break
        else:
            test_passed = True
            log_success(
                "The Source received all representative Set Menu Language frames."
            )

    return report_testcase_result(
        "TCID17_Set_Menu_Language_Multilingual",
        test_passed,
        start_time,
    )
