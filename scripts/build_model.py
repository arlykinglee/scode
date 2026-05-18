#!/usr/bin/env python3
"""
Mark Six recommendation model (rule-based ensemble) + 2026 walk-forward backtest.
Data: data/mark6.db -> mark6_history
Train: year <= 2025 | Validate: year == 2026
"""

from __future__ import annotations

import itertools
import sqlite3
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mark6.db"

# 加权：频率 vs 近20期冷热均衡
W_FREQ = 0.55
W_COLD = 0.45

# 组合偏好（在总分上加权 bonus）
BONUS_OE_PREF = 12.0  # 3奇3偶
BONUS_OE_ALT = 8.0  # 4奇2偶 / 2奇4偶
BONUS_SZ_PREF = 12.0  # 3小3大
BONUS_SZ_ALT = 8.0  # 4小2大 / 2小4大

RECENT_K = 20
TOP_POOL = 18  # 从这 18 个里枚举 6 个，兼顾质量与速度


def load_all_draws(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT year, qishu, draw_date, n1, n2, n3, n4, n5, n6, extra
        FROM mark6_history
        ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
        """
    ).fetchall()
    out: list[dict[str, Any]] = []
    for r in rows:
        main = [r[3], r[4], r[5], r[6], r[7], r[8]]
        out.append(
            {
                "year": r[0],
                "qishu": str(r[1]),
                "draw_date": r[2],
                "main": main,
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


def norm_scores(raw: dict[int, float]) -> dict[int, float]:
    if not raw:
        return {n: 0.0 for n in range(1, 50)}
    lo = min(raw.values())
    hi = max(raw.values())
    if hi - lo < 1e-9:
        return {n: 1.0 for n in range(1, 50)}
    return {n: (raw[n] - lo) / (hi - lo) for n in range(1, 50)}


def count_main_in_draws(draws: list[dict[str, Any]]) -> dict[int, int]:
    c = {n: 0 for n in range(1, 50)}
    for d in draws:
        for x in d["main"]:
            c[x] += 1
    return c


def count_extra_in_draws(draws: list[dict[str, Any]]) -> dict[int, int]:
    c = {n: 0 for n in range(1, 50)}
    for d in draws:
        c[d["extra"]] += 1
    return c


def count_last20_combined(draws: list[dict[str, Any]], k: int = RECENT_K) -> dict[int, int]:
    """近 k 期：正码+特码 合并出现次数"""
    tail = draws[-k:] if len(draws) >= k else draws
    c = {n: 0 for n in range(1, 50)}
    for d in tail:
        for x in d["main"]:
            c[x] += 1
        c[d["extra"]] += 1
    return c


def build_main_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    if not past:
        return {n: 0.0 for n in range(1, 50)}
    freq = count_main_in_draws(past)
    last20 = count_last20_combined(past, RECENT_K)
    max_l20 = max(last20.values()) if last20 else 0
    # 冷号补入：近 k 期出现越少，分越高
    cold_boost = {n: float(max_l20 - last20[n] + 1) for n in range(1, 50)}
    n1 = norm_scores({n: float(freq[n]) for n in range(1, 50)})
    n2 = norm_scores(cold_boost)
    return {n: W_FREQ * n1[n] + W_COLD * n2[n] for n in range(1, 50)}


def build_extra_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    if not past:
        return {n: 0.0 for n in range(1, 50)}
    ex_freq = count_extra_in_draws(past)
    tail = past[-RECENT_K:] if len(past) >= RECENT_K else past
    ex_recent = {n: 0 for n in range(1, 50)}
    for d in tail:
        ex_recent[d["extra"]] += 1
    max_r = max(ex_recent.values()) if ex_recent else 0
    cold_ex = {n: float(max_r - ex_recent[n] + 1) for n in range(1, 50)}
    e1 = norm_scores({n: float(ex_freq[n]) for n in range(1, 50)})
    e2 = norm_scores(cold_ex)
    return {n: W_FREQ * e1[n] + W_COLD * e2[n] for n in range(1, 50)}


def odd_even_tuple(nums: tuple[int, ...]) -> tuple[int, int]:
    odd = sum(1 for x in nums if x % 2 == 1)
    return odd, 6 - odd


def size_tuple(nums: tuple[int, ...]) -> tuple[int, int]:
    sm = sum(1 for x in nums if x <= 24)
    return sm, 6 - sm


def combo_filter_bonus(nums: tuple[int, ...]) -> float:
    o, e = odd_even_tuple(nums)
    s, b = size_tuple(nums)
    bns = 0.0
    if (o, e) == (3, 3):
        bns += BONUS_OE_PREF
    elif (o, e) in ((4, 2), (2, 4)):
        bns += BONUS_OE_ALT
    if (s, b) == (3, 3):
        bns += BONUS_SZ_PREF
    elif (s, b) in ((4, 2), (2, 4)):
        bns += BONUS_SZ_ALT
    return bns


def pick_main_six(main_scores: dict[int, float]) -> tuple[int, ...]:
    ranked = sorted(range(1, 50), key=lambda n: -main_scores[n])[:TOP_POOL]
    best_combo: tuple[int, ...] | None = None
    best_total = -1.0
    for combo in itertools.combinations(ranked, 6):
        base = sum(main_scores[n] for n in combo)
        total = base + combo_filter_bonus(combo)
        if total > best_total:
            best_total = total
            best_combo = combo
    assert best_combo is not None
    return tuple(sorted(best_combo))


def pick_extra_top3(extra_scores: dict[int, float]) -> tuple[int, int, int]:
    top = sorted(range(1, 50), key=lambda n: -extra_scores[n])[:3]
    return tuple(top)  # already sorted by score desc; output as stable order


def main_hits(pred: tuple[int, ...], actual_main: list[int]) -> int:
    return len(set(pred) & set(actual_main))


def backtest_2026(all_draws: list[dict[str, Any]]) -> None:
    val = [d for d in all_draws if d["year"] == 2026]
    if not val:
        print("无 2026 年数据，跳过回测。")
        return

    hits_main = []
    effective = 0
    extra_top3_hit = 0

    for d in val:
        past = [x for x in all_draws if comes_before(x, d)]
        ms = build_main_scores(past)
        es = build_extra_scores(past)
        pred_main = pick_main_six(ms)
        pred_ex3 = pick_extra_top3(es)
        mh = main_hits(pred_main, d["main"])
        hits_main.append(mh)
        if mh >= 2:
            effective += 1
        if d["extra"] in pred_ex3:
            extra_top3_hit += 1

    n = len(val)
    avg_m = sum(hits_main) / n
    print("\n" + "=" * 60)
    print("2026 走步回测（每期仅用当期之前全部历史）")
    print("-" * 60)
    print(f"  验证期数: {n}")
    print(f"  正码平均命中数: {avg_m:.3f}")
    dist = {i: hits_main.count(i) for i in range(7)}
    print("  正码命中个数分布:")
    for i in range(7):
        print(f"    命中 {i} 个: {dist[i]} 期 ({100 * dist[i] / n:.1f}%)")
    print(f"  有效预测（正码命中 ≥2）: {effective} / {n} = {100 * effective / n:.1f}%")
    print(f"  特码 Top3 含真特码: {extra_top3_hit} / {n} = {100 * extra_top3_hit / n:.1f}%")


def final_recommendation(train: list[dict[str, Any]]) -> None:
    ms = build_main_scores(train)
    es = build_extra_scores(train)
    pred_main = pick_main_six(ms)
    pred_ex3 = pick_extra_top3(es)
    print("\n" + "=" * 60)
    print("基于 2021–2025 训练数据的当前推荐（下一期）")
    print("-" * 60)
    print(f"  推荐正码（6 个，升序）: {list(pred_main)}")
    print(f"  推荐特码 Top3 候选: {list(pred_ex3)}")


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
        all_draws = load_all_draws(conn)
    finally:
        conn.close()

    train = [d for d in all_draws if d["year"] <= 2025]
    val2026 = [d for d in all_draws if d["year"] == 2026]

    print(f"数据库: {DB_PATH}")
    print(f"训练集 year<=2025: {len(train)} 期")
    print(f"验证集 year==2026: {len(val2026)} 期")

    final_recommendation(train)
    backtest_2026(all_draws)

    print("\n说明: 本脚本为规则加权组合，非深度学习；回测为逐期滚动历史。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
