#!/usr/bin/env python3
"""
Final V3: rule1_recent + retain_long_gap only.
Grid search on 2021-2025 (Walk-Forward), then recommend Top25 with best params.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RANDOM_BASELINE = 100.0 * 25 / 49

W_RULE1 = 999.0
W_RET_GAP = -999.0

GRID_RECENT = (2, 3, 4, 5, 6)
GRID_LONG_GAP = (30, 40, 50, 60, 70, 80)

VAL_YEARS = (2021, 2022, 2023, 2024, 2025)

# 指定前5名诊断参数（含原基准 3/50 用于对比）
DIAG_TOP5 = (
    (4, 80),
    (3, 80),
    (2, 80),
    (4, 70),
    (3, 50),
)
BASELINE_RW, BASELINE_LG = 3, 50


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


def exclude_score(k: int, past: list[dict[str, Any]], rw: int, lg: int) -> float:
    s = 0.0
    g = gap_extra(k, past)
    if g <= rw:
        s += W_RULE1
    if g > lg:
        s += W_RET_GAP
    return s


def pick_excluded_24(past: list[dict[str, Any]], rw: int, lg: int) -> set[int]:
    scores = {k: exclude_score(k, past, rw, lg) for k in range(1, 50)}
    force_keep = {k for k in range(1, 50) if gap_extra(k, past) > lg}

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


def candidates_25(past: list[dict[str, Any]], rw: int, lg: int) -> set[int]:
    return set(range(1, 50)) - pick_excluded_24(past, rw, lg)


def diagnose_params(
    all_draws: list[dict[str, Any]],
    rw: int,
    lg: int,
) -> dict[str, float]:
    """验证集每期统计后取平均。"""
    n_cold_marked = 0
    n_recent_marked = 0
    n_cold_in_cand = 0
    n_normal_in_cand = 0
    n_periods = 0

    for year in VAL_YEARS:
        for d in all_draws:
            if d["year"] != year:
                continue
            past = [x for x in all_draws if comes_before(x, d)]
            if not past:
                continue
            n_periods += 1

            cold_nums = {k for k in range(1, 50) if gap_extra(k, past) > lg}
            recent_nums = {k for k in range(1, 50) if gap_extra(k, past) <= rw}
            cand = candidates_25(past, rw, lg)

            n_cold_marked += len(cold_nums)
            n_recent_marked += len(recent_nums)
            cold_in = cand & cold_nums
            n_cold_in_cand += len(cold_in)
            n_normal_in_cand += len(cand - cold_nums)

    if n_periods == 0:
        return {}

    return {
        "n_periods": n_periods,
        "avg_cold_marked": n_cold_marked / n_periods,
        "avg_recent_marked": n_recent_marked / n_periods,
        "avg_cold_in_cand": n_cold_in_cand / n_periods,
        "avg_normal_in_cand": n_normal_in_cand / n_periods,
    }


def print_diagnose_block(
    all_draws: list[dict[str, Any]],
    rw: int,
    lg: int,
    label: str,
) -> None:
    h, n = walk_forward_2021_2025(all_draws, rw, lg)
    rate = 100.0 * h / n if n else 0.0
    d = diagnose_params(all_draws, rw, lg)
    print(f"\n  [{label}] RW={rw}, LG={lg}")
    print(f"    验证命中率: {h}/{n} = {rate:.2f}% (vs 随机 {rate - RANDOM_BASELINE:+.2f}%)")
    print(f"    平均每期「冷号」标记数 (间隔>{lg}):     {d['avg_cold_marked']:.2f} / 49")
    print(f"    平均每期「近期排除」标记数 (间隔<={rw}): {d['avg_recent_marked']:.2f} / 49")
    print(
        f"    候选25个中: 冷号 {d['avg_cold_in_cand']:.2f} 个, "
        f"普通号 {d['avg_normal_in_cand']:.2f} 个"
    )


def walk_forward_2021_2025(
    all_draws: list[dict[str, Any]],
    rw: int,
    lg: int,
) -> tuple[int, int]:
    hits = 0
    n = 0
    for year in VAL_YEARS:
        for d in all_draws:
            if d["year"] != year:
                continue
            past = [x for x in all_draws if comes_before(x, d)]
            if not past:
                continue
            n += 1
            if d["extra"] in candidates_25(past, rw, lg):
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
    print("策略: rule1_recent(-999) + retain_long_gap(+999)，无 rule3_last7")
    print(f"验证集: {list(VAL_YEARS)} Walk-Forward，共 {len(GRID_RECENT)*len(GRID_LONG_GAP)} 组参数")
    print(f"随机基准: {RANDOM_BASELINE:.2f}%")
    print()

    results: list[tuple[int, int, int, int, float]] = []

    for rw in GRID_RECENT:
        for lg in GRID_LONG_GAP:
            h, n = walk_forward_2021_2025(all_draws, rw, lg)
            rate = 100.0 * h / n if n else 0.0
            results.append((rate, h, n, rw, lg))

    results.sort(key=lambda x: (-x[0], -x[1], x[3], x[4]))

    print("=" * 72)
    print("全部参数组合（按命中率降序）")
    print("-" * 72)
    print(f"{'排名':>4} {'RW':>4} {'LG':>4} | {'命中':>12} | {'命中率%':>8} | {'vs随机':>8}")
    print("-" * 72)
    for i, (rate, h, n, rw, lg) in enumerate(results, 1):
        print(
            f"{i:4d} {rw:4d} {lg:4d} | {h:4d}/{n:<5} | {rate:8.2f} | "
            f"{rate - RANDOM_BASELINE:+7.2f}%"
        )

    print("\n" + "=" * 72)
    print("前 5 名参数组合")
    print("-" * 72)
    for i, (rate, h, n, rw, lg) in enumerate(results[:5], 1):
        print(
            f"  {i}. RECENT_WINDOW={rw}, LONG_GAP_THRESH={lg}  →  "
            f"{h}/{n} = {rate:.2f}% (vs 随机 {rate - RANDOM_BASELINE:+.2f}%)"
        )

    best_rate, best_h, best_n, best_rw, best_lg = results[0]
    rec = sorted(candidates_25(all_draws, best_rw, best_lg))

    print("\n" + "=" * 72)
    print(
        f"下一期推荐 Top25（最优: RW={best_rw}, LG={best_lg}，基于全部历史）"
    )
    print("-" * 72)
    print(f"  {rec}")
    print(
        f"\n验证集最优命中率: {best_rate:.2f}% ({best_h}/{best_n})，"
        f"vs 随机 {best_rate - RANDOM_BASELINE:+.2f}%"
    )

    print("\n" + "=" * 72)
    print("参数诊断（验证集 2021–2025，Walk-Forward 每期统计后取平均）")
    print("-" * 72)
    print("  冷号: 间隔 > LG；近期排除: 间隔 <= RW；普通号: 候选25中不属于冷号的号码")

    labels = ("RW=4,LG=80", "RW=3,LG=80", "RW=2,LG=80", "RW=4,LG=70", "RW=3,LG=50")
    for label, (rw, lg) in zip(labels, DIAG_TOP5):
        print_diagnose_block(all_draws, rw, lg, label)

    print("\n  --- 原基准 RW=3, LG=50（对比） ---")
    print_diagnose_block(all_draws, BASELINE_RW, BASELINE_LG, "原基准")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
