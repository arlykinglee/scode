#!/usr/bin/env python3
"""
Optimized RandomForest extra-ball predictor with extended features.
Backtest 2026 (rolling, retrain every 10); compare Top-K for K in 20,23,25,28,30.
"""

from __future__ import annotations

import sqlite3
import sys
from collections import Counter, deque
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mark6.db"

RETRAIN_EVERY = 10
RF_N_EST = 200
CANDIDATE_KS = (20, 23, 25, 28, 30)
N_FEATURE = 19  # 11 base + 8 new

RANDOM_BASELINE = {k: 100.0 * k / 49 for k in CANDIDATE_KS}


def wave_code(n: int) -> int:
    if 1 <= n <= 16:
        return 0
    if 17 <= n <= 32:
        return 1
    if 33 <= n <= 49:
        return 2
    return 0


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


class _ExtraTailWindow:
    __slots__ = ("maxlen", "dq", "cnt")

    def __init__(self, maxlen: int):
        self.maxlen = maxlen
        self.dq: deque[int] = deque()
        self.cnt: dict[int, int] = {}

    def append(self, x: int) -> None:
        if len(self.dq) >= self.maxlen:
            old = self.dq.popleft()
            self.cnt[old] -= 1
            if self.cnt[old] == 0:
                del self.cnt[old]
        self.dq.append(x)
        self.cnt[x] = self.cnt.get(x, 0) + 1

    def get(self, k: int) -> int:
        return self.cnt.get(k, 0)


class _WaveWindow10:
    """近10期特码的波色计数，用于欠出度。"""

    __slots__ = ("dq", "wave_cnt")

    def __init__(self) -> None:
        self.dq: deque[int] = deque(maxlen=10)
        self.wave_cnt: list[int] = [0, 0, 0]

    def append(self, extra: int) -> None:
        if len(self.dq) == 10:
            old_ex = self.dq[0]
            self.wave_cnt[wave_code(old_ex)] -= 1
        self.dq.append(extra)
        self.wave_cnt[wave_code(extra)] += 1

    def owe(self, k: int) -> float:
        wk = wave_code(k)
        mx = max(self.wave_cnt[0], self.wave_cnt[1], self.wave_cnt[2])
        return float(mx - self.wave_cnt[wk])


