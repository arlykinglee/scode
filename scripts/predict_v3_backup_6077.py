#!/usr/bin/env python3
"""
V3: statistical exclusion — drop 24 least likely, keep 25 extra candidates.
Strategies: rule1_recent, retain_long_gap, rule3_last7.
Grid search on 2026 (walk-forward), then recommend next draw Top25.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mark6.db"

# 默认参数（网格搜索后会覆盖为最优）
RECENT_WINDOW = 5
LONG_GAP_THRESH = 60

RANDOM_BASELINE = 100.0 * 25 / 49

W_RULE1 = 35.0
W_RULE3 = 28.0
W_RET_GAP = -55.0

GRID_RECENT_WINDOWS = (3, 5, 8, 10)
GRID_LONG_GAP_THRESHS = (40, 50, 60, 80)


def load_draws(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT draw_date, year, qishu, n1, n2, n3, n4, n5, n6, extra
        FROM mark6_history
        ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
        """
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        out.append(
            {
                "draw_date": r[0],
                "year": r[1],
                "qishu": r[2],
                "main": [r[3], r[4], r[5], r[6], r[7], r[8]],
                "extra": r[9],
            }
        )
    return out


def comes_before(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a["draw_date"] != b["draw_date"]:
        return a["draw_date"] < b["draw_date"]
    if a["year"] != b["year"]:
        return a["year"] < b["year"]
    return int(a["qishu"]) < int(b["qishu"])


def gap_extra(k: int, past: list[dict[str, Any]]) -> int:
    L = len(past)
    if L == 0:
        return 999
    for i in range(L - 1, -1, -1):
        if past[i]["extra"] == k:
            return L - 1 - i
    return L


def last7_set(past: list[dict[str, Any]]) -> set[int]:
    if not past:
        return set()
    d = past[-1]
    return set(d["main"]) | {d["extra"]}


def exclude_scores(
    past: list[dict[str, Any]],
    recent_window: int,
    long_gap_thresh: int,
) -> dict[int, float]:
    """分数越高越优先被排除。"""
    s = {k: 0.0 for k in range(1, 50)}
    last7 = last7_set(past)
    rw = max(recent_window, 1)

    for k in range(1, 50):
        g = gap_extra(k, past)

        # rule1_recent：近 N 期内作过特码，提高排除分
        if g <= recent_window:
            s[k] += W_RULE1 * (rw + 1 - g) / float(rw)

        # rule3_last7：上期 7 码降权（更易被排除）
        if k in last7:
            s[k] += W_RULE3

        # retain_long_gap：久未出降低排除分（在 force_keep 中再强制保留）
        if g > long_gap_thresh:
            s[k] += W_RET_GAP

    return s


def pick_excluded_24(
    past: list[dict[str, Any]],
    recent_window: int,
    long_gap_thresh: int,
) -> set[int]:
    scores = exclude_scores(past, recent_window, long_gap_thresh)
    force_keep = {k for k in range(1, 50) if gap_extra(k, past) > long_gap_thresh}

    pool = [k for k in range(1, 50) if k not in force_keep]
    pool.sort(key=lambda k: (-scores[k], -k))

    excluded: set[int] = set()
    for k in pool:
        if len(excluded) >= 24:
            break
        excluded.add(k)

    if len(excluded) < 24:
        fk_sorted = sorted(force_keep, key=lambda k: (-scores[k], -k))
        for k in fk_sorted:
            if len(excluded) >= 24:
                break
            excluded.add(k)

    if len(excluded) > 24:
        excluded = set(sorted(excluded, key=lambda x: (-scores[x], -x))[:24])

    if len(excluded) < 24:
        for k in range(1, 50):
            if len(excluded) >= 24:
                break
            excluded.add(k)

    return set(sorted(excluded, key=lambda x: (-scores[x], -x))[:24])


def candidates_25(
    past: list[dict[str, Any]],
    recent_window: int,
    long_gap_thresh: int,
) -> set[int]:
    excl = pick_excluded_24(past, recent_window, long_gap_thresh)
    return set(range(1, 50)) - excl


def walk_forward_backtest(
    all_draws: list[dict[str, Any]],
    recent_window: int,
    long_gap_thresh: int,
) -> tuple[int, int]:
    """2026 每期仅用该期之前全部历史（Walk-Forward）。"""
    val = [d for d in all_draws if d["year"] == 2026]
    hits = 0
    for d in val:
        past = [x for x in all_draws if comes_before(x, d)]
        cand = candidates_25(past, recent_window, long_gap_thresh)
        if d["extra"] in cand:
            hits += 1
    return hits, len(val)


def grid_search(all_draws: list[dict[str, Any]]) -> tuple[int, int, int, int]:
    """遍历参数网格，返回 (best_rw, best_lg, best_hits, n_val)。"""
    val_n = len([d for d in all_draws if d["year"] == 2026])
    best_rw, best_lg = RECENT_WINDOW, LONG_GAP_THRESH
    best_hits = -1
    best_rate = -1.0

    print("\n" + "=" * 60)
    print("网格搜索 Walk-Forward（验证集 year=2026）")
    print("-" * 60)
    print(f"{'RECENT_WINDOW':>14} {'LONG_GAP_THRESH':>16} {'命中':>10} {'命中率':>10}")
    print("-" * 60)

    for rw in GRID_RECENT_WINDOWS:
        for lg in GRID_LONG_GAP_THRESHS:
            h, n = walk_forward_backtest(all_draws, rw, lg)
            rate = 100.0 * h / n if n else 0.0
            print(f"{rw:14d} {lg:16d} {h:4d}/{n:<4} {rate:9.2f}%")
            if h > best_hits or (h == best_hits and rate > best_rate):
                best_hits = h
                best_rate = rate
                best_rw, best_lg = rw, lg

    print("-" * 60)
    print(
        f"最优: RECENT_WINDOW={best_rw}, LONG_GAP_THRESH={best_lg} "
        f"-> {best_hits}/{val_n} = {best_rate:.2f}%"
    )
    return best_rw, best_lg, best_hits, val_n


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    if not DB_PATH.is_file():
        print(f"数据库不存在: {DB_PATH}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(DB_PATH)
    try:
        all_draws = load_draws(conn)
    finally:
        conn.close()

    val_n = len([d for d in all_draws if d["year"] == 2026])
    if val_n == 0:
        print("无 2026 数据。")
        return 0

    print(f"数据库: {DB_PATH}")
    print(f"策略: rule1_recent | retain_long_gap | rule3_last7")
    print(f"默认参数: RECENT_WINDOW={RECENT_WINDOW}, LONG_GAP_THRESH={LONG_GAP_THRESH}")
    print(f"随机基准 (25/49): {RANDOM_BASELINE:.2f}%")

    best_rw, best_lg, best_hits, n = grid_search(all_draws)
    best_rate = 100.0 * best_hits / n

    print("\n" + "=" * 60)
    print("最优参数 vs 随机基准")
    print("-" * 60)
    print(f"  命中: {best_hits} / {n} = {best_rate:.2f}%")
    print(f"  随机基准: {RANDOM_BASELINE:.2f}%")
    print(f"  差值: {best_rate - RANDOM_BASELINE:+.2f}%")

    rec = sorted(candidates_25(all_draws, best_rw, best_lg))
    print("\n" + "=" * 60)
    print(
        f"下一期推荐 25 个特码候选 "
        f"(RECENT_WINDOW={best_rw}, LONG_GAP_THRESH={best_lg}，基于全部历史)"
    )
    print("-" * 60)
    print(f"  {rec}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
