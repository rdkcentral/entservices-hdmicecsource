"""
/**
 * @file TCID37_On_Active_Source_Status_Updated_False_Event.py
 * @brief L3 HDMI CEC Source active-source status event testcase.
 *
 * @testcase TCID37_On_Active_Source_Status_Updated_False_Event
 * @details Activates a competing Playback device and verifies the false-status
 *          onActiveSourceStatusUpdated notification.
 *
 * @expected_result
 *  - The notification method is ID_onActiveSourceStatusUpdated.onActiveSourceStatusUpdated.
 *  - The notification parameter status is the boolean false.
 */
"""

from helpers.active_source_status_event_helpers import (
    run_active_source_status_updated_event_case,
)


def run_test():
    return run_active_source_status_updated_event_case(
        False,
        "TCID37_On_Active_Source_Status_Updated_False_Event",
    )
