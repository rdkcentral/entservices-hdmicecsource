"""
/**
 * @file TCID42_On_Key_Release_Event.py
 * @brief L3 HDMI CEC Source key-release event testcase.
 *
 * @testcase TCID42_On_Key_Release_Event
 * @details Injects TV User Control Released and verifies the
 *          onKeyReleaseEvent notification from logical address 0.
 */
"""

from helpers.key_event_notification_helpers import (
    run_key_event_notification_case,
)


def run_test():
    return run_key_event_notification_case(
        event_name="onKeyReleaseEvent",
        subscription_id="ID_onKeyReleaseEvent",
        fixture_name="TV_User_Control_Released.yaml",
        expected_params={"logicalAddress": 0},
        cec_disabled=False,
        testcase_name="TCID42_On_Key_Release_Event",
    )
