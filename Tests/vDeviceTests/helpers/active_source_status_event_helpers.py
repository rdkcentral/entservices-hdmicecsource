import time

from helpers.active_source_otp_helpers import (
    get_active_source_status,
    physical_address_bytes,
    post_competing_active_source,
    read_local_physical_address,
    select_competing_device_port,
    wait_for_active_source_status,
)
from helpers.otp_standby_helpers import perform_otp_action
from helpers.source_vdevice_helpers import (
    TEST_DEVICE_LOGICAL_ADDRESS,
    TEST_DEVICE_PORT,
    add_test_playback_device,
    announce_test_playback_device,
    cleanup_test_playback_device,
    get_enabled_state,
    get_otp_enabled_state,
    get_stable_device_addresses,
    post_cec_frame,
    set_cec_enabled,
    set_otp_enabled,
    wait_for_device_list,
)
from utils import (
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    log_success,
    open_jsonrpc_event_subscription,
    receive_jsonrpc_event,
    report_testcase_result,
)


EVENT_NAME = "onActiveSourceStatusUpdated"
SUBSCRIPTION_ID = "ID_onActiveSourceStatusUpdated"
EVENT_TIMEOUT_SECONDS = 8
DISABLED_EVENT_TIMEOUT_SECONDS = 2
DEVICE_LIST_TIMEOUT_SECONDS = 10
POLL_INTERVAL_SECONDS = 0.5


def _active_source_notification_matches(notification, expected_status):
    if not isinstance(notification, dict):
        return False
    params = notification.get("params")
    return (
        notification.get("jsonrpc") == "2.0"
        and notification.get("method")
        == f"{SUBSCRIPTION_ID}.{EVENT_NAME}"
        and isinstance(params, dict)
        and type(params.get("status")) is bool
        and params["status"] is expected_status
    )


def _wait_for_active_source_notification(connection, expected_status):
    notification, error = receive_jsonrpc_event(
        connection,
        EVENT_NAME,
        SUBSCRIPTION_ID,
        EVENT_TIMEOUT_SECONDS,
    )
    if error:
        log_error(error)
        return False
    if notification is None:
        log_error(
            "Timed out waiting for onActiveSourceStatusUpdated with "
            f"status={str(expected_status).lower()}"
        )
        return False
    if not _active_source_notification_matches(notification, expected_status):
        log_error(
            "Received an unexpected onActiveSourceStatusUpdated notification: "
            f"{notification}"
        )
        return False

    log_success(
        "Received onActiveSourceStatusUpdated with "
        f"status={str(expected_status).lower()}"
    )
    return True


def _wait_for_no_active_source_notification(
    connection,
    subscription_id,
    description,
):
    notification, error = receive_jsonrpc_event(
        connection,
        EVENT_NAME,
        subscription_id,
        DISABLED_EVENT_TIMEOUT_SECONDS,
    )
    if error:
        log_error(error)
        return False
    if notification is not None:
        log_error(
            "Unexpected onActiveSourceStatusUpdated notification while CEC "
            f"was disabled after {description}: {notification}"
        )
        return False

    log_success(
        "No onActiveSourceStatusUpdated notification while CEC was disabled "
        f"after {description}"
    )
    return True


def _expect_disabled_active_source_frame(
    connection,
    subscription_id,
    post_frame,
    description,
):
    if not post_frame():
        return False
    if not _wait_for_no_active_source_notification(
        connection,
        subscription_id,
        description,
    ):
        return False
    if not wait_for_active_source_status(
        False,
        timeout=DISABLED_EVENT_TIMEOUT_SECONDS,
    ):
        log_error(
            "getActiveSourceStatus changed while CEC was disabled after "
            f"{description}"
        )
        return False
    return True


def _post_routing_change(from_address, to_address):
    payload = (
        (0x0F, 0x80)
        + physical_address_bytes(from_address)
        + physical_address_bytes(to_address)
    )
    from_text = ".".join(f"{component:X}" for component in from_address)
    to_text = ".".join(f"{component:X}" for component in to_address)
    return post_cec_frame(
        payload,
        f"Routing Change {from_text} -> {to_text}",
    )


def _select_competing_port(source_address):
    if source_address != (TEST_DEVICE_PORT, 0, 0, 0):
        return TEST_DEVICE_PORT
    return select_competing_device_port(source_address)


def _prepare_competing_device(initial_addresses, port):
    if TEST_DEVICE_LOGICAL_ADDRESS in initial_addresses:
        log_info(
            "Using the already-discovered Playback device at logical address 4"
        )
        return initial_addresses, False

    if not add_test_playback_device(port=port):
        log_error("Failed to add a virtual Playback device")
        return None, False
    if not announce_test_playback_device(port=port):
        log_error("Failed to announce the virtual Playback device")
        return None, True

    expected_addresses = initial_addresses | {TEST_DEVICE_LOGICAL_ADDRESS}
    if wait_for_device_list(
        expected_addresses=expected_addresses,
        timeout=DEVICE_LIST_TIMEOUT_SECONDS,
        interval=POLL_INTERVAL_SECONDS,
    ) is None:
        log_error("The Playback device did not appear in getDeviceList")
        return None, True
    return expected_addresses, True


