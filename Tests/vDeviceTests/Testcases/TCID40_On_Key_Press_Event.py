"""
/**
 * @file TCID40_On_Key_Press_Event.py
 * @brief L3 HDMI CEC Source key-press event testcase.
 *
 * @testcase TCID40_On_Key_Press_Event
 * @details Injects TV User Control Pressed for key code 65 and verifies the
 *          onKeyPressEvent notification from logical address 0.
 */
"""

from helpers.key_event_notification_helpers import (
    run_key_event_notification_case,
)


def run_test():
    return run_key_event_notification_case(
        event_name="onKeyPressEvent",
        subscription_id="ID_onKeyPressEvent",
        fixture_name="TV_User_Control_Pressed.yaml",
        expected_params={"logicalAddress": 0, "keyCode": 65},
        cec_disabled=False,
        testcase_name="TCID40_On_Key_Press_Event",
    )
