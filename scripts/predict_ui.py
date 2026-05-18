#!/usr/bin/env python3
"""Interactive Mark Six extra-ball prediction UI."""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Callable

DB_PATH = Path(r"D:\git\scode\data\mark6.db")

RECENT_WINDOW = 3
LONG_GAP_THRESH = 50
WAVE_WINDOW = 20
WAVE_AVG = WAVE_WINDOW / 3.0
ZODIAC_WINDOW = 20

W_RULE1 = 999.0
W_RULE3 = 10.0
W_RET_GAP = -999.0
W_WAVE_BIAS = 8.0
W_ZODIAC_BIAS = 8.0
W_HOT_SEG = 15.0
W_COLD_SEG = -15.0
DEV_THRESH = 0.05

RED_WAVE = frozenset({1, 2, 7, 8, 12, 13, 18, 19, 23, 24, 29, 30, 34, 35, 40, 45, 46})
BLUE_WAVE = frozenset({3, 4, 9, 10, 14, 15, 20, 25, 26, 31, 36, 37, 41, 42, 47, 48})
GREEN_WAVE = frozenset({5, 6, 11, 16, 17, 21, 22, 27, 28, 32, 33, 38, 39, 43, 44, 49})

NUM_TO_WAVE: dict[int, str] = {}
for nums, name in ((RED_WAVE, "红"), (BLUE_WAVE, "蓝"), (GREEN_WAVE, "绿")):
    for n in nums:
        NUM_TO_WAVE[n] = name

MODEL_MENU = (
    (1, "波色平衡", "2026年命中率63.08%，6年合并50.97%"),
    (2, "基准V3", "2026年命中率60.77%，6年合并51.99%"),
    (3, "号码段偏差", "2026年命中率54.62%，6年合并52.53%"),
    (4, "生肖冷热", "2026年命中率55.38%，6年合并49.90%"),
    (5, "predict_final_recommend", "2026年命中率54.62%，6年合并52.53%"),
)


def load_draws(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT draw_date, year, qishu, n1, n2, n3, n4, n5, n6, extra, shengxiao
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
            "shengxiao": r[10],
        }
        for r in rows
    ]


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


def extra_zodiac_from_row(shengxiao: str | None) -> str | None:
    if not shengxiao or not str(shengxiao).strip():
        return None
    parts = [p.strip() for p in str(shengxiao).split(",") if p.strip()]
    if len(parts) < 7:
        return None
    return parts[6]


def build_num_to_zodiac(past: list[dict[str, Any]]) -> dict[int, str]:
    votes: dict[int, Counter[str]] = {k: Counter() for k in range(1, 50)}
    for d in past:
        z = extra_zodiac_from_row(d.get("shengxiao"))
        if z:
            votes[int(d["extra"])][z] += 1
    return {k: c.most_common(1)[0][0] for k, c in votes.items() if c}


def wave_cold_hot(past: list[dict[str, Any]]) -> tuple[set[str], set[str]]:
    tail = past[-WAVE_WINDOW:] if len(past) >= WAVE_WINDOW else past
    wc: Counter[str] = Counter()
    for d in tail:
        w = NUM_TO_WAVE.get(int(d["extra"]))
        if w:
            wc[w] += 1
    cold, hot = set(), set()
    for w in ("红", "蓝", "绿"):
        c = wc.get(w, 0)
        if c < WAVE_AVG:
            cold.add(w)
        elif c > WAVE_AVG:
            hot.add(w)
    return cold, hot


def zodiac_cold_hot(
    past: list[dict[str, Any]], num_zodiac: dict[int, str]
) -> tuple[set[str], set[str]]:
    tail = past[-ZODIAC_WINDOW:] if len(past) >= ZODIAC_WINDOW else past
    zc: Counter[str] = Counter()
    for d in tail:
        z = extra_zodiac_from_row(d.get("shengxiao"))
        if not z:
            z = num_zodiac.get(int(d["extra"]))
        if z:
            zc[z] += 1
    if not zc:
        return set(), set()
    avg = sum(zc.values()) / len(zc)
    cold = {z for z, c in zc.items() if c < avg}
    hot = {z for z, c in zc.items() if c > avg}
    return cold, hot


def freq_deviation(k: int, past: list[dict[str, Any]]) -> float:
    n = len(past)
    if n == 0:
        return 0.0
    expected = n / 49.0
    if expected <= 0:
        return 0.0
    actual = sum(1 for d in past if d["extra"] == k)
    return (actual - expected) / expected


def exclude_scores_v3(past: list[dict[str, Any]]) -> dict[int, float]:
    s = {k: 0.0 for k in range(1, 50)}
    last7 = last7_set(past)
    for k in range(1, 50):
        g = gap_extra(k, past)
        if g <= RECENT_WINDOW:
            s[k] += W_RULE1
        if k in last7:
            s[k] += W_RULE3
        if g > LONG_GAP_THRESH:
            s[k] += W_RET_GAP
    return s


def exclude_scores_wave(past: list[dict[str, Any]]) -> dict[int, float]:
    s = exclude_scores_v3(past)
    cold_w, hot_w = wave_cold_hot(past)
    for k in range(1, 50):
        w = NUM_TO_WAVE.get(k)
        if w:
            if w in cold_w:
                s[k] -= W_WAVE_BIAS
            elif w in hot_w:
                s[k] += W_WAVE_BIAS
    return s


def exclude_scores_zodiac(past: list[dict[str, Any]]) -> dict[int, float]:
    s = exclude_scores_v3(past)
    num_zodiac = build_num_to_zodiac(past)
    cold_z, hot_z = zodiac_cold_hot(past, num_zodiac)
    for k in range(1, 50):
        z = num_zodiac.get(k)
        if z:
            if z in cold_z:
                s[k] -= W_ZODIAC_BIAS
            elif z in hot_z:
                s[k] += W_ZODIAC_BIAS
    return s


