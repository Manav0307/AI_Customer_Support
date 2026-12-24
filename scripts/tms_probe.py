"""Paced helper for exploring the real TMS sandbox.

Every call goes to probe_output/calls.jsonl (git-ignored) because responses
contain customer details. The API key is never written there.

    python scripts/tms_probe.py GET /v1/pincodes/560038
    python scripts/tms_probe.py POST /v1/shipments/AWB/rto '{"reason":"x"}' --key abc
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / "probe_output" / "calls.jsonl"
MIN_GAP_SECONDS = 2.1  # stays below 30 requests a minute

load_dotenv(ROOT / ".env")


class Probe:
    def __init__(self) -> None:
        self._client = httpx.Client(
            base_url=os.environ["TMS_BASE_URL"],
            headers={"Authorization": f"Bearer {os.environ['TMS_API_KEY']}"},
            timeout=40,
        )
        LOG.parent.mkdir(exist_ok=True)

    def call(self, method, path, body=None, key=None, pace=True):
        """Send exactly one request. Nothing is retried, so faults stay visible."""
        if pace:
            time.sleep(MIN_GAP_SECONDS)
        headers = {"Idempotency-Key": key} if key else {}
        started = time.monotonic()
        try:
            r = self._client.request(method, path, json=body, headers=headers)
            status, text, rh = r.status_code, r.text, dict(r.headers)
        except httpx.HTTPError as exc:
            status, text, rh = 0, repr(exc), {}
        ms = int((time.monotonic() - started) * 1000)
        try:
            data = json.loads(text)
        except ValueError:
            data = text
        with LOG.open("a", encoding="utf-8") as f:
            f.write(
                json.dumps(
                    {
                        "method": method,
                        "path": path,
                        "body": body,
                        "key": key,
                        "status": status,
                        "ms": ms,
                        "headers": rh,
                        "data": data,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        return status, data, rh, ms

    def until_ok(self, method, path, body=None, key=None, tries=6):
        """Repeat on 429, 5xx and network errors, printing each fault."""
        for _ in range(tries):
            status, data, rh, ms = self.call(method, path, body, key)
            if status and status != 429 and status < 500:
                break
            print(f"  fault {status} after {ms}ms: {str(data)[:120]}")
            if status == 429:
                time.sleep(float(rh.get("retry-after", 5)))
        return status, data, rh, ms


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("method")
    p.add_argument("path")
    p.add_argument("body", nargs="?")
    p.add_argument("--key")
    a = p.parse_args()
    status, data, headers, ms = Probe().call(
        a.method, a.path, json.loads(a.body) if a.body else None, a.key
    )
    print(status, f"{ms}ms")
    print(json.dumps(data, ensure_ascii=False, indent=1) if not isinstance(data, str) else data)
