#!/usr/bin/env python3
"""
Bias analysis for mark6_history.extra (all draws year <= 2026).
"""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter
from pathlib import Path

import numpy as np

DB_PATH = Path(r"D:\git\scode\data\mark6.db")
ALPHA = 0.05
N_NUMS = 49


def load_extras(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute(
        """
        SELECT extra FROM mark6_history
        WHERE year <= 2026
        ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
        """
    ).fetchall()
    return [int(r[0]) for r in rows]


def segment_index(n: int) -> int:
    """1-49 → 0..6，每段7个：1-7, 8-14, …, 43-49"""
    return (n - 1) // 7


def segment_label(i: int) -> str:
    lo = i * 7 + 1
    hi = min(lo + 6, 49)
    return f"{lo}-{hi}"


def in_small(n: int) -> bool:
    return 1 <= n <= 25


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    from scipy.stats import chisquare

    if not DB_PATH.is_file():
        print(f"数据库不存在: {DB_PATH}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(DB_PATH)
    try:
        extras = load_extras(conn)
    finally:
        conn.close()

    n = len(extras)
    if n == 0:
        print("无数据。")
        return 0

    print(f"数据库: {DB_PATH}  字段: extra")
    print(f"样本: year<=2026，共 {n} 期")
    print()

    # ----- 分析1 -----
    print("=" * 60)
    print("分析1：小号(1-25) vs 大号(26-49)")
    print("-" * 60)
    small = sum(1 for x in extras if in_small(x))
    large = n - small
    p_small_theory = 25 / N_NUMS
    p_large_theory = 24 / N_NUMS
    exp_small = n * p_small_theory
    exp_large = n * p_large_theory
    obs = np.array([small, large], dtype=float)
    exp = np.array([exp_small, exp_large], dtype=float)
    chi2, p_val = chisquare(obs, f_exp=exp)

    print(f"  小号 1-25:  {small:4d} ({100*small/n:.2f}%)  理论 {100*p_small_theory:.2f}%  期望 {exp_small:.1f}")
    print(f"  大号 26-49: {large:4d} ({100*large/n:.2f}%)  理论 {100*p_large_theory:.2f}%  期望 {exp_large:.1f}")
    print(f"  卡方检验: χ²={chi2:.4f}, p={p_val:.6f}")
    if p_val < ALPHA:
        print(f"  结论: 存在显著偏差 (α={ALPHA})")
    else:
        print(f"  结论: 无显著偏差，无法拒绝理论比例 (α={ALPHA})")

    # ----- 分析2 -----
    print("\n" + "=" * 60)
    print("分析2：号码段（7 段 × 每段 7 个号）")
    print("-" * 60)
    seg_cnt = Counter(segment_index(x) for x in extras)
    exp_per_seg = n * (7 / N_NUMS)
    print(f"  理论每段期望: {exp_per_seg:.2f} 次/段 (7/49 × {n})")
    print(f"  {'段':>8} | {'实际':>6} | {'理论':>8} | {'偏差':>8} | {'偏差%':>8}")
    print("  " + "-" * 48)

    max_bias = -1.0
    max_seg = 0
    obs_seg = []
    exp_seg = []
    for i in range(7):
        actual = seg_cnt.get(i, 0)
        diff = actual - exp_per_seg
        diff_pct = 100.0 * diff / exp_per_seg if exp_per_seg else 0.0
        obs_seg.append(actual)
        exp_seg.append(exp_per_seg)
        if abs(diff_pct) > abs(max_bias):
            max_bias = diff_pct
            max_seg = i
        print(
            f"  {segment_label(i):>8} | {actual:6d} | {exp_per_seg:8.2f} | "
            f"{diff:+8.1f} | {diff_pct:+7.2f}%"
        )

    chi2_seg, p_seg = chisquare(np.array(obs_seg, dtype=float), f_exp=np.full(7, exp_per_seg))
    print(f"\n  段间均匀性卡方: χ²={chi2_seg:.4f}, p={p_seg:.6f}")
    print(
        f"  偏差最大段: {segment_label(max_seg)} "
        f"(相对理论 {max_bias:+.2f}%)"
    )

    # ----- 分析3 -----
    print("\n" + "=" * 60)
    print("分析3：单号码频率排行")
    print("-" * 60)
    cnt = Counter(extras)
    exp_each = n / N_NUMS
    ranked = sorted(range(1, 50), key=lambda k: (-cnt.get(k, 0), k))

    print(f"  理论每号期望: {exp_each:.2f} 次")
    print("\n  出现最多 Top10:")
    print(f"  {'号码':>4} {'次数':>6} {'偏差%':>8} {'1-25?':>6}")
    for num in ranked[:10]:
        c = cnt[num]
        diff_pct = 100.0 * (c - exp_each) / exp_each
        flag = "是" if in_small(num) else "否"
        print(f"  {num:4d} {c:6d} {diff_pct:+7.2f}% {flag:>6}")

    print("\n  出现最少 Top10:")
    for num in ranked[-10:]:
        c = cnt[num]
        diff_pct = 100.0 * (c - exp_each) / exp_each
        flag = "是" if in_small(num) else "否"
        print(f"  {num:4d} {c:6d} {diff_pct:+7.2f}% {flag:>6}")

    small_in_top = sum(1 for num in ranked[:10] if in_small(num))
    small_in_bottom = sum(1 for num in ranked[-10:] if in_small(num))
    print(f"\n  Top10 中属于 1-25: {small_in_top}/10")
    print(f"  Bottom10 中属于 1-25: {small_in_bottom}/10")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
