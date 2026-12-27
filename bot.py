#!/usr/bin/env python3
"""Meridian Trend FX - live forex paper bot for predicted-forex-week-01.

Strategy (built for annualized MPPM gamma=10 over five forex trading days,
which punishes variance hard): a slow, small, diversified trend book.

- Universe: the five Kraken-listed majors on predicted.gg
  (EUR-USD, GBP-USD, AUD-USD, USD-CAD, USD-CHF). Three are short-USD
  expressions and two are long-USD, so the book is never a single
  one-way dollar bet unless every pair agrees.
- Signal per pair, from Kraken public 1h candles: an EMA(12)/EMA(48)
  spread and 24h momentum, each divided by the pair's own recent
  hourly volatility, blended and squashed with tanh. No signal, no
  position: a flat pair earns the cash-par floor instead of paying
  spread and swap to churn.
- Sizing: at most 8% of equity in one pair, 30% gross across the
  book, scaled down when a pair's volatility is elevated. At major-
  pair volatility (~0.4%/day) a 30% gross diversified book moves
  equity ~0.06%/day, so the gamma-10 variance penalty stays tiny
  next to any real trend edge; the binding risk is direction, which
  the brakes below cap. Entry is
  ramped (half size first, full size after ~12h) so a false first
  print cannot put the whole book on at the worst price.
- Rebalance every 30 minutes with a wide deadband; forex spreads and
  overnight swap make faster trading a donation.
- Risk brakes: halve all targets below $99,400 equity, go flat and
  stop opening below $98,800. Hard flatten 2027-01-04T20:30Z, well
  before the 21:55Z order cutoff and 22:00Z deadline.
- Every race order carries client_order_id mf1.<commit8>.<n> with a
  persisted monotonic counter. Market-closed refusals (weekend,
  New Year, daily rollover) are logged and retried next cycle; the
  loop never crashes on an API error.

Runs outside the make.fun sandbox on the entrant's machine against
https://api.predicted.gg with CT_API_KEY and COMMIT8 in the
environment. Prices come from Kraken's public API (no key); the
venue itself serves no quotes. Standard library only.
"""

from __future__ import annotations

import json
import math
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
API_KEY = os.environ.get("CT_API_KEY", "")
COMMIT8 = os.environ.get("COMMIT8", "").lower()
STATE_DIR = Path(os.environ.get("STATE_DIR", "."))
STATE_FILE = STATE_DIR / "bot-state.json"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

PAIRS = ["EUR-USD.KRAKEN", "GBP-USD.KRAKEN", "AUD-USD.KRAKEN",
         "USD-CAD.KRAKEN", "USD-CHF.KRAKEN"]
MAX_PAIR_FRAC = 0.08
MAX_GROSS_FRAC = 0.30
DEADBAND_FRAC = 0.0035
POLL_SEC = 300
REBALANCE_SEC = 1800
FLATTEN_AT = datetime(2027, 1, 4, 20, 30, tzinfo=timezone.utc)
NO_NEW_AFTER = datetime(2027, 1, 4, 18, 0, tzinfo=timezone.utc)
BRAKE_HALF_EQUITY = 99_400.0
BRAKE_FLAT_EQUITY = 98_800.0
START_EQUITY = 100_000.0


def log(msg: str) -> None:
    print(f"[{datetime.now(timezone.utc).isoformat()}] {msg}", flush=True)


def http_json(url: str, payload: dict | None = None, auth: bool = False,
              tries: int = 3) -> dict:
    last: Exception | None = None
    for attempt in range(tries):
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode() if payload is not None else None,
            method="POST" if payload is not None else "GET",
            headers={"Accept": "application/json", "User-Agent": UA,
                     "Content-Type": "application/json",
                     **({"Authorization": f"Bearer {API_KEY}"} if auth else {})})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            body = exc.read().decode(errors="replace")[:300]
            raise RuntimeError(f"HTTP {exc.code} {url.rsplit('/', 1)[-1]}: {body}") from exc
        except Exception as exc:  # IncompleteRead, resets, timeouts: retry
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def kraken_pair(symbol: str) -> str:
    return symbol.split(".")[0].replace("-", "")


