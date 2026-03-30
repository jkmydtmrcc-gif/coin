"""
In-memory microstructure state per canonical mint — no paid services, optional telemetry for exits/rug layer.

Tracks short rolling samples of 5m volume + price for:
  - volume crash detection (sharp drop inside ~60s),
  - spike-then-dump heuristics.

All dicts keyed by **canonical** mint (no pg| prefix).
"""

from __future__ import annotations

import time
from collections import deque
from typing import Deque, Dict, Optional, Tuple

# (unix_ts, volume_m5_usd, price_usd)
Sample = Tuple[float, float, float]

_MAX_LEN = 40  # enough for ~5–10 min at several Hz
_state: Dict[str, Deque[Sample]] = {}

# Last seen top10 % for dump detection: mint -> (ts, pct)
_top10_last: Dict[str, Tuple[float, float]] = {}


def record_market_sample(canonical_mint: str, volume_m5_usd: float, price_usd: float) -> None:
    """Call on each evaluation tick while a position is open (or during intensive screening)."""
    if not canonical_mint or price_usd <= 0:
        return
    now = time.time()
    dq = _state.setdefault(canonical_mint, deque(maxlen=_MAX_LEN))
    # Avoid duplicate stale points inside same second spam
    if dq and dq[-1][0] == now and abs(dq[-1][1] - volume_m5_usd) < 1e-6:
        dq[-1] = (now, volume_m5_usd, price_usd)
    else:
        dq.append((now, volume_m5_usd, price_usd))


def volume_dropped_severely(
    canonical_mint: str,
    window_sec: float = 60.0,
    drop_ratio: float = 0.60,
) -> bool:
    """
    True if 5m volume in the last sample is <= (1 - drop_ratio) * max-volume seen in window.
    E.g. drop_ratio 0.60 means current is less than 40% of recent peak → >60% drop.
    """
    dq = _state.get(canonical_mint)
    if not dq or len(dq) < 2:
        return False
    now = time.time()
    peak_v = 0.0
    cur_v: Optional[float] = None
    for ts, vol, _ in dq:
        if now - ts > window_sec:
            continue
        peak_v = max(peak_v, vol)
        cur_v = vol
    if cur_v is None or peak_v <= 1e-9:
        return False
    return cur_v <= peak_v * (1.0 - drop_ratio)


def volume_spike_then_fade(
    canonical_mint: str,
    window_sec: float = 120.0,
    spike_mult: float = 2.0,
    fade_ratio: float = 0.55,
) -> bool:
    """
    Heuristic: within window, we saw >= spike_mult × min_volume followed by a sample <= fade_ratio × local peak.
    """
    dq = _state.get(canonical_mint)
    if not dq or len(dq) < 4:
        return False
    now = time.time()
    samples = [(t, v, p) for t, v, p in dq if now - t <= window_sec]
    if len(samples) < 4:
        return False
    vmin = min(v for _, v, _ in samples)
    vmax = max(v for _, v, _ in samples)
    if vmin <= 1e-9 or vmax < vmin * spike_mult:
        return False
    last_v = samples[-1][1]
    return last_v <= vmax * fade_ratio


def update_top10_snapshot(canonical_mint: str, top10_pct: Optional[float]) -> Optional[str]:
    """
    Compare with previous top10 concentration; return reason string if sudden holder dump suspected.
    """
    global _top10_last
    if top10_pct is None:
        return None
    now = time.time()
    prev = _top10_last.get(canonical_mint)
    _top10_last[canonical_mint] = (now, top10_pct)
    if prev is None:
        return None
    _, prev_p = prev
    if prev_p - top10_pct >= 8.0:  # percentage points of supply flipped out of top10 bucket
        return f"top10_dump_delta_{prev_p - top10_pct:.1f}pp"
    return None


def clear_mint(canonical_mint: str) -> None:
    _state.pop(canonical_mint, None)
    _top10_last.pop(canonical_mint, None)
