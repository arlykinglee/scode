#!/usr/bin/env python3
"""
Deep analysis of Mark Six special number (extra), years <= 2025 only.
"""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mark6.db"


def wave(n: int) -> str:
    """波色：红 1-16，蓝 17-32，绿 33-49（按题述规则）"""
    if 1 <= n <= 16:
        return "红波"
    if 17 <= n <= 32:
        return "蓝波"
    if 33 <= n <= 49:
        return "绿波"
    return "?"


def extra_zodiac(shengxiao: str | None) -> str | None:
    """shengxiao 为 7 段逗号分隔，最后一段为特码生肖"""
    if not shengxiao or not str(shengxiao).strip():
        return None
    parts = [p.strip() for p in str(shengxiao).split(",") if p.strip()]
    if len(parts) < 7:
        return None
    return parts[-1]


def load_rows(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        """
        SELECT draw_date, year, qishu, n1, n2, n3, n4, n5, n6, extra, shengxiao
        FROM mark6_history
        WHERE year <= 2025
        ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
        """
    ).fetchall()
    out = []
    for r in rows:
        main = [r[3], r[4], r[5], r[6], r[7], r[8]]
        out.append(
            {
                "draw_date": r[0],
                "year": r[1],
                "qishu": r[2],
                "main": main,
                "extra": r[9],
                "shengxiao": r[10],
            }
        )
    return out


