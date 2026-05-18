#!/usr/bin/env python3
"""
Multi-year Walk-Forward backtest (2020–2026) with fixed V3 params.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RECENT_WINDOW = 3
LONG_GAP_THRESH = 50

RANDOM_BASELINE = 100.0 * 25 / 49

TEST_YEARS = (2020, 2021, 2022, 2023, 2024, 2025, 2026)

W_RULE1_RECENT = 999.0
W_RULE3_LAST7 = 10.0
W_RET_GAP = -999.0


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


def exclude_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    s = {k: 0.0 for k in range(1, 50)}
    last7 = last7_set(past)
    for k in range(1, 50):
        g = gap_extra(k, past)
        if g <= RECENT_WINDOW:
            s[k] += W_RULE1_RECENT
        if k in last7:
            s[k] += W_RULE3_LAST7
        if g > LONG_GAP_THRESH:
            s[k] += W_RET_GAP
    return s


def pick_excluded_24(past: list[dict[str, Any]]) -> set[int]:
    scores = exclude_scores(past)
    force_keep = {k for k in range(1, 50) if gap_extra(k, past) > LONG_GAP_THRESH}

    pool = [k for k in range(1, 50) if k not in force_keep]
    pool.sort(key=lambda k: (-scores[k], -k))

    excluded: set[int] = set()
    for k in pool:
        if len(excluded) >= 24:
            break
        excluded.add(k)

    if len(excluded) < 24:
        for k in sorted(force_keep, key=lambda x: (-scores[x], -x)):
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


def candidates_25(past: list[dict[str, Any]]) -> set[int]:
    return set(range(1, 50)) - pick_excluded_24(past)


def walk_forward_year(all_draws: list[dict[str, Any]], year: int) -> tuple[int, int]:
    test = [d for d in all_draws if d["year"] == year]
    hits = 0
    for d in test:
        past = [x for x in all_draws if comes_before(x, d)]
        if not past:
            continue
        if d["extra"] in candidates_25(past):
            hits += 1
    return hits, len(test)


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

    print(f"数据库: {DB_PATH}  表: mark6_history")
    print(f"固定参数: RECENT_WINDOW={RECENT_WINDOW}, LONG_GAP_THRESH={LONG_GAP_THRESH}")
    print(
        f"策略: rule1_recent 排除+{W_RULE1_RECENT:.0f}, "
        f"retain_long_gap 保留(W_RET_GAP={W_RET_GAP:.0f}), "
        f"rule3_last7 排除+{W_RULE3_LAST7:.0f}"
    )
    print("Walk-Forward: 每期仅用该期之前全部历史")
    print()
    print(f"{'年份':>6} | {'期数':>6} | {'命中':>6} | {'命中率%':>8} | {'vs随机基准':>12}")
    print("-" * 52)

    total_hits = 0
    total_n = 0
    beat_random_years = 0

    for year in TEST_YEARS:
        h, n = walk_forward_year(all_draws, year)
        if n == 0:
            rate = 0.0
            delta = 0.0
            print(f"{year:6d} | {n:6d} | {h:6d} | {'N/A':>8} | {'无数据':>12}")
            continue

        rate = 100.0 * h / n
        delta = rate - RANDOM_BASELINE
        total_hits += h
        total_n += n
        if rate > RANDOM_BASELINE:
            beat_random_years += 1

        print(f"{year:6d} | {n:6d} | {h:6d} | {rate:8.2f} | {delta:+11.2f}%")

    print("-" * 52)
    if total_n > 0:
        total_rate = 100.0 * total_hits / total_n
        total_delta = total_rate - RANDOM_BASELINE
        print()
        print(f"7年合计: 命中 {total_hits} / {total_n} = {total_rate:.2f}%")
        print(f"与随机基准(51.02%)差值: {total_delta:+.2f}%")
        print(f"跑赢随机基准的年份数: {beat_random_years} / {len(TEST_YEARS)}")
    else:
        print("无有效测试数据。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
