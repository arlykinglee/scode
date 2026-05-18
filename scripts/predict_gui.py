#!/usr/bin/env python3
"""六合彩预测系统 v2.0 — tkinter GUI."""

from __future__ import annotations

import os
import sqlite3
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from tkinter import messagebox, ttk
from typing import Any

# Windows Tcl/Tk 路径修复
_base = getattr(sys, "base_prefix", sys.prefix)
_tcl = os.path.join(_base, "tcl", "tcl8.6")
_tk = os.path.join(_base, "tcl", "tk8.6")
if os.path.isfile(os.path.join(_tcl, "init.tcl")):
    os.environ.setdefault("TCL_LIBRARY", _tcl)
    os.environ.setdefault("TK_LIBRARY", _tk)

import tkinter as tk  # noqa: E402

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import predict_ui as engine  # noqa: E402

DB_PATH = Path(r"D:\git\scode\data\mark6.db")
YEAR_BASE_DATE = {2026: date(2026, 1, 1)}

# ── 波色 ─────────────────────────────────────────────────────
RED_WAVE = frozenset({1, 2, 7, 8, 12, 13, 18, 19, 23, 24, 29, 30, 34, 35, 40, 45, 46})
BLUE_WAVE = frozenset({3, 4, 9, 10, 14, 15, 20, 25, 26, 31, 36, 37, 41, 42, 47, 48})
GREEN_WAVE = frozenset({5, 6, 11, 16, 17, 21, 22, 27, 28, 32, 33, 38, 39, 43, 44, 49})

# ── 五行 ─────────────────────────────────────────────────────
WUXING_GROUPS: dict[str, list[int]] = {
    "水": [1, 14, 15, 22, 23, 30, 31, 44, 45],
    "火": [2, 3, 10, 11, 18, 19, 32, 33, 40, 41, 48, 49],
    "金": [4, 5, 12, 13, 26, 27, 34, 35, 42, 43],
    "木": [8, 9, 16, 17, 24, 25, 38, 39, 46, 47],
    "土": [6, 7, 20, 21, 28, 29, 36, 37],
}
NUM_TO_WUXING: dict[int, str] = {}
for wx, nums in WUXING_GROUPS.items():
    for n in nums:
        NUM_TO_WUXING[n] = wx

# ── 2026 马年生肖（库内无映射时回退）──────────────────────────
ZODIAC_GROUPS_2026: dict[str, list[int]] = {
    "马": [1, 13, 25, 37, 49],
    "蛇": [2, 14, 26, 38],
    "龙": [3, 15, 27, 39],
    "兔": [4, 16, 28, 40],
    "虎": [5, 17, 29, 41],
    "牛": [6, 18, 30, 42],
    "鼠": [7, 19, 31, 43],
    "猪": [8, 20, 32, 44],
    "狗": [9, 21, 33, 45],
    "鸡": [10, 22, 34, 46],
    "猴": [11, 23, 35, 47],
    "羊": [12, 24, 36, 48],
}
STATIC_ZODIAC_2026: dict[int, str] = {}
for z, nums in ZODIAC_GROUPS_2026.items():
    for n in nums:
        STATIC_ZODIAC_2026[n] = z

MODELS: list[tuple[int, str, str]] = [
    (1, "波色平衡", "2026样本外命中率 63.08%"),
    (2, "基准V3", "2026样本外命中率 60.77%"),
    (3, "号码段偏差", "2026样本外命中率 54.62%"),
    (4, "生肖冷热", "2026样本外命中率 55.38%"),
    (5, "最终推荐", "2026样本外命中率 54.62%"),
]

PREDICT_DDL = """
CREATE TABLE IF NOT EXISTS predict_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    year INTEGER NOT NULL,
    qishu INTEGER NOT NULL,
    model_id INTEGER NOT NULL,
    model_name TEXT NOT NULL,
    predict_date TEXT NOT NULL,
    candidates TEXT NOT NULL,
    extra_actual INTEGER,
    hit INTEGER,
    shengxiao_hit INTEGER,
    bose_hit INTEGER,
    wuxing_hit INTEGER,
    UNIQUE(year, qishu, model_id)
);
CREATE INDEX IF NOT EXISTS idx_pr_year_q ON predict_records(year, qishu);
"""

