#!/usr/bin/env python3
"""
Analyze mark6_history (years <= 2025 only) from data/mark6.db.
"""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mark6.db"


def load_draws(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT year, qishu, draw_date, n1, n2, n3, n4, n5, n6, extra
        FROM mark6_history
        WHERE year <= 2025
        ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
        """
    ).fetchall()
    out = []
    for r in rows:
        out.append(
            {
                "year": r[0],
                "qishu": r[1],
                "draw_date": r[2],
                "main": [r[3], r[4], r[5], r[6], r[7], r[8]],
                "extra": r[9],
            }
        )
    return out


def print_section(title: str) -> None:
    print("\n" + "=" * 60)
    print(title)
    print("-" * 60)


def rank_lines(counter: Counter, top: int | None = None) -> list[tuple[int, int]]:
    items = sorted(counter.items(), key=lambda x: (-x[1], x[0]))
    if top is not None:
        items = items[:top]
    return items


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
        draws = load_draws(conn)
    finally:
        conn.close()

    n_draws = len(draws)
    if n_draws == 0:
        print("无数据（year <= 2025）。")
        return 0

    print(f"数据源: {DB_PATH}")
    print(f"分析范围: year <= 2025，共 {n_draws} 期")

    # ---------- 1. 正码 n1-n6 合并频率 + extra 单独频率 ----------
    main_freq: Counter[int] = Counter()
    extra_freq: Counter[int] = Counter()
    for d in draws:
        for x in d["main"]:
            main_freq[x] += 1
        extra_freq[d["extra"]] += 1

    print_section("1. 号码频率排名（正码 n1–n6 合并，每期 6 个球各计 1 次）")
    for num, cnt in rank_lines(main_freq):
        print(f"  {num:2d} : {cnt:4d} 次")
    print("\n  特码 extra 各号码出现次数排名:")
    for num, cnt in rank_lines(extra_freq):
        print(f"  {num:2d} : {cnt:4d} 次")

    # ---------- 2. 近 50 期 热号 / 冷号（7 个号码均计入：6 正码 + 特码）----------
    print_section("2. 热号 vs 冷号（最近 50 期，每期 7 个号码）")
    last50 = draws[-50:] if len(draws) >= 50 else draws
    hot_window = Counter()
    for d in last50:
        for x in d["main"]:
            hot_window[x] += 1
        hot_window[d["extra"]] += 1
    hot = sorted([n for n in range(1, 50) if hot_window[n] >= 3])
    cold = sorted([n for n in range(1, 50) if hot_window[n] == 0])
    print(f"  统计窗口: 最近 {len(last50)} 期（{last50[0]['draw_date']} ~ {last50[-1]['draw_date']}）")
    print(f"  热号（出现 ≥3 次）: {len(hot)} 个 — {hot}")
    print(f"  冷号（未出现）:     {len(cold)} 个 — {cold}")

    # ---------- 3. 特码 Top10 ----------
    print_section("3. 特码(extra) 出现频率 Top 10")
    for i, (num, cnt) in enumerate(rank_lines(extra_freq, top=10), 1):
        print(f"  {i:2d}. 号码 {num:2d} : {cnt:4d} 次")

    # ---------- 4. 相邻两期正码重复率 ----------
    print_section("4. 相邻两期正码重复（仅 n1–n6，每期 6 个不重复号码）")
    overlaps: list[int] = []
    rates: list[float] = []
    for i in range(len(draws) - 1):
        a = set(draws[i]["main"])
        b = set(draws[i + 1]["main"])
        ov = len(a & b)
        overlaps.append(ov)
        rates.append(ov / 6.0)
    if overlaps:
        print(f"  相邻期对数: {len(overlaps)}")
        print(f"  重复个数: 最小 {min(overlaps)}, 最大 {max(overlaps)}, 平均 {mean(overlaps):.2f}")
        print(f"  重复率(重复数/6): 最小 {min(rates):.3f}, 最大 {max(rates):.3f}, 平均 {mean(rates):.3f}")
        dist = Counter(overlaps)
        print("  重复个数分布:")
        for k in sorted(dist):
            print(f"    重复 {k} 个: {dist[k]} 对")

    # ---------- 5. 奇偶（仅正码 6 个）----------
    print_section("5. 奇偶比例（正码 n1–n6）")
    odd_even_dist: Counter[tuple[int, int]] = Counter()
    total_odd = total_even = 0
    for d in draws:
        m = d["main"]
        odd = sum(1 for x in m if x % 2 == 1)
        even = 6 - odd
        odd_even_dist[(odd, even)] += 1
        total_odd += odd
        total_even += even
    print(f"  全样本: 奇数球合计 {total_odd}, 偶数球合计 {total_even}")
    if total_odd + total_even:
        print(
            f"  整体奇:偶 ≈ {100 * total_odd / (total_odd + total_even):.1f}% : "
            f"{100 * total_even / (total_odd + total_even):.1f}%"
        )
    print("  每期「奇数个数, 偶数个数」分布（期数）:")
    for (o, e), c in sorted(odd_even_dist.items(), key=lambda x: (-x[1], -x[0][0])):
        print(f"    ({o} 奇, {e} 偶): {c} 期")

    # ---------- 6. 大小 1-24 小，25-49 大（仅正码）----------
    print_section("6. 大小比例（小: 1–24，大: 25–49，正码 n1–n6）")
    size_dist: Counter[tuple[int, int]] = Counter()
    total_small = total_big = 0
    for d in draws:
        m = d["main"]
        sm = sum(1 for x in m if x <= 24)
        bg = 6 - sm
        size_dist[(sm, bg)] += 1
        total_small += sm
        total_big += bg
    print(f"  全样本: 小号球合计 {total_small}, 大号球合计 {total_big}")
    if total_small + total_big:
        print(
            f"  整体小:大 ≈ {100 * total_small / (total_small + total_big):.1f}% : "
            f"{100 * total_big / (total_small + total_big):.1f}%"
        )
    print("  每期「小号个数, 大号个数」分布（期数）:")
    for (s, b), c in sorted(size_dist.items(), key=lambda x: (-x[1], -x[0][0])):
        print(f"    ({s} 小, {b} 大): {c} 期")

    print("\n分析结束。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
