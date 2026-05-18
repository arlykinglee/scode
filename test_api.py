#!/usr/bin/env python3
"""
Probe POST https://cdn-bm.kj1234com.app:2096/kj with several JSON bodies.
"""

import json
import sys

try:
    import requests
except ImportError:
    print("需要安装 requests: pip install requests", file=sys.stderr)
    sys.exit(1)

URL = "https://cdn-bm.kj1234com.app:2096/kj"

PAYLOADS = [
    ("格式1", {"year": 2026, "pageSize": 500}),
    ("格式2", {"year": "2026", "num": 50}),
    ("格式3", {"year": 2026}),
]


def main():
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    session = requests.Session()
    session.headers.update(
        {
            "Content-Type": "application/json",
            "Accept": "application/json, text/plain, */*",
            "User-Agent": "Mozilla/5.0 (compatible; API-probe/1.0)",
        }
    )

    for label, body in PAYLOADS:
        print("=" * 60)
        print(f"{label}: {json.dumps(body, ensure_ascii=False)}")
        print("-" * 60)
        try:
            r = session.post(URL, json=body, timeout=30)
            print(f"HTTP {r.status_code}")
            print(f"Content-Type: {r.headers.get('Content-Type', '')}")
            text = r.text
            if len(text) > 4000:
                print(text[:4000])
                print(f"\n... (truncated, total {len(text)} chars)")
            else:
                print(text)
        except requests.RequestException as e:
            print(f"请求失败: {e}")
        print()


if __name__ == "__main__":
    main()
