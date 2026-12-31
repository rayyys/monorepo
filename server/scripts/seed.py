"""生成 AskData 演示数据（SQLite：server/data/app.db）。

用法（在 server 目录下）：
    .venv/Scripts/python scripts/seed.py

- 随机种子固定 42，结果可复现
- 可重复执行：先 DROP TABLE IF EXISTS 再重建
- 表：cities(30) / customers(20) / orders(200)
"""
from __future__ import annotations

import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app import db  # noqa: E402

SEED = 42
ORDER_COUNT = 200
ORDER_START = date(2026, 1, 1)
ORDER_END = date(2026, 12, 30)

# 30 个城市：按大区分组（华东 10 / 华南 5 / 华北 4 / 华中 3 / 西南 4 / 西北 2 / 东北 2）
CITIES: list[tuple[str, str]] = [
    ("上海", "华东"), ("杭州", "华东"), ("南京", "华东"), ("苏州", "华东"), ("宁波", "华东"),
    ("合肥", "华东"), ("无锡", "华东"), ("厦门", "华东"), ("福州", "华东"), ("青岛", "华东"),
    ("广州", "华南"), ("深圳", "华南"), ("东莞", "华南"), ("佛山", "华南"), ("南宁", "华南"),
    ("北京", "华北"), ("天津", "华北"), ("石家庄", "华北"), ("太原", "华北"),
    ("武汉", "华中"), ("长沙", "华中"), ("郑州", "华中"),
    ("成都", "西南"), ("重庆", "西南"), ("昆明", "西南"), ("贵阳", "西南"),
    ("西安", "西北"), ("兰州", "西北"),
    ("沈阳", "东北"), ("大连", "东北"),
]

# 20 个中文公司名
CUSTOMER_NAMES: list[str] = [
    "华辰物流", "鼎盛供应链", "恒通货运", "远航国际物流", "鑫达运输",
    "顺捷物流", "昌隆供应链", "宏图货运", "中瑞物流", "联诚运输",
    "嘉禾供应链", "博远物流", "瑞丰货运", "天顺运输", "安泰物流",
    "德盛迅达", "锦程供应链", "汇通物流", "万象货运", "凯旋运输",
]

REGIONS_7: list[str] = ["华东", "华南", "华北", "华中", "西南", "西北", "东北"]

CARGOS: list[str] = ["服装", "家电", "日用品", "食品", "五金", "建材", "图书", "3C数码"]

# 目的城市权重：让杭州/上海/广州/深圳/北京等枢纽城市单量更多，演示数据更有层次
CITY_DEST_WEIGHTS: dict[str, int] = {
    "杭州": 10, "上海": 9, "广州": 7, "深圳": 7, "北京": 7, "成都": 6,
    "武汉": 5, "西安": 4, "南京": 4, "苏州": 4,
    "重庆": 3, "青岛": 3, "长沙": 3, "郑州": 3, "天津": 3, "厦门": 3, "宁波": 3, "合肥": 3,
}

DDL: list[str] = [
    "DROP TABLE IF EXISTS orders",
    "DROP TABLE IF EXISTS customers",
    "DROP TABLE IF EXISTS cities",
    """CREATE TABLE cities (
        city TEXT PRIMARY KEY,
        region TEXT NOT NULL
    )""",
    """CREATE TABLE customers (
        customer_id TEXT PRIMARY KEY,
        customer_name TEXT NOT NULL,
        region TEXT NOT NULL,
        level TEXT NOT NULL
    )""",
    """CREATE TABLE orders (
        order_id TEXT PRIMARY KEY,
        order_date TEXT NOT NULL,
        customer_id TEXT NOT NULL,
        origin_city TEXT NOT NULL,
        dest_city TEXT NOT NULL,
        cargo TEXT NOT NULL,
        weight_kg REAL NOT NULL,
        is_carpool INTEGER NOT NULL,
        freight REAL NOT NULL,
        status TEXT NOT NULL
    )""",
]

INDEXES: list[str] = [
    "CREATE INDEX idx_orders_dest_city ON orders(dest_city)",
    "CREATE INDEX idx_orders_order_date ON orders(order_date)",
    "CREATE INDEX idx_orders_customer_id ON orders(customer_id)",
]


