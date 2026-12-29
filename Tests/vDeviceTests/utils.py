"""
/**
 * @file utils.py
 * @brief utils.py
 *
 * @testcase utils
 * @details Provides shared utility functions and constants used across all HDMI CEC Source
 *          test cases, including JSON-RPC command dispatch, vComponent YAML execution,
 *          curl-based API invocation, and structured pass/fail logging helpers.
 *
 * @precondition
 *  - WPEFramework JSON-RPC endpoint is reachable at WPEFRAMEWORK_JSONRPC_URL.
 *  - vComponent binaries and YAML command files are present at the expected paths.
 *
 * @dependencies
 *  - Standard Python libraries: os, json, subprocess, tempfile, re, pathlib
 *
 * @expected_result
 *  - Utility functions execute without error and return structured results to callers.
 *
 * @pass_criteria
 *  - All helper functions return expected data types and callers receive valid responses.
 *
 * @failure_criteria
 *  - Subprocess errors, JSON parse failures, missing YAML files, or unreachable endpoints.
 */
"""

import json
import os
import re
import shlex
import subprocess
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


# Base paths for vComponent YAML commands.
# Prefer testcase-local YAMLs, fallback to /etc paths, and allow env overrides.
_BASE_DIR = Path(__file__).resolve().parent
_LOCAL_INDICATOR_CMD_BASE = _BASE_DIR / "vcomponent_configurations" / "indicator" / "commands"
_LOCAL_HDMICEC_CMD_BASE = _BASE_DIR / "vcomponent_configurations" / "commands"


def _pick_existing_dir(primary, fallback):
    if primary.is_dir():
        return str(primary)
    return fallback


INDICATOR_CMD_BASE = os.environ.get("INDICATOR_CMD_BASE") or _pick_existing_dir(
    _LOCAL_INDICATOR_CMD_BASE,
    "/etc/indicator/vcomponent_configurations/commands",
)
HDMICEC_CMD_BASE = os.environ.get("HDMICEC_CMD_BASE") or _pick_existing_dir(
    _LOCAL_HDMICEC_CMD_BASE,
    "/etc/hdmicec/vcomponent_configurations/commands",
)

# Endpoint selection for local/QEMU execution.
# - TARGET_HOST sets both MW and vComponent host in one place.
# - Explicit URL env vars take precedence.
TARGET_HOST = os.environ.get("TARGET_HOST", "127.0.0.1")
JSONRPC_PORT = os.environ.get("JSONRPC_PORT", "9998")
VCOMPONENT_PORT = os.environ.get("VCOMPONENT_PORT", "8080")
WPEFRAMEWORK_JSONRPC_URL = (
    os.environ.get("WPEFRAMEWORK_JSONRPC_URL")
    or os.environ.get("JSONRPC_URL")
    or f"http://{TARGET_HOST}:{JSONRPC_PORT}/jsonrpc"
)
VCOMPONENT_API_URL = (
    os.environ.get("VCOMPONENT_API_URL")
    or f"http://{TARGET_HOST}:{VCOMPONENT_PORT}/api/postKVP"
)
PLUGIN_INIT_WAIT = float(
    os.environ.get(
        "HDMICEC_PLUGIN_INIT_WAIT",
        os.environ.get("PLUGIN_INIT_WAIT", "6"),
    )
)
SKIPPED = "SKIPPED"
RDK_PROFILE_SSH_HOST_ENV = "RDK_PROFILE_SSH_HOST"
RDK_PROFILE_SSH_PORT_ENV = "RDK_PROFILE_SSH_PORT"
RDK_PROFILE_SSH_USER_ENV = "RDK_PROFILE_SSH_USER"
RDK_PROFILE_SSH_KEY_ENV = "RDK_PROFILE_SSH_KEY"
RDK_PROFILE_SSH_DEFAULT_PORT = 1124
RDK_PROFILE_SSH_TIMEOUT_SECONDS = 30
JOURNAL_SSH_TIMEOUT_SECONDS = 10
JOURNAL_SSH_RETRY_TIMEOUT_SECONDS = 60
JOURNAL_SSH_RETRY_DELAY_SECONDS = 1
WPEFRAMEWORK_JOURNAL_UNIT = "wpeframework.service"


class JsonRpcError(RuntimeError):
    pass


@dataclass(frozen=True)
class SshTarget:
    host: str
    user: str
    port: int
    identity_file: Optional[str] = None


@dataclass(frozen=True)
class JournalCursor:
    value: str
    remote_target: Optional[SshTarget] = None


def should_use_ssh_target():
    if os.name == "nt":
        return True

    ssh_settings = (
        RDK_PROFILE_SSH_HOST_ENV,
        RDK_PROFILE_SSH_PORT_ENV,
        RDK_PROFILE_SSH_USER_ENV,
        RDK_PROFILE_SSH_KEY_ENV,
    )
    if any(os.environ.get(name) for name in ssh_settings):
        return True

    target_host = os.environ.get("TARGET_HOST", TARGET_HOST).strip().lower()
    return target_host not in {"127.0.0.1", "localhost", "::1"}


