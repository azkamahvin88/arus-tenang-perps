"""Arus Tenang Perps — live crypto perpetuals bot for predicted.gg.

Strategy (chosen for MPPM gamma=10 over UTC daily splits): volatility-scaled
trend following on the most liquid perps, moderate gross instead of the
250-300% concentrated books leading the early snapshot. Signal: sign of
(EMA12 - EMA48) on hourly closes from Binance public klines (predicted.gg
serves no quotes; the bot brings its own data). Target gross 120% of equity,
at most 40% per asset, only assets whose |trend| clears a noise floor.
UTC-day guards: -2.5% day stop flattens and halts new opens that day;
+4% day profit lock flattens to bank the split. Rebalance every 15 minutes,
only when target differs from current by >5% of equity (fee/churn control).
Dry-run unless LIVE=1. Env: COMMIT8 (auth via PREDICTED_API_KEY or surrogate connector), LIVE=1 to trade.
Every race order is tagged mf1.<commit8>.<n> with a persisted counter.
Only instrument_type=perp instruments are traded (asset-class purity).
"""
import json
import math
import os
import sys
import time
import urllib.request

API = os.environ.get("PREDICTED_API", "https://predicted.gg")

CONNECTOR = os.environ.get("PREDICTED_CONNECTOR", "custom.predicted-arus")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused on authenticated request")


def _authed(req):
    """Attach bearer auth: env key if set, else Secure Vault surrogate."""
    key = os.environ.get("PREDICTED_API_KEY", "")
    if key:
        req.add_header("Authorization", f"Bearer {key}")
        return req
    sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
    from dynamic_credentials import add_surrogate_to_request
    add_surrogate_to_request(req, CONNECTOR, allowed_hosts=["predicted.gg"])
    return req


def _open_json(req):
    with urllib.request.build_opener(_NoRedirect()).open(req, timeout=30) as resp:
        return json.load(resp)

COMMIT8 = os.environ.get("COMMIT8", "")
LIVE = os.environ.get("LIVE") == "1"
STATE = os.environ.get("BOT_STATE", ".bot-state.json")
UNDERLYINGS = ["BTC", "ETH", "SOL", "XRP", "DOGE"]
GROSS, PER_ASSET, NOISE = 1.20, 0.24, 0.002  # venue caps one order at 25% of equity
DAY_STOP, DAY_LOCK, REBAL_BAND = -0.025, 0.04, 0.05


def call(path, body=None):
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body else None,
        headers={"Content-Type": "application/json"},
        method="POST" if body else "GET",
    )
    return _open_json(_authed(req))


def load_state():
    try:
        return json.load(open(STATE))
    except Exception:
        return {"n": 0, "day": "", "day_start_equity": 0, "halted_day": ""}


def save(state):
    json.dump(state, open(STATE, "w"))


def hourly_closes(asset):
    url = (f"https://data-api.binance.vision/api/v3/klines?symbol={asset}USDT"
           "&interval=1h&limit=72")
    with urllib.request.urlopen(url, timeout=15) as resp:
        rows = json.load(resp)
    return [float(r[4]) for r in rows]


def ema(values, span):
    k = 2 / (span + 1)
    out = values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def trend_and_vol(closes):
    fast, slow = ema(closes, 12), ema(closes, 48)
    rets = [math.log(b / a) for a, b in zip(closes, closes[1:])]
    vol = math.sqrt(sum(r * r for r in rets) / len(rets)) if rets else 0
    return (fast - slow) / slow, vol, closes[-1]


def perp_symbols():
    page = call("/v1/instruments?asset_class=crypto&instrument_type=perp&limit=200")
    found = {}
    for inst in page.get("instruments", page.get("items", [])):
        symbol = inst.get("symbol", "")
        for asset in UNDERLYINGS:
            if symbol.upper().startswith(asset) and asset not in found:
                found[asset] = (symbol, float(inst.get("qty_increment") or 0.00001))
    return found


