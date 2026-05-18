#!/usr/bin/env python3
"""
ML ensemble (RandomForest + optional XGBoost) for Mark Six extra ball:
top-25 from 49 by probability. Rolling backtest on 2026; retrain every 10 val steps.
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

RANDOM_BASELINE = 25 / 49
RETRAIN_EVERY = 10
RF_N_EST = 200

try:
    import xgboost as xgb

    XGB_AVAILABLE = True
except ImportError:
    XGB_AVAILABLE = False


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


def build_training_xy(past: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    """
    past: 截止到某一期的全部历史。
    O(L*49)：增量维护窗口与累计，对每个 t 输出 49 行。
    """
    L = len(past)
    if L < 2:
        return np.zeros((0, 11), dtype=np.float64), np.zeros((0,), dtype=np.int32)

    last_extra_idx = [-1] * 50
    cum_total = [0] * 50
    w30 = _ExtraTailWindow(30)
    w90 = _ExtraTailWindow(90)
    w365 = _ExtraTailWindow(365)

    X_list: list[list[float]] = []
    y_list: list[int] = []

    for t in range(L - 1):
        d = past[t]
        ex = int(d["extra"])
        for b in d["main"]:
            cum_total[int(b)] += 1
        cum_total[ex] += 1
        w30.append(ex)
        w90.append(ex)
        w365.append(ex)
        last_extra_idx[ex] = t

        y_extra = int(past[t + 1]["extra"])
        for k in range(1, 50):
            if last_extra_idx[k] < 0:
                gap = float(t + 1)
            else:
                gap = float(t - last_extra_idx[k])
            in_main = 1.0 if k in d["main"] else 0.0
            in_extra = 1.0 if ex == k else 0.0
            odd = 1.0 if k % 2 == 1 else 0.0
            big = 1.0 if k >= 25 else 0.0
            w = float(wave_code(k))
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
                    w,
                ]
            )
            y_list.append(1 if k == y_extra else 0)

    X = np.asarray(X_list, dtype=np.float64)
    y = np.asarray(y_list, dtype=np.int32)
    return X, y


def features_matrix_for_past(past: list[dict[str, Any]]) -> np.ndarray:
    """形状 (49, 11)，与训练特征一致；O(L + 49)。"""
    L = len(past)
    Xp = np.zeros((49, 11), dtype=np.float64)
    if L == 0:
        for k in range(1, 50):
            kk = k - 1
            Xp[kk, 7] = float(k)
            Xp[kk, 8] = 1.0 if k % 2 == 1 else 0.0
            Xp[kk, 9] = 1.0 if k >= 25 else 0.0
            Xp[kk, 10] = float(wave_code(k))
        return Xp

    last_idx = [-1] * 50
    for i in range(L - 1, -1, -1):
        ex = int(past[i]["extra"])
        if last_idx[ex] < 0:
            last_idx[ex] = i

    s30 = max(0, L - 30)
    s90 = max(0, L - 90)
    s365 = max(0, L - 365)

    c30 = Counter(int(past[i]["extra"]) for i in range(s30, L))
    c90 = Counter(int(past[i]["extra"]) for i in range(s90, L))
    c365 = Counter(int(past[i]["extra"]) for i in range(s365, L))

    cum = [0] * 50
    for i in range(L):
        dd = past[i]
        for b in dd["main"]:
            cum[int(b)] += 1
        cum[int(dd["extra"])] += 1

    last = past[-1]
    lex = int(last["extra"])
    for k in range(1, 50):
        kk = k - 1
        if last_idx[k] < 0:
            gap = float(L)
        else:
            gap = float(L - 1 - last_idx[k])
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
        Xp[kk, 10] = float(wave_code(k))
    return Xp


def fit_models(X: np.ndarray, y: np.ndarray) -> tuple[Any, Any | None]:
    from sklearn.ensemble import RandomForestClassifier

    rf = RandomForestClassifier(
        n_estimators=RF_N_EST,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1,
        max_depth=20,
    )
    rf.fit(X, y)

    xgb_model = None
    if XGB_AVAILABLE and len(y) > 100:
        pos = max(int(y.sum()), 1)
        neg = max(len(y) - pos, 1)
        spw = neg / pos
        xgb_model = xgb.XGBClassifier(
            n_estimators=200,
            max_depth=8,
            learning_rate=0.08,
            subsample=0.9,
            colsample_bytree=0.9,
            scale_pos_weight=spw,
            random_state=42,
            n_jobs=-1,
            eval_metric="logloss",
        )
        xgb_model.fit(X, y)

    return rf, xgb_model


def predict_proba_ensemble(
    rf: Any, xgb_model: Any | None, past: list[dict[str, Any]]
) -> np.ndarray:
    Xp = features_matrix_for_past(past)
    prf = rf.predict_proba(Xp)[:, 1]
    if xgb_model is not None:
        pxgb = xgb_model.predict_proba(Xp)[:, 1]
        return (prf + pxgb) / 2.0
    return prf


def predict_proba_rf_only(rf: Any, past: list[dict[str, Any]]) -> np.ndarray:
    Xp = features_matrix_for_past(past)
    return rf.predict_proba(Xp)[:, 1]


def predict_proba_xgb_only(xgb_model: Any, past: list[dict[str, Any]]) -> np.ndarray:
    Xp = features_matrix_for_past(past)
    return xgb_model.predict_proba(Xp)[:, 1]


def top25_from_proba(proba: np.ndarray) -> set[int]:
    # proba[i] = number (i+1)
    idx = np.argsort(-proba)[:25]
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

    hits_rf = hits_xgb = hits_ens = 0
    rf_model: Any | None = None
    xgb_model: Any | None = None

    for j, d in enumerate(val2026):
        past = [x for x in all_draws if comes_before(x, d)]
        if len(past) < 2:
            continue

        if j % RETRAIN_EVERY == 0 or rf_model is None:
            X, y = build_training_xy(past)
            rf_model, xgb_model = fit_models(X, y)

        true_ex = d["extra"]
        pr_rf = predict_proba_rf_only(rf_model, past)
        if true_ex in top25_from_proba(pr_rf):
            hits_rf += 1

        if xgb_model is not None:
            pr_x = predict_proba_xgb_only(xgb_model, past)
            if true_ex in top25_from_proba(pr_x):
                hits_xgb += 1
        pr_ens = predict_proba_ensemble(rf_model, xgb_model, past)
        if true_ex in top25_from_proba(pr_ens):
            hits_ens += 1

    def pct(h: int) -> float:
        return 100.0 * h / n_val

    print(f"数据库: {DB_PATH}")
    print(f"2026 验证期数: {n_val}，每 {RETRAIN_EVERY} 期重训，集成=RF+XGB 概率平均")
    print(f"XGBoost: {'可用' if XGB_AVAILABLE else '未安装，仅 RF'}")

    print("\n" + "=" * 60)
    print("回测命中率（Top25 含当期真实特码）")
    print("-" * 60)
    print(f"  RandomForest:     {hits_rf:3d} / {n_val} = {pct(hits_rf):.2f}%")
    if XGB_AVAILABLE:
        print(f"  XGBoost:          {hits_xgb:3d} / {n_val} = {pct(hits_xgb):.2f}%")
    else:
        print("  XGBoost:          —（未安装）")
    print(f"  集成（平均概率）: {hits_ens:3d} / {n_val} = {pct(hits_ens):.2f}%")
    print(f"  随机基准 25/49:   {100 * RANDOM_BASELINE:.2f}%")

    # 当前推荐：用全部历史训练一次
    Xf, yf = build_training_xy(all_draws)
    rf_f, xgb_f = fit_models(Xf, yf)
    pr_final = predict_proba_ensemble(rf_f, xgb_f, all_draws)
    order = np.argsort(-pr_final)
    top25_list = [int(i) + 1 for i in order[:25]]

    print("\n" + "=" * 60)
    print("当前推荐 25 个特码候选（基于全库最新数据，集成概率 Top25）")
    print("-" * 60)
    print(f"  {top25_list}")
    print("\n说明: 开奖近似随机，回测结果不代表未来可复现收益。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
