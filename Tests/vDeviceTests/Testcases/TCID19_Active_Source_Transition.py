"""
/**
 * @file TCID19_Active_Source_Transition.py
 * @brief L3 HDMI CEC active-source transition testcase.
 *
 * @testcase TCID19_Active_Source_Transition
 * @details Establishes the local Source as active without One Touch Play, then
 *          verifies a competing Playback device makes it inactive.
 *
 * @expected_result
 *  - Set Stream Path to the local physical address makes getActiveSourceStatus true.
 *  - A competing Active Source frame changes getActiveSourceStatus to false.
 *  - No OTP API is called.
 */
"""

from helpers.active_source_transition_helpers import (
    run_active_source_transition_case,
)


def run_test():
    return run_active_source_transition_case(
        cec_enabled=True,
        testcase_name="TCID19_Active_Source_Transition",
    )
