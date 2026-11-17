"""
/**
 * @file TCID39_On_Active_Source_Status_Updated_Event_CEC_Disabled.py
 * @brief L3 HDMI CEC Source negative event testcase.
 *
 * @testcase TCID39_On_Active_Source_Status_Updated_Event_CEC_Disabled
 * @details Disables CEC, injects frames that would produce true and false
 *          active-source status notifications, and verifies neither event
 *          nor status change occurs.
 */
"""

from helpers.active_source_status_event_helpers import (
    run_active_source_status_updated_event_disabled_case,
)


def run_test():
    return run_active_source_status_updated_event_disabled_case(
        "TCID39_On_Active_Source_Status_Updated_Event_CEC_Disabled",
    )