def order(symbol, side, qty, state, effect, increment=0.00001):
    qty = int(qty / increment) * increment if increment else qty
    state["n"] += 1
    save(state)
    body = {
        "client_order_id": f"mf1.{COMMIT8}.{state['n']}",
        "symbol": symbol,
        "asset_class": "crypto",
        "side": side,
        "qty": f"{qty:.8f}".rstrip("0").rstrip("."),
        "type": "market",
        "time_in_force": "gtc",
        "position_effect": effect,
    }
    print("ORDER", body, "live" if LIVE else "dry-run", flush=True)
    if LIVE:
        try:
            print(call("/v1/orders", body), flush=True)
        except Exception as exc:
            print("order error", repr(exc), flush=True)


def tick():
    account = call("/v1/account")
    equity = float(account.get("equity") or account.get("cash") or 0)
    if equity <= 0:
        print("no equity read; skipping", flush=True)
        return
    state = load_state()
    today = time.strftime("%Y-%m-%d", time.gmtime())
    if state.get("day") != today:
        state.update(day=today, day_start_equity=equity)
        save(state)
    day_ret = equity / state["day_start_equity"] - 1 if state.get("day_start_equity") else 0
    symbols = perp_symbols()
    positions = call("/v1/positions").get("items", [])
    current = {}
    for pos in positions:
        qty = float(pos.get("qty") or 0)
        if qty:
            current[pos["symbol"]] = qty
    halted = state.get("halted_day") == today
    if day_ret <= DAY_STOP or day_ret >= DAY_LOCK:
        halted = True
        state["halted_day"] = today
        save(state)
    targets = {}
    if not halted:
        raw = {}
        for asset in UNDERLYINGS:
            if asset not in symbols:
                continue
            trend, vol, price = trend_and_vol(hourly_closes(asset))
            if abs(trend) < NOISE or vol == 0:
                continue
            # inverse-vol weight, capped per asset below
            raw[asset] = (math.copysign(1, trend) / vol, price)
        total = sum(abs(w) for w, _ in raw.values())
        for asset, (weight, price) in raw.items():
            frac = max(-PER_ASSET, min(PER_ASSET, GROSS * weight / total)) if total else 0
            targets[symbols[asset][0]] = (frac * equity, price, symbols[asset][1])
    for symbol in set(current) | set(targets):
        target_usd, price, increment = targets.get(symbol, (0.0, None, 0.00001))
        if price is None:
            # need a price to size a close; use position mark if present
            pos = next((p for p in positions if p["symbol"] == symbol), {})
            price = float(pos.get("mark_price") or pos.get("avg_price") or 0)
            if not price:
                continue
        target_qty = target_usd / price
        diff = target_qty - current.get(symbol, 0.0)
        if abs(diff) * price < REBAL_BAND * equity and symbol in targets:
            continue
        if abs(diff) * price < 10:  # dust
            continue
        effect = "close" if target_qty == 0 or (current.get(symbol, 0) * target_qty < 0) else "open"
        order(symbol, "buy" if diff > 0 else "sell", abs(diff), state, effect, increment)
    print(f"tick equity={equity:.2f} day_ret={day_ret:.4f} halted={halted} "
          f"targets={ {k: round(v[0]) for k, v in targets.items()} }", flush=True)


def main():
    if "--selftest" in sys.argv:
        closes = [100 + i * 0.5 for i in range(72)]
        trend, vol, _ = trend_and_vol(closes)
        assert trend > 0 and GROSS <= 1.5 and PER_ASSET * len(UNDERLYINGS) >= GROSS
        print("selftest ok")
        return 0
    if len(COMMIT8) != 8:
        print("need COMMIT8 (8 hex of submitted commit)",
              file=sys.stderr)
        return 2
    while True:
        try:
            tick()
        except Exception as exc:  # keep the week-long loop alive
            print("tick error", repr(exc), flush=True)
        time.sleep(int(os.environ.get("TICK_SECONDS", "900")))


if __name__ == "__main__":
    raise SystemExit(main())
