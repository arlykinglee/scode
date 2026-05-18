#!/usr/bin/env python3
"""
Compare extra-ball features: A=2021-2025 vs B=2026 (walk-forward per draw).
"""

from __future__ import annotations

import math
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np

DB_PATH = Path(r"D:\git\scode\data\mark6.db")
ALPHA = 0.05

COLD_GAP = 50
RECENT_WINDOW = 3


def load_draws(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT draw_date, year, qishu, extra
        FROM mark6_history
        ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
        """
    ).fetchall()
    return [
        {"draw_date": r[0], "year": r[1], "qishu": r[2], "extra": int(r[3])}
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


def recent_extra_set(past: list[dict[str, Any]], window: int = RECENT_WINDOW) -> set[int]:
    tail = past[-window:] if len(past) >= window else past
    return {d["extra"] for d in tail}


def zone_of(n: int) -> str:
    if n <= 16:
        return "低区(1-16)"
    if n <= 32:
        return "中区(17-32)"
    return "高区(33-49)"


def two_proportion_z(n1: int, x1: int, n2: int, x2: int) -> tuple[float, float]:
    if n1 == 0 or n2 == 0:
        return float("nan"), float("nan")
    p1, p2 = x1 / n1, x2 / n2
    p_pool = (x1 + x2) / (n1 + n2)
    if p_pool in (0, 1):
        return 0.0, 1.0
    se = math.sqrt(p_pool * (1 - p_pool) * (1 / n1 + 1 / n2))
    z = (p1 - p2) / se
    from scipy.stats import norm

    p = 2 * (1 - norm.cdf(abs(z)))
    return z, p


def sig_label(p: float) -> str:
    if math.isnan(p):
        return "N/A"
    return "显著*" if p < ALPHA else "不显著"


def analyze_group(
    all_draws: list[dict[str, Any]],
    years_filter,
) -> dict[str, Any]:
    """对组内每期 walk-forward 统计。"""
    group = [d for d in all_draws if years_filter(d["year"])]
    n = len(group)
    cold_hit = recent_hit = 0
    same_prev = 0
    abs_diffs: list[int] = []
    zones = {"低区(1-16)": 0, "中区(17-32)": 0, "高区(33-49)": 0}

    last_idx: dict[int, int] = {}
    gaps_by_num: dict[int, list[int]] = defaultdict(list)

    for idx, d in enumerate(all_draws):
        if not years_filter(d["year"]):
            continue
        past = [x for x in all_draws if comes_before(x, d)]
        ex = d["extra"]
        g = gap_extra(ex, past)

        if g > COLD_GAP:
            cold_hit += 1
        if ex in recent_extra_set(past):
            recent_hit += 1

        zones[zone_of(ex)] += 1

        if past:
            prev_ex = past[-1]["extra"]
            if ex == prev_ex:
                same_prev += 1
            abs_diffs.append(abs(ex - prev_ex))

        if ex in last_idx:
            gaps_by_num[ex].append(idx - last_idx[ex])
        last_idx[ex] = idx

    per_num_mean_gap = {}
    for num in range(1, 50):
        gs = gaps_by_num.get(num, [])
        per_num_mean_gap[num] = sum(gs) / len(gs) if gs else float("nan")

    return {
        "n": n,
        "cold_hit": cold_hit,
        "recent_hit": recent_hit,
        "same_prev": same_prev,
        "abs_diffs": abs_diffs,
        "zones": zones,
        "per_num_mean_gap": per_num_mean_gap,
        "gaps_by_num": gaps_by_num,
    }


def print_compare(title: str, label: str, va: float, vb: float, p: float, unit: str = "%") -> None:
    diff = vb - va
    print(f"  {label}")
    print(f"    A组(2021-25): {va:.2f}{unit}  |  B组(2026): {vb:.2f}{unit}  |  差(B-A): {diff:+.2f}{unit}")
    print(f"    差异检验 p={p:.4f}  → {sig_label(p)}")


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

    A = analyze_group(all_draws, lambda y: y <= 2025)
    B = analyze_group(all_draws, lambda y: y == 2026)

    print(f"数据库: {DB_PATH}")
    print(f"A组: year<=2025, {A['n']} 期  |  B组: year=2026, {B['n']} 期")
    print()

    # ----- 分析1 -----
    print("=" * 60)
    print("分析1：冷号出现率（开奖前 >50 期未作特码）")
    print("-" * 60)
    pa = 100 * A["cold_hit"] / A["n"]
    pb = 100 * B["cold_hit"] / B["n"]
    z, p = two_proportion_z(A["n"], A["cold_hit"], B["n"], B["cold_hit"])
    print_compare("冷号", "特码为冷号比例", pa, pb, p)

    # ----- 分析2 -----
    print("\n" + "=" * 60)
    print(f"分析2：近期号出现率（开奖前 {RECENT_WINDOW} 期内作过特码，策略希望偏低）")
    print("-" * 60)
    pa = 100 * A["recent_hit"] / A["n"]
    pb = 100 * B["recent_hit"] / B["n"]
    z, p = two_proportion_z(A["n"], A["recent_hit"], B["n"], B["recent_hit"])
    print_compare("近期", "特码为近期号比例", pa, pb, p)

    # ----- 分析3 -----
    print("\n" + "=" * 60)
    print("分析3：特码区间分布")
    print("-" * 60)
    for zname in ("低区(1-16)", "中区(17-32)", "高区(33-49)"):
        ca, cb = A["zones"][zname], B["zones"][zname]
        pa = 100 * ca / A["n"]
        pb = 100 * cb / B["n"]
        _, p = two_proportion_z(A["n"], ca, B["n"], cb)
        print(f"  {zname}: A={pa:.2f}% ({ca})  B={pb:.2f}% ({cb})  p={p:.4f} {sig_label(p)}")

    # ----- 分析4 -----
    print("\n" + "=" * 60)
    print("分析4：连续性")
    print("-" * 60)
    na, nb = A["n"] - 1, B["n"] - 1  # 有上期才可比
    pa = 100 * A["same_prev"] / na if na else 0
    pb = 100 * B["same_prev"] / nb if nb else 0
    z, p = two_proportion_z(na, A["same_prev"], nb, B["same_prev"])
    print_compare("连号", "与上期特码相同比例", pa, pb, p)

    ma = float(np.mean(A["abs_diffs"])) if A["abs_diffs"] else float("nan")
    mb = float(np.mean(B["abs_diffs"])) if B["abs_diffs"] else float("nan")
    from scipy.stats import ttest_ind

    if A["abs_diffs"] and B["abs_diffs"]:
        tstat, p_t = ttest_ind(A["abs_diffs"], B["abs_diffs"], equal_var=False)
    else:
        p_t = float("nan")
    print(f"  |本期特码-上期特码| 均值")
    print(f"    A组: {ma:.2f}  |  B组: {mb:.2f}  |  差: {mb-ma:+.2f}")
    print(f"    Welch t检验 p={p_t:.4f}  → {sig_label(p_t)}")

    # ----- 分析5 -----
    print("\n" + "=" * 60)
    print("分析5：组内号码平均出现间隔（仅统计组内相邻两次特码间隔）")
    print("-" * 60)
    gaps_a = [g for gs in A["gaps_by_num"].values() for g in gs]
    gaps_b = [g for gs in B["gaps_by_num"].values() for g in gs]
    mean_a = np.mean(gaps_a) if gaps_a else float("nan")
    mean_b = np.mean(gaps_b) if gaps_b else float("nan")
    print(f"  全号码间隔合并均值: A={mean_a:.2f}期  B={mean_b:.2f}期  (理论独立约49期)")

    cnt_b = defaultdict(int)
    for d in all_draws:
        if d["year"] == 2026:
            cnt_b[d["extra"]] += 1

    exp_per = B["n"] / 49.0
    print(f"  2026 每期期望出现次数(均匀): {exp_per:.2f} 次/号")
    hot_2026 = sorted(
        ((num, cnt_b[num]) for num in range(1, 50)),
        key=lambda x: -x[1],
    )[:5]
    cold_2026 = sorted(
        ((num, cnt_b[num]) for num in range(1, 50)),
        key=lambda x: x[1],
    )[:5]
    print("  2026 出现最多 Top5:", hot_2026)
    print("  2026 出现最少 Top5:", cold_2026)

    # 各号在A组的平均间隔 vs B组内间隔（有则比）
    diffs_gap = []
    for num in range(1, 50):
        ga = A["per_num_mean_gap"].get(num)
        gb_list = B["gaps_by_num"].get(num, [])
        if gb_list and not math.isnan(ga):
            diffs_gap.append(np.mean(gb_list) - ga)
    if diffs_gap:
        print(
            f"  B组相对A组同号平均间隔偏差(均值): {np.mean(diffs_gap):+.2f}期 "
            f"(>0表示2026内该号更分散)"
        )

    # chi-square uniformity 2026 counts
    from scipy.stats import chisquare

    obs = np.array([cnt_b[i] for i in range(1, 50)], dtype=float)
    exp = np.full(49, B["n"] / 49.0)
    chi2, p_uni = chisquare(obs, f_exp=exp)
    print(f"  2026 特码频率均匀性卡方: χ²={chi2:.2f}, p={p_uni:.4f} {sig_label(p_uni)}")

    print("\n" + "=" * 60)
    print("简要结论")
    print("-" * 60)
    print("  * 表示双样本比例或 t 检验在 α=0.05 下显著。")
    print("  B组样本仅130期，检验功效有限，不显著不代表无差异。")
    print("  若冷号/近期号比例与A组显著不同，可解释V3策略在2026表现波动。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
