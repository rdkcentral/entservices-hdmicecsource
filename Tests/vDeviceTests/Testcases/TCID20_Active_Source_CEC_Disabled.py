"""
/**
 * @file TCID20_Active_Source_CEC_Disabled.py
 * @brief L3 HDMI CEC Source testcase.
 *
 * @testcase TCID20_Active_Source_CEC_Disabled
 * @details Establishes the local Source as active, disables CEC, and verifies
 *          a competing Active Source frame is ignored.
 */
"""

from helpers.active_source_transition_helpers import (
    run_active_source_transition_case,
)


def run_test():
    return run_active_source_transition_case(
        cec_enabled=False,
        testcase_name="TCID20_Active_Source_CEC_Disabled",
    )
