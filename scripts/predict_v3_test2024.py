#!/usr/bin/env python3
"""
Out-of-sample test on year=2024 with fixed params (RECENT_WINDOW=3, LONG_GAP_THRESH=50).
Train context: history before each draw (year<=2023 + prior 2024 in walk-forward).
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RECENT_WINDOW = 3
LONG_GAP_THRESH = 50

RANDOM_BASELINE = 100.0 * 25 / 49

# 排除分：越高越优先被排除（与 predict_v3 结构一致）
W_RULE1_RECENT = 999.0
W_RULE3_LAST7 = 10.0
W_RET_GAP = -999.0  # 久未出：大幅降低排除分（等同 +999 保留）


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


def exclude_scores(past: list[dict[str, Any]]) -> dict[int, float]:
    """分数越高越优先被排除。"""
    s = {k: 0.0 for k in range(1, 50)}
    last7 = last7_set(past)
    rw = max(RECENT_WINDOW, 1)

    for k in range(1, 50):
        g = gap_extra(k, past)
        if g <= RECENT_WINDOW:
            s[k] += W_RULE1_RECENT
        if k in last7:
            s[k] += W_RULE3_LAST7
        if g > LONG_GAP_THRESH:
            s[k] += W_RET_GAP

    return s


def pick_excluded_24(past: list[dict[str, Any]]) -> set[int]:
    scores = exclude_scores(past)
    force_keep = {k for k in range(1, 50) if gap_extra(k, past) > LONG_GAP_THRESH}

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


def candidates_25(past: list[dict[str, Any]]) -> set[int]:
    return set(range(1, 50)) - pick_excluded_24(past)


def walk_forward_test_2024(all_draws: list[dict[str, Any]]) -> tuple[int, int]:
    test = [d for d in all_draws if d["year"] == 2024]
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

    n_train = len([d for d in all_draws if d["year"] <= 2023])
    hits, n_test = walk_forward_test_2024(all_draws)

    if n_test == 0:
        print("无 2024 年测试数据。")
        return 0

    rate = 100.0 * hits / n_test
    delta = rate - RANDOM_BASELINE

    print(f"数据库: {DB_PATH}  表: mark6_history")
    print(f"训练参考: year<=2023 共 {n_train} 期")
    print(f"固定参数: RECENT_WINDOW={RECENT_WINDOW}, LONG_GAP_THRESH={LONG_GAP_THRESH}")
    print(
        f"策略: rule1_recent 排除+{W_RULE1_RECENT:.0f}, "
        f"retain_long_gap 保留(W_RET_GAP={W_RET_GAP:.0f}), "
        f"rule3_last7 排除+{W_RULE3_LAST7:.0f}"
    )
    print(f"测试: year=2024 Walk-Forward（每期仅用该期之前全部历史）")
    print()
    print(f"测试集总期数: {n_test}")
    print(f"命中期数:     {hits}")
    print(f"命中率:       {rate:.2f}%")
    print(f"随机基准:     {RANDOM_BASELINE:.2f}%")
    print(f"与随机基准差值: {delta:+.2f}%")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
