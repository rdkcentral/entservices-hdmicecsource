import time

from helpers.source_vdevice_helpers import (
    get_enabled_state,
    post_fixture_to_source,
    set_cec_enabled,
)
from utils import (
    log_error,
    log_info,
    log_success,
    open_jsonrpc_event_subscription,
    receive_jsonrpc_event,
    report_testcase_result,
)


EVENT_TIMEOUT_SECONDS = 8
DISABLED_EVENT_TIMEOUT_SECONDS = 2


def _notification_matches(
    notification,
    event_name,
    subscription_id,
    expected_params,
):
    if not isinstance(notification, dict):
        return False
    params = notification.get("params")
    if (
        notification.get("jsonrpc") != "2.0"
        or notification.get("method") != f"{subscription_id}.{event_name}"
        or not isinstance(params, dict)
        or set(params) != set(expected_params)
    ):
        return False
    return all(
        type(params[key]) is type(expected_value)
        and params[key] == expected_value
        for key, expected_value in expected_params.items()
    )


def _inject_fixture(fixture_name):
    # The TV fixtures are addressed to LA 3; deliver them to the Source's LA.
    if not post_fixture_to_source(fixture_name):
        log_error(f"Failed to inject {fixture_name}")
        return False
    return True


def run_key_event_notification_case(
    event_name,
    subscription_id,
    fixture_name,
    expected_params,
    cec_disabled,
    testcase_name,
):
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing key event notifications")
        return False

    connection = open_jsonrpc_event_subscription(
        event_name,
        subscription_id,
    )
    if connection is None:
        return False

    test_passed = False
    cleanup_succeeded = True
    restore_cec = False
    try:
        if cec_disabled:
            restore_cec = True
            if not set_cec_enabled(False):
                log_error("Failed to disable CEC")
            elif get_enabled_state() is not False:
                log_error("getEnabled did not report CEC disabled")
            elif not _inject_fixture(fixture_name):
                pass
            else:
                notification, error = receive_jsonrpc_event(
                    connection,
                    event_name,
                    subscription_id,
                    DISABLED_EVENT_TIMEOUT_SECONDS,
                )
                if error:
                    log_error(error)
                elif notification is not None:
                    log_error(
                        f"Unexpected {event_name} notification while CEC was "
                        f"disabled: {notification}"
                    )
                elif get_enabled_state() is not False:
                    log_error("CEC was not disabled after the event fixture")
                else:
                    log_success(
                        f"No {event_name} notification while CEC was disabled"
                    )
                    test_passed = True
        elif not _inject_fixture(fixture_name):
            pass
        else:
            notification, error = receive_jsonrpc_event(
                connection,
                event_name,
                subscription_id,
                EVENT_TIMEOUT_SECONDS,
            )
            if error:
                log_error(error)
            elif notification is None:
                log_error(f"Timed out waiting for {event_name}")
            elif not _notification_matches(
                notification,
                event_name,
                subscription_id,
                expected_params,
            ):
                log_error(
                    f"{event_name} returned an unexpected notification: "
                    f"{notification}"
                )
            else:
                log_success(f"Received expected {event_name} notification")
                test_passed = True
    finally:
        if restore_cec:
            log_info("Restoring CEC enabled state")
            if not set_cec_enabled(True) or get_enabled_state() is not True:
                log_error("Failed to restore CEC to enabled")
                cleanup_succeeded = False
        connection.close()

    return report_testcase_result(
        testcase_name,
        test_passed and cleanup_succeeded,
        start_time,
    )
