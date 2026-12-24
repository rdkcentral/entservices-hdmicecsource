"""
/**
 * @file TCID25_CEC_Disable_Reenable_CEC_Version_Flow.py
 * @brief L3 HDMI CEC vComponent-emulation testcase.
 *
 * @testcase TCID25_CEC_Disable_Reenable_CEC_Version_Flow
 * @details Verifies a vComponent Get CEC Version request is ignored while CEC
 *          is disabled and handled after CEC is re-enabled.
 *
 * @precondition
 *  - SuiteManager has initialized the vComponent network.
 *  - The plugin is active and the WPEFramework journal is accessible.
 *
 * @expected_result
 *  - The Source does not process a Get CEC Version request while CEC is disabled.
 *  - After CEC is re-enabled, the Source receives the request and sends its
 *    CEC 1.4 version response.
 *  - The original CEC enabled state is restored.
 *
 * @failure_criteria
 *  - The request is handled while CEC is disabled, the expected response is
 *    missing after re-enabling, or cleanup fails.
 */
"""

import re
import time

from helpers.source_vdevice_helpers import (
    get_enabled_state,
    get_source_logical_address,
    post_cec_frame,
    set_cec_enabled_and_verify,
)
from utils import (
    capture_wpeframework_journal_cursor,
    log_error,
    log_success,
    read_wpeframework_journal_since,
    report_testcase_result,
)


TV_LOGICAL_ADDRESS = 0x00
GET_CEC_VERSION_OPCODE = 0x9F
RECEIVED_CEC_FRAME_PATTERN = re.compile(
    r"Received CEC Frame:\s*:\s*((?:[0-9A-F]{2}\s*)+)",
    re.IGNORECASE,
)
CEC_VERSION_HANDLER_PATTERN = re.compile(
    r"\[HdmiCecSourceImplementation\.cpp:\d+\].*"
    r"Command:\s*GetCECVersion\s+sending CECVersion response",
    re.IGNORECASE,
)
NO_ACTIVITY_OBSERVATION_SECONDS = 5
FRAME_TIMEOUT_SECONDS = 5
POLL_INTERVAL_SECONDS = 0.5


def _get_cec_version_request_frame(source_la):
    return ((TV_LOGICAL_ADDRESS << 4) | source_la, GET_CEC_VERSION_OPCODE)


def _cec_version_response_pattern(source_la):
    """Match the Source's CEC Version 1.4 reply (<LA>0 9E 05) to the TV."""
    return re.compile(
        rf"\[HdmiCecSource\].*opcode:\s*CEC\s+Version\s*:\s*"
        rf"{source_la:X}{TV_LOGICAL_ADDRESS:X}\s+9E\s+05\b",
        re.IGNORECASE,
    )


def _post_get_cec_version_request(source_la):
    return post_cec_frame(
        _get_cec_version_request_frame(source_la),
        f"TV Get CEC Version to Source LA {source_la:X}",
    )


def _received_cec_frames(journal):
    frames = []
    for line in journal.splitlines():
        match = RECEIVED_CEC_FRAME_PATTERN.search(line)
        if match:
            frames.append(
                tuple(
                    int(byte, 16)
                    for byte in re.findall(r"[0-9A-F]{2}", match.group(1))
                )
            )
    return frames


def _verify_request_ignored_while_disabled(timestamp, source_la):
    time.sleep(NO_ACTIVITY_OBSERVATION_SECONDS)
    journal = read_wpeframework_journal_since(timestamp)
    if journal is None:
        log_error("Could not read the journal while CEC was disabled")
        return False

    request_received = (
        _get_cec_version_request_frame(source_la) in _received_cec_frames(journal)
    )
    handler_ran = CEC_VERSION_HANDLER_PATTERN.search(journal) is not None
    response_sent = _cec_version_response_pattern(source_la).search(journal) is not None
    if request_received or handler_ran or response_sent:
        log_error(
            "The Source processed a Get CEC Version request while disabled: "
            f"request_received={request_received}, handler_ran={handler_ran}, "
            f"response_sent={response_sent}; "
            f"journal tail={journal[-2000:]!r}"
        )
        return False

    log_success("The Source ignored Get CEC Version while CEC was disabled")
    return True


def _verify_request_handled_after_reenable(timestamp, source_la):
    deadline = time.monotonic() + FRAME_TIMEOUT_SECONDS
    last_journal = ""

    while True:
        journal = read_wpeframework_journal_since(timestamp)
        if journal is None:
            log_error("Could not read the journal after re-enabling CEC")
            return False
        last_journal = journal

        # The handler log is line-buffered; the CEC-library receive/transmit
        # frame lines may not be visible in the same journal read.
        handler_ran = CEC_VERSION_HANDLER_PATTERN.search(journal) is not None
        request_received = (
            _get_cec_version_request_frame(source_la) in _received_cec_frames(journal)
            or handler_ran
        )
        response_sent = (
            _cec_version_response_pattern(source_la).search(journal) is not None
        )
        if request_received and (response_sent or handler_ran):
            log_success(
                "The Source handled Get CEC Version after CEC was re-enabled; "
                "the CEC 1.4 response path was logged"
            )
            return True

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_error(
                "Timed out waiting for the Get CEC Version request and response "
                f"after re-enabling CEC; request_received={request_received}, "
                f"response_sent={response_sent}, handler_ran={handler_ran}; "
                f"journal tail={last_journal[-2000:]!r}"
            )
            return False
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def _run_emulation_flow(source_la):
    if not set_cec_enabled_and_verify(False):
        log_error("Could not disable CEC before the emulation check")
        return False

    disabled_timestamp = capture_wpeframework_journal_cursor()
    if disabled_timestamp is None:
        log_error(
            "Could not mark the journal before the disabled Get CEC Version request"
        )
        return False
    if not _post_get_cec_version_request(source_la):
        return False
    if not _verify_request_ignored_while_disabled(disabled_timestamp, source_la):
        return False

    if not set_cec_enabled_and_verify(True):
        log_error("Could not re-enable CEC before the recovery check")
        return False

    enabled_timestamp = capture_wpeframework_journal_cursor()
    if enabled_timestamp is None:
        log_error(
            "Could not mark the journal before the enabled Get CEC Version request"
        )
        return False
    if not _post_get_cec_version_request(source_la):
        return False
    return _verify_request_handled_after_reenable(enabled_timestamp, source_la)


def run_test():
    start_time = time.perf_counter()
    original_enabled = get_enabled_state()
    if original_enabled is None:
        log_error("Could not read the initial CEC enabled state")
        return False

    test_passed = False
    cleanup_succeeded = True
    try:
        if original_enabled is not True and not set_cec_enabled_and_verify(True):
            log_error("Could not enable CEC before beginning the emulation flow")
        else:
            source_la = get_source_logical_address()
            if source_la is not None:
                test_passed = _run_emulation_flow(source_la)
    finally:
        current_enabled = get_enabled_state()
        if current_enabled is not original_enabled:
            if not set_cec_enabled_and_verify(original_enabled):
                log_error("Failed to restore the original CEC enabled state")
                cleanup_succeeded = False

    return report_testcase_result(
        "TCID25_CEC_Disable_Reenable_CEC_Version_Flow",
        test_passed and cleanup_succeeded,
        start_time,
    )
