"""sql_guard 单测：清洗、校验（单语句 / SELECT|WITH / 禁词 / LIMIT）、只读执行、超时。"""
from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parents[1]
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

from app import db, sql_guard  # noqa: E402


# ---------------------------------------------------------------------------
# clean_sql
# ---------------------------------------------------------------------------
def test_clean_sql_strips_code_fence():
    raw = "```sql\nSELECT 1\n```"
    assert sql_guard.clean_sql(raw) == "SELECT 1"


def test_clean_sql_strips_fence_without_language_and_trailing_semicolons():
    assert sql_guard.clean_sql("```\nSELECT 1;\n```") == "SELECT 1"
    assert sql_guard.clean_sql("  SELECT 1 ;;  ") == "SELECT 1"
    assert sql_guard.clean_sql("SELECT 1;") == "SELECT 1"


def test_clean_sql_extracts_fenced_block_from_prose():
    raw = "这是查询：\n```sql\nSELECT 2\n```\n希望有帮助"
    assert sql_guard.clean_sql(raw) == "SELECT 2"


def test_clean_sql_empty_inputs():
    assert sql_guard.clean_sql("") == ""
    assert sql_guard.clean_sql(None) == ""
    assert sql_guard.clean_sql("   \n ") == ""


# ---------------------------------------------------------------------------
# validate_sql：通过的情况
# ---------------------------------------------------------------------------
def test_validate_select_appends_limit_200():
    sql, err = sql_guard.validate_sql("SELECT * FROM orders")
    assert err is None
    assert sql == "SELECT * FROM orders LIMIT 200"


def test_validate_keeps_existing_top_level_limit():
    sql, err = sql_guard.validate_sql("SELECT * FROM orders ORDER BY freight DESC LIMIT 10")
    assert err is None
    assert sql == "SELECT * FROM orders ORDER BY freight DESC LIMIT 10"
    assert sql.lower().count("limit") == 1


def test_validate_keeps_existing_limit_after_fence_and_semicolon():
    sql, err = sql_guard.validate_sql("```sql\nSELECT city FROM cities LIMIT 3;\n```")
    assert err is None
    assert sql == "SELECT city FROM cities LIMIT 3"


def test_validate_with_query_allowed():
    sql, err = sql_guard.validate_sql(
        "WITH t AS (SELECT dest_city AS city, COUNT(*) AS c FROM orders GROUP BY dest_city) "
        "SELECT city FROM t ORDER BY c DESC LIMIT 5"
    )
    assert err is None
    assert sql.endswith("LIMIT 5")


def test_validate_with_query_without_limit_gets_limit_200():
    sql, err = sql_guard.validate_sql("WITH t AS (SELECT 1 AS x) SELECT * FROM t")
    assert err is None
    assert sql == "WITH t AS (SELECT 1 AS x) SELECT * FROM t LIMIT 200"


def test_validate_limit_only_inside_subquery_gets_outer_limit():
    sql, err = sql_guard.validate_sql("SELECT * FROM (SELECT * FROM orders LIMIT 3)")
    assert err is None
    assert sql == "SELECT * FROM (SELECT * FROM orders LIMIT 3) LIMIT 200"


def test_validate_limit_inside_string_is_not_top_level():
    sql, err = sql_guard.validate_sql("SELECT 'limit 5' AS note FROM orders")
    assert err is None
    assert sql.endswith("LIMIT 200")


def test_validate_comment_is_removed_before_checks():
    sql, err = sql_guard.validate_sql("/* drop table orders; */ SELECT 1 -- delete from orders\n")
    assert err is None
    assert sql == "SELECT 1 LIMIT 200"


def test_validate_semicolon_inside_string_literal_is_allowed():
    sql, err = sql_guard.validate_sql("SELECT ';' AS sep, 'a;b' AS txt FROM cities LIMIT 1")
    assert err is None
    assert sql == "SELECT ';' AS sep, 'a;b' AS txt FROM cities LIMIT 1"


def test_validate_forbidden_word_inside_string_literal_is_allowed():
    sql, err = sql_guard.validate_sql("SELECT * FROM orders WHERE cargo = 'drop table' LIMIT 5")
    assert err is None
    assert sql == "SELECT * FROM orders WHERE cargo = 'drop table' LIMIT 5"


def test_validate_chinese_alias_and_strings_ok():
    sql, err = sql_guard.validate_sql(
        'SELECT dest_city AS "城市", COUNT(*) AS "订单数" FROM orders GROUP BY dest_city LIMIT 5'
    )
    assert err is None
    assert sql.startswith('SELECT dest_city AS "城市"')


# ---------------------------------------------------------------------------
# validate_sql：拒绝的情况
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad_sql",
    [
        "DROP TABLE orders",
        "DELETE FROM orders",
        "UPDATE orders SET freight = 0",
        "INSERT INTO cities VALUES ('x', 'y')",
        "ALTER TABLE orders ADD COLUMN x TEXT",
        "CREATE TABLE x (a TEXT)",
        "PRAGMA table_info(orders)",
        "ATTACH DATABASE 'x.db' AS x",
        "DETACH DATABASE x",
        "VACUUM",
        "REINDEX",
        "SELECT load_extension('evil')",
        "SELECT replace(cargo, 'a', 'b') FROM orders",
        "EXPLAIN SELECT 1",
        "VALUES (1, 2)",
    ],
)
def test_validate_rejects_dangerous_or_non_select(bad_sql):
    sql, err = sql_guard.validate_sql(bad_sql)
    assert err is not None, f"应当拒绝: {bad_sql}"
    assert err  # 有中文原因


