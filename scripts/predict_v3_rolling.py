#!/usr/bin/env python3
"""
Rolling parameter validation: grid-search on year T, apply best params on year T+1.
Three experiments: 2024→2025, 2025→2026, 2023→2024.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RANDOM_BASELINE = 100.0 * 25 / 49

GRID_RECENT_WINDOWS = (3, 5, 8, 10)
GRID_LONG_GAP_THRESHS = (40, 50, 60, 80)

W_RULE1_RECENT = 999.0
W_RULE3_LAST7 = 10.0
W_RET_GAP = -999.0

EXPERIMENTS = (
    (2024, 2025),
    (2025, 2026),
    (2023, 2024),
)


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


def exclude_scores(
    past: list[dict[str, Any]],
    recent_window: int,
    long_gap_thresh: int,
) -> dict[int, float]:
    s = {k: 0.0 for k in range(1, 50)}
    last7 = last7_set(past)
    for k in range(1, 50):
        g = gap_extra(k, past)
        if g <= recent_window:
            s[k] += W_RULE1_RECENT
        if k in last7:
            s[k] += W_RULE3_LAST7
        if g > long_gap_thresh:
            s[k] += W_RET_GAP
    return s


def pick_excluded_24(
    past: list[dict[str, Any]],
    recent_window: int,
    long_gap_thresh: int,
) -> set[int]:
    scores = exclude_scores(past, recent_window, long_gap_thresh)
    force_keep = {
        k for k in range(1, 50) if gap_extra(k, past) > long_gap_thresh
    }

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


def candidates_25(
    past: list[dict[str, Any]],
    recent_window: int,
    long_gap_thresh: int,
) -> set[int]:
    return set(range(1, 50)) - pick_excluded_24(past, recent_window, long_gap_thresh)


def walk_forward_year(
    all_draws: list[dict[str, Any]],
    year: int,
    recent_window: int,
    long_gap_thresh: int,
) -> tuple[int, int]:
    test = [d for d in all_draws if d["year"] == year]
    hits = 0
    for d in test:
        past = [x for x in all_draws if comes_before(x, d)]
        if not past:
            continue
        if d["extra"] in candidates_25(past, recent_window, long_gap_thresh):
            hits += 1
    return hits, len(test)


def grid_search_year(
    all_draws: list[dict[str, Any]],
    tune_year: int,
) -> tuple[int, int, int, int, float]:
    """返回 (best_rw, best_lg, best_hits, n_tune, tune_rate)。"""
    best_rw, best_lg = 3, 50
    best_hits = -1
    n_tune = 0

    for rw in GRID_RECENT_WINDOWS:
        for lg in GRID_LONG_GAP_THRESHS:
            h, n = walk_forward_year(all_draws, tune_year, rw, lg)
            if n == 0:
                continue
            if h > best_hits:
                best_hits = h
                best_rw, best_lg = rw, lg
                n_tune = n

    tune_rate = 100.0 * best_hits / n_tune if n_tune else 0.0
    return best_rw, best_lg, best_hits, n_tune, tune_rate


def run_experiment(
    all_draws: list[dict[str, Any]],
    tune_year: int,
    test_year: int,
    exp_no: int,
) -> tuple[float, int, int]:
    best_rw, best_lg, tune_hits, n_tune, tune_rate = grid_search_year(
        all_draws, tune_year
    )
    test_hits, n_test = walk_forward_year(all_draws, test_year, best_rw, best_lg)
    test_rate = 100.0 * test_hits / n_test if n_test else 0.0

    print(f"\n{'=' * 60}")
    print(f"实验{exp_no}：{tune_year} 年选参 → {test_year} 年测试")
    print("-" * 60)
    print(f"  选参年份 {tune_year}：")
    print(f"    最优参数 RECENT_WINDOW={best_rw}, LONG_GAP_THRESH={best_lg}")
    if n_tune:
        print(
            f"    该年 Walk-Forward 命中 {tune_hits}/{n_tune} = {tune_rate:.2f}% "
            f"(vs 随机 {tune_rate - RANDOM_BASELINE:+.2f}%)"
        )
    else:
        print(f"    该年无数据，无法选参")

    print(f"  测试年份 {test_year}：")
    if n_test:
        print(
            f"    命中 {test_hits}/{n_test} = {test_rate:.2f}% "
            f"(vs 随机 {test_rate - RANDOM_BASELINE:+.2f}%)"
        )
    else:
        print(f"    该年无数据")

    return test_rate, test_hits, n_test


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
    print(
        f"策略: rule1_recent 排除+{W_RULE1_RECENT:.0f}, "
        f"retain_long_gap 保留(W_RET_GAP={W_RET_GAP:.0f}), "
        f"rule3_last7 排除+{W_RULE3_LAST7:.0f}"
    )
    print(
        f"网格: RECENT_WINDOW={list(GRID_RECENT_WINDOWS)}, "
        f"LONG_GAP_THRESH={list(GRID_LONG_GAP_THRESHS)} (共16组)"
    )
    print(f"随机基准: {RANDOM_BASELINE:.2f}%")

    test_rates: list[float] = []
    total_test_hits = 0
    total_test_n = 0

    for i, (tune_y, test_y) in enumerate(EXPERIMENTS, 1):
        rate, th, tn = run_experiment(all_draws, tune_y, test_y, i)
        if tn > 0:
            test_rates.append(rate)
            total_test_hits += th
            total_test_n += tn

    print(f"\n{'=' * 60}")
    print("汇总：三组测试年份")
    print("-" * 60)
    if test_rates:
        avg_rate = sum(test_rates) / len(test_rates)
        pooled_rate = 100.0 * total_test_hits / total_test_n
        print(f"  各年测试命中率算术平均: {avg_rate:.2f}%")
        print(
            f"  三期合并: {total_test_hits}/{total_test_n} = {pooled_rate:.2f}% "
            f"(vs 随机 {pooled_rate - RANDOM_BASELINE:+.2f}%)"
        )
        print(f"  测试年份: 2025, 2026, 2024")
    else:
        print("  无有效测试数据。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
