"""数据库路径与只读连接。

DB_PATH 一律用基于本文件的绝对路径，避免「相对 cwd 会飘」的坑。
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = SERVER_DIR / "data"
DB_PATH = (DATA_DIR / "app.db").resolve()

# 对外暴露的数据集清单：(表名, 中文名)，顺序与 docs/api.md 一致
DATASETS: list[tuple[str, str]] = [
    ("orders", "订单表"),
    ("customers", "客户表"),
    ("cities", "城市表"),
]


def ro_uri(path: Path | str | None = None) -> str:
    """只读 SQLite URI，如 file:///D:/26dtf/wb/server/data/app.db?mode=ro。"""
    target = Path(path) if path is not None else DB_PATH
    return f"{target.resolve().as_uri()}?mode=ro"


def connect_ro(path: Path | str | None = None) -> sqlite3.Connection:
    """打开只读连接（?mode=ro，uri=True）：任何写操作都会被 SQLite 拒绝。"""
    return sqlite3.connect(ro_uri(path), uri=True)


def list_datasets() -> list[dict]:
    """实时统计每张表的行数与字段（供 /api/datasets 与 MCP list_tables 复用）。"""
    if not DB_PATH.is_file():
        return [{"table": t, "label": l, "rows": 0, "columns": []} for t, l in DATASETS]
    conn = connect_ro()
    try:
        result: list[dict] = []
        for table, label in DATASETS:
            columns = [row[1] for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()]
            try:
                rows = int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
            except sqlite3.Error:
                rows = 0
            result.append({"table": table, "label": label, "rows": rows, "columns": columns})
        return result
    finally:
        conn.close()
