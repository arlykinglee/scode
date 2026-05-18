#!/usr/bin/env python3
"""
Final recommendation: segbias strategy with rolling param pick on 2024, OOS on 2025/2026.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RECENT_WINDOW = 3
W_RULE1 = 999.0
RANDOM_BASELINE = 100.0 * 25 / 49
N_NUMS = 49

VAL_YEAR = 2024
OOS_YEARS = (2025, 2026)
GRID_DEV_THRESH = (0.03, 0.05, 0.08)
GRID_W_BIAS = (10, 15, 20)
DEFAULT_DEV, DEFAULT_W = 0.05, 15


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


def retention_score(
    k: int,
    past: list[dict[str, Any]],
    dev_thresh: float,
    w_bias: float,
) -> float:
    s = 0.0
    if gap_extra(k, past) <= RECENT_WINDOW:
        s -= W_RULE1
    dev = freq_deviation(k, past)
    if dev > dev_thresh:
        s += w_bias
    elif dev < -dev_thresh:
        s -= w_bias
    return s


def candidates_25(
    past: list[dict[str, Any]],
    dev_thresh: float,
    w_bias: float,
) -> set[int]:
    ranked = sorted(
        range(1, 50),
        key=lambda k: (
            -retention_score(k, past, dev_thresh, w_bias),
            -gap_extra(k, past),
            k,
        ),
    )
    return set(ranked[:25])


def walk_forward_year(
    all_draws: list[dict[str, Any]],
    year: int,
    dev_thresh: float,
    w_bias: float,
) -> tuple[int, int]:
    hits = n = 0
    for d in all_draws:
        if d["year"] != year:
            continue
        past = [x for x in all_draws if comes_before(x, d)]
        if not past:
            continue
        n += 1
        if d["extra"] in candidates_25(past, dev_thresh, w_bias):
            hits += 1
    return hits, n


def rate_pct(h: int, n: int) -> float:
    return 100.0 * h / n if n else 0.0


def pick_best_on_val(
    all_draws: list[dict[str, Any]],
) -> tuple[float, float, list[tuple[float, float, int, int, float]]]:
    rows: list[tuple[float, float, int, int, float]] = []
    best: tuple[float, float, int, int] | None = None
    for dev in GRID_DEV_THRESH:
        for w in GRID_W_BIAS:
            h, n = walk_forward_year(all_draws, VAL_YEAR, dev, w)
            r = rate_pct(h, n)
            rows.append((dev, w, h, n, r))
            if best is None:
                best = (dev, w, h, n)
                continue
            bh = best[2]
            if h > bh:
                best = (dev, w, h, n)
            elif h == bh:
                cur_dist = abs(dev - DEFAULT_DEV) + abs(w - DEFAULT_W) / 100.0
                best_dist = abs(best[0] - DEFAULT_DEV) + abs(best[1] - DEFAULT_W) / 100.0
                if cur_dist < best_dist:
                    best = (dev, w, h, n)
    assert best is not None
    return best[0], best[1], rows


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

    print("=" * 60)
    print("最终推荐系统 — 滚动参数验证")
    print("=" * 60)
    print(f"数据库: {DB_PATH}")
    print(
        f"基础策略: 近{RECENT_WINDOW}期特码排除(-{W_RULE1:.0f}) + "
        "历史频率偏差加减分；同分按间隔大者优先；Top25"
    )
    print(f"随机基准: {RANDOM_BASELINE:.2f}%")
    print()

    dev_best, w_best, grid_rows = pick_best_on_val(all_draws)

    print(f"【1】{VAL_YEAR} 年验证集网格搜索（Walk-Forward）")
    print(f"  阈值候选: {[f'{x*100:.0f}%' for x in GRID_DEV_THRESH]}")
    print(f"  分值候选: {list(GRID_W_BIAS)}")
    print()
    print(f"  {'阈值':>6} | {'分值':>4} | {'命中':>8} | {'命中率%':>8}")
    print("  " + "-" * 36)
    for dev, w, h, n, r in sorted(grid_rows, key=lambda x: (-x[4], x[0], x[1])):
        mark = " *" if dev == dev_best and w == w_best else ""
        print(f"  {dev*100:5.0f}% | {w:4d} | {h:4d}/{n:<3d} | {r:8.2f}{mark}")
    h_val, n_val = walk_forward_year(all_draws, VAL_YEAR, dev_best, w_best)
    r_val = rate_pct(h_val, n_val)
    print()
    print(
        f"  → 选定参数: 偏差阈值 {dev_best*100:.0f}%, 分值 ±{w_best} "
        f"（{VAL_YEAR} 验证 {h_val}/{n_val} = {r_val:.2f}%）"
    )
    print()

    oos_rates: list[float] = []
    print("【2】样本外测试（使用上述参数，不再调参）")
    for year in OOS_YEARS:
        h, n = walk_forward_year(all_draws, year, dev_best, w_best)
        r = rate_pct(h, n)
        if n:
            oos_rates.append(r)
        print(
            f"  {year}: {h}/{n} = {r:.2f}%  "
            f"(vs 随机 {r - RANDOM_BASELINE:+.2f}%)"
        )
    print()

    rec = sorted(candidates_25(all_draws, dev_best, w_best))
    print("【3】下一期推荐 Top25（全部历史 + 选定参数）")
    print(f"  {rec}")
    print()

    # reference: fixed 5%/15 on 2021-2026 for expectation range
    ref_rates: list[float] = []
    for y in (2021, 2022, 2023, 2024, 2025, 2026):
        h, n = walk_forward_year(all_draws, y, DEFAULT_DEV, DEFAULT_W)
        if n:
            ref_rates.append(rate_pct(h, n))
    ref_pool_h = ref_pool_n = 0
    for y in (2021, 2022, 2023, 2024, 2025, 2026):
        h, n = walk_forward_year(all_draws, y, DEFAULT_DEV, DEFAULT_W)
        ref_pool_h += h
        ref_pool_n += n
    ref_pooled = rate_pct(ref_pool_h, ref_pool_n)

    all_observed = ref_rates + oos_rates + [r_val]
    lo = min(all_observed)
    hi = max(all_observed)

    print("=" * 60)
    print("说明")
    print("=" * 60)
    print(
        "策略逻辑: 排除近3期已开特码，并对历史频率显著偏高/偏低的号码"
        f"加减分（阈值 {dev_best*100:.0f}%，±{w_best}），按综合分取 Top25。"
    )
    print(
        f"预期真实命中率: 约 {lo:.1f}%–{hi:.1f}%（单年波动大；"
        f"参考默认参数 6 年合并 {ref_pooled:.2f}%，随机基准 {RANDOM_BASELINE:.2f}%）。"
    )
    print(
        "使用建议: 将 Top25 作为特码候选池缩小范围，勿视为必中；"
        "参数仅在 2024 年选取，2025–2026 为样本外，若样本外明显低于随机应降低权重；"
        "仅供娱乐分析，理性投注。"
    )
    print("=" * 60)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
