#!/usr/bin/env python3
"""
V3 ablation: rule1_recent only (no long_gap, no last7).
Tie-break: same score → prefer larger gap since last extra (not number order).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RANDOM_BASELINE = 100.0 * 25 / 49
W_RULE1 = 999.0

GRID_RECENT = (2, 3, 4, 5, 6, 7, 8)
VAL_YEARS = (2021, 2022, 2023, 2024, 2025)
TEST_YEAR = 2026
COMPARE_RW = (4, 5)
RECOMMEND_RW = 4

GAP_SHORT_MAX = 50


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


def candidates_25(
    past: list[dict[str, Any]],
    rw: int,
    *,
    tie_by_gap: bool,
) -> set[int]:
    """排除分低者优先；同分时 tie_by_gap=True 则间隔大者优先。"""
    scores = {k: (W_RULE1 if gap_extra(k, past) <= rw else 0.0) for k in range(1, 50)}

    def sort_key(k: int) -> tuple:
        if tie_by_gap:
            return (scores[k], -gap_extra(k, past), k)
        return (scores[k], k)

    ranked = sorted(range(1, 50), key=sort_key)
    return set(ranked[:25])


def hit_rate(
    all_draws: list[dict[str, Any]],
    rw: int,
    years: tuple[int, ...],
    tie_by_gap: bool,
) -> tuple[int, int, float]:
    hits = 0
    n = 0
    for year in years:
        for d in all_draws:
            if d["year"] != year:
                continue
            past = [x for x in all_draws if comes_before(x, d)]
            if not past:
                continue
            n += 1
            if d["extra"] in candidates_25(past, rw, tie_by_gap=tie_by_gap):
                hits += 1
    rate = 100.0 * hits / n if n else 0.0
    return hits, n, rate


def eval_years(
    all_draws: list[dict[str, Any]],
    rw: int,
    years: tuple[int, ...],
    tie_by_gap: bool,
) -> dict[str, float]:
    hits = 0
    n = 0
    sum_recent_marked = 0
    sum_short = sum_mid = sum_long = 0.0

    for year in years:
        for d in all_draws:
            if d["year"] != year:
                continue
            past = [x for x in all_draws if comes_before(x, d)]
            if not past:
                continue
            n += 1
            sum_recent_marked += sum(1 for k in range(1, 50) if gap_extra(k, past) <= rw)
            cand = candidates_25(past, rw, tie_by_gap=tie_by_gap)
            if d["extra"] in cand:
                hits += 1
            for k in cand:
                g = gap_extra(k, past)
                if g <= rw:
                    sum_short += 1
                elif g <= GAP_SHORT_MAX:
                    sum_mid += 1
                else:
                    sum_long += 1

    return {
        "hits": hits,
        "n": n,
        "rate": 100.0 * hits / n if n else 0.0,
        "avg_recent_marked": sum_recent_marked / n if n else 0.0,
        "avg_short_in_cand": sum_short / n if n else 0.0,
        "avg_mid_in_cand": sum_mid / n if n else 0.0,
        "avg_long_in_cand": sum_long / n if n else 0.0,
    }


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
    print("策略: 仅 rule1_recent；同分按「间隔从大到小」优先（修正后）")
    print(f"随机基准: {RANDOM_BASELINE:.2f}%")
    print()

    print("=" * 78)
    print("修正前 vs 修正后 命中率对比（RW=4, 5）")
    print("-" * 78)
    print(
        f"{'RW':>4} {'数据集':>12} | {'修正前':>10} | {'修正后':>10} | {'变化':>8}"
    )
    print("-" * 78)

    for rw in COMPARE_RW:
        h0, n0, r0 = hit_rate(all_draws, rw, VAL_YEARS, tie_by_gap=False)
        h1, n1, r1 = hit_rate(all_draws, rw, VAL_YEARS, tie_by_gap=True)
        print(
            f"{rw:4d} {'2021-2025':>12} | {r0:9.2f}% | {r1:9.2f}% | {r1 - r0:+7.2f}%"
        )
        h0, n0, r0 = hit_rate(all_draws, rw, (TEST_YEAR,), tie_by_gap=False)
        h1, n1, r1 = hit_rate(all_draws, rw, (TEST_YEAR,), tie_by_gap=True)
        print(
            f"{rw:4d} {str(TEST_YEAR):>12} | {r0:9.2f}% | {r1:9.2f}% | {r1 - r0:+7.2f}%"
        )
        print("-" * 78)

    print("\n" + "=" * 78)
    print("网格搜索（修正后，2021-2025）")
    print("-" * 78)
    print(f"{'RW':>4} | {'命中':>12} | {'命中率':>7} | {'vs随机':>7}")
    print("-" * 78)

    grid_results: list[tuple[float, int]] = []
    for rw in GRID_RECENT:
        m = eval_years(all_draws, rw, VAL_YEARS, tie_by_gap=True)
        grid_results.append((m["rate"], rw))
        print(
            f"{rw:4d} | {int(m['hits']):4d}/{int(m['n']):<5} | {m['rate']:6.2f}% | "
            f"{m['rate'] - RANDOM_BASELINE:+6.2f}%"
        )

    print("\n" + "=" * 78)
    print(f"样本外 {TEST_YEAR}（修正后，RW=4,5）")
    print("-" * 78)
    for rw in COMPARE_RW:
        m = eval_years(all_draws, rw, (TEST_YEAR,), tie_by_gap=True)
        print(
            f"  RW={rw}: {int(m['hits'])}/{int(m['n'])} = {m['rate']:.2f}% "
            f"(vs 随机 {m['rate'] - RANDOM_BASELINE:+.2f}%)"
        )

    rec = sorted(candidates_25(all_draws, RECOMMEND_RW, tie_by_gap=True))
    print("\n" + "=" * 78)
    print(f"下一期推荐 Top25（修正后 RW={RECOMMEND_RW}，全历史 Walk-Forward 至最新）")
    print("-" * 78)
    print(f"  {rec}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