def build_rows() -> tuple[list[tuple], list[tuple], list[tuple]]:
    rng = random.Random(SEED)

    # ---------- cities ----------
    city_rows = list(CITIES)
    city_names = [c for c, _ in city_rows]

    # ---------- customers ----------
    # 前 7 个客户保证 7 个大区各至少 1 个，其余按大区城市数量权重随机
    first7 = REGIONS_7[:]
    rng.shuffle(first7)
    rest = rng.choices(REGIONS_7, weights=[10, 5, 4, 3, 4, 2, 2], k=len(CUSTOMER_NAMES) - len(first7))
    customer_regions = first7 + rest
    levels = rng.choices(["A", "B", "C"], weights=[3, 4, 3], k=len(CUSTOMER_NAMES))
    customer_rows = [
        (f"C{i:03d}", name, customer_regions[i - 1], levels[i - 1])
        for i, name in enumerate(CUSTOMER_NAMES, start=1)
    ]

    # ---------- orders ----------
    span_days = (ORDER_END - ORDER_START).days
    dates = sorted(ORDER_START + timedelta(days=rng.randint(0, span_days)) for _ in range(ORDER_COUNT))
    dest_weights = [CITY_DEST_WEIGHTS.get(c, 2) for c in city_names]

    order_rows: list[tuple] = []
    for idx, order_date in enumerate(dates, start=1):
        order_id = f"SH-2026-{idx:04d}"
        customer_id = customer_rows[rng.randrange(len(customer_rows))][0]
        origin = city_names[rng.randrange(len(city_names))]
        dest = rng.choices(city_names, weights=dest_weights)[0]
        while dest == origin:  # 发货城市与收货城市必须不同
            dest = rng.choices(city_names, weights=dest_weights)[0]
        cargo = CARGOS[rng.randrange(len(CARGOS))]
        weight_kg = round(rng.uniform(5, 800), 1)
        is_carpool = 1 if rng.random() < 0.35 else 0
        distance_factor = rng.uniform(0.5, 1.25)  # 随机距离系数
        freight = 35 + weight_kg * distance_factor + rng.uniform(20, 350)
        freight = round(min(1500.0, max(50.0, freight)), 2)
        status = rng.choices(["completed", "pending", "cancelled"], weights=[78, 12, 10])[0]
        order_rows.append(
            (
                order_id,
                order_date.isoformat(),
                customer_id,
                origin,
                dest,
                cargo,
                weight_kg,
                is_carpool,
                freight,
                status,
            )
        )

    return city_rows, customer_rows, order_rows


def main() -> None:
    db.DATA_DIR.mkdir(parents=True, exist_ok=True)
    city_rows, customer_rows, order_rows = build_rows()

    conn = sqlite3.connect(str(db.DB_PATH))
    try:
        cur = conn.cursor()
        for stmt in DDL:
            cur.execute(stmt)
        cur.executemany("INSERT INTO cities (city, region) VALUES (?, ?)", city_rows)
        cur.executemany(
            "INSERT INTO customers (customer_id, customer_name, region, level) VALUES (?, ?, ?, ?)",
            customer_rows,
        )
        cur.executemany(
            "INSERT INTO orders (order_id, order_date, customer_id, origin_city, dest_city, "
            "cargo, weight_kg, is_carpool, freight, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            order_rows,
        )
        for stmt in INDEXES:
            cur.execute(stmt)
        conn.commit()

        print(f"数据库：{db.DB_PATH}（随机种子 {SEED}，可重复执行）")
        for table, label in db.DATASETS:
            n = cur.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"  {table:<10} {label}  {n} 行")

        row = cur.execute(
            "SELECT MIN(order_date), MAX(order_date), ROUND(AVG(is_carpool), 3), "
            "SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) FROM orders"
        ).fetchone()
        print(f"  order_date 范围：{row[0]} ~ {row[1]}")
        print(f"  拼车占比：{row[2]:.1%}；completed 订单：{row[3]} 单")
        top_dest = cur.execute(
            "SELECT dest_city, COUNT(*) FROM orders GROUP BY dest_city ORDER BY COUNT(*) DESC LIMIT 3"
        ).fetchall()
        print("  目的城市 Top3：" + "、".join(f"{c}({n})" for c, n in top_dest))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