def retention_score_segbias(k: int, past: list[dict[str, Any]]) -> float:
    s = 0.0
    if gap_extra(k, past) <= RECENT_WINDOW:
        s -= W_RULE1
    dev = freq_deviation(k, past)
    if dev > DEV_THRESH:
        s += W_HOT_SEG
    elif dev < -DEV_THRESH:
        s += W_COLD_SEG
    return s


def pick_excluded_24(scores: dict[int, float], past: list[dict[str, Any]]) -> set[int]:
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


def candidates_exclude(scores_fn: Callable[..., dict[int, float]], past: list[dict]) -> set[int]:
    scores = scores_fn(past)
    return set(range(1, 50)) - pick_excluded_24(scores, past)


def candidates_retention(past: list[dict[str, Any]]) -> set[int]:
    ranked = sorted(
        range(1, 50),
        key=lambda k: (-retention_score_segbias(k, past), -gap_extra(k, past), k),
    )
    return set(ranked[:25])


def predict_model(choice: int, past: list[dict[str, Any]]) -> set[int]:
    if choice == 1:
        return candidates_exclude(exclude_scores_wave, past)
    if choice == 2:
        return candidates_exclude(exclude_scores_v3, past)
    if choice in (3, 5):
        return candidates_retention(past)
    if choice == 4:
        return candidates_exclude(exclude_scores_zodiac, past)
    raise ValueError(f"unknown model {choice}")


def parse_main_line(line: str) -> list[int]:
    parts = line.replace(",", " ").split()
    if len(parts) != 6:
        raise ValueError("需要恰好 6 个正码")
    nums = [int(x) for x in parts]
    if any(n < 1 or n > 49 for n in nums):
        raise ValueError("号码须在 1–49")
    if len(set(nums)) != 6:
        raise ValueError("正码不能重复")
    return nums


def parse_extra(line: str) -> int:
    n = int(line.strip())
    if n < 1 or n > 49:
        raise ValueError("特码须在 1–49")
    return n


def append_user_draw(
    draws: list[dict[str, Any]], mains: list[int], extra: int
) -> list[dict[str, Any]]:
    if draws:
        last = draws[-1]
        year = last["year"]
        try:
            qishu = str(int(last["qishu"]) + 1)
        except ValueError:
            qishu = "0"
    else:
        year = 2026
        qishu = "1"
    row: dict[str, Any] = {
        "draw_date": "9999-12-31",
        "year": year,
        "qishu": qishu,
        "main": mains,
        "extra": extra,
        "shengxiao": None,
    }
    return draws + [row]


def wave_bucket(nums: list[int]) -> tuple[list[int], list[int], list[int]]:
    red, blue, green = [], [], []
    for n in sorted(nums):
        if n in RED_WAVE:
            red.append(n)
        elif n in BLUE_WAVE:
            blue.append(n)
        elif n in GREEN_WAVE:
            green.append(n)
    return red, blue, green


def zone_counts(nums: list[int]) -> tuple[int, int, int]:
    low = sum(1 for n in nums if 1 <= n <= 16)
    mid = sum(1 for n in nums if 17 <= n <= 32)
    high = sum(1 for n in nums if 33 <= n <= 49)
    return low, mid, high


def print_result(model_name: str, picked: set[int]) -> None:
    nums = sorted(picked)
    print(f"\n══ {model_name} 预测结果 ══")
    print("本期推荐特码候选25个：")
    print(f"  {nums}")
    print()
    print("号码分布：")
    red, blue, green = wave_bucket(nums)
    print(f"  红波：{len(red)}个 {red}")
    print(f"  蓝波：{len(blue)}个 {blue}")
    print(f"  绿波：{len(green)}个 {green}")
    low, mid, high = zone_counts(nums)
    print()
    print(f"  低区(1-16)：{low}个")
    print(f"  中区(17-32)：{mid}个")
    print(f"  高区(33-49)：{high}个")


def read_line(prompt: str) -> str:
    print(prompt, end="", flush=True)
    line = sys.stdin.readline()
    if not line:
        raise EOFError("输入结束")
    return line.strip()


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
        draws = load_draws(conn)
    finally:
        conn.close()

    print("澳门六合彩 · 特码预测工具")
    print(f"已加载历史 {len(draws)} 期（{DB_PATH}）\n")

    while True:
        try:
            main_line = read_line("请输入上一期6个正码（空格分隔）：\n> ")
            mains = parse_main_line(main_line)
            break
        except ValueError as e:
            print(f"  输入无效: {e}，请重试。\n")
        except EOFError:
            return 1

    while True:
        try:
            extra = parse_extra(read_line("请输入上一期特码：\n> "))
            break
        except ValueError as e:
            print(f"  输入无效: {e}，请重试。\n")
        except EOFError:
            return 1

    past = append_user_draw(draws, mains, extra)
    print(
        f"\n已追加临时上期数据（内存）：正码 {mains}，特码 {extra}；"
        f"计算基准共 {len(past)} 期。\n"
    )

    print("请选择预测模型：")
    for num, name, desc in MODEL_MENU:
        print(f"  {num}. {name}（{desc}）")
    while True:
        try:
            choice_line = read_line("请输入1-5：\n> ")
            choice = int(choice_line)
            if choice not in range(1, 6):
                raise ValueError("请选择 1–5")
            break
        except ValueError as e:
            print(f"  {e}，请重试。\n")
        except EOFError:
            return 1

    model_name = next(n for i, n, _ in MODEL_MENU if i == choice)
    picked = predict_model(choice, past)
    print_result(model_name, picked)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
