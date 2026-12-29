"""Shared JSON-RPC response checks for the HdmiCecSource API get/set testcases.

Each helper raises the caller's testcase-specific exception type so testcases
keep their own error handling and messages.
"""

import json

from utils import log_info


def parse_jsonrpc_response(response_text, operation, error_type):
    """Parse a curl response string into a JSON-RPC response dict."""
    if not isinstance(response_text, str) or not response_text:
        raise error_type(f"{operation}: no response from WPEFramework")
    try:
        response = json.loads(response_text)
    except json.JSONDecodeError as exc:
        raise error_type(
            f"{operation}: invalid JSON response: {response_text!r}"
        ) from exc
    if not isinstance(response, dict):
        raise error_type(f"{operation}: expected a JSON object")
    return response


def require_success_result(response, operation, error_type):
    """Return the result dict of a JSON-RPC response that reports success=true."""
    if not isinstance(response, dict):
        raise error_type(f"{operation}: no valid JSON-RPC response")
    if "error" in response:
        raise error_type(f"{operation}: JSON-RPC error: {response['error']}")

    result = response.get("result")
    if not isinstance(result, dict) or result.get("success") is not True:
        raise error_type(f"{operation}: unsuccessful response: {response}")
    return result


def malformed_set_request_accepted(response, method, checked_value, error_type):
    """Return the success flag of a malformed setter request.

    A JSON-RPC error object is treated as a rejection (False). checked_value
    names the state the caller verifies next and is used only for logging.
    """
    if "error" in response:
        if not isinstance(response["error"], dict):
            raise error_type(
                f"{method} returned a malformed JSON-RPC error: "
                f"{response['error']!r}"
            )
        log_info(f"Malformed {method} request was rejected")
        return False

    result = response.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("success"), bool):
        raise error_type(f"{method} returned an invalid response: {response}")
    log_info(
        f"Malformed {method} request returned "
        f"success={result['success']}; checking the resulting {checked_value}"
    )
    return result["success"]