def build_training_xy(past: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    """增量构建 (L-1)*49 行，19 维特征。"""
    L = len(past)
    if L < 2:
        return np.zeros((0, N_FEATURE), dtype=np.float64), np.zeros((0,), dtype=np.int32)

    last_extra_idx = [-1] * 50
    sum_gap = [0.0] * 50
    n_gap = [0] * 50
    cum_total = [0] * 50

    w5 = _ExtraTailWindow(5)
    w10 = _ExtraTailWindow(10)
    w20 = _ExtraTailWindow(20)
    w30 = _ExtraTailWindow(30)
    w90 = _ExtraTailWindow(90)
    w365 = _ExtraTailWindow(365)
    w10_wave = _WaveWindow10()

    X_list: list[list[float]] = []
    y_list: list[int] = []

    for t in range(L - 1):
        d = past[t]
        ex = int(d["extra"])
        for b in d["main"]:
            cum_total[int(b)] += 1
        cum_total[ex] += 1

        old = last_extra_idx[ex]
        if old >= 0:
            sum_gap[ex] += float(t - old)
            n_gap[ex] += 1
        last_extra_idx[ex] = t

        w5.append(ex)
        w10.append(ex)
        w20.append(ex)
        w30.append(ex)
        w90.append(ex)
        w365.append(ex)
        w10_wave.append(ex)

        y_extra = int(past[t + 1]["extra"])

        for k in range(1, 50):
            if last_extra_idx[k] < 0:
                gap = float(t + 1)
            else:
                gap = float(t - last_extra_idx[k])

            if n_gap[k] >= 1:
                avg_gap = sum_gap[k] / max(n_gap[k], 1)
            elif last_extra_idx[k] >= 0:
                j = last_extra_idx[k]
                avg_gap = max(((j + 1) + (t - j)) / 2.0, 1.0)
            else:
                avg_gap = max(float(t + 1), 1.0)
            gap_ratio = gap / max(avg_gap, 0.5)

            in_main = 1.0 if k in d["main"] else 0.0
            in_extra = 1.0 if ex == k else 0.0
            odd = 1.0 if k % 2 == 1 else 0.0
            big = 1.0 if k >= 25 else 0.0
            wv = float(wave_code(k))

            d1 = 1.0 if (k == ex - 1 or k == ex + 1) and 1 <= k <= 49 else 0.0
            d2 = 1.0 if (k == ex - 2 or k == ex + 2) and 1 <= k <= 49 else 0.0
            d3 = 1.0 if (k == ex - 3 or k == ex + 3) and 1 <= k <= 49 else 0.0

            owe = w10_wave.owe(k)

            X_list.append(
                [
                    gap,
                    float(w30.get(k)),
                    float(w90.get(k)),
                    float(w365.get(k)),
                    float(cum_total[k]),
                    in_main,
                    in_extra,
                    float(k),
                    odd,
                    big,
                    wv,
                    gap_ratio,
                    float(w5.get(k)),
                    float(w10.get(k)),
                    float(w20.get(k)),
                    d1,
                    d2,
                    d3,
                    owe,
                ]
            )
            y_list.append(1 if k == y_extra else 0)

    return np.asarray(X_list, dtype=np.float64), np.asarray(y_list, dtype=np.int32)


def features_matrix_for_past(past: list[dict[str, Any]]) -> np.ndarray:
    """单期预测用：O(L+49)。"""
    L = len(past)
    Xp = np.zeros((49, N_FEATURE), dtype=np.float64)
    if L == 0:
        for k in range(1, 50):
            kk = k - 1
            Xp[kk, 7] = float(k)
            Xp[kk, 8] = 1.0 if k % 2 == 1 else 0.0
            Xp[kk, 9] = 1.0 if k >= 25 else 0.0
            Xp[kk, 10] = float(wave_code(k))
        return Xp

    last_appear = [-1] * 50
    sum_g = [0.0] * 50
    n_g = [0] * 50
    for i in range(L):
        ex = int(past[i]["extra"])
        old = last_appear[ex]
        if old >= 0:
            sum_g[ex] += float(i - old)
            n_g[ex] += 1
        last_appear[ex] = i

    last_idx = last_appear

    s5 = max(0, L - 5)
    s10 = max(0, L - 10)
    s20 = max(0, L - 20)
    s30 = max(0, L - 30)
    s90 = max(0, L - 90)
    s365 = max(0, L - 365)

    c5 = Counter(int(past[i]["extra"]) for i in range(s5, L))
    c10 = Counter(int(past[i]["extra"]) for i in range(s10, L))
    c20 = Counter(int(past[i]["extra"]) for i in range(s20, L))
    c30 = Counter(int(past[i]["extra"]) for i in range(s30, L))
    c90 = Counter(int(past[i]["extra"]) for i in range(s90, L))
    c365 = Counter(int(past[i]["extra"]) for i in range(s365, L))

    cum = [0] * 50
    for i in range(L):
        dd = past[i]
        for b in dd["main"]:
            cum[int(b)] += 1
        cum[int(dd["extra"])] += 1

    extras10 = [int(past[i]["extra"]) for i in range(max(0, L - 10), L)]
    wc = [0, 0, 0]
    for e in extras10:
        wc[wave_code(e)] += 1

    last = past[-1]
    lex = int(last["extra"])

    for k in range(1, 50):
        kk = k - 1
        if last_idx[k] < 0:
            gap = float(L)
        else:
            gap = float(L - 1 - last_idx[k])

        if n_g[k] >= 1:
            avg_gap = sum_g[k] / max(n_g[k], 1)
        elif last_idx[k] >= 0:
            j = last_idx[k]
            avg_gap = max(((j + 1) + (L - 1 - j)) / 2.0, 1.0)
        else:
            avg_gap = max(float(L), 1.0)
        gap_ratio = gap / max(avg_gap, 0.5)

        wk = wave_code(k)
        owe = float(max(wc[0], wc[1], wc[2]) - wc[wk])

        Xp[kk, 0] = gap
        Xp[kk, 1] = float(c30.get(k, 0))
        Xp[kk, 2] = float(c90.get(k, 0))
        Xp[kk, 3] = float(c365.get(k, 0))
        Xp[kk, 4] = float(cum[k])
        Xp[kk, 5] = 1.0 if k in last["main"] else 0.0
        Xp[kk, 6] = 1.0 if lex == k else 0.0
        Xp[kk, 7] = float(k)
        Xp[kk, 8] = 1.0 if k % 2 == 1 else 0.0
        Xp[kk, 9] = 1.0 if k >= 25 else 0.0
        Xp[kk, 10] = float(wk)
        Xp[kk, 11] = gap_ratio
        Xp[kk, 12] = float(c5.get(k, 0))
        Xp[kk, 13] = float(c10.get(k, 0))
        Xp[kk, 14] = float(c20.get(k, 0))
        Xp[kk, 15] = 1.0 if (k == lex - 1 or k == lex + 1) and 1 <= k <= 49 else 0.0
        Xp[kk, 16] = 1.0 if (k == lex - 2 or k == lex + 2) and 1 <= k <= 49 else 0.0
        Xp[kk, 17] = 1.0 if (k == lex - 3 or k == lex + 3) and 1 <= k <= 49 else 0.0
        Xp[kk, 18] = owe

    return Xp


def fit_rf(X: np.ndarray, y: np.ndarray) -> Any:
    from sklearn.ensemble import RandomForestClassifier

    rf = RandomForestClassifier(
        n_estimators=RF_N_EST,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1,
        max_depth=22,
    )
    rf.fit(X, y)
    return rf


def predict_proba(rf: Any, past: list[dict[str, Any]]) -> np.ndarray:
    Xp = features_matrix_for_past(past)
    return rf.predict_proba(Xp)[:, 1]


def top_k_set(proba: np.ndarray, k: int) -> set[int]:
    idx = np.argsort(-proba)[:k]
    return set(int(i) + 1 for i in idx)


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
    n_val = len(val2026)
    if n_val == 0:
        print("无 2026 数据。")
        return 0

    hits = {k: 0 for k in CANDIDATE_KS}
    rf_model: Any | None = None
    best_k_detail: dict[int, list[tuple[str, int, bool]]] = {k: [] for k in CANDIDATE_KS}

    for j, d in enumerate(val2026):
        past = [x for x in all_draws if comes_before(x, d)]
        if len(past) < 2:
            continue

        if j % RETRAIN_EVERY == 0 or rf_model is None:
            X, y = build_training_xy(past)
            rf_model = fit_rf(X, y)

        pr = predict_proba(rf_model, past)
        true_ex = int(d["extra"])
        for kk in CANDIDATE_KS:
            hit = true_ex in top_k_set(pr, kk)
            if hit:
                hits[kk] += 1
            best_k_detail[kk].append((str(d["draw_date"]), true_ex, hit))

    rates = {k: 100.0 * hits[k] / n_val for k in CANDIDATE_KS}
    best_k = max(CANDIDATE_KS, key=lambda k: (rates[k], -k))

    print(f"数据库: {DB_PATH}")
    print(f"模型: RandomForest (n_estimators={RF_N_EST})，特征维数 {N_FEATURE}")
    print(f"2026 滚动验证: {n_val} 期，每 {RETRAIN_EVERY} 期重训")

    print("\n" + "=" * 60)
    print("各候选数量命中率 vs 随机基准")
    print("-" * 60)
    print(f"{'K':>4} {'命中':>8} {'命中率':>10} {'随机基准':>10} {'Δ':>8}")
    for k in CANDIDATE_KS:
        rb = RANDOM_BASELINE[k]
        delta = rates[k] - rb
        print(f"{k:4d} {hits[k]:3d}/{n_val}  {rates[k]:8.2f}%  {rb:8.2f}%  {delta:+7.2f}%")

    print("\n" + "=" * 60)
    print(f"最优候选数量: K = {best_k}（命中率 {rates[best_k]:.2f}%）")
    print("-" * 60)
    det = best_k_detail[best_k]
    print("  逐期结果（日期 | 真特码 | 是否命中 Top{}）:".format(best_k))
    for row in det[:15]:
        print(f"    {row[0]}  {row[1]:2d}  {'是' if row[2] else '否'}")
    if len(det) > 30:
        print("    ...")
    for row in det[-15:]:
        print(f"    {row[0]}  {row[1]:2d}  {'是' if row[2] else '否'}")
    print(f"  命中合计: {hits[best_k]} / {n_val}")

    Xf, yf = build_training_xy(all_draws)
    rf_final = fit_rf(Xf, yf)
    pr_f = predict_proba(rf_final, all_draws)
    order = np.argsort(-pr_f)
    rec = [int(i) + 1 for i in order[:best_k]]

    print("\n" + "=" * 60)
    print(f"当前推荐 Top{best_k} 特码候选（按模型概率降序，基于全库最新数据）")
    print("-" * 60)
    print(f"  {rec}")
    print("\n说明: 回测为样本内验证；随机过程下命中率波动正常。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