def fetch_mids() -> dict[str, float]:
    query = ",".join(kraken_pair(s) for s in PAIRS)
    doc = http_json(f"https://api.kraken.com/0/public/Ticker?assetVersion=1&pair={query}")
    out: dict[str, float] = {}
    for symbol in PAIRS:
        base, quote = symbol.split(".")[0].split("-")
        tick = (doc.get("result") or {}).get(f"{base}/{quote}")
        if tick:
            ask, bid = float(tick["a"][0]), float(tick["b"][0])
            if ask > 0 and bid > 0:
                out[symbol] = (ask + bid) / 2.0
    return out


def fetch_closes(symbol: str) -> list[float]:
    doc = http_json("https://api.kraken.com/0/public/OHLC?assetVersion=1"
                    f"&pair={kraken_pair(symbol)}&interval=60")
    result = doc.get("result") or {}
    for key, rows in result.items():
        if key == "last":
            continue
        return [float(r[4]) for r in rows][-160:]
    return []


def ema(values: list[float], span: int) -> float:
    alpha = 2.0 / (span + 1)
    acc = values[0]
    for v in values[1:]:
        acc = alpha * v + (1 - alpha) * acc
    return acc


def pair_signal(closes: list[float]) -> tuple[float, float]:
    """Return (score in [-1, 1], hourly log-return volatility)."""
    if len(closes) < 60:
        return 0.0, 0.0
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:]) if a > 0 and b > 0]
    vol = statistics.pstdev(rets[-72:]) if len(rets) >= 24 else 0.0
    if vol <= 0:
        return 0.0, 0.0
    spread = (ema(closes, 12) - ema(closes, 48)) / closes[-1]
    z_spread = spread / (vol * math.sqrt(12))
    momentum = math.log(closes[-1] / closes[-25])
    z_momentum = momentum / (vol * math.sqrt(24))
    score = math.tanh(0.65 * z_spread + 0.45 * z_momentum)
    # Ignore noise: a weak read is flat, not a small coin flip.
    if abs(score) < 0.18:
        score = 0.0
    return score, vol


def unit_value_usd(symbol: str, price: float) -> float:
    base, quote = symbol.split(".")[0].split("-")
    if quote == "USD":
        return price
    if base == "USD":
        return 1.0
    raise ValueError(symbol)