def _restore_active_source_status(
    original_status,
    source_address,
    competing_address,
):
    current_status = get_active_source_status()
    if current_status is original_status:
        return True
    if current_status is None:
        return False
    if source_address is None or competing_address is None:
        log_error(
            "Cannot restore active-source status without both physical addresses"
        )
        return False

    if original_status:
        from_address, to_address = competing_address, source_address
    else:
        from_address, to_address = source_address, competing_address
    if not _post_routing_change(from_address, to_address):
        return False
    return wait_for_active_source_status(original_status)


class _CompetingSourceSetup:
    """Addresses and resources established before injecting active-source frames."""

    def __init__(self, initial_addresses):
        self.initial_addresses = initial_addresses
        self.device_addresses = initial_addresses
        self.device_added = False
        self.source_address = None
        self.competing_address = None
        self.competing_port = None


def _read_initial_state():
    """Return (active status, OTP enabled, stable device addresses), or None."""
    original_active_status = get_active_source_status()
    original_otp_enabled = get_otp_enabled_state()
    if original_active_status is None or original_otp_enabled is None:
        log_error("Could not read the initial active-source or OTP state")
        return None

    initial_addresses = get_stable_device_addresses(
        timeout=DEVICE_LIST_TIMEOUT_SECONDS,
        interval=POLL_INTERVAL_SECONDS,
    )
    if initial_addresses is None:
        log_error("Could not obtain a stable initial device list")
        return None
    return original_active_status, original_otp_enabled, initial_addresses


def _establish_competing_source(setup, original_otp_enabled):
    """Make the local Source active, read its address, and add a competitor."""
    setup_ready = original_otp_enabled or set_otp_enabled(True)
    if not setup_ready:
        log_error("Could not enable OTP to establish the local physical address")
    else:
        action_log_since = capture_wpeframework_journal_cursor()
        action_response = perform_otp_action()
        action_result = (
            action_response.get("result")
            if isinstance(action_response, dict)
            else None
        )
        if not isinstance(action_result, dict) or action_result.get(
            "success"
        ) is not True:
            log_error(
                "performOTPAction could not establish the local Source "
                f"state: {action_response}"
            )
            setup_ready = False

    if setup_ready and not wait_for_active_source_status(True):
        log_error("The local Source did not become the active source")
        setup_ready = False
    if setup_ready:
        setup.source_address = read_local_physical_address(action_log_since)
        setup_ready = setup.source_address is not None
    if setup_ready:
        setup.competing_port = _select_competing_port(setup.source_address)
        if setup.competing_port is None:
            setup_ready = False
        else:
            setup.competing_address = (setup.competing_port, 0, 0, 0)
            log_info(
                "Local Source physical address is "
                f"{'.'.join(f'{part:X}' for part in setup.source_address)}; "
                f"using port {setup.competing_port} for the competing device"
            )
            (
                setup.device_addresses,
                setup.device_added,
            ) = _prepare_competing_device(
                setup.initial_addresses,
                setup.competing_port,
            )
            setup_ready = setup.device_addresses is not None
    return setup_ready


def _remove_competing_device_and_restore_otp(setup, original_otp_enabled):
    """Undo _establish_competing_source(); return False if cleanup failed."""
    cleanup_succeeded = True
    if setup.device_added:
        if not cleanup_test_playback_device():
            log_error("Failed to remove the virtual Playback device")
            cleanup_succeeded = False
        else:
            restored_addresses = get_stable_device_addresses(
                timeout=DEVICE_LIST_TIMEOUT_SECONDS,
                interval=POLL_INTERVAL_SECONDS,
            )
            if restored_addresses != setup.initial_addresses:
                log_error(
                    "The initial device list was not restored: "
                    f"{restored_addresses}"
                )
                cleanup_succeeded = False
    if not set_otp_enabled(original_otp_enabled):
        log_error("Failed to restore the original OTP setting")
        cleanup_succeeded = False
    return cleanup_succeeded


