"""Minimal RFC 6455 WebSocket client built only on the Python standard library.

utils.py uses this module when the optional websocket-client package is not
installed (for example on RDK target images without pip). It provides the
small subset of the websocket-client API that the event testcases use:
create_connection(), send(), recv(), settimeout(), close(), and the
WebSocketException / WebSocketTimeoutException exception types.
"""

import base64
import hashlib
import os
import socket
import ssl
import struct
from urllib.parse import urlsplit

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_OPCODE_CONTINUATION = 0x0
_OPCODE_TEXT = 0x1
_OPCODE_BINARY = 0x2
_OPCODE_CLOSE = 0x8
_OPCODE_PING = 0x9
_OPCODE_PONG = 0xA
_MAX_HANDSHAKE_BYTES = 65536


class WebSocketException(Exception):
    pass


class WebSocketTimeoutException(WebSocketException):
    pass


class WebSocketConnectionClosedException(WebSocketException):
    pass


class WebSocket:
    def __init__(self, sock):
        self._sock = sock
        # Received bytes not yet consumed as complete frames. Keeping partial
        # frames here means a receive timeout never desynchronizes the stream.
        self._buffer = bytearray()
        self._fragments = None
        self._closed = False

    def settimeout(self, timeout):
        self._sock.settimeout(timeout)

    def send(self, payload):
        if isinstance(payload, str):
            self._send_frame(_OPCODE_TEXT, payload.encode("utf-8"))
        else:
            self._send_frame(_OPCODE_BINARY, bytes(payload))

    def recv(self):
        while True:
            frame = self._next_frame()
            fin, opcode, data = frame
            if opcode == _OPCODE_PING:
                self._send_frame(_OPCODE_PONG, data)
                continue
            if opcode == _OPCODE_PONG:
                continue
            if opcode == _OPCODE_CLOSE:
                self._closed = True
                try:
                    self._send_frame(_OPCODE_CLOSE, data[:2])
                except (OSError, WebSocketException):
                    pass
                raise WebSocketConnectionClosedException(
                    "Connection closed by the server"
                )
            if opcode in (_OPCODE_TEXT, _OPCODE_BINARY):
                self._fragments = (opcode, bytearray(data))
            elif opcode == _OPCODE_CONTINUATION and self._fragments is not None:
                self._fragments[1].extend(data)
            else:
                raise WebSocketException(f"Unexpected WebSocket opcode {opcode:#x}")

            if not fin:
                continue
            message_opcode, message = self._fragments
            self._fragments = None
            if message_opcode == _OPCODE_TEXT:
                return bytes(message).decode("utf-8")
            return bytes(message)

    def close(self):
        if self._sock is None:
            return
        try:
            if not self._closed:
                self._send_frame(_OPCODE_CLOSE, struct.pack("!H", 1000))
        except (OSError, WebSocketException):
            pass
        finally:
            try:
                self._sock.close()
            finally:
                self._sock = None
                self._closed = True

    def _send_frame(self, opcode, data):
        if self._sock is None:
            raise WebSocketConnectionClosedException("Connection is closed")
        header = bytearray([0x80 | opcode])
        length = len(data)
        # Client-to-server frames must be masked.
        if length < 126:
            header.append(0x80 | length)
        elif length < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        mask = os.urandom(4)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(data))
        try:
            self._sock.sendall(bytes(header) + mask + masked)
        except socket.timeout as exc:
            raise WebSocketTimeoutException(str(exc) or "send timed out") from exc

    def _parse_buffered_frame(self):
        buffer = self._buffer
        if len(buffer) < 2:
            return None
        fin = bool(buffer[0] & 0x80)
        opcode = buffer[0] & 0x0F
        masked = bool(buffer[1] & 0x80)
        length = buffer[1] & 0x7F
        offset = 2
        if length == 126:
            if len(buffer) < offset + 2:
                return None
            length = struct.unpack("!H", bytes(buffer[offset:offset + 2]))[0]
            offset += 2
        elif length == 127:
            if len(buffer) < offset + 8:
                return None
            length = struct.unpack("!Q", bytes(buffer[offset:offset + 8]))[0]
            offset += 8
        mask = b""
        if masked:
            if len(buffer) < offset + 4:
                return None
            mask = bytes(buffer[offset:offset + 4])
            offset += 4
        if len(buffer) < offset + length:
            return None

        data = bytes(buffer[offset:offset + length])
        if masked:
            data = bytes(byte ^ mask[index % 4] for index, byte in enumerate(data))
        del buffer[:offset + length]
        return fin, opcode, data

    def _next_frame(self):
        while True:
            frame = self._parse_buffered_frame()
            if frame is not None:
                return frame
            if self._sock is None:
                raise WebSocketConnectionClosedException("Connection is closed")
            try:
                chunk = self._sock.recv(65536)
            except socket.timeout as exc:
                raise WebSocketTimeoutException(str(exc) or "timed out") from exc
            if not chunk:
                self._closed = True
                raise WebSocketConnectionClosedException(
                    "Connection closed by the server"
                )
            self._buffer.extend(chunk)


def create_connection(url, timeout=None, header=None):
    """Open a WebSocket; header is an optional list of "Name: value" strings."""
    parts = urlsplit(url)
    if parts.scheme not in ("ws", "wss") or not parts.hostname:
        raise ValueError(f"Unsupported WebSocket URL: {url!r}")
    secure = parts.scheme == "wss"
    port = parts.port or (443 if secure else 80)
    resource = parts.path or "/"
    if parts.query:
        resource += f"?{parts.query}"
    default_port = (secure and port == 443) or (not secure and port == 80)
    host_header = parts.hostname if default_port else f"{parts.hostname}:{port}"
    if ":" in parts.hostname and not default_port:
        host_header = f"[{parts.hostname}]:{port}"

    sock = socket.create_connection((parts.hostname, port), timeout=timeout)
    try:
        if secure:
            sock = ssl.create_default_context().wrap_socket(
                sock, server_hostname=parts.hostname
            )
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        extra_headers = "".join(f"{line}\r\n" for line in (header or ()))
        request = (
            f"GET {resource} HTTP/1.1\r\n"
            f"Host: {host_header}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Origin: {'https' if secure else 'http'}://{host_header}\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            f"{extra_headers}"
            "\r\n"
        )
        try:
            sock.sendall(request.encode("ascii"))
            response = bytearray()
            while b"\r\n\r\n" not in response:
                chunk = sock.recv(4096)
                if not chunk:
                    raise WebSocketException("Connection closed during handshake")
                response.extend(chunk)
                if len(response) > _MAX_HANDSHAKE_BYTES:
                    raise WebSocketException("WebSocket handshake response too large")
        except socket.timeout as exc:
            raise WebSocketTimeoutException("WebSocket handshake timed out") from exc

        header_bytes, _, remainder = bytes(response).partition(b"\r\n\r\n")
        lines = header_bytes.decode("iso-8859-1").split("\r\n")
        status = lines[0].split(" ", 2)
        if len(status) < 2 or status[1] != "101":
            raise WebSocketException(f"WebSocket handshake failed: {lines[0]}")
        headers = {}
        for line in lines[1:]:
            name, _, value = line.partition(":")
            headers[name.strip().lower()] = value.strip()
        expected_accept = base64.b64encode(
            hashlib.sha1((key + _GUID).encode("ascii")).digest()
        ).decode("ascii")
        if headers.get("sec-websocket-accept") != expected_accept:
            raise WebSocketException("Invalid Sec-WebSocket-Accept in handshake")
    except BaseException:
        sock.close()
        raise

    connection = WebSocket(sock)
    connection._buffer.extend(remainder)
    return connection
