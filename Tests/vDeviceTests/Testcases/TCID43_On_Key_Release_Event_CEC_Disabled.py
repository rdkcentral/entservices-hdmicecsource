"""
/**
 * @file TCID43_On_Key_Release_Event_CEC_Disabled.py
 * @brief L3 HDMI CEC Source negative key-release event testcase.
 *
 * @testcase TCID43_On_Key_Release_Event_CEC_Disabled
 * @details Disables CEC, injects TV User Control Released, and verifies that no
 *          onKeyReleaseEvent notification is emitted.
 */
"""

from helpers.key_event_notification_helpers import (
    run_key_event_notification_case,
)


def run_test():
    return run_key_event_notification_case(
        event_name="onKeyReleaseEvent",
        subscription_id="ID_onKeyReleaseEvent_CEC_Disabled",
        fixture_name="TV_User_Control_Released.yaml",
        expected_params={"logicalAddress": 0},
        cec_disabled=True,
        testcase_name="TCID43_On_Key_Release_Event_CEC_Disabled",
    )