def print_section(title: str) -> None:
    print("\n" + "=" * 60)
    print(title)
    print("-" * 60)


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
        draws = load_rows(conn)
    finally:
        conn.close()

    n = len(draws)
    if n == 0:
        print("无 year<=2025 数据。")
        return 0

    print(f"数据源: {DB_PATH}")
    print(f"分析范围: year <= 2025，共 {n} 期")

    # ---------- 1. 分布 ----------
    print_section("1. 特码 extra 分布（1–49，次数与占比）")
    cnt = Counter(d["extra"] for d in draws)
    for num in range(1, 50):
        c = cnt.get(num, 0)
        pct = 100.0 * c / n
        print(f"  {num:2d}: {c:4d} 次  ({pct:5.2f}%)")

    # ---------- 2. 连续性 ----------
    print_section("2. 连续性分析")

    # 2a 相邻两期 extra
    trans = Counter()
    diff_cnt = Counter()
    same_repeat = 0
    for i in range(1, n):
        a, b = draws[i - 1]["extra"], draws[i]["extra"]
        trans[(a, b)] += 1
        diff_cnt[b - a] += 1
        if a == b:
            same_repeat += 1
    print(f"  相邻期「特码相同」次数: {same_repeat} / {n - 1} ({100 * same_repeat / (n - 1):.2f}%)")
    print("  相邻期特码差值 (下一期 - 上一期) 分布（Top 12）:")
    for d, c in diff_cnt.most_common(12):
        print(f"    差值 {d:+3d}: {c} 次")
    print("  最常见的「上一期特码 → 下一期特码」转移（Top 15）:")
    for (a, b), c in trans.most_common(15):
        print(f"    {a:2d} → {b:2d}: {c} 次")

    # 2b 间隔：每个号码相邻两次出现之间的期数差
    last_idx: dict[int, int] = {}
    gaps_by_num: dict[int, list[int]] = defaultdict(list)
    for i, d in enumerate(draws):
        ex = d["extra"]
        if ex in last_idx:
            gaps_by_num[ex].append(i - last_idx[ex])
        last_idx[ex] = i

    print("\n  各号码两次特码出现之间的「间隔期数」（仅统计出现≥2次的号码）")
    print("  列：号码 | 出现次数 | 最小间隔 | 最大间隔 | 平均间隔")
    all_mins, all_maxs = [], []
    for num in range(1, 50):
        g = gaps_by_num.get(num, [])
        if not g:
            continue
        mn, mx = min(g), max(g)
        all_mins.append(mn)
        all_maxs.append(mx)
        print(f"    {num:2d} | {len(g) + 1:3d} 次 | {mn:3d} | {mx:4d} | {mean(g):6.1f}")
    if all_mins:
        print(f"\n  全体有间隔记录的号码：最小间隔的全局最小值 = {min(all_mins)}，最大间隔的全局最大值 = {max(all_maxs)}")

    # 当前「距上次出现」在最后一期时各号状态（对<=2025最后一期）
    last_seen = {}
    for i, d in enumerate(draws):
        last_seen[d["extra"]] = i
    tail_idx = n - 1
    pending = {num: tail_idx - last_seen[num] for num in range(1, 50) if num in last_seen}
    print("\n  截至最后一期 ({})，各特码距上次出现的期数（越大越久未出）:".format(draws[-1]["draw_date"]))
    cold_rank = sorted(pending.items(), key=lambda x: -x[1])[:10]
    hot_rank = sorted(pending.items(), key=lambda x: x[1])[:10]
    print("    最久未出 Top10:", [(k, v) for k, v in cold_rank])
    print("    最近刚出 Top10:", [(k, v) for k, v in hot_rank])

    # ---------- 3. 与正码关系 ----------
    print_section("3. 特码与「上期」号码的关系")
    in_main6 = 0
    in7 = 0
    neither = 0
    for i in range(1, n):
        prev = draws[i - 1]
        ex = draws[i]["extra"]
        prev7 = set(prev["main"]) | {prev["extra"]}
        if ex in prev["main"]:
            in_main6 += 1
        if ex in prev7:
            in7 += 1
        else:
            neither += 1
    tot = n - 1
    print(f"  本期特码 ∈ 上期正码6个: {in_main6} / {tot} ({100 * in_main6 / tot:.2f}%)")
    print(f"  本期特码 ∈ 上期7个号(6正+上特): {in7} / {tot} ({100 * in7 / tot:.2f}%)")
    print(f"  本期特码 ∉ 上期7个号: {neither} / {tot} ({100 * neither / tot:.2f}%)")

    # ---------- 4. 分组 ----------
    print_section("4. 分组规律（特码）")
    zodiac_cnt = Counter()
    missing_z = 0
    for d in draws:
        z = extra_zodiac(d.get("shengxiao"))
        if z:
            zodiac_cnt[z] += 1
        else:
            missing_z += 1
    print("  按生肖（shengxiao 第7段，特码）出现次数:")
    for z, c in zodiac_cnt.most_common():
        print(f"    {z}: {c} ({100 * c / n:.2f}%)")
    if missing_z:
        print(f"    （缺字段或格式不足7段: {missing_z} 期）")

    wave_cnt = Counter(wave(d["extra"]) for d in draws)
    print("\n  按波色（红1-16 / 蓝17-32 / 绿33-49）:")
    for w in ("红波", "蓝波", "绿波"):
        c = wave_cnt.get(w, 0)
        print(f"    {w}: {c} ({100 * c / n:.2f}%)")

    odd = sum(1 for d in draws if d["extra"] % 2 == 1)
    even = n - odd
    print("\n  特码奇偶:")
    print(f"    奇: {odd} ({100 * odd / n:.2f}%)  偶: {even} ({100 * even / n:.2f}%)")

    small = sum(1 for d in draws if d["extra"] <= 24)
    big = n - small
    print("\n  特码大小（小1-24，大25-49）:")
    print(f"    小: {small} ({100 * small / n:.2f}%)  大: {big} ({100 * big / n:.2f}%)")

    # ---------- 5. 最近20期 ----------
    print_section("5. 最近20期特码走势（按时间，year<=2025 末段）")
    last20 = draws[-20:]
    for d in last20:
        zx = extra_zodiac(d.get("shengxiao")) or "?"
        print(
            f"  {d['draw_date']}  特码 {d['extra']:2d}  "
            f"{'奇' if d['extra'] % 2 else '偶'} "
            f"{'小' if d['extra'] <= 24 else '大'} "
            f"{wave(d['extra'])}  生肖:{zx}"
        )

    # ---------- 结论 ----------
    print_section("结论：可用于缩小特码候选范围的特征（统计描述，非保证）")
    print(
        """
  • 频率与长期未出：特码在 1–49 上并非完全均匀，可结合「历史出现次数」与
    「距上次出现的期数」做冷热分层，优先观察久未出的号码是否进入回补窗口
    （仍属随机波动，勿过度解读）。
  • 相邻期依赖弱：相邻特码相同概率很低；差值分布较分散，不宜单独用
    「上期特码+常数」押注，可作弱先验。
  • 与上期 7 码关系：统计「本期特码是否落在上期 7 个号里」的比例，可判断
    是否要把「上期正码+上特」并入候选池或显式排除一部分号码。
  • 分组结构：生肖、波色、奇偶、大小在样本内会有占比差异，可用于生成
    「约束候选集」（例如先定波色/奇偶再选号），减少搜索空间但会牺牲覆盖。
  • 短期走势：最近20期列表用于人工观察局部波动，不宜单独作为线性外推依据。

  建议组合使用：历史频率 + 间隔分层 + 分组约束（波色/奇偶/大小）+
  可选「上期7码邻域」，并始终保留较宽的随机覆盖以防模型过拟合噪声。
"""
    )

    print("分析结束。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
