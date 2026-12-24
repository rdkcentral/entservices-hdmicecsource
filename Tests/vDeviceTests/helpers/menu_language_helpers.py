import re
import time

from helpers.source_vdevice_helpers import (
    SOURCE_RECEIVED_CEC_FRAME_PATTERN,
    post_cec_frame,
)
from utils import (
    capture_wpeframework_journal_cursor,
    log_error,
    log_info,
    log_success,
    post_hdmicec_fixture,
    read_wpeframework_journal_since,
)


BROADCAST_HEADER = 0x0F
SET_MENU_LANGUAGE_OPCODE = 0x32
ENGLISH_LANGUAGE_FIXTURE = "Device_Set_Menu_Language.yaml"
MENU_LANGUAGES = (
    ("Chinese", "zho"),
    ("English", "eng"),
    ("French", "fra"),
    ("Spanish", "spa"),
)
RECEIVED_CEC_FRAME_PATTERN = re.compile(
    r"Received CEC Frame:\s*:\s*((?:[0-9A-F]{2}\s*)+)",
    re.IGNORECASE,
)
FRAME_TIMEOUT_SECONDS = 5
POLL_INTERVAL_SECONDS = 0.5


def menu_language_frame(language_code):
    return (
        BROADCAST_HEADER,
        SET_MENU_LANGUAGE_OPCODE,
        *language_code.encode("ascii"),
    )


def frame_text(frame):
    return " ".join(f"{byte:02X}" for byte in frame)


def post_menu_language(language_name, code, journal_since=None):
    frame = menu_language_frame(code)
    description = f"TV Set Menu Language {language_name} ({code})"
    log_info(
        f"TV emulation sends Set Menu Language {language_name} ({code}); "
        f"expected frame: {frame_text(frame)}"
    )

    if journal_since is None:
        journal_since = capture_wpeframework_journal_cursor()
    if journal_since is None:
        log_error(
            "Could not mark the WPEFramework journal before posting "
            f"Set Menu Language {language_name} ({code})"
        )
        return None

    if code == "eng":
        posted = post_hdmicec_fixture(ENGLISH_LANGUAGE_FIXTURE)
    else:
        posted = post_cec_frame(frame, description)
    if not posted:
        log_error(f"Failed to post Set Menu Language {language_name} ({code})")
        return None
    return journal_since, frame


def wait_for_menu_language_frame(timestamp, expected_frame, language_name, code):
    deadline = time.monotonic() + FRAME_TIMEOUT_SECONDS
    last_journal = ""
    journal_read_failed = False
    journal_read_succeeded = False

    while True:
        if journal_read_failed:
            journal = read_wpeframework_journal_since(
                timestamp,
                log_errors=False,
            )
        else:
            journal = read_wpeframework_journal_since(timestamp)
        if journal is None:
            journal_read_failed = True
        else:
            journal_read_failed = False
            journal_read_succeeded = True
            last_journal = journal

            for line in journal.splitlines():
                match = RECEIVED_CEC_FRAME_PATTERN.search(line)
                if match is None:
                    continue
                frame = tuple(
                    int(byte, 16)
                    for byte in re.findall(r"[0-9A-F]{2}", match.group(1))
                )
                if frame == expected_frame:
                    log_success(
                        f"Source received Set Menu Language {language_name} ({code}): "
                        f"{frame_text(frame)}"
                    )
                    log_info(f"  Matched Source journal line: {line.strip()}")
                    return True

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            if journal_read_failed and not journal_read_succeeded:
                log_error(
                    "Could not read the journal while checking Set Menu Language"
                )
                return False
            log_error(
                f"Timed out waiting for Set Menu Language {language_name} ({code}); "
                f"expected frame={frame_text(expected_frame)}, "
                f"journal tail={last_journal[-2000:]!r}"
            )
            return False
        time.sleep(min(POLL_INTERVAL_SECONDS, remaining))


def wait_for_no_source_cec_frames(timestamp, observation_seconds):
    log_info(
        "Checking that the Source receives no CEC frames while CEC is disabled "
        f"for {observation_seconds} second(s)."
    )
    time.sleep(max(0, observation_seconds))
    journal = read_wpeframework_journal_since(timestamp)
    if journal is None:
        log_error("Could not read the journal while CEC was disabled")
        return False

    received_lines = [
        line.strip()
        for line in journal.splitlines()
        if SOURCE_RECEIVED_CEC_FRAME_PATTERN.search(line)
    ]
    if received_lines:
        log_error(
            "The Source received a CEC frame while CEC was disabled: "
            f"{received_lines!r}; journal tail={journal[-2000:]!r}"
        )
        return False

    log_success(
        "No Source CEC receive frames were logged for "
        f"{observation_seconds} second(s) while CEC was disabled."
    )
    return True
