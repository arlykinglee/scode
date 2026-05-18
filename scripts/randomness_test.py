#!/usr/bin/env python3
"""
Randomness tests on mark6_history.extra (year <= 2025).
"""

from __future__ import annotations

import math
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import numpy as np

DB_PATH = Path(r"D:\git\scode\data\mark6.db")
ALPHA = 0.05
MEDIAN_SPLIT = 25


def load_extras(conn: sqlite3.Connection) -> list[int]:
    rows = conn.execute(
        """
        SELECT extra FROM mark6_history
        WHERE year <= 2025
        ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
        """
    ).fetchall()
    return [int(r[0]) for r in rows]


def runs_test_binary(bits: list[int]) -> dict[str, float]:
    """Wald-Wolfowitz runs test for binary sequence."""
    n = len(bits)
    n1 = sum(bits)
    n0 = n - n1
    if n0 == 0 or n1 == 0:
        return {"runs": 0, "z": float("nan"), "p": float("nan")}

    runs = 1
    for i in range(1, n):
        if bits[i] != bits[i - 1]:
            runs += 1

    mu = 1 + 2 * n0 * n1 / n
    var = (2 * n0 * n1 * (2 * n0 * n1 - n)) / (n * n * (n - 1)) if n > 1 else 0.0
    if var <= 0:
        z = 0.0
        p = 1.0
    else:
        z = (runs - mu) / math.sqrt(var)
        # two-sided normal approx
        from scipy.stats import norm

        p = 2 * (1 - norm.cdf(abs(z)))

    return {"runs": runs, "n0": n0, "n1": n1, "expected_runs": mu, "z": z, "p": p}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    from scipy.stats import chisquare, norm

    if not DB_PATH.is_file():
        print(f"数据库不存在: {DB_PATH}", file=sys.stderr)
        return 1

    conn = sqlite3.connect(DB_PATH)
    try:
        extras = load_extras(conn)
    finally:
        conn.close()

    n = len(extras)
    if n == 0:
        print("无数据。")
        return 0

    print(f"数据库: {DB_PATH}  表: mark6_history")
    print(f"样本: year<=2025, 共 {n} 期特码")
    print()

    passed: list[str] = []
    failed: list[str] = []

    # ----- 检验1：卡方均匀性 -----
    print("=" * 60)
    print("检验1：频率均匀性（卡方检验，1–49）")
    print("-" * 60)
    cnt = Counter(extras)
    observed = np.array([cnt.get(i, 0) for i in range(1, 50)], dtype=float)
    expected = np.full(49, n / 49.0)
    chi2, p_chi = chisquare(observed, f_exp=expected)
    ok1 = p_chi > ALPHA
    print(f"  卡方统计量: {chi2:.4f}")
    print(f"  p 值:       {p_chi:.6f}")
    print(f"  结论:       {'无法拒绝均匀分布（近似随机）' if ok1 else '拒绝均匀分布（存在频率偏差）'} (α={ALPHA})")
    if ok1:
        passed.append("检验1 频率均匀性")
    else:
        failed.append("检验1 频率均匀性")

    # ----- 检验2：游程检验 -----
    print("\n" + "=" * 60)
    print(f"检验2：游程检验（以 {MEDIAN_SPLIT} 分高/低，extra>{MEDIAN_SPLIT} 为高组）")
    print("-" * 60)
    bits = [1 if x > MEDIAN_SPLIT else 0 for x in extras]
    rt = runs_test_binary(bits)
    p_run = rt["p"]
    ok2 = p_run > ALPHA if not math.isnan(p_run) else False
    print(f"  高组(1)个数: {int(rt['n1'])}, 低组(0)个数: {int(rt['n0'])}")
    print(f"  游程数:       {int(rt['runs'])} (期望约 {rt['expected_runs']:.2f})")
    print(f"  Z 统计量:     {rt['z']:.4f}")
    print(f"  p 值:         {p_run:.6f}")
    print(f"  结论:         {'无法拒绝随机性（游程正常）' if ok2 else '拒绝随机性（游程异常）'}")
    if ok2:
        passed.append("检验2 游程检验")
    else:
        failed.append("检验2 游程检验")

    # ----- 检验3：自相关 -----
    print("\n" + "=" * 60)
    print("检验3：自相关（1–10 阶）")
    print("-" * 60)
    arr = np.asarray(extras, dtype=float)
    arr_c = arr - arr.mean()
    denom = np.dot(arr_c, arr_c)
    bound = 1.96 / math.sqrt(n)
    sig_lags: list[int] = []
    print(f"  95% 界: ±{bound:.4f}  (±1.96/√n)")
    print(f"  {'阶':>4} {'自相关系数':>12} {'显著?':>8}")
    ok3 = True
    for lag in range(1, 11):
        if lag >= n:
            break
        num = np.dot(arr_c[:-lag], arr_c[lag:])
        acf = num / denom if denom > 0 else 0.0
        sig = abs(acf) > bound
        if sig:
            sig_lags.append(lag)
            ok3 = False
        print(f"  {lag:4d} {acf:12.4f} {'是' if sig else '否':>8}")
    if ok3:
        passed.append("检验3 自相关（1–10阶无显著）")
        print("  结论: 各阶自相关均在 95% 界内，无明显序列相关")
    else:
        failed.append(f"检验3 自相关（显著阶: {sig_lags}）")
        print(f"  结论: 第 {sig_lags} 阶自相关显著，存在弱序列结构")

    # ----- 检验4：相邻期差值 -----
    print("\n" + "=" * 60)
    print("检验4：相邻期特码差值绝对值 |extra_t - extra_{t-1}|")
    print("-" * 60)
    diffs = [abs(extras[i] - extras[i - 1]) for i in range(1, n)]
    diff_cnt = Counter(diffs)
    mean_d = sum(diffs) / len(diffs)
    # 两独立均匀1..49差的绝对值理论均值（近似）
    # E|U-V| for U,V uniform 1..49: 数值约 16.33
    theoretical_mean_diff = sum(
        abs(i - j) for i in range(1, 50) for j in range(1, 50)
    ) / (49 * 49)
    # 卡方：差值分布是否均匀（0..48共49种）——通常不期望均匀，只做描述+粗检验
    obs_d = np.array([diff_cnt.get(d, 0) for d in range(49)], dtype=float)
    exp_d = np.full(49, len(diffs) / 49.0)
    chi2_d, p_diff = chisquare(obs_d, f_exp=exp_d)
    ok4 = p_diff > ALPHA
    print(f"  样本差值个数: {len(diffs)}")
    print(f"  差值均值:     {mean_d:.2f} (两期独立同分布时理论约 {theoretical_mean_diff:.2f})")
    print(f"  差值范围:     {min(diffs)} – {max(diffs)}")
    print("  差值分布 Top8:")
    for d, c in diff_cnt.most_common(8):
        print(f"    |Δ|={d:2d}: {c:4d} ({100*c/len(diffs):.1f}%)")
    print(f"  差值分布卡方(是否均匀): χ²={chi2_d:.2f}, p={p_diff:.6f}")
    print(
        f"  结论:       {'差值分布与均匀无显著差异' if ok4 else '差值分布显著非均匀'}"
        "（注：即使随机，|Δ|分布通常也不均匀）"
    )
    if ok4:
        passed.append("检验4 相邻差值分布（卡方均匀）")
    else:
        failed.append("检验4 相邻差值分布（卡方均匀）")

    # ----- 检验5：重复间隔 -----
    print("\n" + "=" * 60)
    print("检验5：同一号码两次特码出现之间的间隔期数")
    print("-" * 60)
    all_gaps: list[int] = []
    per_num_means: list[float] = []
    for num in range(1, 50):
        idx = [i for i, x in enumerate(extras) if x == num]
        if len(idx) < 2:
            continue
        gaps = [idx[j + 1] - idx[j] for j in range(len(idx) - 1)]
        all_gaps.extend(gaps)
        per_num_means.append(sum(gaps) / len(gaps))

    mean_gap = sum(all_gaps) / len(all_gaps) if all_gaps else float("nan")
    theory_gap = 49.0  # 几何分布均值 (1/p), p=1/49
    # 几何分布检验：Kolmogorov-Smirnov vs Geom(p=1/49) on gaps
    from scipy.stats import kstest, geom

    if all_gaps:
        gaps_arr = np.array(all_gaps)
        # scipy geom: 支持 1,2,... 间隔期数（两次出现之间隔了多少期未出）
        ks_stat, p_geom = kstest(gaps_arr, geom(1 / 49).cdf)
        ok5 = p_geom > ALPHA
        print(f"  间隔样本数:   {len(all_gaps)} (所有号码相邻出现间隔合并)")
        print(f"  实际间隔均值: {mean_gap:.2f} 期")
        print(f"  理论均值:     {theory_gap:.2f} 期 (p=1/49 几何分布)")
        print(f"  各号平均间隔均值(49号): {np.mean(per_num_means):.2f} 期")
        print(f"  KS检验 vs Geom(1/49): stat={ks_stat:.4f}, p={p_geom:.6f}")
        print(
            f"  结论:       {'间隔与几何分布一致（近似随机）' if ok5 else '间隔显著偏离几何分布'}"
        )
        if ok5:
            passed.append("检验5 间隔几何分布")
        else:
            failed.append("检验5 间隔几何分布")
    else:
        ok5 = False
        failed.append("检验5 间隔（样本不足）")

    # ----- 总结 -----
    print("\n" + "=" * 60)
    print("总结")
    print("-" * 60)
    print(f"  通过（未检出显著偏离随机，p>{ALPHA} 或自相关不显著）: {len(passed)} 项")
    for s in passed:
        print(f"    ✓ {s}")
    print(f"  未通过（检出结构或偏差）: {len(failed)} 项")
    for s in failed:
        print(f"    ✗ {s}")

    print()
    if len(failed) == 0:
        overall = "整体：在所用检验下，特码序列与常见随机性假设基本一致。"
    elif len(passed) >= len(failed):
        overall = (
            "整体：部分检验提示轻微偏差或检验假设不完全适用，"
            "但未发现强可预测规律；预测模型仍应谨慎。"
        )
    else:
        overall = (
            "整体：多项检验拒绝简单随机假设，存在可检测的统计结构，"
            "但未必可被简单规则稳定利用。"
        )
    print(f"  {overall}")
    print()
    print("说明: 彩票开奖设计上接近独立均匀；p 值解释需结合多重检验，勿过度推断因果。")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
