#!/usr/bin/env python3
"""
V3 + wuxing (five elements) balance: Walk-Forward per year 2021–2026.
"""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RECENT_WINDOW = 3
LONG_GAP_THRESH = 50
WUXING_WINDOW = 20
WUXING_AVG = WUXING_WINDOW / 5.0  # 20/5 = 4

RANDOM_BASELINE = 100.0 * 25 / 49
BASELINE_V3_RATE = 51.99

W_RULE1_RECENT = 999.0
W_RULE3_LAST7 = 10.0
W_RET_GAP = -999.0
W_WUXING_COLD = -8.0
W_WUXING_HOT = 8.0

TEST_YEARS = (2021, 2022, 2023, 2024, 2025, 2026)

WUXING_SETS: dict[str, frozenset[int]] = {
    "水": frozenset({1, 14, 15, 22, 23, 30, 31, 44, 45}),
    "火": frozenset({2, 3, 10, 11, 18, 19, 32, 33, 40, 41, 48, 49}),
    "金": frozenset({4, 5, 12, 13, 26, 27, 34, 35, 42, 43}),
    "木": frozenset({8, 9, 16, 17, 24, 25, 38, 39, 46, 47}),
    "土": frozenset({6, 7, 20, 21, 28, 29, 36, 37}),
}

NUM_TO_WUXING: dict[int, str] = {}
for name, nums in WUXING_SETS.items():
    for n in nums:
        NUM_TO_WUXING[n] = name


def wuxing_of_extra(extra: int) -> str | None:
    return NUM_TO_WUXING.get(extra)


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


def wuxing_cold_hot(past: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    tail = past[-WUXING_WINDOW:] if len(past) >= WUXING_WINDOW else past
    wc: Counter[str] = Counter()
    for d in tail:
        wx = wuxing_of_extra(int(d["extra"]))
        if wx:
            wc[wx] += 1

    cold: set[str] = set()
    hot: set[str] = set()
    for wx in WUXING_SETS:
        c = wc.get(wx, 0)
        if c < WUXING_AVG:
            cold.add(wx)
        elif c > WUXING_AVG:
            hot.add(wx)
    return cold, hot


def exclude_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    s = {k: 0.0 for k in range(1, 50)}
    last7 = last7_set(past)
    cold_wx, hot_wx = wuxing_cold_hot(past)

    for k in range(1, 50):
        g = gap_extra(k, past)
        if g <= RECENT_WINDOW:
            s[k] += W_RULE1_RECENT
        if k in last7:
            s[k] += W_RULE3_LAST7
        if g > LONG_GAP_THRESH:
            s[k] += W_RET_GAP

        wx = NUM_TO_WUXING.get(k)
        if wx:
            if wx in cold_wx:
                s[k] += W_WUXING_COLD
            elif wx in hot_wx:
                s[k] += W_WUXING_HOT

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
        f"策略: rule1 +{W_RULE1_RECENT:.0f}, retain_long_gap {W_RET_GAP:.0f}, "
        f"rule3 +{W_RULE3_LAST7:.0f}, 五行平衡 ±8 (近{WUXING_WINDOW}期, 均值={WUXING_AVG:.0f})"
    )
    sizes = {wx: len(nums) for wx, nums in WUXING_SETS.items()}
    print(
        f"五行号码数: 水{sizes['水']} 火{sizes['火']} 金{sizes['金']} "
        f"木{sizes['木']} 土{sizes['土']}"
    )
    print("Walk-Forward: 每期仅用该期之前全部历史")
    print()
    print(f"{'年份':>6} | {'期数':>6} | {'命中':>6} | {'命中率%':>8} | {'vs随机':>10}")
    print("-" * 48)

    total_hits = 0
    total_n = 0

    for year in TEST_YEARS:
        h, n = walk_forward_year(all_draws, year)
        if n == 0:
            print(f"{year:6d} | {n:6d} | {h:6d} | {'N/A':>8} | {'N/A':>10}")
            continue
        rate = 100.0 * h / n
        delta = rate - RANDOM_BASELINE
        total_hits += h
        total_n += n
        print(f"{year:6d} | {n:6d} | {h:6d} | {rate:8.2f} | {delta:+9.2f}%")

    print("-" * 48)
    if total_n > 0:
        pooled = 100.0 * total_hits / total_n
        print()
        print(f"6年合并: {total_hits}/{total_n} = {pooled:.2f}%")
        print(f"vs 随机基准 ({RANDOM_BASELINE:.2f}%): {pooled - RANDOM_BASELINE:+.2f}%")
        print(f"vs 基准策略无五行 ({BASELINE_V3_RATE:.2f}%): {pooled - BASELINE_V3_RATE:+.2f}%")
    else:
        print("无有效数据。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