TAG_HIT = "hit"
TAG_MISS = "miss"
TAG_PENDING = "pending"
TAG_WAITING = "waiting"
BG_HIT = "#c8e6c9"
BG_MISS = "#ffcdd2"
BG_PENDING = "#ffffff"
BG_WAITING = "#bbdefb"


# ══════════════════════════════════════════════════════════════
# 数据库
# ══════════════════════════════════════════════════════════════
def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    info = conn.execute("PRAGMA table_info(predict_records)").fetchall()
    if info:
        cols = {r["name"] for r in info}
        if "model_id" not in cols or "shengxiao_hit" not in cols:
            conn.execute("DROP TABLE IF EXISTS predict_records")
    conn.executescript(PREDICT_DDL)
    conn.commit()


def load_all_draws(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return engine.load_draws(conn)


def draw_date_for(year: int, qishu: int) -> str:
    base = YEAR_BASE_DATE.get(year)
    if base is None:
        return date.today().isoformat()
    return (base + timedelta(days=qishu - 1)).isoformat()


def parse_sx_parts(sx: str | None) -> list[str]:
    if not sx:
        return []
    return [p.strip() for p in str(sx).split(",") if p.strip()]


def zodiac_map_for_year(conn: sqlite3.Connection, year: int) -> dict[int, str]:
    rows = conn.execute(
        """
        SELECT n1,n2,n3,n4,n5,n6,extra,shengxiao
        FROM mark6_history WHERE year=? AND shengxiao IS NOT NULL
        """,
        (year,),
    ).fetchall()
    votes: dict[int, Counter[str]] = {k: Counter() for k in range(1, 50)}
    for r in rows:
        nums = [int(r[i]) for i in range(7)]
        parts = parse_sx_parts(r["shengxiao"])
        if len(parts) >= 7:
            for num, z in zip(nums, parts):
                if 1 <= num <= 49:
                    votes[num][z] += 1
    mapping = {n: c.most_common(1)[0][0] for n, c in votes.items() if c}
    if year == 2026:
        for n, z in STATIC_ZODIAC_2026.items():
            mapping.setdefault(n, z)
    return mapping


def num_zodiac(n: int, zmap: dict[int, str]) -> str:
    return zmap.get(n, STATIC_ZODIAC_2026.get(n, "—"))


def num_wave(n: int) -> str:
    return engine.NUM_TO_WAVE.get(n, "—")


def wave_display(n: int) -> str:
    w = num_wave(n)
    if w == "—":
        return "-"
    return f"{w}波"


def fmt_label(s: str) -> str:
    return "-" if s == "—" else s


def num_wuxing(n: int) -> str:
    return NUM_TO_WUXING.get(n, "—")


def build_sx_wx(
    mains: list[int], extra: int, zmap: dict[int, str]
) -> tuple[str, str]:
    nums = mains + [extra]
    return (
        ",".join(num_zodiac(n, zmap) for n in nums),
        ",".join(num_wuxing(n) for n in nums),
    )


def past_before(
    all_draws: list[dict[str, Any]], year: int, qishu: int
) -> list[dict[str, Any]]:
    return [
        d
        for d in all_draws
        if int(d["year"]) < year
        or (int(d["year"]) == year and int(d["qishu"]) < qishu)
    ]


def predict_candidates(model_id: int, past: list[dict[str, Any]]) -> set[int]:
    return engine.predict_model(model_id, past)


def attr_sets(candidates: set[int], zmap: dict[int, str]) -> tuple[set[str], set[str], set[str]]:
    zs, ws, wxs = set(), set(), set()
    for n in candidates:
        z = num_zodiac(n, zmap)
        if z != "—":
            zs.add(z)
        w = num_wave(n)
        if w != "—":
            ws.add(w)
        wx = num_wuxing(n)
        if wx != "—":
            wxs.add(wx)
    return zs, ws, wxs


def verify_record(
    candidates: set[int],
    extra: int | None,
    zmap: dict[int, str],
) -> tuple[int | None, int | None, int | None, int | None, int | None]:
    if extra is None:
        return None, None, None, None, None
    hit = 1 if extra in candidates else 0
    z_act = num_zodiac(extra, zmap)
    w_act = num_wave(extra)
    wx_act = num_wuxing(extra)
    zs, ws, wxs = attr_sets(candidates, zmap)
    sx_hit = 1 if z_act in zs else 0
    bo_hit = 1 if w_act in ws else 0
    wx_hit = 1 if wx_act in wxs else 0
    return extra, hit, sx_hit, bo_hit, wx_hit


def save_prediction(
    conn: sqlite3.Connection,
    year: int,
    qishu: int,
    model_id: int,
    model_name: str,
    candidates: set[int],
    extra_actual: int | None,
    zmap: dict[int, str],
    *,
    force: bool = False,
) -> bool:
    existing = conn.execute(
        "SELECT id FROM predict_records WHERE year=? AND qishu=? AND model_id=?",
        (year, qishu, model_id),
    ).fetchone()
    if existing and not force:
        return False
    cands = ",".join(str(n) for n in sorted(candidates))
    ex, hit, sx, bo, wx = verify_record(candidates, extra_actual, zmap)
    pdate = date.today().isoformat()
    if existing:
        conn.execute(
            """
            UPDATE predict_records SET model_name=?, predict_date=?, candidates=?,
                extra_actual=?, hit=?, shengxiao_hit=?, bose_hit=?, wuxing_hit=?
            WHERE year=? AND qishu=? AND model_id=?
            """,
            (model_name, pdate, cands, ex, hit, sx, bo, wx, year, qishu, model_id),
        )
    else:
        conn.execute(
            """
            INSERT INTO predict_records
            (year,qishu,model_id,model_name,predict_date,candidates,
             extra_actual,hit,shengxiao_hit,bose_hit,wuxing_hit)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (year, qishu, model_id, model_name, pdate, cands, ex, hit, sx, bo, wx),
        )
    return True


def get_draw_extra(conn: sqlite3.Connection, year: int, qishu: int) -> int | None:
    row = conn.execute(
        "SELECT extra FROM mark6_history WHERE year=? AND CAST(qishu AS INTEGER)=?",
        (year, qishu),
    ).fetchone()
    return int(row["extra"]) if row else None


def verify_period_predictions(conn: sqlite3.Connection, year: int, qishu: int) -> int:
    extra = get_draw_extra(conn, year, qishu)
    if extra is None:
        return 0
    zmap = zodiac_map_for_year(conn, year)
    rows = conn.execute(
        "SELECT id, candidates FROM predict_records WHERE year=? AND qishu=?",
        (year, qishu),
    ).fetchall()
    n = 0
    for r in rows:
        cands = {int(x) for x in r["candidates"].split(",") if x.strip()}
        ex, hit, sx, bo, wx = verify_record(cands, extra, zmap)
        conn.execute(
            """
            UPDATE predict_records SET extra_actual=?, hit=?, shengxiao_hit=?,
                bose_hit=?, wuxing_hit=? WHERE id=?
            """,
            (ex, hit, sx, bo, wx, r["id"]),
        )
        n += 1
    conn.commit()
    return n


def backfill_2026(conn: sqlite3.Connection) -> int:
    draws = conn.execute(
        """
        SELECT year, CAST(qishu AS INTEGER) AS qi, draw_date, extra
        FROM mark6_history WHERE year=2026
        ORDER BY CAST(qishu AS INTEGER)
        """
    ).fetchall()
    all_draws = load_all_draws(conn)
    zmap = zodiac_map_for_year(conn, 2026)
    added = 0
    for row in draws:
        q = int(row["qi"])
        extra = int(row["extra"])
        past = past_before(all_draws, 2026, q)
        if not past:
            continue
        for mid, mname, _ in MODELS:
            exists = conn.execute(
                "SELECT 1 FROM predict_records WHERE year=2026 AND qishu=? AND model_id=?",
                (q, mid),
            ).fetchone()
            if exists:
                continue
            cands = predict_candidates(mid, past)
            save_prediction(conn, 2026, q, mid, mname, cands, extra, zmap, force=True)
            added += 1
    conn.commit()
    return added


def get_latest_qishu(conn: sqlite3.Connection, year: int = 2026) -> int | None:
    row = conn.execute(
        """
        SELECT CAST(qishu AS INTEGER) AS qi FROM mark6_history
        WHERE year=? ORDER BY CAST(qishu AS INTEGER) DESC LIMIT 1
        """,
        (year,),
    ).fetchone()
    return int(row["qi"]) if row else None


def get_latest_draw_record(conn: sqlite3.Connection) -> tuple[int, int, str] | None:
    """返回 (year, qishu, draw_date) 全局最新一期。"""
    row = conn.execute(
        """
        SELECT year, CAST(qishu AS INTEGER) AS qi, draw_date
        FROM mark6_history
        ORDER BY year DESC, CAST(qishu AS INTEGER) DESC
        LIMIT 1
        """
    ).fetchone()
    if not row:
        return None
    return int(row["year"]), int(row["qi"]), str(row["draw_date"])


def delete_latest_draw(conn: sqlite3.Connection) -> tuple[int, int, str] | None:
    """删除最新一期开奖及该期预测；清理无开奖的未来期预测。返回被删期信息。"""
    latest = get_latest_draw_record(conn)
    if not latest:
        return None
    year, qishu, draw_date = latest
    conn.execute(
        "DELETE FROM mark6_history WHERE year=? AND CAST(qishu AS INTEGER)=?",
        (year, qishu),
    )
    conn.execute(
        "DELETE FROM predict_records WHERE year=? AND qishu=?",
        (year, qishu),
    )
    new_latest = get_latest_qishu(conn, year)
    if new_latest is not None:
        conn.execute(
            "DELETE FROM predict_records WHERE year=? AND qishu > ?",
            (year, new_latest),
        )
    else:
        conn.execute("DELETE FROM predict_records WHERE year=?", (year,))
    conn.commit()
    return year, qishu, draw_date


def ensure_next_period_prediction(
    conn: sqlite3.Connection, model_id: int, year: int = 2026
) -> None:
    """自动预测最新期之后的下一期并写入/更新 predict_records。"""
    latest = get_latest_qishu(conn, year)
    if latest is None:
        return
    next_q = latest + 1
    all_draws = load_all_draws(conn)
    past = past_before(all_draws, year, next_q)
    if not past:
        return
    mname = next(n for i, n, _ in MODELS if i == model_id)
    zmap = zodiac_map_for_year(conn, year)
    extra = get_draw_extra(conn, year, next_q)
    cands = predict_candidates(model_id, past)
    save_prediction(
        conn, year, next_q, model_id, mname, cands, extra, zmap, force=True
    )
    conn.commit()


def run_all_models_next(
    conn: sqlite3.Connection,
    year: int,
    qishu: int,
    parent: tk.Misc | None = None,
) -> int:
    all_draws = load_all_draws(conn)
    past = past_before(all_draws, year, qishu)
    if not past:
        return 0
    extra_next = get_draw_extra(conn, year, qishu)
    zmap = zodiac_map_for_year(conn, year)
    saved = 0
    for mid, mname, _ in MODELS:
        exists = conn.execute(
            "SELECT 1 FROM predict_records WHERE year=? AND qishu=? AND model_id=?",
            (year, qishu, mid),
        ).fetchone()
        if exists:
            if parent:
                ok = messagebox.askyesno(
                    "重新预测",
                    f"第{qishu}期 · {mname}\n已有预测记录，是否重新预测？",
                    parent=parent,
                )
            else:
                ok = False
            if not ok:
                continue
        cands = predict_candidates(mid, past)
        save_prediction(
            conn, year, qishu, mid, mname, cands, extra_next, zmap, force=True
        )
        saved += 1
    conn.commit()
    return saved


# ══════════════════════════════════════════════════════════════
# GUI
# ══════════════════════════════════════════════════════════════
class PredictApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("六合彩预测系统 v2.0")
        self.geometry("1400x680")
        self.minsize(1400, 680)

        self._ready = False
        if not DB_PATH.is_file():
            messagebox.showerror("错误", f"数据库不存在:\n{DB_PATH}")
            self.destroy()
            return

        self.conn = get_conn()
        init_db(self.conn)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=6, pady=6)

        self.tab_entry = ttk.Frame(self.notebook)
        self.notebook.add(self.tab_entry, text="录入开奖")
        self._build_tab_entry()

        self.model_tabs: dict[int, ttk.Frame] = {}
        self.model_trees: dict[int, ttk.Treeview] = {}
        self.model_stats: dict[int, dict[str, ttk.Label]] = {}
        for mid, name, desc in MODELS:
            tab = ttk.Frame(self.notebook)
            self.notebook.add(tab, text=name)
            self.model_tabs[mid] = tab
            self._build_model_tab(mid, name, desc, tab)

        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._ready = True
        added = backfill_2026(self.conn)
        self.refresh_all_tables()
        messagebox.showinfo(
            "启动完成",
            f"历史预测数据补全完成，共新增 {added} 条记录",
        )

    def _on_close(self) -> None:
        self.conn.close()
        self.destroy()

    # ── Tab0 ───────────────────────────────────────────────────
    def _build_tab_entry(self) -> None:
        f = self.tab_entry
        r1 = ttk.Frame(f)
        r1.pack(fill=tk.X, padx=16, pady=(16, 8))
        ttk.Label(r1, text="年份").pack(side=tk.LEFT)
        self.var_year = tk.StringVar(value="2026")
        ttk.Entry(r1, textvariable=self.var_year, width=8).pack(side=tk.LEFT, padx=8)
        ttk.Label(r1, text="期数").pack(side=tk.LEFT)
        self.var_qishu = tk.StringVar()
        ttk.Entry(r1, textvariable=self.var_qishu, width=10).pack(side=tk.LEFT, padx=8)
        self._prefill_qishu()

        r2 = ttk.Frame(f)
        r2.pack(fill=tk.X, padx=16, pady=8)
        ttk.Label(r2, text="开奖号码(7个，空格隔开，最后一个为特码)").pack(anchor=tk.W)
        self.var_nums = tk.StringVar()
        self.var_nums.trace_add("write", lambda *_: self._update_preview())
        ttk.Entry(r2, textvariable=self.var_nums, width=52).pack(fill=tk.X, pady=4)

        self.lbl_preview = ttk.Label(f, text="", font=("", 11), wraplength=820)
        self.lbl_preview.pack(padx=16, pady=12, anchor=tk.W)

        ttk.Button(f, text="保存开奖数据", command=self._save_draw).pack(pady=12)

        self.btn_delete_latest = tk.Button(
            f,
            text="删除最新一期开奖数据",
            command=self._delete_latest_draw,
            bg="#c62828",
            fg="white",
            activebackground="#b71c1c",
            activeforeground="white",
            relief=tk.FLAT,
            padx=12,
            pady=6,
            cursor="hand2",
        )
        self.btn_delete_latest.pack(pady=(4, 12))

        self.lbl_status = ttk.Label(f, text="", foreground="#2e7d32")
        self.lbl_status.pack()
        self._update_delete_button_state()

    def _update_delete_button_state(self) -> None:
        if not hasattr(self, "btn_delete_latest"):
            return
        if get_latest_draw_record(self.conn):
            self.btn_delete_latest.config(state=tk.NORMAL)
        else:
            self.btn_delete_latest.config(state=tk.DISABLED)

    def _confirm_delete_dialog(self, message: str) -> bool:
        dlg = tk.Toplevel(self)
        dlg.title("确认删除")
        dlg.transient(self)
        dlg.grab_set()
        dlg.resizable(False, False)
        frm = ttk.Frame(dlg, padding=20)
        frm.pack()
        ttk.Label(frm, text=message, justify=tk.LEFT, wraplength=420).pack(pady=(0, 16))
        btn_row = ttk.Frame(frm)
        btn_row.pack()
        result = {"ok": False}

        def on_ok() -> None:
            result["ok"] = True
            dlg.destroy()

        def on_cancel() -> None:
            dlg.destroy()

        tk.Button(
            btn_row,
            text="确认删除",
            command=on_ok,
            bg="#c62828",
            fg="white",
            activebackground="#b71c1c",
            padx=14,
            pady=4,
        ).pack(side=tk.LEFT, padx=6)
        ttk.Button(btn_row, text="取消", command=on_cancel).pack(side=tk.LEFT, padx=6)
        dlg.protocol("WM_DELETE_WINDOW", on_cancel)
        dlg.update_idletasks()
        x = self.winfo_x() + (self.winfo_width() - dlg.winfo_width()) // 2
        y = self.winfo_y() + (self.winfo_height() - dlg.winfo_height()) // 2
        dlg.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.wait_window(dlg)
        return result["ok"]

    def _delete_latest_draw(self) -> None:
        latest = get_latest_draw_record(self.conn)
        if not latest:
            messagebox.showinfo("提示", "没有可删除的开奖数据", parent=self)
            return
        year, qishu, draw_date = latest
        msg = (
            f"确认删除第{qishu}期（{draw_date}）的开奖数据？\n"
            f"同时将删除所有模型对该期的预测记录。\n"
            f"此操作不可恢复！"
        )
        if not self._confirm_delete_dialog(msg):
            return
        deleted = delete_latest_draw(self.conn)
        if not deleted:
            messagebox.showerror("错误", "删除失败", parent=self)
            return
        y, q, _ = deleted
        self.lbl_status.config(text=f"已删除 {y}年第{q}期开奖数据及关联预测")
        self.var_year.set(str(y))
        self._prefill_qishu()
        self.var_nums.set("")
        self._update_delete_button_state()
        self.refresh_all_tables()
        messagebox.showinfo("已删除", f"第{q}期数据已删除", parent=self)

    def _prefill_qishu(self) -> None:
        row = self.conn.execute(
            """
            SELECT CAST(qishu AS INTEGER) AS qi FROM mark6_history
            WHERE year=2026 ORDER BY CAST(qishu AS INTEGER) DESC LIMIT 1
            """
        ).fetchone()
        self.var_qishu.set(str(int(row["qi"]) + 1) if row else "1")

    def _parse_seven(self) -> tuple[int, int, list[int], int]:
        parts = self.var_nums.get().replace(",", " ").split()
        if len(parts) != 7:
            raise ValueError("请输入7个号码（空格分隔）")
        nums = [int(p) for p in parts]
        if any(n < 1 or n > 49 for n in nums):
            raise ValueError("号码须在 1–49")
        if len(set(nums)) != 7:
            raise ValueError("7个号码不能重复")
        year = int(self.var_year.get().strip())
        qishu = int(self.var_qishu.get().strip())
        mains = sorted(nums[:6])
        extra = nums[6]
        return year, qishu, mains, extra

    def _update_preview(self) -> None:
        try:
            year, qishu, mains, extra = self._parse_seven()
        except Exception:
            self.lbl_preview.config(text="正码：—\n特码：—")
            return
        zmap = zodiac_map_for_year(self.conn, year)
        self.lbl_preview.config(
            text=(
                f"正码：{' '.join(f'{n:02d}' for n in mains)}\n"
                f"特码：{extra:02d} | 生肖：{num_zodiac(extra, zmap)} | "
                f"波色：{num_wave(extra)} | 五行：{num_wuxing(extra)} | "
                f"推算日期：{draw_date_for(year, qishu)}"
            )
        )

    def _save_draw(self) -> None:
        try:
            year, qishu, mains, extra = self._parse_seven()
        except ValueError as e:
            messagebox.showerror("输入错误", str(e), parent=self)
            return

        ddate = draw_date_for(year, qishu)
        zmap = zodiac_map_for_year(self.conn, year)
        sx, wx = build_sx_wx(mains, extra, zmap)

        exists = self.conn.execute(
            "SELECT id FROM mark6_history WHERE year=? AND CAST(qishu AS INTEGER)=?",
            (year, qishu),
        ).fetchone()

        if exists:
            if not messagebox.askyesno(
                "确认更新",
                f"第{qishu}期数据已存在，是否更新？",
                parent=self,
            ):
                return
            self.conn.execute(
                """
                UPDATE mark6_history SET draw_date=?, n1=?,n2=?,n3=?,n4=?,n5=?,n6=?,
                    extra=?, shengxiao=?, wuxing=?
                WHERE year=? AND CAST(qishu AS INTEGER)=?
                """,
                (
                    ddate,
                    *mains,
                    extra,
                    sx,
                    wx,
                    year,
                    qishu,
                ),
            )
        else:
            self.conn.execute(
                """
                INSERT INTO mark6_history
                (year,qishu,draw_date,n1,n2,n3,n4,n5,n6,extra,shengxiao,wuxing)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (year, str(qishu), ddate, *mains, extra, sx, wx),
            )
        self.conn.commit()

        verified = verify_period_predictions(self.conn, year, qishu)
        nxt = qishu + 1
        predicted = run_all_models_next(self.conn, year, nxt, parent=self)

        self.lbl_status.config(
            text=f"已保存 {year}年第{qishu}期；验证 {verified} 条；"
            f"下一期({nxt})预测 {predicted} 条"
        )
        messagebox.showinfo(
            "保存成功",
            f"{year}年第{qishu}期已保存\n"
            f"验证预测 {verified} 条\n"
            f"下一期预测保存 {predicted} 条",
            parent=self,
        )
        self.var_qishu.set(str(nxt))
        self.var_nums.set("")
        self._update_delete_button_state()
        self.refresh_all_tables()

    # ── 模型 Tab ───────────────────────────────────────────────
    def _build_model_tab(
        self, model_id: int, name: str, desc: str, parent: ttk.Frame
    ) -> None:
        hdr = ttk.Label(
            parent, text=f"{name}  —  {desc}", font=("", 12, "bold")
        )
        hdr.pack(pady=(10, 6))

        body = ttk.Frame(parent)
        body.pack(fill=tk.BOTH, expand=True)

        side = ttk.Frame(body, width=220)
        side.pack_propagate(False)
        side.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 10), pady=4)

        ttk.Label(side, text="统计", font=("", 10, "bold")).pack(
            anchor=tk.W, padx=10, pady=(10, 6)
        )
        lbl_total = ttk.Label(side, text="共预测 — 期", wraplength=200)
        lbl_total.pack(anchor=tk.W, padx=10, pady=3)
        lbl_verified = ttk.Label(side, text="已验证 — 期", wraplength=200)
        lbl_verified.pack(anchor=tk.W, padx=10, pady=3)
        lbl_hits = ttk.Label(side, text="命中 — 期", wraplength=200)
        lbl_hits.pack(anchor=tk.W, padx=10, pady=3)
        lbl_rate = ttk.Label(side, text="命中率 —", wraplength=200)
        lbl_rate.pack(anchor=tk.W, padx=10, pady=3)
        ttk.Button(
            side,
            text="刷新",
            command=lambda: self.refresh_model_table(model_id),
        ).pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=12)

        table_frame = ttk.Frame(body)
        table_frame.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(10, 0), pady=4)

        cols = (
            "qishu",
            "draw_date",
            "candidates",
            "extra",
            "sx",
            "wave",
            "wx",
            "hit",
        )
        tree = ttk.Treeview(table_frame, columns=cols, show="headings", height=22)
        heads = [
            ("qishu", "期数", 55),
            ("draw_date", "开奖日期", 95),
            ("candidates", "预测25个号码", 400),
            ("extra", "实际特码", 70),
            ("sx", "生肖", 55),
            ("wave", "波色", 55),
            ("wx", "五行", 45),
            ("hit", "命中", 85),
        ]
        for c, t, w in heads:
            tree.heading(c, text=t)
            tree.column(c, width=w, anchor=tk.W)
        vsb = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tree.tag_configure(TAG_HIT, background=BG_HIT)
        tree.tag_configure(TAG_MISS, background=BG_MISS)
        tree.tag_configure(TAG_PENDING, background=BG_PENDING)
        tree.tag_configure(TAG_WAITING, background=BG_WAITING)

        tree.bind(
            "<Double-1>",
            lambda e, mid=model_id: self._on_row_double_click(mid, e),
        )

        self.model_trees[model_id] = tree
        self.model_stats[model_id] = {
            "total": lbl_total,
            "verified": lbl_verified,
            "hits": lbl_hits,
            "rate": lbl_rate,
        }

    def _on_row_double_click(self, model_id: int, event: tk.Event) -> None:
        tree = self.model_trees[model_id]
        iid = tree.identify_row(event.y)
        if not iid:
            return
        vals = tree.item(iid, "values")
        if len(vals) < 3:
            return
        text = str(vals[2])
        self.clipboard_clear()
        self.clipboard_append(text)
        messagebox.showinfo("复制", "已复制25个号码到剪切板", parent=self)

    def refresh_model_table(self, model_id: int) -> None:
        ensure_next_period_prediction(self.conn, model_id)

        tree = self.model_trees[model_id]
        for iid in tree.get_children():
            tree.delete(iid)

        rows = self.conn.execute(
            """
            SELECT pr.qishu, pr.candidates, pr.extra_actual, pr.hit,
                   pr.shengxiao_hit, pr.bose_hit, pr.wuxing_hit,
                   h.draw_date, h.shengxiao
            FROM predict_records pr
            LEFT JOIN mark6_history h
              ON h.year=pr.year AND CAST(h.qishu AS INTEGER)=pr.qishu
            WHERE pr.year=2026 AND pr.model_id=?
            """,
            (model_id,),
        ).fetchall()

        latest = get_latest_qishu(self.conn, 2026)
        next_q = (latest + 1) if latest is not None else None

        def sort_key(r: sqlite3.Row) -> tuple[int, int]:
            q = int(r["qishu"])
            waiting = r["hit"] is None and r["extra_actual"] is None
            if next_q is not None and q == next_q and waiting:
                return (0, -q)
            return (1, -q)

        rows = sorted(rows, key=sort_key)

        total = verified = hits = 0
        zmap = zodiac_map_for_year(self.conn, 2026)

        for r in rows:
            total += 1
            hit = r["hit"]
            ex = r["extra_actual"]
            waiting = hit is None and ex is None

            if not waiting and hit is not None:
                verified += 1
                if hit == 1:
                    hits += 1

            if waiting:
                tag, hit_txt = TAG_WAITING, "等待开奖"
                ex_txt = "未开奖"
                sx_txt = wv_txt = wx_txt = "-"
            elif hit == 1:
                tag, hit_txt = TAG_HIT, "✓命中"
                ex_txt = f"{ex:02d}"
                sx_txt = fmt_label(num_zodiac(ex, zmap))
                wv_txt = wave_display(ex)
                wx_txt = fmt_label(num_wuxing(ex))
            elif hit == 0:
                tag, hit_txt = TAG_MISS, "✗未中"
                ex_txt = f"{ex:02d}"
                sx_txt = fmt_label(num_zodiac(ex, zmap))
                wv_txt = wave_display(ex)
                wx_txt = fmt_label(num_wuxing(ex))
            else:
                tag, hit_txt = TAG_PENDING, "待验证"
                ex_txt = f"{ex:02d}" if ex is not None else "—"
                if ex is not None:
                    sx_txt = fmt_label(num_zodiac(ex, zmap))
                    wv_txt = wave_display(ex)
                    wx_txt = fmt_label(num_wuxing(ex))
                else:
                    sx_txt = wv_txt = wx_txt = "-"

            ddate = r["draw_date"] or draw_date_for(2026, int(r["qishu"]))

            tree.insert(
                "",
                tk.END,
                values=(
                    r["qishu"],
                    ddate,
                    r["candidates"],
                    ex_txt,
                    sx_txt,
                    wv_txt,
                    wx_txt,
                    hit_txt,
                ),
                tags=(tag,),
            )

        rate = f"{100.0 * hits / verified:.2f}%" if verified else "N/A"
        stats = self.model_stats[model_id]
        stats["total"].config(text=f"共预测 {total} 期")
        stats["verified"].config(text=f"已验证 {verified} 期")
        stats["hits"].config(text=f"命中 {hits} 期")
        stats["rate"].config(text=f"命中率 {rate}")

    def refresh_all_tables(self) -> None:
        for mid, _, _ in MODELS:
            self.refresh_model_table(mid)


def main() -> int:
    if not DB_PATH.is_file():
        print(f"数据库不存在: {DB_PATH}", file=sys.stderr)
        return 1
    app = PredictApp()
    if not getattr(app, "_ready", False):
        return 1
    try:
        app.mainloop()
    except tk.TclError:
        print("无法启动 GUI（Tcl/Tk 未正确安装）", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