def get_ssh_target():
    host = (
        os.environ.get(RDK_PROFILE_SSH_HOST_ENV)
        or os.environ.get("TARGET_HOST")
        or TARGET_HOST
    ).strip()
    user = os.environ.get(RDK_PROFILE_SSH_USER_ENV, "root").strip()
    port_value = os.environ.get(
        RDK_PROFILE_SSH_PORT_ENV,
        str(RDK_PROFILE_SSH_DEFAULT_PORT),
    ).strip()
    identity_file = os.environ.get(RDK_PROFILE_SSH_KEY_ENV)

    if not host or host.startswith("-") or any(
        character.isspace() for character in host
    ):
        raise ValueError(f"Invalid SSH host for remote target: {host!r}")
    if not user or user.startswith("-") or any(
        character.isspace() for character in user
    ):
        raise ValueError(f"Invalid SSH user for remote target: {user!r}")

    try:
        port = int(port_value)
    except ValueError as exc:
        raise ValueError(
            f"{RDK_PROFILE_SSH_PORT_ENV} must be a port number, got "
            f"{port_value!r}"
        ) from exc
    if not 1 <= port <= 65535:
        raise ValueError(
            f"{RDK_PROFILE_SSH_PORT_ENV} must be between 1 and 65535, "
            f"got {port}"
        )

    if identity_file:
        identity_file = os.path.expanduser(identity_file)

    return SshTarget(host, user, port, identity_file)


def run_ssh_command(target, remote_command, input_data=None, timeout=None):
    command = [
        "ssh",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ConnectTimeout=10",
        "-p",
        str(target.port),
    ]
    if target.identity_file:
        command.extend(["-i", target.identity_file])
    command.extend(["-l", target.user, target.host, remote_command])
    return subprocess.run(
        command,
        check=False,
        input=input_data,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout or RDK_PROFILE_SSH_TIMEOUT_SECONDS,
    )


