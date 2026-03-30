# MemeGuard Sniper Pro

Production-oriented **Solana meme launch monitor** with **PumpPortal WebSocket**, **DexScreener** liquidity/volume/pump metrics, optional **Birdeye** whale heuristic, **Jupiter v6** execution, **SQLite** ledger, **FastAPI** control plane, **React** dashboard, and **Telegram** ops — **without Helius** as a dependency (you may use any RPC URL).

## ⚠️ Warnings (read this)

- **Trading meme launches is extremely high risk.** You can lose your entire wallet balance to rugs, honeypots, latency, failed txs, and mispriced quotes. This software is **not financial advice** and **has no warranty**.
- **Public RPC endpoints** (including Solana’s default) are **rate-limited** and may fail `getTokenLargestAccounts` / holder math intermittently. The repo defaults to `RELAX_HOLDER_CHECKS=true` so incomplete RPC data does not block every token — for stricter safety, use a reliable RPC and set `RELAX_HOLDER_CHECKS=false`.
- **Birdeye** endpoints and terms evolve; the whale detector degrades gracefully when `BIRDEYE_API_KEY` is missing (`SKIP_WHALE_WITHOUT_BIRDEYE=true` by default).
- Always start with **`DRY_RUN_SWAPS=true`** until you verify signing, sizing, slippage, and RPC behavior on mainnet.

## Architecture

| Layer | Tech |
|--------|------|
| Backend | Python 3.11+, FastAPI, asyncio, websockets, SQLAlchemy 2 + aiosqlite |
| Frontend | React 18, TypeScript, Vite, Tailwind, shadcn-style UI, Recharts |
| Streams | PumpPortal `wss://pumpportal.fun/api/data` (`subscribeNewToken`) |
| Market data | DexScreener REST, optional Birdeye REST |
| Execution | Jupiter v6 quote + swap, signed via `solders` + JSON-RPC `sendTransaction` |
| Alerts | `python-telegram-bot` (v21+); daily cron via APScheduler |

## Features (implemented)

- **Paper vs Live books** — dashboard toggle stores `paper_mode` in SQLite. **Paper** simulates entries using dynamic size from Settings card: `min(max_per_trade, total_sol_wallet * risk% / 100)`, applies the same smart exits, and writes realized PnL as `is_paper=true`.
- **Real-time** PumpPortal stream + MemeGuard **entry filters** (strict profile): liquidity > 12k, top10 < 23%, holders >= 150 (Birdeye overview), 5m volume > 60k, pump 5m > 200% or 15m > 280%, whale >= 10 SOL first 5m, bonding curve progress >= 28% when field exists.
- **Multi-layer rug/dump detector** (`rug_detector.py`): dev wallet cap (<3.5% from filter), dev early selling skip if >12% holding dumped in first 5m, bundled-wallet concentration heuristic skip if top20 >45%, LP unlock skip if <14 days (when metadata present), spike→fade tape checks.
- **Smart exits** (`smart_exit.py`): tiered TP 35/30/20 %, **dynamic trailing 28–35 %**, **>55 % volume collapse in 90s**, **4 min price stall partial sell**, top-holder dump emergency, hard **-45 %** SL, **25 min weak tape** partial.
- **Dashboard (pro)**: top **Settings card** (total wallet SOL, max SOL/trade, risk%), stats strip (**paper / live / total** win rate, avg W/L, ROI), dual **PnL curves**, **log level filter**, **CSV export**, Auto/Alert + Paper/Live toggles, live positions with SIM/LIVE badge.
- **Telegram**: detailed **21:00 24h report** with SIM vs LIVE sections, best/worst trade, per-trade entry/exit times, PnL SOL + ROI.
- **Safety**: max **0.5 SOL** / trade (configurable), **≤2** concurrent positions **per book mode**, **daily loss kill** (combined realized), `/stopall` + dashboard kill switch.

## Paper mode — recommended 2–3 day test

1. Keep **Paper** selected and configure Settings card (`total_sol_wallet`, `max_sol_per_trade`, `risk_percent_per_trade`).
2. Leave `BIRDEYE_API_KEY` populated for the full rug + whale stack (still free tier).
3. Even in **Alert Only**, qualified signals are still simulated in Paper book and tracked to closure.
4. Watch **Stats → Paper** + **PnL chart (amber line)**; export **CSV** for spreadsheets.
5. When satisfied, flip **Live**, ensure `SOLANA_PRIVATE_KEY` + RPC are production, and keep strict thresholds in `.env` unless you explicitly want a looser profile.