@pytest.mark.parametrize("word", sql_guard.FORBIDDEN_WORDS)
def test_validate_rejects_every_forbidden_word(word):
    sql, err = sql_guard.validate_sql(f"SELECT {word} FROM orders")
    assert err is not None
    assert word.upper() in err or "禁止" in err


@pytest.mark.parametrize(
    "bad_sql",
    [
        "SELECT 1; SELECT 2",
        "SELECT * FROM orders; DROP TABLE orders",
        "SELECT 1;DROP TABLE orders;",
        "SELECT 1; -- c\nDELETE FROM orders",
    ],
)
def test_validate_rejects_multiple_statements(bad_sql):
    sql, err = sql_guard.validate_sql(bad_sql)
    assert err is not None
    assert "单条" in err


def test_validate_rejects_empty():
    for empty in ["", "   ", "```sql\n```", "-- only comment"]:
        _, err = sql_guard.validate_sql(empty)
        assert err is not None


def test_validate_allows_superficially_similar_identifiers():
    # 整词匹配：order_date / customer_id / updated_at 之类不应被误杀
    sql, err = sql_guard.validate_sql(
        "SELECT order_id, order_date, customer_id, dest_city, created_at, updated_by, deleted_flag "
        "FROM orders LIMIT 5"
    )
    assert err is None
    assert sql.endswith("LIMIT 5")


# ---------------------------------------------------------------------------
# run_query：只读执行
# ---------------------------------------------------------------------------
@pytest.fixture()
def temp_db(tmp_path, monkeypatch):
    """临时 SQLite 库 + 把 db.DB_PATH 指过去。"""
    path = tmp_path / "temp.db"
    conn = sqlite3.connect(str(path))
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT, score REAL, payload BLOB)")
    conn.executemany(
        "INSERT INTO t (id, name, score, payload) VALUES (?, ?, ?, ?)",
        [
            (1, "a", 1.5, b"xy"),
            (2, "b", None, None),
            (3, "c", 2.0, b"\xff\xfe"),
        ],
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(db, "DB_PATH", path.resolve())
    return path


def test_run_query_returns_columns_and_json_safe_rows(temp_db):
    columns, rows, err = sql_guard.run_query("SELECT id, name, score, payload FROM t ORDER BY id")
    assert err is None
    assert columns == ["id", "name", "score", "payload"]
    assert rows == [
        [1, "a", 1.5, "xy"],
        [2, "b", None, None],
        [3, "c", 2.0, "\ufffd\ufffd"],
    ]
    # 只包含 JSON 安全类型
    for row in rows:
        for v in row:
            assert v is None or isinstance(v, (str, int, float))


def test_run_query_empty_result_keeps_columns(temp_db):
    columns, rows, err = sql_guard.run_query("SELECT id, name FROM t WHERE id > 100")
    assert err is None
    assert columns == ["id", "name"]
    assert rows == []


def test_run_query_is_readonly(temp_db):
    for write_sql in ["DELETE FROM t", "UPDATE t SET name = 'x'", "DROP TABLE t", "INSERT INTO t (id) VALUES (9)"]:
        columns, rows, err = sql_guard.run_query(write_sql)
        assert err is not None, f"只读连接应当拒绝写操作: {write_sql}"
        assert rows == [] and columns == []

    # 原数据未被破坏
    _, rows, err = sql_guard.run_query("SELECT COUNT(*) FROM t")
    assert err is None and rows == [[3]]


def test_run_query_syntax_error_returns_message(temp_db):
    columns, rows, err = sql_guard.run_query("SELECT no_such_column FROM t")
    assert err is not None
    assert "SQL 执行出错" in err
    assert columns == [] and rows == []


def test_run_query_missing_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", (tmp_path / "nope.db").resolve())
    columns, rows, err = sql_guard.run_query("SELECT 1")
    assert err is not None
    assert "数据库" in err
    assert columns == [] and rows == []


def test_run_query_busy_timeout_interrupts(temp_db):
    slow_sql = (
        "WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM c WHERE x < 100000000) "
        "SELECT COUNT(*) FROM c"
    )
    columns, rows, err = sql_guard.run_query(slow_sql, timeout_seconds=0.1)
    assert err is not None
    assert "超时" in err
    assert rows == []


def test_validate_then_run_on_temp_db(temp_db):
    sql, err = sql_guard.validate_sql("SELECT name, score FROM t ORDER BY id")
    assert err is None
    assert sql.endswith("LIMIT 200")
    columns, rows, qerr = sql_guard.run_query(sql)
    assert qerr is None
    assert columns == ["name", "score"]
    assert len(rows) == 3
