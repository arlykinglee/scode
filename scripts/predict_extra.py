#!/usr/bin/env python3
"""
Select 25 extra-ball candidates via weighted scoring; backtest on 2026 (walk-forward).
Random baseline: 25/49 ≈ 51.02%.
"""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mark6.db"

W_GAP = 0.40
W_FREQ = 0.25
W_EXCL = 0.20
W_WAVE = 0.15

RANDOM_BASELINE = 25 / 49
BONUS_GAP_MULT = 1.5
BONUS_GAP_ADD = 0.35  # extra bump after ratio, before min-max norm
LAST_K_WAVE = 10
IN_PREV7_SCORE = 0.12  # scaled contribution when in last 7 (strong penalty vs 1.0)


def wave(n: int) -> str:
    if 1 <= n <= 16:
        return "红"
    if 17 <= n <= 32:
        return "蓝"
    if 33 <= n <= 49:
        return "绿"
    return "?"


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


def min_max(vals: dict[int, float]) -> dict[int, float]:
    xs = list(vals.values())
    lo, hi = min(xs), max(xs)
    if hi - lo < 1e-12:
        return {n: 1.0 for n in vals}
    return {n: (vals[n] - lo) / (hi - lo) for n in vals}


def gap_raw_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    """间隔得分：当前间隔/历史平均间隔 + 超1.5倍平均则加分"""
    L = len(past)
    raw: dict[int, float] = {}

    for n in range(1, 50):
        indices = [i for i, d in enumerate(past) if d["extra"] == n]
        if not indices:
            cur_gap = float(L)
            avg_gap = max(L / 15.0, 1.0)
        else:
            last_i = indices[-1]
            cur_gap = float(L - 1 - last_i)
            if len(indices) >= 2:
                gaps = [indices[j + 1] - indices[j] for j in range(len(indices) - 1)]
                avg_gap = max(mean(gaps), 1.0)
            else:
                # 仅出现过一次：用「到首次出现」与「首次到末尾」作粗糙平均
                k = indices[0]
                avg_gap = max(((k + 1) + (L - 1 - k)) / 2.0, 1.0)

        ratio = cur_gap / avg_gap
        bonus = BONUS_GAP_ADD if cur_gap > BONUS_GAP_MULT * avg_gap else 0.0
        raw[n] = ratio + bonus

    return raw


def freq_raw_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    c = Counter(d["extra"] for d in past)
    return {n: float(c.get(n, 0)) for n in range(1, 50)}


def exclude_prev7_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    """不在上期7码 -> 高分；在上期7码 -> 低分（归一化前）"""
    if len(past) < 1:
        return {n: 1.0 for n in range(1, 50)}
    prev = past[-1]
    prev7 = set(prev["main"]) | {prev["extra"]}
    return {n: (IN_PREV7_SCORE if n in prev7 else 1.0) for n in range(1, 50)}


def wave_balance_raw_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    """近10期特码波色偏少者，该波号码得分高"""
    tail = past[-LAST_K_WAVE:] if len(past) >= LAST_K_WAVE else past
    wc = Counter()
    for d in tail:
        wc[wave(d["extra"])] += 1
    if not tail:
        return {n: 1.0 for n in range(1, 50)}
    mx = max(wc[w] for w in "红蓝绿")
    raw = {}
    for n in range(1, 50):
        w = wave(n)
        raw[n] = float(mx - wc.get(w, 0) + 1)
    return raw


def total_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    if not past:
        return {n: 0.0 for n in range(1, 50)}

    g = min_max(gap_raw_scores(past))
    f = min_max(freq_raw_scores(past))
    e = min_max(exclude_prev7_scores(past))
    wv = min_max(wave_balance_raw_scores(past))

    return {
        n: W_GAP * g[n] + W_FREQ * f[n] + W_EXCL * e[n] + W_WAVE * wv[n]
        for n in range(1, 50)
    }


def top25(scores: dict[int, float]) -> set[int]:
    ranked = sorted(range(1, 50), key=lambda x: (-scores[x], x))
    return set(ranked[:25])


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

    val2026 = [d for d in all_draws if d["year"] == 2026]
    hits = 0
    for d in val2026:
        past = [x for x in all_draws if comes_before(x, d)]
        if not past:
            continue
        cand = top25(total_scores(past))
        if d["extra"] in cand:
            hits += 1

    n_val = len(val2026)
    hit_rate = 100.0 * hits / n_val if n_val else 0.0

    print(f"数据库: {DB_PATH}")
    print("\n" + "=" * 60)
    print("2026 走步回测（每期仅用该期之前全部历史，取 Top25）")
    print("-" * 60)
    print(f"  验证期数: {n_val}")
    print(f"  命中次数: {hits} / {n_val} = {hit_rate:.2f}%")
    print(f"  随机基准（25/49）: {100 * RANDOM_BASELINE:.2f}%")
    if hit_rate > 100 * RANDOM_BASELINE:
        print(f"  结论: 高于随机基准 {hit_rate - 100 * RANDOM_BASELINE:.2f} 个百分点")
    elif hit_rate < 100 * RANDOM_BASELINE:
        print(f"  结论: 低于随机基准 {100 * RANDOM_BASELINE - hit_rate:.2f} 个百分点")
    else:
        print("  结论: 与随机基准接近")

    # 当前推荐：基于全库最新一期之后（用全部历史）
    final_scores = total_scores(all_draws)
    ranked = sorted(range(1, 50), key=lambda n: (-final_scores[n], n))
    top25_list = ranked[:25]

    print("\n" + "=" * 60)
    print("当前推荐 25 个特码候选（按得分从高到低，基于最新全部数据）")
    print("-" * 60)
    print(f"  {top25_list}")
    print("\n权重: 间隔 {:.0%} | 频率 {:.0%} | 排除上期7码 {:.0%} | 波色均衡 {:.0%}".format(W_GAP, W_FREQ, W_EXCL, W_WAVE))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
