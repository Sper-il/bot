#!/usr/bin/env python3
"""Tự lấy token công khai của FireAnt từ JS bundle (không cần tài khoản)."""
import re
import requests

JS = "https://fireant.vn/assets/common-CUw14QuY.js"


def get_token():
    text = requests.get(JS, timeout=30).text
    m = re.search(r"cr=`([A-Za-z0-9._-]+)`", text)
    if not m:
        # fallback: JWT开头的 base64 header eyJ...
        m = re.search(r"`(eyJ[A-Za-z0-9._-]+)`", text)
    if not m:
        raise RuntimeError("Không tìm thấy token trong JS của FireAnt")
    return m.group(1)


if __name__ == "__main__":
    print(get_token())