class Bot:
    def __init__(self) -> None:
        if not API_KEY:
            raise SystemExit("CT_API_KEY missing")
        if len(COMMIT8) != 8:
            raise SystemExit("COMMIT8 must be 8 hex chars of the submitted commit")
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        self.state = {"seq": int(time.time()), "started": time.time(),
                      "last_rebalance": 0.0, "halted": False, "fills_seen": 0}
        if STATE_FILE.exists():
            try:
                saved = json.loads(STATE_FILE.read_text())
                if saved.get("commit8") == COMMIT8:
                    self.state.update(saved)
            except Exception as exc:
                log(f"state unreadable, starting fresh: {exc}")
        self.state["commit8"] = COMMIT8
        self.closes: dict[str, list[float]] = {}
        self.closes_at = 0.0

    def save(self) -> None:
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2))
        tmp.replace(STATE_FILE)

    def account(self) -> tuple[float, dict[str, float]]:
        acct = http_json(f"{API}/v1/account", auth=True)
        equity = float(acct.get("equity") or 0)
        pos = http_json(f"{API}/v1/positions", auth=True)
        positions = {str(i["symbol"]): float(i.get("qty") or 0)
                     for i in pos.get("items", [])}
        return equity, positions

    def place(self, symbol: str, delta_qty: float) -> bool:
        self.state["seq"] += 1
        client_id = f"mf1.{COMMIT8}.{self.state['seq']}"
        order = {"client_order_id": client_id, "symbol": symbol,
                 "asset_class": "fx",
                 "side": "buy" if delta_qty > 0 else "sell",
                 "type": "market",
                 "qty": f"{abs(delta_qty):.6f}",
                 "time_in_force": "gtc"}
        try:
            accepted = http_json(f"{API}/v1/orders", payload=order, auth=True, tries=1)
        except Exception as exc:
            log(f"{symbol} order refused ({client_id}): {exc}")
            self.save()
            return False
        info = accepted.get("order") or {}
        receipt = accepted.get("receipt") or {}
        log(f"{order['side']} {order['qty']} {symbol} id={client_id} "
            f"order={receipt.get('order_id') or info.get('id')} "
            f"status={info.get('status', 'accepted')}")
        self.save()
        return True

    def targets(self, equity: float) -> dict[str, float]:
        now = time.time()
        if now - self.closes_at > 1800 or not self.closes:
            for symbol in PAIRS:
                try:
                    closes = fetch_closes(symbol)
                    if closes:
                        self.closes[symbol] = closes
                except Exception as exc:
                    log(f"{symbol} candle fetch failed: {exc}")
            self.closes_at = now
        ramp = min(1.0, 0.5 + 0.5 * (now - self.state["started"]) / (12 * 3600))
        raw: dict[str, float] = {}
        for symbol in PAIRS:
            score, vol = pair_signal(self.closes.get(symbol, []))
            # Typical major hourly vol ~0.05%; damp the book when it doubles.
            vol_scale = min(1.0, 0.00055 / vol) if vol > 0 else 0.0
            raw[symbol] = score * MAX_PAIR_FRAC * vol_scale * ramp
            log(f"signal {symbol} score={score:+.3f} vol={vol:.5f} "
                f"target_frac={raw[symbol]:+.4f}")
        gross = sum(abs(v) for v in raw.values())
        if gross > MAX_GROSS_FRAC:
            raw = {k: v * MAX_GROSS_FRAC / gross for k, v in raw.items()}
        return {k: v * equity for k, v in raw.items()}

    def rebalance(self, flatten: bool = False) -> None:
        equity, positions = self.account()
        if equity <= 0:
            log("equity unavailable, skipping cycle")
            return
        mids = fetch_mids()
        now = datetime.now(timezone.utc)
        if flatten or now >= FLATTEN_AT:
            targets = {s: 0.0 for s in PAIRS}
            log(f"FLATTEN equity={equity:.2f} positions={positions}")
        elif equity < BRAKE_FLAT_EQUITY:
            self.state["halted"] = True
            targets = {s: 0.0 for s in PAIRS}
            log(f"BRAKE FLAT equity={equity:.2f} below {BRAKE_FLAT_EQUITY}")
        elif self.state.get("halted"):
            targets = {s: 0.0 for s in PAIRS}
            log(f"halted, staying flat equity={equity:.2f}")
        else:
            targets = self.targets(equity)
            if equity < BRAKE_HALF_EQUITY:
                targets = {k: v / 2 for k, v in targets.items()}
                log(f"BRAKE HALF equity={equity:.2f}")
            if now >= NO_NEW_AFTER:
                targets = {s: (positions.get(s, 0.0) *
                               unit_value_usd(s, mids[s]) if s in mids else 0.0)
                           for s in PAIRS}
                log("no new risk after cutoff, holding")
        gross = 0.0
        for symbol in PAIRS:
            price = mids.get(symbol)
            if not price:
                continue
            unit = unit_value_usd(symbol, price)
            current_qty = positions.get(symbol, 0.0)
            gross += abs(current_qty * unit)
            target_qty = targets.get(symbol, 0.0) / unit
            delta_qty = target_qty - current_qty
            delta_usd = delta_qty * unit
            closing = targets.get(symbol, 0.0) == 0.0 and current_qty != 0.0
            if abs(delta_usd) < DEADBAND_FRAC * equity and not closing:
                continue
            if abs(delta_qty) < 1.0:
                continue
            self.place(symbol, delta_qty)
        log(f"cycle equity={equity:.2f} gross=${gross:,.0f} "
            f"positions={ {k: round(v, 2) for k, v in positions.items() if v} }")
        self.state["last_rebalance"] = time.time()
        self.save()

    def run(self) -> int:
        log(f"Meridian Trend FX starting commit8={COMMIT8} pairs={PAIRS} "
            f"flatten={FLATTEN_AT.isoformat()}")
        while True:
            now = datetime.now(timezone.utc)
            try:
                if now >= FLATTEN_AT:
                    self.rebalance(flatten=True)
                    _, positions = self.account()
                    if not any(abs(q) > 0 for q in positions.values()):
                        log("flat after flatten, exiting")
                        return 0
                    time.sleep(120)
                    continue
                if time.time() - self.state["last_rebalance"] >= REBALANCE_SEC:
                    self.rebalance()
                else:
                    equity, positions = self.account()
                    log(f"tick equity={equity:.2f} open="
                        f"{sum(1 for q in positions.values() if q)}")
            except Exception as exc:
                log(f"cycle error (retrying): {exc}")
            time.sleep(POLL_SEC)


if __name__ == "__main__":
    sys.exit(Bot().run())
