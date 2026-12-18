from utils import (
    log_error,
    log_success,
    post_hdmicec_fixture,
    receive_jsonrpc_event,
)


STANDBY_EVENT = "standbyMessageReceived"
STANDBY_SUBSCRIPTION_ID = "ID_standbyMessageReceived"
STANDBY_EVENT_TIMEOUT_SECONDS = 5
STANDBY_DISABLED_EVENT_TIMEOUT_SECONDS = 2


def post_standby_message_fixture(fixture_name):
    return post_hdmicec_fixture(
        fixture_name,
        f"Failed to apply Standby fixture {fixture_name}",
    )


def wait_for_standby_message_event(
    connection,
    expected_logical_address,
    context,
    timeout=STANDBY_EVENT_TIMEOUT_SECONDS,
):
    notification, error = receive_jsonrpc_event(
        connection,
        STANDBY_EVENT,
        STANDBY_SUBSCRIPTION_ID,
        timeout,
    )
    if error:
        log_error(error)
        return False
    if notification is None:
        log_error(
            f"Timed out waiting for {STANDBY_EVENT} {context}"
        )
        return False

    params = notification.get("params")
    if (
        notification.get("jsonrpc") != "2.0"
        or notification.get("method")
        != f"{STANDBY_SUBSCRIPTION_ID}.{STANDBY_EVENT}"
        or not isinstance(params, dict)
        or type(params.get("logicalAddress")) is not int
        or params["logicalAddress"] != expected_logical_address
    ):
        log_error(
            f"{STANDBY_EVENT} had unexpected parameters {context}: "
            f"{notification}"
        )
        return False

    log_success(
        f"{STANDBY_EVENT} received with logicalAddress="
        f"{expected_logical_address} {context}"
    )
    return True


def expect_no_standby_message_event(
    connection,
    context,
    timeout=STANDBY_DISABLED_EVENT_TIMEOUT_SECONDS,
):
    notification, error = receive_jsonrpc_event(
        connection,
        STANDBY_EVENT,
        STANDBY_SUBSCRIPTION_ID,
        timeout,
    )
    if error:
        log_error(error)
        return False
    if notification is not None:
        log_error(
            "Unexpected standbyMessageReceived notification while CEC was "
            f"disabled {context}: {notification}"
        )
        return False

    log_success(
        f"No standbyMessageReceived notification while CEC was disabled {context}"
    )
    return True
