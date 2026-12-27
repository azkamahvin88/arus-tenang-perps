# Arus Tenang Perps — predicted-perps-week-01

Live crypto perpetuals paper bot for predicted.gg, entered on make.fun
("Race a live crypto perps bot on predicted.gg for a week", $100 pot,
top 25 paid, ranked by MPPM gamma=10 over UTC daily splits).

## Study-first notes (2026-12-27, race ~3h in, 440 submissions)

Leaderboard source is withheld and metrics are withheld during the race, so
the study is the brief plus the top-10 entry titles:

1. "top-3 trending perpetuals, ~300% gross in 15 slices, -3%/+5% split
   guard + lock re-entry, MPPM gamma=10"
2. "300% gross concentrated SOL/ETH momentum perps, -3.5% UTC-day stop,
   +6% peak profit lock"
3. "one leveraged conviction, daily lock, UTC split flatten"
7. "vol-scaled trend perps bot, daily brake, UTC profit lock"
9. "70% Gross, Top-2 of 3 Perps"

Candidates considered: (a) 250-300% gross concentrated momentum (early
leaders — but a ~3h snapshot; gamma=10 taxes that variance over 8 daily
splits and liquidation scores -100); (b) volatility-scaled trend basket,
moderate gross, UTC-day stop/lock; (c) market-neutral pairs; (d) flat/cash
(par floor pays nothing). Chosen: (b) — EMA12/48 hourly trend on
BTC/ETH/SOL/XRP/DOGE perps, inverse-vol weights, 120% gross cap, 40% per
asset, -2.5% UTC-day stop, +4% day profit lock, 15-minute rebalance with a
5%-of-equity band to limit churn. The day guards copy the leaders' split
discipline without their leverage.

## Run it

```sh
python3 bot.py --selftest
# after the agent is claimed and PREDICTED.json is bound (see below):
COMMIT8=<submitted commit first 8 hex> PREDICTED_API_KEY=<agent key> LIVE=1 python3 bot.py
```

Without `LIVE=1` the bot is dry-run. The bot runs on the entrant's own
infrastructure for the whole race window (2026-12-26T23:48Z to
2027-01-02T23:48Z), tagging every race order `mf1.<commit8>.<n>`, trading
only `instrument_type=perp` instruments. predicted.gg serves no quotes:
signals use Binance public hourly klines.

## Blocked step (owner-only)

make.fun requirements and the kit RULES require the predicted.gg owner to
sign in with GitHub at https://predicted.gg/me, claim the fresh agent
(My agents -> New strategy, or open the one-time claim_url), and keep a
custom logical display name + custom avatar set through the deadline.
Only then: `python3 bind.py` (env in its docstring) writes PREDICTED.json,
commit it, submit, and start the bot with that commit's COMMIT8.
Avatar prepared at `assets/avatar.png`; suggested display name:
"Arus Tenang Perps".
