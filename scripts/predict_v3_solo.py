#!/usr/bin/env python3
"""
Ablation: test each V3 strategy configuration alone (Walk-Forward 2021–2026).
"""

from __future__ import annotations

import random
import sqlite3
import sys
from enum import Enum
from pathlib import Path
from typing import Any

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RECENT_WINDOW = 3
LONG_GAP_THRESH = 50

RANDOM_BASELINE = 100.0 * 25 / 49
RANDOM_SEED = 42

W_RULE1 = 999.0
W_RET_GAP = -999.0
W_RULE3 = 10.0

TEST_YEARS = (2021, 2022, 2023, 2024, 2025, 2026)


class Config(str, Enum):
    A_RANDOM = "A"
    B_RULE1 = "B"
    C_LONG_GAP = "C"
    D_LAST7 = "D"
    E_RULE1_GAP = "E"


CONFIG_LABELS = {
    Config.A_RANDOM: "配置A 纯随机(seed=42)",
    Config.B_RULE1: "配置B 仅 rule1_recent",
    Config.C_LONG_GAP: "配置C 仅 retain_long_gap",
    Config.D_LAST7: "配置D 仅 rule3_last7",
    Config.E_RULE1_GAP: "配置E rule1 + long_gap（无 last7）",
}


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


def last7_set(past: list[dict[str, Any]]) -> set[int]:
    if not past:
        return set()
    d = past[-1]
    return set(d["main"]) | {d["extra"]}


def exclude_score(k: int, past: list[dict[str, Any]], cfg: Config) -> float:
    """排除分越高越优先被排除；取排除分最低的 25 个为候选。"""
    s = 0.0
    g = gap_extra(k, past)
    last7 = last7_set(past)

    if cfg in (Config.B_RULE1, Config.E_RULE1_GAP):
        if g <= RECENT_WINDOW:
            s += W_RULE1

    if cfg in (Config.C_LONG_GAP, Config.E_RULE1_GAP):
        if g > LONG_GAP_THRESH:
            s += W_RET_GAP

    if cfg == Config.D_LAST7:
        if k in last7:
            s += W_RULE3

    return s


def candidates_25(past: list[dict[str, Any]], cfg: Config, rng: random.Random) -> set[int]:
    if cfg == Config.A_RANDOM:
        return set(rng.sample(range(1, 50), 25))
    ranked = sorted(range(1, 50), key=lambda k: (exclude_score(k, past, cfg), k))
    return set(ranked[:25])


def eval_config(all_draws: list[dict[str, Any]], cfg: Config) -> tuple[int, int]:
    rng = random.Random(RANDOM_SEED)
    hits = 0
    n = 0
    for year in TEST_YEARS:
        for d in all_draws:
            if d["year"] != year:
                continue
            past = [x for x in all_draws if comes_before(x, d)]
            n += 1
            if d["extra"] in candidates_25(past, cfg, rng):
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
    print(f"测试年份: {list(TEST_YEARS)}，Walk-Forward，每期 Top25")
    print(f"随机理论基准: {RANDOM_BASELINE:.2f}%")
    print()
    print(f"{'配置':<32} | {'命中':>12} | {'命中率':>8} | {'vs随机':>10}")
    print("-" * 70)

    for cfg in Config:
        h, n = eval_config(all_draws, cfg)
        rate = 100.0 * h / n if n else 0.0
        print(
            f"{CONFIG_LABELS[cfg]:<32} | {h:4d}/{n:<5} | {rate:7.2f}% | "
            f"{rate - RANDOM_BASELINE:+9.2f}%"
        )

    print("-" * 70)
    print("说明: 策略配置按排除分升序取前25个号码；同分按号码从小到大。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
