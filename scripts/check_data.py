#!/usr/bin/env python3
"""
Inspect mark6_history in data/mark6.db: counts, samples, nulls, valid ranges.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "mark6.db"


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
    conn.row_factory = sqlite3.Row
    try:
        # 1. 按年份统计期数
        print("=" * 60)
        print("1. 按年份统计期数")
        print("-" * 60)
        rows = conn.execute(
            """
            SELECT year, COUNT(*) AS cnt
            FROM mark6_history
            GROUP BY year
            ORDER BY year
            """
        ).fetchall()
        total = 0
        for r in rows:
            print(f"  {r['year']}: {r['cnt']} 期")
            total += r["cnt"]
        print(f"  合计: {total} 期")

        cols = "year, qishu, draw_date, n1, n2, n3, n4, n5, n6, extra"

        # 2. 最新 5 条 / 最早 5 条（按开奖日期）
        print("\n" + "=" * 60)
        print("2. 最新 5 条记录（按 draw_date 降序）")
        print("-" * 60)
        latest = conn.execute(
            f"""
            SELECT {cols}
            FROM mark6_history
            ORDER BY draw_date DESC, year DESC, CAST(qishu AS INTEGER) DESC
            LIMIT 5
            """
        ).fetchall()
        for r in latest:
            print(dict(r))

        print("\n最早 5 条记录（按 draw_date 升序）")
        print("-" * 60)
        earliest = conn.execute(
            f"""
            SELECT {cols}
            FROM mark6_history
            ORDER BY draw_date ASC, year ASC, CAST(qishu AS INTEGER) ASC
            LIMIT 5
            """
        ).fetchall()
        for r in earliest:
            print(dict(r))

        # 3. 号码字段为空（NULL）
        print("\n" + "=" * 60)
        print("3. 脏数据：n1–n6 或 extra 为 NULL")
        print("-" * 60)
        bad_null = conn.execute(
            """
            SELECT COUNT(*) FROM mark6_history
            WHERE n1 IS NULL OR n2 IS NULL OR n3 IS NULL OR n4 IS NULL
               OR n5 IS NULL OR n6 IS NULL OR extra IS NULL
            """
        ).fetchone()[0]
        print(f"  NULL 行数: {bad_null}")
        if bad_null:
            sample = conn.execute(
                """
                SELECT id, year, qishu, draw_date, n1, n2, n3, n4, n5, n6, extra
                FROM mark6_history
                WHERE n1 IS NULL OR n2 IS NULL OR n3 IS NULL OR n4 IS NULL
                   OR n5 IS NULL OR n6 IS NULL OR extra IS NULL
                LIMIT 10
                """
            ).fetchall()
            for r in sample:
                print(dict(r))

        # 4. 号码范围 1–49
        print("\n" + "=" * 60)
        print("4. 号码范围检查（须在 1–49，含边界）")
        print("-" * 60)
        bad_range = conn.execute(
            """
            SELECT COUNT(*) FROM mark6_history
            WHERE NOT (
                n1 BETWEEN 1 AND 49 AND n2 BETWEEN 1 AND 49 AND n3 BETWEEN 1 AND 49
                AND n4 BETWEEN 1 AND 49 AND n5 BETWEEN 1 AND 49 AND n6 BETWEEN 1 AND 49
                AND extra BETWEEN 1 AND 49
            )
            """
        ).fetchone()[0]
        print(f"  超出范围或异常行数: {bad_range}")
        if bad_range:
            sample = conn.execute(
                """
                SELECT id, year, qishu, draw_date, n1, n2, n3, n4, n5, n6, extra
                FROM mark6_history
                WHERE NOT (
                    n1 BETWEEN 1 AND 49 AND n2 BETWEEN 1 AND 49 AND n3 BETWEEN 1 AND 49
                    AND n4 BETWEEN 1 AND 49 AND n5 BETWEEN 1 AND 49 AND n6 BETWEEN 1 AND 49
                    AND extra BETWEEN 1 AND 49
                )
                LIMIT 10
                """
            ).fetchall()
            for r in sample:
                print(dict(r))

        print("\n检查完成。")
    finally:
        conn.close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