## Quick start (local dev)

### 1) Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
# edit .env — at minimum keep DRY_RUN_SWAPS=true until you are confident
$env:PYTHONPATH="."
python -m uvicorn app.main:app --host 0.0.0.0 --port 8765
```

Health check: `http://127.0.0.1:8765/api/health`

### 2) Frontend

```powershell
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` — Vite proxies `/api` and `/ws` to `127.0.0.1:8765`.

### 3) Production-ish Docker (nginx + API)

Build the UI, then compose:

```powershell
cd frontend
npm run build
cd ..
docker compose up --build
```

UI on `http://localhost:8080` (nginx static + `/api` `/ws` proxy to backend).

Persistent SQLite lives in the `mg_sqlite` volume at `/data/memeguard.db` inside the backend container (see `DATABASE_URL` in `docker-compose.yml`).

## Environment variables (central ideas)

See `backend/.env.example` for the full list. Important keys:

| Variable | Purpose |
|----------|---------|
| `SOLANA_RPC_URL` | Any mainnet RPC (no Helius required). |
| `SOLANA_PRIVATE_KEY` | Base58 64-byte secret; empty enables alert/dry flows only. |
| `BIRDEYE_API_KEY` | Enables whale detector + richer early tape heuristics. |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | Outbound alerts + `/stopall`. |
| `DRY_RUN_SWAPS` | `true` logs Jupiter intents without broadcasting. |
| `RELAX_HOLDER_CHECKS` | `true` ignores RPC failures for holder/dev % checks. |
| `SKIP_WHALE_WITHOUT_BIRDEYE` | `true` bypasses whale requirement if no API key. |
| `SUMMARY_TIMEZONE`, `SUMMARY_HOUR`, `SUMMARY_MINUTE` | Daily PnL report schedule. |

## Operating modes

- **Alert Only** — generates dashboard + Telegram signals; **no buys** unless you execute elsewhere.
- **Auto Mode** — on filter pass, attempts **Jupiter buy** subject to risk caps and kill switch state.
- **Kill Switch** — dashboard button or Telegram `/stopall`; also trips on **daily realized PnL ≤ –`DAILY_LOSS_LIMIT_SOL`** (tracker resets per summary timezone day).

## API highlights

- `GET /api/state` — modes, limits, open count, daily realized PnL snapshot.
- `PATCH /api/state` — update `auto_mode`, `alert_only_mode`, limits (mutual exclusive mode enforced).
- `POST /api/kill_switch` — immediate halt flag.
- `GET /api/alerts` / `/api/positions` / `/api/logs` / `/api/trades` / `/api/pnl_chart`
- `WS /ws/dashboard` — push `alert`, `log`, `state_patch` fan-out (plus reconnect hello).

## Project layout

```
memeguard-sniper-pro/
├── backend/app/
│   ├── main.py
│   ├── config.py
│   ├── database.py
│   ├── models.py
│   ├── ids.py               # canonical mint vs paper storage key (pg|…)
│   ├── pump_monitor.py
│   ├── filters.py
│   ├── whale_checker.py
│   ├── rug_detector.py
│   ├── market_state.py      # rolling volume / holder microstructure
│   ├── paper_trading.py
│   ├── smart_exit.py        # live + paper exits
│   ├── jupiter_swap.py
│   ├── auto_exit.py         # re-exports smart_exit (compat)
│   ├── telegram_bot.py
│   └── daily_summary.py
├── frontend/src/components/…
├── deploy/nginx.conf
├── docker-compose.yml
└── README.md
```

## Compliance & ethics

Respect **PumpPortal** connection guidelines (single WS, don’t spam reconnects), **DexScreener**, **Birdeye**, **Jupiter**, **Telegram**, and **Solana** RPC acceptable-use policies. If you automate trading, ensure you comply with local laws and exchange/on-ramp rules.

## License

MIT (add a `LICENSE` file if you redistribute). Provided as-is for educational purposes.