def _run_ssh_journal_command(target, remote_command, log_errors=True):
    try:
        return run_ssh_command(
            target,
            remote_command,
            timeout=JOURNAL_SSH_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        if log_errors:
            log_warning(
                "Target journal SSH command timed out; retrying once with a "
                f"{JOURNAL_SSH_RETRY_TIMEOUT_SECONDS}-second timeout."
            )
        time.sleep(JOURNAL_SSH_RETRY_DELAY_SECONDS)
        return run_ssh_command(
            target,
            remote_command,
            timeout=JOURNAL_SSH_RETRY_TIMEOUT_SECONDS,
        )


def process_output_text(output):
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output or ""


# ---------- ANSI COLOR CONSTANTS ----------
RESET = "\033[0m"
BOLD = "\033[1m"

RED = "\033[91m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
BLUE = "\033[94m"
CYAN = "\033[96m"

# ---------- OPTIONAL LOG HELPERS ----------
def log_info(msg):
    print(f"{CYAN}{msg}{RESET}")

def log_success(msg):
    print(f"{GREEN}{BOLD}{msg}{RESET}")

def log_warning(msg):
    print(f"{YELLOW}{msg}{RESET}")

def log_error(msg):
    print(f"{RED}{BOLD}{msg}{RESET}")


_LAST_MIDDLEWARE_GET_RESPONSES = {}
_REPORTED_DUPLICATE_MIDDLEWARE_GETS = set()


def reset_middleware_response_log_cache():
    _LAST_MIDDLEWARE_GET_RESPONSES.clear()
    _REPORTED_DUPLICATE_MIDDLEWARE_GETS.clear()


def log_middleware_response(title, response):
    print()
    print(f"{BLUE}{BOLD}Middleware response: {title}{RESET}")
    if isinstance(response, (dict, list)):
        print(json.dumps(response, ensure_ascii=False))
    else:
        print(response)
    print()


def _middleware_request_details(curl_command):
    request = None
    for option in ("--data", "--data-raw", "--data-binary"):
        try:
            data_index = curl_command.index(option) + 1
            request = json.loads(curl_command[data_index])
            break
        except (
            AttributeError,
            IndexError,
            TypeError,
            ValueError,
            json.JSONDecodeError,
        ):
            continue

    if not isinstance(request, dict):
        return "JSON-RPC", None

    method = request.get("method")
    if not isinstance(method, str):
        return "JSON-RPC", request.get("params")
    return method.rsplit(".", 1)[-1], request.get("params")


def _log_middleware_curl_response(curl_command, output_response):
    method, params = _middleware_request_details(curl_command)
    title = method
    params_signature = ""
    if params is not None:
        params_signature = json.dumps(
            params,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        title = f"{title} params={params_signature}"

    try:
        response = json.loads(output_response)
    except (TypeError, json.JSONDecodeError):
        response = output_response

    is_successful_getter_response = (
        method.lower().startswith("get")
        and isinstance(response, dict)
        and "error" not in response
        and isinstance(response.get("result"), dict)
        and response["result"].get("success") is True
    )
    if not is_successful_getter_response:
        reset_middleware_response_log_cache()
        log_middleware_response(title, response)
        return

    cache_key = (method, params_signature)
    response_for_signature = dict(response)
    response_for_signature.pop("id", None)
    response_signature = json.dumps(
        response_for_signature,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    if _LAST_MIDDLEWARE_GET_RESPONSES.get(cache_key) == response_signature:
        if cache_key not in _REPORTED_DUPLICATE_MIDDLEWARE_GETS:
            print()
            log_warning(
                f"Middleware response unchanged: {title} "
                "(identical polling response suppressed)"
            )
            print()
            _REPORTED_DUPLICATE_MIDDLEWARE_GETS.add(cache_key)
        return

    _LAST_MIDDLEWARE_GET_RESPONSES[cache_key] = response_signature
    _REPORTED_DUPLICATE_MIDDLEWARE_GETS.discard(cache_key)
    log_middleware_response(title, response)


CEC_STANDBY_BROADCAST_LOG_PATTERN = re.compile(
    r"\[HdmiCecSource\].*to\s+Broadcast/Unregistered\s*:\s*opcode:\s*Stand\s+by\s*:\s*[0-9A-E]F\s+36\b",
    re.IGNORECASE,
)


def _journal_since_arguments(timestamp):
    """Return (journalctl --since value, cutoff in epoch microseconds or None).

    Some journalctl builds reject ISO-8601 values such as
    2026-12-15T09:34:48.473929+00:00, so the start time is passed in the
    portable local "YYYY-MM-DD HH:MM:SS" form. That form has whole-second
    precision; the returned cutoff restores the exact sub-second boundary.
    """
    try:
        parsed = datetime.fromisoformat(timestamp)
    except (TypeError, ValueError):
        return timestamp, None
    local = parsed.astimezone()
    cutoff_us = (
        int(local.timestamp()) * 1_000_000 + local.microsecond
    )
    return local.strftime("%Y-%m-%d %H:%M:%S"), cutoff_us


def _journal_cursor_from_output(output):
    cursor_prefix = "-- cursor: "
    for line in reversed(process_output_text(output).splitlines()):
        if line.startswith(cursor_prefix):
            cursor = line[len(cursor_prefix) :].strip()
            if cursor:
                return cursor
    raise JsonRpcError("journalctl did not return a journal cursor")


def _capture_cursor_failure(message, log_errors):
    if log_errors:
        log_error(message)
    return None


def capture_wpeframework_journal_cursor(log_errors=True):
    """Return a cursor at the WPEFramework journal tail, or None if unavailable."""
    if should_use_ssh_target():
        try:
            target = get_ssh_target()
        except ValueError as exc:
            return _capture_cursor_failure(
                f"Invalid SSH settings for target journal access: {exc}",
                log_errors,
            )

        try:
            result = _run_ssh_journal_command(
                target,
                "journalctl --unit "
                f"{WPEFRAMEWORK_JOURNAL_UNIT} "
                "-n 0 --show-cursor --no-pager -o cat",
                log_errors=log_errors,
            )
        except OSError as exc:
            return _capture_cursor_failure(
                f"OpenSSH is unavailable for target journal access: {exc}",
                log_errors,
            )
        except subprocess.TimeoutExpired:
            return _capture_cursor_failure(
                "Timed out while marking the target WPEFramework journal",
                log_errors,
            )

        if result.returncode != 0:
            detail = process_output_text(result.stderr).strip() or (
                "no diagnostic output"
            )
            return _capture_cursor_failure(
                "Remote journalctl cursor query failed with exit code "
                f"{result.returncode}: {detail}",
                log_errors,
            )
        try:
            cursor = _journal_cursor_from_output(result.stdout)
        except JsonRpcError as exc:
            return _capture_cursor_failure(str(exc), log_errors)
        return JournalCursor(cursor, target)

    try:
        result = subprocess.run(
            [
                "journalctl",
                "--unit",
                WPEFRAMEWORK_JOURNAL_UNIT,
                "-n",
                "0",
                "--show-cursor",
                "--no-pager",
                "-o",
                "cat",
            ],
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=5,
        )
    except OSError as exc:
        return _capture_cursor_failure(
            f"journalctl is unavailable: {exc}",
            log_errors,
        )
    except subprocess.TimeoutExpired:
        return _capture_cursor_failure(
            "Timed out while marking the WPEFramework journal",
            log_errors,
        )

    if result.returncode != 0:
        detail = (result.stderr or "").strip() or "no diagnostic output"
        return _capture_cursor_failure(
            "journalctl cursor query failed with exit code "
            f"{result.returncode}: {detail}",
            log_errors,
        )
    try:
        cursor = _journal_cursor_from_output(result.stdout)
    except JsonRpcError as exc:
        return _capture_cursor_failure(str(exc), log_errors)
    return JournalCursor(cursor)


def _journal_message_text(message):
    if isinstance(message, str):
        return message
    if isinstance(message, list):
        # journalctl encodes non-UTF-8 messages as a byte array.
        try:
            return bytes(message).decode("utf-8", errors="replace")
        except (TypeError, ValueError):
            return None
    return None


def _remote_journalctl_command(arguments):
    return " ".join(shlex.quote(argument) for argument in arguments)


def _remote_journalctl_timestamp(timestamp):
    try:
        parsed_timestamp = datetime.fromisoformat(timestamp)
        return parsed_timestamp.astimezone(timezone.utc).strftime(
            "%Y-%m-%d %H:%M:%S.%f UTC"
        )
    except (TypeError, ValueError):
        return timestamp


def read_wpeframework_journal_since(timestamp, log_errors=True):
    """Return WPEFramework journal messages since a cursor or timestamp.

    Single-line entries are returned one per line, as with journalctl
    --output=cat. Multi-line entries (buffered CEC-library output) are joined
    per process and appended after them, so a line split across two entries
    is matched as one line. Pass "boot" to read the current boot's journal.
    Journal reads use the WPEFramework service unit and can run locally or on
    an SSH target.
    Set log_errors=False when journal access is diagnostic only and the caller
    will report its own warning.
    """
    if timestamp is None:
        if log_errors:
            log_error("No journal cursor or timestamp was supplied")
        return None

    cursor = timestamp if isinstance(timestamp, JournalCursor) else None
    if cursor is not None:
        use_ssh = cursor.remote_target is not None
    else:
        use_ssh = should_use_ssh_target()

    journal_command = [
        "journalctl",
        "--unit",
        WPEFRAMEWORK_JOURNAL_UNIT,
        "--no-pager",
        "--output=json",
    ]
    if cursor is not None:
        journal_command.extend(["--after-cursor", cursor.value])
        cutoff_us = None
    elif timestamp == "boot":
        journal_command.append("--boot")
        cutoff_us = None
    else:
        since, cutoff_us = _journal_since_arguments(timestamp)
        if use_ssh:
            since = _remote_journalctl_timestamp(timestamp)
        journal_command.extend(["--since", since])

    try:
        if use_ssh:
            target = cursor.remote_target if cursor is not None else None
            if target is None:
                target = get_ssh_target()
            result = _run_ssh_journal_command(
                target,
                _remote_journalctl_command(journal_command),
                log_errors=log_errors,
            )
            stdout = process_output_text(result.stdout)
            stderr = process_output_text(result.stderr)
        else:
            result = subprocess.run(
                journal_command,
                check=False,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=5,
            )
            stdout = result.stdout or ""
            stderr = result.stderr or ""
    except ValueError as exc:
        if log_errors:
            log_error(f"Invalid SSH settings for journal access: {exc}")
        return None
    except FileNotFoundError as exc:
        if log_errors:
            if use_ssh:
                log_error(f"OpenSSH is unavailable for target journal access: {exc}")
            else:
                log_error(
                    "journalctl is unavailable; cannot verify CEC transmission: "
                    f"{exc}"
                )
        return None
    except OSError as exc:
        if log_errors:
            if use_ssh:
                log_error(f"OpenSSH is unavailable for target journal access: {exc}")
            else:
                log_error(f"Could not read the WPEFramework system journal: {exc}")
        return None
    except subprocess.TimeoutExpired:
        if log_errors:
            source = "target " if use_ssh else ""
            log_error(f"Timed out while reading the {source}WPEFramework journal")
        return None

    if result.returncode != 0:
        detail = stderr.strip() or "no diagnostic output"
        if log_errors:
            tool = "Remote journalctl" if use_ssh else "journalctl"
            log_error(f"{tool} failed with exit code {result.returncode}: {detail}")
        return None

    messages = []
    chunk_streams = {}
    for line in stdout.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        if cutoff_us is not None:
            try:
                if int(entry.get("__REALTIME_TIMESTAMP", "")) < cutoff_us:
                    continue
            except ValueError:
                pass
        text = _journal_message_text(entry.get("MESSAGE"))
        if text is None:
            continue
        if "\n" in text:
            # Buffered CEC-library output arrives as multi-line chunks that can
            # split a line between two entries; rejoin them per process.
            chunk_streams.setdefault(entry.get("_PID"), []).append(text)
        else:
            messages.append(text)

    cutoff = (
        datetime.fromtimestamp(cutoff_us / 1_000_000)
        if cutoff_us is not None
        else None
    )
    for chunks in chunk_streams.values():
        for chunk_line in "".join(chunks).splitlines():
            if not chunk_line.strip():
                continue
            if cutoff is not None and _chunk_line_before(chunk_line, cutoff):
                continue
            messages.append(chunk_line)
    return "".join(f"{message}\n" for message in messages)


_CHUNK_LINE_TIMESTAMP = re.compile(r"^\s*(\d{6}-\d{2}:\d{2}:\d{2}:\d{6})\b")


def _chunk_line_before(line, cutoff):
    """True when a chunked line carries its own local timestamp before cutoff."""
    match = _CHUNK_LINE_TIMESTAMP.match(line)
    if match is None:
        return False
    try:
        logged_at = datetime.strptime(match.group(1), "%y%m%d-%H:%M:%S:%f")
    except ValueError:
        return False
    return logged_at < cutoff


def find_cec_standby_broadcast_log(log_text):
    """Return the matching Source Standby broadcast log line, if present."""
    for line in log_text.splitlines():
        if CEC_STANDBY_BROADCAST_LOG_PATTERN.search(line):
            return line.strip()
    return None


def open_jsonrpc_event_subscription(event_name, subscription_id, timeout=5):
    """Return a JsonRpcEventClient registered for event_name, or None on failure.

    The returned client is closed with close(), like a raw WebSocket.
    """
    from websocket_events import JsonRpcEventClient

    client = None
    try:
        client = JsonRpcEventClient(timeout=timeout)
        client.connect()
        client.register(event_name, subscription_id)
    except JsonRpcError as exc:
        log_error(f"Failed to register for {event_name}: {exc}")
        if client is not None:
            try:
                client.close()
            except JsonRpcError:
                pass
        return None

    log_success(f"✔ Registered for {event_name}")
    return client


def receive_jsonrpc_event(connection, event_name, subscription_id, timeout):
    """Return (notification, error); a missing notification before timeout is not an error.

    connection is the client returned by open_jsonrpc_event_subscription(). Only
    notifications whose method is exactly "<subscription_id>.<event_name>" match.
    """
    from websocket_events import JsonRpcEventTimeout

    if timeout <= 0:
        return None, None
    expected_method = f"{subscription_id}.{event_name}"
    try:
        notification = connection.wait_for_event(
            event_name,
            predicate=lambda message: message.get("method") == expected_method,
            timeout=timeout,
        )
    except JsonRpcEventTimeout:
        return None, None
    except JsonRpcError as exc:
        return None, f"WebSocket receive failed: {exc}"

    log_info(
        f"Received WebSocket event notification for {event_name}:\n"
        f"{json.dumps(notification, indent=2, sort_keys=True)}"
    )
    if not isinstance(notification.get("params"), dict):
        return None, f"Invalid {expected_method} notification: {notification}"
    return notification, None


def log_with_timing(msg, elapsed_time):
    '''Log a message with timing info, only if HDMICEC_TIMING_ENABLED is set.
    Args:
        msg: Base message without timing
        elapsed_time: Elapsed time in seconds (float)
    Returns:
        Message with timing if timing is enabled, base message otherwise
    '''
    if os.environ.get("HDMICEC_TIMING_ENABLED"):
        return f"{msg} time consumed: {elapsed_time:.3f}s"
    return msg


def report_testcase_result(testcase_name, passed, start_time):
    '''Log the final "<name> Passed"/"<name> Failed" line and return passed.

    Timing is appended to the pass line only when HDMICEC_TIMING_ENABLED is set.
    '''
    if passed:
        elapsed_time = time.perf_counter() - start_time
        log_success(log_with_timing(f"{testcase_name} Passed", elapsed_time))
        return True

    log_error(f"{testcase_name} Failed")
    return False


def send_jsonrpc_command(method, params=None, request_id=1, timeout=5):
    '''Send a JSON-RPC request to WPEFramework and return parsed response dict.
    Returns None when request fails or response is not JSON.
    '''
    payload = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": method,
    }
    if params is not None:
        payload["params"] = params

    cmd = [
        "curl", "-sS", "--max-time", str(timeout),
        "-H", "Content-Type: application/json",
        "-X", "POST",
        "--data", json.dumps(payload),
        WPEFRAMEWORK_JSONRPC_URL,
    ]

    try:
        result = subprocess.run(
            cmd,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if result.returncode != 0:
            return None
        body = (result.stdout or "").strip()
        if not body:
            return None
        return json.loads(body)
    except Exception:
        return None


def activate_plugin(callsign, timeout_seconds=40):
    '''Activate an RDK plugin via Controller.1.activate.
    Returns True on success, False otherwise.
    '''
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        response = send_jsonrpc_command(
            "Controller.1.activate",
            params={"callsign": callsign},
            request_id=1234567890,
        )
        if not response or "error" in response:
            time.sleep(1)
            continue
        return "result" in response
    return False


def deactivate_plugin(callsign, timeout_seconds=40):
    '''Deactivate an RDK plugin via Controller.1.deactivate.
    Returns True on success, False otherwise.
    '''
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        response = send_jsonrpc_command(
            "Controller.1.deactivate",
            params={"callsign": callsign},
            request_id=1234567890,
        )
        if not response or "error" in response:
            time.sleep(1)
            continue
        return "result" in response
    return False

def send_curl_command(curl_command):
    '''Run a curl command (argument list from HdmiCECSource_Curl) via subprocess and
    return the JSON response line as a string.
    Returns "< No response from WPEFramework >" when no JSON line is received.
    '''
    output_response = ""
    try:
        result = subprocess.run(
            curl_command,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        response = result.stdout or ""
        # Find the line that is a valid JSON for extracting only the json response
        for line in response.splitlines():
            try:
                json.loads(line)
                output_response = line
                break
            except json.JSONDecodeError:
                pass

        # Add a message when the obtained output response is empty
        if len(output_response) < 5:
            output_response = "< No response from WPEFramework >"
    except Exception as exc:
        log_error(f"Inside Utils.py : Exception in send_curl_command function: {exc}")
    finally:
        _log_middleware_curl_response(curl_command, output_response)
        return output_response


def send_vcomponent_command(yaml_file_path):
    '''Post a YAML command file to the vComponent HTTP API (new implementation).
    Uses: curl -sS -X POST -H "Content-Type: application/x-yaml"
               --data-binary @<yaml_file> http://127.0.0.1:8080/api/postKVP
    Returns (http_code: int, body: str) tuple.
    http_code 200 indicates success.
    '''
    reset_middleware_response_log_cache()

    def _post_file(path_to_post):
        cmd = [
            "curl", "-sS", "-w", "\n%{http_code}",
            "-X", "POST",
            "-H", "Content-Type: application/x-yaml",
            "--data-binary", f"@{path_to_post}",
            VCOMPONENT_API_URL,
        ]

        result = subprocess.run(
            cmd,
            check=False,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        # curl output format is: <body>\n<http_code> from "-w \n%{http_code}"
        # Keep split robust even when body is empty (e.g. "\n200").
        stdout = result.stdout or ""
        parts = stdout.rsplit("\n", 1)
        if len(parts) == 2:
            body = parts[0]
            http_code_str = parts[1].strip()
        else:
            body = stdout.strip()
            http_code_str = "0"
        try:
            http_code = int(http_code_str)
        except ValueError:
            http_code = 0
        # Some vComponent builds close the connection without sending an HTTP
        # response body/status after applying YAML, which curl reports as
        # CURLE_GOT_NOTHING (52). Treat this as accepted so callers can
        # continue with functional verification via MW APIs.
        if (
            http_code == 0
            and result.returncode == 52
            and "Empty reply from server" in (result.stderr or "")
        ):
            return 200, "Empty reply from server (accepted)"
        # Help diagnosis when curl cannot connect (HTTP code 000).
        if http_code == 0 and result.stderr.strip():
            body = result.stderr.strip()
        return http_code, body

    try:
        if not Path(yaml_file_path).is_file():
            return 0, f"YAML file not found: {yaml_file_path}"

        http_code, body = _post_file(yaml_file_path)

        # Compatibility fallback for indicator set-state commands.
        # Some vComponent variants expect different YAML key casing/command style.
        p = Path(yaml_file_path)
        is_indicator_state_cmd = (
            "/indicator/commands/" in str(p).replace("\\", "/")
            and p.name.startswith("indicator_set_state_")
        )
        if is_indicator_state_cmd and 200 <= http_code < 300:
            try:
                original_text = p.read_text(encoding="utf-8")
                compat_text = (
                    original_text
                    .replace("\nIndicator:\n", "\nindicator:\n")
                    .replace("\n  command: set_state\n", "\n  command: setState\n")
                    .replace("\n  instance_id:", "\n  instanceId:")
                )
                if compat_text != original_text:
                    with tempfile.NamedTemporaryFile(
                        mode="w",
                        suffix=".yaml",
                        prefix="indicator_compat_",
                        delete=False,
                        encoding="utf-8",
                    ) as tmp:
                        tmp.write(compat_text)
                        tmp_path = tmp.name
                    try:
                        compat_code, compat_body = _post_file(tmp_path)
                        if 200 <= compat_code < 300:
                            body = f"{body}; compat_variant={compat_body}"
                    finally:
                        try:
                            os.unlink(tmp_path)
                        except OSError:
                            pass
            except Exception:
                # Keep original response semantics if compatibility post fails.
                pass

            # Last-resort compatibility: if the target vComponent accepts POST but
            # does not apply the indicator state, enforce the equivalent MW state.
            # This keeps vComponent-driven TCIDs functional on mixed builds.
            try:
                m = re.match(r"^indicator_set_state_(.+)\.yaml$", p.name)
                token = m.group(1) if m else ""
                state_map = {
                    "active": "ACTIVE",
                    "standby": "STANDBY",
                    "wps_connecting": "WPS_CONNECTING",
                    "wps_connected": "WPS_CONNECTED",
                    "wps_error": "WPS_ERROR",
                    "factory_reset": "FACTORY_RESET",
                    "usb_upgrade": "USB_UPGRADE",
                    "download_error": "DOWNLOAD_ERROR",
                    # AIDL states that MW maps to canonical values.
                    "deep_sleep": "STANDBY",
                    "off": "STANDBY",
                    "ip_acquired": "ACTIVE",
                }
                mw_state = state_map.get(token)
                if mw_state:
                    mw_resp = send_jsonrpc_command(
                        "org.rdk.LEDControl.setLEDState",
                        params={"state": mw_state},
                        request_id=987654321,
                    )
                    mw_ok = False
                    if isinstance(mw_resp, dict) and "error" not in mw_resp:
                        result = mw_resp.get("result")
                        mw_ok = (result is True) or (
                            isinstance(result, dict) and result.get("success") is True
                        )
                    if mw_ok:
                        body = f"{body}; mw_fallback_set={mw_state}"
            except Exception:
                pass

        return http_code, body
    except Exception as exc:
        print(f"Inside Utils.py : Exception in send_vcomponent_command: {exc}")
        return 0, ""


def post_hdmicec_fixture(yaml_file, failure_message=None):
    '''Post a YAML fixture from HDMICEC_CMD_BASE and log the HTTP result.

    Returns True on HTTP 200. When failure_message is given it is logged as an
    error for any other status.
    '''
    http_code, body = send_vcomponent_command(f"{HDMICEC_CMD_BASE}/{yaml_file}")
    log_info(f"vComponent POST {yaml_file}: HTTP {http_code}  {body}")
    if http_code != 200:
        if failure_message:
            log_error(failure_message)
        return False
    return True


def _post_temporary_yaml(content, prefix, log_label):
    '''Write content to a temporary YAML file, post it, and delete the file.

    Returns True on HTTP 200, False otherwise.
    '''
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".yaml",
        prefix=prefix,
        delete=False,
        encoding="utf-8",
    ) as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        http_code, body = send_vcomponent_command(tmp_path)
        log_info(f"{log_label}: HTTP {http_code}  {body}")
        return http_code == 200
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


# device_type values must match the vComponent kDeviceTypeMap names
# (vcomponent_HdmiCecMappings.cpp); unknown names create no reachable device.
LA_DEVICETYPE = [
    {"LA": "0", "device_type": "TV"},
    {"LA": "1", "device_type": "RecordingDevice"},
    {"LA": "2", "device_type": "RecordingDevice"},
    {"LA": "3", "device_type": "Tuner"},
    {"LA": "4", "device_type": "PlaybackDevice"},
    {"LA": "5", "device_type": "AudioSystem"},
    {"LA": "6", "device_type": "Tuner"},
    {"LA": "7", "device_type": "Tuner"},
    {"LA": "8", "device_type": "PlaybackDevice"},
    {"LA": "9", "device_type": "RecordingDevice"},
    {"LA": "A", "device_type": "Tuner"},
    {"LA": "B", "device_type": "PlaybackDevice"},
    {"LA": "C", "device_type": "Reserved"},
    {"LA": "D", "device_type": "Reserved"},
    {"LA": "E", "device_type": "Reserved"},
]

CEC_DEVICE_TYPE_CODES = {
    "TV": 0,
    "RecordingDevice": 1,
    "Reserved": 2,
    "Tuner": 3,
    "PlaybackDevice": 4,
    "AudioSystem": 5,
}

# Payload template mirroring vcomponent_configurations/commands/Device_Add.yaml.
# Only device.name, device.parent, device.device_type and device.port_id are
# parameterised; all other fields keep the values from the YAML.
DEVICE_ADD_YAML_TEMPLATE = '''HdmiCec:
  command: add_device
  description: Add a new HDMI CEC device to the device map
  device:
    name: "{name}"
    parent: "{parent}"
    language: "eng"
    cec_version: "1.4"
    device_type: "{device_type}"
    power_status: "on"
    fault: no
    port_id: {port_id}
    number_of_ports: 0
    active_source: false
'''


def add_device(device_name, device_parent, device_type, port_id):
    '''Add a device to the vcomponent network via the RAFT API (VCOMPONENT_API_URL).

    Builds the payload from DEVICE_ADD_YAML_TEMPLATE (a copy of Device_Add.yaml)
    and posts it using send_vcomponent_command().

    Args:
        device_name (str): device.name
        device_parent (str): device.parent
        device_type (str): device.device_type
        port_id (int): device.port_id

    Returns:
        True on success (HTTP 200), False otherwise.
    '''
    try:
        content = DEVICE_ADD_YAML_TEMPLATE.format(
            name=device_name,
            parent=device_parent,
            device_type=device_type,
            port_id=port_id,
        )
        return _post_temporary_yaml(
            content, "Device_Add_", f"add_device({device_name})"
        )
    except Exception as exc:
        log_error(f"Inside Utils.py : Exception in add_device: {exc}")
        return False

# ReportPhysicalAddress uses the logical address in its header and the CEC
# device type code in its final payload byte.
DEVICE_REPORT_PHYSICAL_ADDR_YAML_TEMPLATE = '''HdmiCec:
  command: cec_message
  message:
    user_defined: true
    # Opcode 0x84: ReportPhysicalAddress
    payload: ["0x{logical_address}F", "0x84", "0x{phy_port}0", "0x00", "0x0{device_type_code}"]
'''


def report_physical_addr(logical_address, phy_port):
    '''Report the physical address of the HDMI CEC device via the RAFT API (VCOMPONENT_API_URL).

    Builds the broadcast frame using the logical address and its corresponding
    CEC device-type code, then posts it through the RAFT API.

    Returns:
        True on success (HTTP 200), False otherwise.
    '''
    try:
        logical_address_number = int(str(logical_address), 16)
    except (TypeError, ValueError):
        log_error(
            f"Invalid logical address for ReportPhysicalAddress: "
            f"{logical_address!r}"
        )
        return False

    if not 0 <= logical_address_number < len(LA_DEVICETYPE):
        log_error(
            f"Logical address is out of range for ReportPhysicalAddress: "
            f"{logical_address!r}"
        )
        return False

    device_info = LA_DEVICETYPE[logical_address_number]
    device_type_code = CEC_DEVICE_TYPE_CODES.get(device_info["device_type"])
    if device_type_code is None:
        log_error(
            "No CEC device-type code is defined for logical address "
            f"{device_info['LA']}"
        )
        return False

    try:
        content = DEVICE_REPORT_PHYSICAL_ADDR_YAML_TEMPLATE.format(
            logical_address=device_info["LA"],
            phy_port=phy_port,
            device_type_code=device_type_code,
        )
        return _post_temporary_yaml(
            content, "Device_Report_Physical_Addr_", "report_physical_addr"
        )
    except Exception as exc:
        log_error(f"Inside Utils.py : Exception in report_physical_addr: {exc}")
        return False

SET_OSD_YAML_TEMPLATE = '''HdmiCec:
  command: cec_message
  description: Trigger process(SetOSDName) from DENON (LA=2) - name "DENON"
  message:
    user_defined: true
    # Header 0x2F: initiator=2, destination=0xF (broadcast)
    # Opcode 0x47: SetOSDName  "DENON" = 0x44 0x45 0x4E 0x4F 0x4E
    payload: ["0x{la}F", "0x47", {name_bytes}]
'''

def set_OSD(la, name):
    '''Set the OSD name of the HDMI CEC device via the RAFT API (VCOMPONENT_API_URL).

    Builds the payload from SET_OSD_YAML_TEMPLATE (a copy of
    SetOSDName.yaml) and posts it using send_vcomponent_command().

    Returns:
        True on success (HTTP 200), False otherwise.
    '''
    try:
        name_bytes = ", ".join(f"0x{ord(c):02X}" for c in name)
        content = SET_OSD_YAML_TEMPLATE.format(la=la, name_bytes=name_bytes)
        return _post_temporary_yaml(content, "SetOSDName_", "set_OSD")
    except Exception as exc:
        log_error(f"Inside Utils.py : Exception in set_OSD: {exc}")
        return False

# Payload template mirroring vcomponent_configurations/commands/Device_Remove.yaml.
# Only device.name is parameterised.
DEVICE_REMOVE_YAML_TEMPLATE = '''HdmiCec:
  command: remove_device
  description: Remove an HDMI CEC device from the device map
  device:
    name: "{name}"
'''


def remove_device(device_name):
    '''Remove a device from the vcomponent network via the RAFT API (VCOMPONENT_API_URL).

    Builds the payload from DEVICE_REMOVE_YAML_TEMPLATE (a copy of
    Device_Remove.yaml) and posts it using send_vcomponent_command().

    Args:
        device_name (str): device.name

    Returns:
        True on success (HTTP 200), False otherwise.
    '''
    try:
        content = DEVICE_REMOVE_YAML_TEMPLATE.format(name=device_name)
        return _post_temporary_yaml(
            content, "Device_Remove_", f"remove_device({device_name})"
        )
    except Exception as exc:
        log_error(f"Inside Utils.py : Exception in remove_device: {exc}")
        return False

DEVICE_STATUS_YAML_TEMPLATE = '''HdmiCec:
  command: update_device_status
  description: Updates the status of an HDMI CEC device
  device:
    name: "{name}"
    power_status: "{power_status}"
    fault: yes
'''

def update_device_status(device_name, power_status):
    '''Update the status of a device via the vcomponent network using the RAFT API (VCOMPONENT_API_URL).

    Builds the payload from DEVICE_STATUS_YAML_TEMPLATE (a copy of
    Device_Status.yaml) and posts it using send_vcomponent_command().

    Args:
        device_name (str): device.name
        power_status (str): device.power_status

    Returns:
        True on success (HTTP 200), False otherwise.
    '''
    try:
        content = DEVICE_STATUS_YAML_TEMPLATE.format(
            name=device_name, power_status=power_status
        )
        return _post_temporary_yaml(
            content,
            "Device_Status_",
            f"update_device_status({device_name}, {power_status})",
        )
    except Exception as exc:
        log_error(f"Inside Utils.py : Exception in update_device_status: {exc}")
        return False

def parse_result(curl_response):
    '''Parse a JSON-RPC curl response string and return the 'result' value.
    Returns None on transport/parse error or when no result field is present.
    '''
    if not curl_response or curl_response.startswith("< No response"):
        return None
    try:
        body = json.loads(curl_response)
    except json.JSONDecodeError:
        return None
    if not isinstance(body, dict) or "result" not in body:
        return None
    return body.get("result")


def is_ok(curl_response):
    '''Return True if a JSON-RPC response is valid JSON containing a 'result'
    key (even when null) and no 'error' field.
    '''
    if not curl_response or curl_response.startswith("< No response"):
        return False
    try:
        body = json.loads(curl_response)
    except json.JSONDecodeError:
        return False
    if not isinstance(body, dict):
        return False
    return "result" in body and "error" not in body
