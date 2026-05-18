#!/usr/bin/env python3
"""
V3 gradient scoring: recent decay + cold bonus + last7 penalty.
Keep top 25 by score (Walk-Forward per year 2021–2026).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RANDOM_BASELINE = 100.0 * 25 / 49
BASELINE_V3_RATE = 51.99

TEST_YEARS = (2021, 2022, 2023, 2024, 2025, 2026)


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
    """距上次作为特码出现的间隔期数；从未出现则为 len(past)。"""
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


def score_recent_decay(g: int) -> float:
    """策略1：近期衰减（间隔越小扣分越多）。"""
    if g == 1:
        return -200.0
    if g == 2:
        return -100.0
    if g == 3:
        return -50.0
    if g == 4:
        return -20.0
    if g == 5:
        return -10.0
    return 0.0


def score_cold_bonus(g: int) -> float:
    """策略2：冷号梯度加分。"""
    if 10 <= g <= 20:
        return 5.0
    if 21 <= g <= 35:
        return 15.0
    if 36 <= g <= 50:
        return 30.0
    if 51 <= g <= 70:
        return 60.0
    if g > 70:
        return 100.0
    return 0.0


def retention_score(k: int, past: list[dict[str, Any]]) -> float:
    """分数越高越优先进入 Top25 候选。"""
    g = gap_extra(k, past)
    s = score_recent_decay(g) + score_cold_bonus(g)
    if k in last7_set(past):
        s -= 10.0
    return s


def candidates_25(past: list[dict[str, Any]]) -> set[int]:
    ranked = sorted(range(1, 50), key=lambda k: (-retention_score(k, past), k))
    return set(ranked[:25])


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

    print(f"数据库: {DB_PATH}")
    print("梯度策略: 近期衰减(1–5期) + 冷号梯度(10期+) + 上期7码(-10)")
    print("选分最高的 25 个号码为候选（Walk-Forward）")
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
        print(f"vs 基准策略二元版 ({BASELINE_V3_RATE:.2f}%): {pooled - BASELINE_V3_RATE:+.2f}%")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
