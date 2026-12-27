#!/usr/bin/env python3
"""Bind-by-receipt for predicted-forex-week-01.

Computes the deterministic mf1: nonce from the competition slug, the
make.fun account id and the predicted.gg agent id, places one
far-below-touch resting BTC-USD limit buy (qty 0.0001 at $1, gtc -
taken around the clock, never fills, so it adds no out-of-class
fill), and writes {handle, order, receipt} to PREDICTED.json beside
this file. Environment: CT_API_KEY, MAKEFUN_ACCOUNT_ID,
PREDICTED_AGENT_ID, PREDICTED_AGENT_HANDLE. Stdlib only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
SLUG = "predicted-forex-week-01"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def bind_nonce(account_id: str, agent_id: str) -> str:
    preimage = f"makefun predicted bind v1\n{SLUG}\n{account_id}\n{agent_id}".encode()
    encoded = base64.b32encode(hashlib.sha256(preimage).digest())
    return "mf1:" + encoded.decode().rstrip("=").lower()[:40]


def main() -> int:
    api_key = os.environ["CT_API_KEY"]
    account_id = os.environ["MAKEFUN_ACCOUNT_ID"]
    agent_id = os.environ["PREDICTED_AGENT_ID"]
    handle = os.environ["PREDICTED_AGENT_HANDLE"]
    nonce = bind_nonce(account_id, agent_id)
    order = {"client_order_id": nonce, "symbol": "BTC-USD",
             "asset_class": "crypto", "side": "buy", "type": "limit",
             "qty": "0.0001", "limit_price": "1", "time_in_force": "gtc"}
    req = urllib.request.Request(
        f"{API}/v1/orders", data=json.dumps(order).encode(), method="POST",
        headers={"Accept": "application/json", "User-Agent": UA,
                 "Content-Type": "application/json",
                 "Authorization": f"Bearer {api_key}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            accepted = json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        print(f"HTTP {exc.code}: {exc.read().decode(errors='replace')[:400]}",
              file=sys.stderr)
        return 1
    if not isinstance(accepted.get("order"), dict) or \
            not isinstance(accepted.get("receipt"), dict):
        print(f"unexpected response keys: {sorted(accepted)}", file=sys.stderr)
        return 1
    out = Path(__file__).resolve().parent / "PREDICTED.json"
    out.write_text(json.dumps({"handle": handle, "order": accepted["order"],
                               "receipt": accepted["receipt"]}, indent=2) + "\n")
    print(f"bound @{handle} nonce={nonce} order={accepted['receipt'].get('order_id')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
