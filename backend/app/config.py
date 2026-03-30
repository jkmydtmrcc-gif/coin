"""
Application configuration via environment variables.
See README for .env.example and security notes.
"""

from functools import lru_cache
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # API
    api_host: str = "0.0.0.0"
    api_port: int = 8765
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Solana (public RPC — no Helius; user may override with any RPC)
    solana_rpc_url: str = "https://api.mainnet-beta.solana.com"

    # Jupiter v6
    jupiter_quote_url: str = "https://quote-api.jup.ag/v6/quote"
    jupiter_swap_url: str = "https://quote-api.jup.ag/v6/swap"

    # Wallet — Base58-encoded secret key (optional for dry-run / alert-only)
    solana_private_key: Optional[str] = None

    # Birdeye (free tier — public API key)
    birdeye_api_key: Optional[str] = None
    birdeye_base_url: str = "https://public-api.birdeye.so"

    # Telegram
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None

    # PumpPortal
    pumpportal_ws_url: str = "wss://pumpportal.fun/api/data"

    # SQLite
    database_url: str = "sqlite+aiosqlite:///./memeguard.db"

    # Risk defaults
    total_sol_wallet: float = 10.0
    max_sol_per_trade: float = 0.5
    risk_percent_per_trade: float = 5.0
    max_open_positions: int = 2
    daily_loss_limit_sol: float = 2.5

    # Entry filter thresholds (USD / %)
    min_liquidity_usd: float = 12_000.0
    max_dev_wallet_pct: float = 3.5
    max_top10_holders_pct: float = 23.0
    min_holders_count: int = 150
    min_volume_5m_usd: float = 60_000.0
    pump_5m_min_pct: float = 200.0
    pump_15m_min_pct: float = 280.0
    min_bonding_curve_progress_pct: float = 28.0

    # Whale: min SOL notional for early buy signal (first 5 minutes)
    whale_min_sol_buy: float = 10.0

    # If True, failing to load holder/dev % from RPC does not reject the token (public RPC friendly)
    relax_holder_checks: bool = True

    # Without Birdeye key, whale filter is skipped (DexScreener-only mode). Set False to require whale.
    skip_whale_without_birdeye: bool = True

    # Auto-exit
    tier_sell_200_pct: float = 0.35
    tier_sell_500_pct: float = 0.30
    tier_sell_1000_pct: float = 0.20
    trailing_drop_from_peak_pct: float = 30.0  # fallback mid when volume neutral
    trailing_drop_min_pct: float = 28.0  # high-liquidity / hot tape (tighter trail)
    trailing_drop_max_pct: float = 35.0  # thin / quiet tape (wider trail)
    hard_stop_loss_pct: float = -45.0
    time_exit_minutes: float = 25.0
    time_exit_min_pump_pct: float = 15.0  # below this = "no significant pump"
    time_exit_sell_fraction: float = 0.80
    # Smart exit — microstructure
    volume_crash_window_sec: float = 90.0
    volume_crash_drop_ratio: float = 0.55  # >55% vs local peak inside window → exit
    price_stall_no_new_high_sec: float = 240.0  # 4 minutes
    price_stall_partial_sell_fraction: float = 0.50

    # Rug detector — LP unlock horizon (days). If Dex reports unlock sooner, skip entry / emergency.
    rug_lp_unlock_min_days: float = 14.0
    # Minimum seconds between heavy open-position rug rescans (Birdeye rate limit friendly)
    rug_recheck_open_position_sec: float = 14.0
    # Dev selling threshold in first 5min: if >X% of dev holding sold, skip / exit
    rug_dev_early_sell_pct_threshold: float = 12.0
    # Bundled-wallet concentration cap heuristic (% supply in linked/clustered wallets)
    rug_bundled_wallets_max_pct: float = 45.0

    # Scheduling (daily summary)
    summary_hour: int = 21
    summary_minute: int = 0
    summary_timezone: str = "Europe/Zagreb"

    # Dry-run: never broadcast swap txs (log only)
    dry_run_swaps: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