def run_active_source_status_updated_event_case(expected_status, testcase_name):
    if type(expected_status) is not bool:
        log_error("Expected active-source status must be a boolean")
        return False

    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before testing active-source events")
        return False

    initial_state = _read_initial_state()
    if initial_state is None:
        return False
    original_active_status, original_otp_enabled, initial_addresses = initial_state

    setup = _CompetingSourceSetup(initial_addresses)
    connection = None
    test_passed = False
    cleanup_succeeded = True

    try:
        setup_ready = _establish_competing_source(setup, original_otp_enabled)

        if setup_ready and expected_status:
            if not post_competing_active_source(setup.competing_port):
                log_error(
                    "Could not establish an inactive baseline before testing "
                    "the true-status event"
                )
                setup_ready = False
            elif not wait_for_active_source_status(False):
                log_error(
                    "The competing Active Source did not make the local Source "
                    "inactive"
                )
                setup_ready = False

        if setup_ready:
            connection = open_jsonrpc_event_subscription(
                EVENT_NAME,
                SUBSCRIPTION_ID,
            )
            if connection is None:
                setup_ready = False

        if setup_ready:
            if expected_status:
                frame_sent = _post_routing_change(
                    setup.competing_address,
                    setup.source_address,
                )
                description = "Routing Change to the local Source"
            else:
                frame_sent = post_competing_active_source(setup.competing_port)
                description = "competing Active Source"

            if not frame_sent:
                log_error(f"Failed to inject {description}")
            elif not _wait_for_active_source_notification(
                connection,
                expected_status,
            ):
                pass
            elif not wait_for_active_source_status(expected_status):
                log_error(
                    "getActiveSourceStatus did not become "
                    f"{str(expected_status).lower()} after {description}"
                )
            else:
                addresses_after = get_stable_device_addresses(
                    timeout=DEVICE_LIST_TIMEOUT_SECONDS,
                    interval=POLL_INTERVAL_SECONDS,
                )
                if addresses_after != setup.device_addresses:
                    log_error(
                        "Active-source changes unexpectedly modified "
                        f"getDeviceList: {addresses_after}"
                    )
                else:
                    test_passed = True
    finally:
        if connection is not None:
            connection.close()
        if not _restore_active_source_status(
            original_active_status,
            setup.source_address,
            setup.competing_address,
        ):
            log_error("Failed to restore the original active-source state")
            cleanup_succeeded = False
        if not _remove_competing_device_and_restore_otp(
            setup,
            original_otp_enabled,
        ):
            cleanup_succeeded = False

    return report_testcase_result(
        testcase_name,
        test_passed and cleanup_succeeded,
        start_time,
    )


def run_active_source_status_updated_event_disabled_case(testcase_name):
    start_time = time.perf_counter()
    if get_enabled_state() is not True:
        log_error("CEC must be enabled before this testcase starts")
        return False

    initial_state = _read_initial_state()
    if initial_state is None:
        return False
    original_active_status, original_otp_enabled, initial_addresses = initial_state

    setup = _CompetingSourceSetup(initial_addresses)
    connection = None
    restore_cec = False
    test_passed = False
    cleanup_succeeded = True

    try:
        setup_ready = _establish_competing_source(setup, original_otp_enabled)

        if setup_ready:
            if not post_competing_active_source(setup.competing_port):
                log_error("Could not establish an inactive baseline")
                setup_ready = False
            elif not wait_for_active_source_status(False):
                log_error("The competing Active Source did not make the local Source inactive")
                setup_ready = False

        if setup_ready:
            restore_cec = True
            if not set_cec_enabled(False):
                log_error("Failed to disable CEC")
            elif get_enabled_state() is not False:
                log_error("getEnabled did not report CEC disabled")
            elif not wait_for_active_source_status(False):
                log_error(
                    "The inactive Source state did not persist after disabling CEC"
                )
            else:
                subscription_id = f"{SUBSCRIPTION_ID}_CEC_Disabled"
                connection = open_jsonrpc_event_subscription(
                    EVENT_NAME,
                    subscription_id,
                )
                if connection is None:
                    log_error(
                        "Could not subscribe to onActiveSourceStatusUpdated "
                        "while CEC was disabled"
                    )
                else:
                    frames_passed = _expect_disabled_active_source_frame(
                        connection,
                        subscription_id,
                        lambda: _post_routing_change(
                            setup.competing_address,
                            setup.source_address,
                        ),
                        "Routing Change to the local Source",
                    )
                    if frames_passed:
                        frames_passed = _expect_disabled_active_source_frame(
                            connection,
                            subscription_id,
                            lambda: post_competing_active_source(
                                setup.competing_port
                            ),
                            "competing Active Source",
                        )
                    test_passed = frames_passed
    finally:
        if connection is not None:
            connection.close()
        if restore_cec:
            log_info("Restoring CEC enabled state")
            if not set_cec_enabled(True) or get_enabled_state() is not True:
                log_error("Failed to restore CEC to enabled")
                cleanup_succeeded = False

        if get_enabled_state() is True:
            if not _restore_active_source_status(
                original_active_status,
                setup.source_address,
                setup.competing_address,
            ):
                log_error("Failed to restore the original active-source state")
                cleanup_succeeded = False
        else:
            log_error(
                "Cannot restore the original active-source state while CEC "
                "is disabled"
            )
            cleanup_succeeded = False

        if not _remove_competing_device_and_restore_otp(
            setup,
            original_otp_enabled,
        ):
            cleanup_succeeded = False

    return report_testcase_result(
        testcase_name,
        test_passed and cleanup_succeeded,
        start_time,
    )
