#!/usr/bin/env python3
"""
V3 best combo: rule1_recent + frequency bias + soft retain_long_gap (+50).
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
BASELINE_V3_RATE = 51.99
SEGBIAS_RATE = 52.53

W_RULE1 = 999.0
W_LONG_GAP = 50.0
W_HOT = 15.0
W_COLD = -15.0
DEV_THRESH = 0.05

TEST_YEARS = (2021, 2022, 2023, 2024, 2025, 2026)
N_NUMS = 49


def load_draws(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT draw_date, year, qishu, n1, n2, n3, n4, n5, n6, extra
        FROM mark6_history
        ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
        """
    ).fetchall()
    return [
        {
            "draw_date": r[0],
            "year": r[1],
            "qishu": r[2],
            "main": [r[3], r[4], r[5], r[6], r[7], r[8]],
            "extra": r[9],
        }
        for r in rows
    ]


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


def freq_deviation(k: int, past: list[dict[str, Any]]) -> float:
    n = len(past)
    if n == 0:
        return 0.0
    expected = n / N_NUMS
    if expected <= 0:
        return 0.0
    actual = sum(1 for d in past if d["extra"] == k)
    return (actual - expected) / expected


def retention_score(k: int, past: list[dict[str, Any]]) -> float:
    s = 0.0
    g = gap_extra(k, past)
    if g <= RECENT_WINDOW:
        s -= W_RULE1
    if g > LONG_GAP_THRESH:
        s += W_LONG_GAP
    dev = freq_deviation(k, past)
    if dev > DEV_THRESH:
        s += W_HOT
    elif dev < -DEV_THRESH:
        s += W_COLD
    return s


def candidates_25(past: list[dict[str, Any]]) -> set[int]:
    ranked = sorted(
        range(1, 50),
        key=lambda k: (-retention_score(k, past), -gap_extra(k, past), k),
    )
    return set(ranked[:25])


def walk_forward_year(all_draws: list[dict[str, Any]], year: int) -> tuple[int, int]:
    hits = 0
    n = 0
    for d in all_draws:
        if d["year"] != year:
            continue
        past = [x for x in all_draws if comes_before(x, d)]
        if not past:
            continue
        n += 1
        if d["extra"] in candidates_25(past):
            hits += 1
    return hits, n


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

    print(f"数据库: {DB_PATH}")
    print(
        f"策略1 rule1: 近{RECENT_WINDOW}期排除 (-{W_RULE1:.0f})\n"
        f"策略2 频率偏差: >{DEV_THRESH*100:.0f}% → +{W_HOT:.0f}, "
        f"<{-DEV_THRESH*100:.0f}% → {W_COLD:.0f}\n"
        f"策略3 long_gap: 间隔>{LONG_GAP_THRESH}期 → +{W_LONG_GAP:.0f}（软性）"
    )
    print("同分按间隔从大到小；每期 Top25")
    print(f"随机基准: {RANDOM_BASELINE:.2f}%")
    print()
    print(f"{'年份':>6} | {'期数':>6} | {'命中':>6} | {'命中率%':>8} | {'vs随机':>10}")
    print("-" * 48)

    total_h = total_n = 0
    for year in TEST_YEARS:
        h, n = walk_forward_year(all_draws, year)
        if n == 0:
            print(f"{year:6d} | {n:6d} | {h:6d} | {'N/A':>8} | {'N/A':>10}")
            continue
        rate = 100.0 * h / n
        total_h += h
        total_n += n
        print(f"{year:6d} | {n:6d} | {h:6d} | {rate:8.2f} | {rate - RANDOM_BASELINE:+9.2f}%")

    print("-" * 48)
    if total_n > 0:
        pooled = 100.0 * total_h / total_n
        print()
        print(f"6年合并: {total_h}/{total_n} = {pooled:.2f}%")
        print(f"vs 随机基准 ({RANDOM_BASELINE:.2f}%): {pooled - RANDOM_BASELINE:+.2f}%")
        print(f"vs 号码段偏差版 ({SEGBIAS_RATE:.2f}%): {pooled - SEGBIAS_RATE:+.2f}%")
        print(f"vs 原基准 V3 二元版 ({BASELINE_V3_RATE:.2f}%): {pooled - BASELINE_V3_RATE:+.2f}%")

    rec = sorted(candidates_25(all_draws))
    print("\n下一期推荐 Top25（基于全部历史）:")
    print(f"  {rec}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
