#!/usr/bin/env python3
"""
V3 strategy: per-year split into first 130 draws vs draws 131+ (up to 235).
Walk-Forward each draw using all prior history.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RECENT_WINDOW = 3
LONG_GAP_THRESH = 50
FRONT_N = 130
BACK_N = 235
MIN_YEAR_FOR_BACK = 165

RANDOM_BASELINE = 100.0 * 25 / 49

W_RULE1_RECENT = 999.0
W_RULE3_LAST7 = 10.0
W_RET_GAP = -999.0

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
    s = {k: 0.0 for k in range(1, 50)}
    last7 = last7_set(past)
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


def eval_segment(
    all_draws: list[dict[str, Any]],
    segment: list[dict[str, Any]],
) -> tuple[int, int]:
    hits = 0
    for d in segment:
        past = [x for x in all_draws if comes_before(x, d)]
        if not past:
            continue
        if d["extra"] in candidates_25(past):
            hits += 1
    return hits, len(segment)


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
    print(
        f"策略: RECENT_WINDOW={RECENT_WINDOW}, LONG_GAP_THRESH={LONG_GAP_THRESH} "
        f"(rule1 -999, long_gap +999, rule3 -10)"
    )
    print(f"分段: 前{FRONT_N}期 | 后{BACK_N}期(第{FRONT_N+1}期起, 全年≥{MIN_YEAR_FOR_BACK}期才测后段)")
    print(f"随机基准: {RANDOM_BASELINE:.2f}%")
    print()
    print(f"{'分段':<16} | {'命中':>8} | {'命中率%':>8} | {'vs随机':>10}")
    print("-" * 52)

    total_front_h = total_front_n = 0
    total_back_h = total_back_n = 0

    for year in TEST_YEARS:
        year_draws = [d for d in all_draws if d["year"] == year]
        if not year_draws:
            continue

        front = year_draws[:FRONT_N]
        h_f, n_f = eval_segment(all_draws, front)
        if n_f > 0:
            r_f = 100.0 * h_f / n_f
            print(
                f"{year}-前130期   | {h_f:3d}/{n_f:<3} | {r_f:8.2f} | {r_f - RANDOM_BASELINE:+9.2f}%"
            )
            total_front_h += h_f
            total_front_n += n_f

        if len(year_draws) >= MIN_YEAR_FOR_BACK:
            back = year_draws[FRONT_N : FRONT_N + BACK_N]
            h_b, n_b = eval_segment(all_draws, back)
            if n_b > 0:
                r_b = 100.0 * h_b / n_b
                print(
                    f"{year}-后235期   | {h_b:3d}/{n_b:<3} | {r_b:8.2f} | {r_b - RANDOM_BASELINE:+9.2f}%"
                )
                total_back_h += h_b
                total_back_n += n_b
        else:
            print(f"{year}-后235期   |   —      |    —     | (全年{len(year_draws)}期, 跳过后段)")

    print("-" * 52)
    if total_front_n > 0:
        rf = 100.0 * total_front_h / total_front_n
        print(
            f"\n所有年份前130期合并: {total_front_h}/{total_front_n} = {rf:.2f}% "
            f"(vs 随机 {rf - RANDOM_BASELINE:+.2f}%)"
        )
    if total_back_n > 0:
        rb = 100.0 * total_back_h / total_back_n
        print(
            f"所有年份后235期合并: {total_back_h}/{total_back_n} = {rb:.2f}% "
            f"(vs 随机 {rb - RANDOM_BASELINE:+.2f}%)"
        )

    if total_front_n > 0 and total_back_n > 0:
        rf = 100.0 * total_front_h / total_front_n
        rb = 100.0 * total_back_h / total_back_n
        diff = rf - rb
        print("\n对比说明:")
        if diff > 1.0:
            print(
                f"  前段命中率比后段高 {diff:.2f} 个百分点，"
                "存在「每年开局阶段更易命中」的系统性倾向（样本为各年前130期拼接）。"
            )
        elif diff < -1.0:
            print(
                f"  前段命中率比后段低 {-diff:.2f} 个百分点，"
                "后段整体表现更好，前段无系统性优势。"
            )
        else:
            print(
                f"  前段与后段命中率接近（差 {diff:+.2f}%），"
                "未见明显「前130期系统性更高」现象。"
            )
        print(
            f"  注：2026年仅130期，只计入前段；后段为2021–2025共5×235期。"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
