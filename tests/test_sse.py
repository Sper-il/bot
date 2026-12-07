#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Test SSE endpoint /api/stream."""
import socket
import sys
import time

HOST, PORT = "127.0.0.1", 8901


def test_sse(seconds=6):
    s = socket.create_connection((HOST, PORT), timeout=5)
    req = (f"GET /api/stream HTTP/1.1\r\nHost: {HOST}:{PORT}\r\n"
           f"Accept: text/event-stream\r\nConnection: close\r\n\r\n")
    s.sendall(req.encode("utf-8"))

    s.settimeout(seconds)
    buf = b""
    start = time.time()
    try:
        while time.time() - start < seconds:
            chunk = s.recv(4096)
            if not chunk:
                break
            buf += chunk
    except socket.timeout:
        pass
    finally:
        s.close()

    text = buf.decode("utf-8", "replace")
    print(f"Nhận được {len(buf)} bytes")
    print("--- 400 ký tự đầu ---")
    print(text[:400])
    ok = "text/event-stream" in text
    print(f"\nContent-Type đúng: {ok}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(test_sse())
