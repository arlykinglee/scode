#!/usr/bin/env python3
"""
Import Mark Six JSON dumps (2021.txt–2026.txt) into SQLite mark6_history.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "mark6.db"
YEAR_FILES = [DATA_DIR / f"{y}.txt" for y in range(2021, 2027)]

DDL = """
CREATE TABLE IF NOT EXISTS mark6_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    year INTEGER NOT NULL,
    qishu TEXT NOT NULL,
    draw_date TEXT NOT NULL,
    n1 INTEGER NOT NULL,
    n2 INTEGER NOT NULL,
    n3 INTEGER NOT NULL,
    n4 INTEGER NOT NULL,
    n5 INTEGER NOT NULL,
    n6 INTEGER NOT NULL,
    extra INTEGER NOT NULL,
    shengxiao TEXT,
    wuxing TEXT,
    UNIQUE(year, qishu)
);
"""


def parse_nums(num_str: str) -> tuple[list[int], int]:
    parts = [p.strip() for p in num_str.split(",") if p.strip()]
    if len(parts) != 7:
        raise ValueError(f"num must have 7 integers, got {len(parts)}: {num_str!r}")
    ints = [int(p, 10) for p in parts]
    main = sorted(ints[:6])
    extra = ints[6]
    return main, extra


def load_file(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    obj = json.loads(text)
    rows = obj.get("data")
    if not isinstance(rows, list):
        raise ValueError(f"{path}: missing or invalid 'data' array")
    return rows


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    missing = [p for p in YEAR_FILES if not p.is_file()]
    if missing:
        print("缺少文件:", file=sys.stderr)
        for p in missing:
            print(f"  {p}", file=sys.stderr)
        return 1

    DATA_DIR.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DB_PATH)
    try:
        conn.execute(DDL)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_mark6_draw_date ON mark6_history(draw_date);"
        )

        inserted = 0
        skipped = 0
        sql = """
            INSERT OR IGNORE INTO mark6_history
            (year, qishu, draw_date, n1, n2, n3, n4, n5, n6, extra, shengxiao, wuxing)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """

        for path in YEAR_FILES:
            for item in load_file(path):
                year = int(item["year"])
                qishu = str(item["qishu"]).strip()
                draw_date = str(item["date"]).strip()
                main, extra = parse_nums(str(item["num"]))
                sx = item.get("shengxiao")
                wx = item.get("wuxing")
                if sx is not None:
                    sx = str(sx)
                if wx is not None:
                    wx = str(wx)

                cur = conn.execute(
                    sql,
                    (
                        year,
                        qishu,
                        draw_date,
                        main[0],
                        main[1],
                        main[2],
                        main[3],
                        main[4],
                        main[5],
                        extra,
                        sx,
                        wx,
                    ),
                )
                if cur.rowcount == 1:
                    inserted += 1
                else:
                    skipped += 1

        conn.commit()

        total = conn.execute("SELECT COUNT(*) FROM mark6_history").fetchone()[0]
        print(f"数据库: {DB_PATH}")
        print(f"本次新插入: {inserted} 条")
        print(f"本次跳过(已存在): {skipped} 条")
        print(f"mark6_history 表总记录数: {total}")
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
