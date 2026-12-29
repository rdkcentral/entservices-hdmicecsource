"""
/**
 * @file TCID38_On_Active_Source_Status_Updated_True_Event.py
 * @brief L3 HDMI CEC Source active-source status event testcase.
 *
 * @testcase TCID38_On_Active_Source_Status_Updated_True_Event
 * @details Routes to the local Source and verifies the true-status
 *          onActiveSourceStatusUpdated notification.
 *
 * @expected_result
 *  - The notification method is ID_onActiveSourceStatusUpdated.onActiveSourceStatusUpdated.
 *  - The notification parameter status is the boolean true.
 */
"""

from helpers.active_source_status_event_helpers import (
    run_active_source_status_updated_event_case,
)


def run_test():
    return run_active_source_status_updated_event_case(
        True,
        "TCID38_On_Active_Source_Status_Updated_True_Event",
    )
