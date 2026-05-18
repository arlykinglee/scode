#!/usr/bin/env python3
"""
V3 + wave-color balance: Walk-Forward per year 2021–2026.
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
WAVE_WINDOW = 20
WAVE_AVG = WAVE_WINDOW / 3.0  # 20/3 ≈ 6.67

RANDOM_BASELINE = 100.0 * 25 / 49
BASELINE_V3_RATE = 51.99

W_RULE1_RECENT = 999.0
W_RULE3_LAST7 = 10.0
W_RET_GAP = -999.0
W_WAVE_COLD = -8.0
W_WAVE_HOT = 8.0

TEST_YEARS = (2021, 2022, 2023, 2024, 2025, 2026)

RED_WAVE = frozenset({1, 2, 7, 8, 12, 13, 18, 19, 23, 24, 29, 30, 34, 35, 40, 45, 46})
BLUE_WAVE = frozenset({3, 4, 9, 10, 14, 15, 20, 25, 26, 31, 36, 37, 41, 42, 47, 48})
GREEN_WAVE = frozenset({5, 6, 11, 16, 17, 21, 22, 27, 28, 32, 33, 38, 39, 43, 44, 49})

WAVE_SETS = {"红": RED_WAVE, "蓝": BLUE_WAVE, "绿": GREEN_WAVE}

NUM_TO_WAVE: dict[int, str] = {}
for name, nums in WAVE_SETS.items():
    for n in nums:
        NUM_TO_WAVE[n] = name


def wave_of_extra(extra: int) -> str | None:
    return NUM_TO_WAVE.get(extra)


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


def wave_cold_hot(past: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    """近 WAVE_WINDOW 期特码波色计数，相对 20/3 判冷热。"""
    tail = past[-WAVE_WINDOW:] if len(past) >= WAVE_WINDOW else past
    wc: Counter[str] = Counter()
    for d in tail:
        w = wave_of_extra(int(d["extra"]))
        if w:
            wc[w] += 1

    cold: set[str] = set()
    hot: set[str] = set()
    for w in ("红", "蓝", "绿"):
        c = wc.get(w, 0)
        if c < WAVE_AVG:
            cold.add(w)
        elif c > WAVE_AVG:
            hot.add(w)
    return cold, hot


def exclude_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    s = {k: 0.0 for k in range(1, 50)}
    last7 = last7_set(past)
    cold_w, hot_w = wave_cold_hot(past)

    for k in range(1, 50):
        g = gap_extra(k, past)
        if g <= RECENT_WINDOW:
            s[k] += W_RULE1_RECENT
        if k in last7:
            s[k] += W_RULE3_LAST7
        if g > LONG_GAP_THRESH:
            s[k] += W_RET_GAP

        w = NUM_TO_WAVE.get(k)
        if w:
            if w in cold_w:
                s[k] += W_WAVE_COLD
            elif w in hot_w:
                s[k] += W_WAVE_HOT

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
        f"rule3 +{W_RULE3_LAST7:.0f}, 波色平衡 ±8 (近{WAVE_WINDOW}期, 均值={WAVE_AVG:.2f})"
    )
    print(f"红波 {len(RED_WAVE)} 个 | 蓝波 {len(BLUE_WAVE)} 个 | 绿波 {len(GREEN_WAVE)} 个")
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
        print(f"vs 基准策略无波色 ({BASELINE_V3_RATE:.2f}%): {pooled - BASELINE_V3_RATE:+.2f}%")
    else:
        print("无有效数据。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
