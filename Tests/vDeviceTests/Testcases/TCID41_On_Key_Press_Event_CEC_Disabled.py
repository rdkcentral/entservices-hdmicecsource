"""
/**
 * @file TCID41_On_Key_Press_Event_CEC_Disabled.py
 * @brief L3 HDMI CEC Source negative key-press event testcase.
 *
 * @testcase TCID41_On_Key_Press_Event_CEC_Disabled
 * @details Disables CEC, injects TV User Control Pressed, and verifies that no
 *          onKeyPressEvent notification is emitted.
 */
"""

from helpers.key_event_notification_helpers import (
    run_key_event_notification_case,
)


def run_test():
    return run_key_event_notification_case(
        event_name="onKeyPressEvent",
        subscription_id="ID_onKeyPressEvent_CEC_Disabled",
        fixture_name="TV_User_Control_Pressed.yaml",
        expected_params={"logicalAddress": 0, "keyCode": 65},
        cec_disabled=True,
        testcase_name="TCID41_On_Key_Press_Event_CEC_Disabled",
    )
