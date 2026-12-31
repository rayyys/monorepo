"""SQL 安全校验与只读执行（docs/plan.md 第 6 节）。

规则：
- 去掉注释后只允许单条语句（中间不能有 `;`）
- 必须以 SELECT 或 WITH 开头（忽略大小写）
- 禁词（整词、忽略大小写）：insert update delete drop alter create attach
  detach pragma replace vacuum reindex load_extension
- 无顶层 LIMIT 时自动追加 LIMIT 200；已有顶层 LIMIT 则保留
- 执行：只读连接（?mode=ro）+ 5 秒超时（progress handler 返回 1 中断）

说明：禁词 / 分号 / 开头 / LIMIT 的判断都在「遮罩后的 SQL」上做——字符串字面量
和双引号 / 反引号标识符里的内容会被替换成空格，所以 `WHERE cargo = 'delete'`
不会误杀；注释会被去掉，所以 `SELECT 1 -- drop table` 也不会误杀。
"""
from __future__ import annotations

import math
import re
import sqlite3
import time

from . import db

MAX_ROWS = 200
TIMEOUT_SECONDS = 5.0

FORBIDDEN_WORDS: tuple[str, ...] = (
    "insert",
    "update",
    "delete",
    "drop",
    "alter",
    "create",
    "attach",
    "detach",
    "pragma",
    "replace",
    "vacuum",
    "reindex",
    "load_extension",
)

_FORBIDDEN_RE = re.compile(r"\b(" + "|".join(FORBIDDEN_WORDS) + r")\b", re.IGNORECASE | re.ASCII)
_START_RE = re.compile(r"^\s*(select|with)\b", re.IGNORECASE | re.ASCII)
_FENCE_NL_RE = re.compile(r"```[ \t]*(?:sql|sqlite)?[ \t]*\r?\n(.*?)```", re.DOTALL | re.IGNORECASE)
_FENCE_INLINE_RE = re.compile(r"```[ \t]*(?:sql|sqlite)[ \t]+(.*?)```", re.DOTALL | re.IGNORECASE)


# ---------------------------------------------------------------------------
# 文本清洗
# ---------------------------------------------------------------------------
def clean_sql(sql: str) -> str:
    """去掉 ```sql 围栏、前后空白、末尾分号。"""
    if sql is None:
        return ""
    text = str(sql).strip()
    if not text:
        return ""
    m = _FENCE_NL_RE.search(text) or _FENCE_INLINE_RE.search(text)
    if m:
        text = m.group(1).strip()
    else:
        # 只有开围栏没有闭围栏（模型输出被截断）时的兜底
        text = re.sub(r"^```[a-zA-Z0-9_-]*[ \t]*\r?\n?", "", text).strip()
        if text.endswith("```"):
            text = text[:-3].strip()
    while text.endswith(";"):
        text = text[:-1].rstrip()
    return text.strip()


def _strip_comments(sql: str) -> str:
    """去掉 `-- 行注释` 与 `/* 块注释 */`，保留字符串字面量里的内容。"""
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"', "`"):
            j = i + 1
            while j < n:
                if sql[j] == ch:
                    if ch != "`" and j + 1 < n and sql[j + 1] == ch:
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            out.append(sql[i:j])
            i = j
        elif ch == "-" and i + 1 < n and sql[i + 1] == "-":
            j = sql.find("\n", i)
            if j == -1:
                i = n
            else:
                out.append(" ")  # 用空格代替注释，保留换行
                i = j
        elif ch == "/" and i + 1 < n and sql[i + 1] == "*":
            j = sql.find("*/", i + 2)
            out.append(" ")
            i = n if j == -1 else j + 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _mask_strings(sql: str) -> str:
    """把字符串字面量 / 引号标识符的内容替换成空格（长度、引号、换行保持不变）。"""
    chars = list(sql)
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch in ("'", '"', "`"):
            j = i + 1
            closed = False
            while j < n:
                if sql[j] == ch:
                    if ch != "`" and j + 1 < n and sql[j + 1] == ch:
                        chars[j] = " "
                        chars[j + 1] = " "
                        j += 2
                        continue
                    closed = True
                    break
                if sql[j] != "\n":
                    chars[j] = " "
                j += 1
            i = j + 1 if closed else n
        else:
            i += 1
    return "".join(chars)


def _has_top_level_limit(masked: str) -> bool:
    """是否已有顶层（括号外）的 LIMIT。"""
    depth = 0
    for m in re.finditer(r"[()]|\blimit\b", masked, re.IGNORECASE | re.ASCII):
        tok = m.group(0)
        if tok == "(":
            depth += 1
        elif tok == ")":
            depth = max(0, depth - 1)
        elif depth == 0:
            return True
    return False


# ---------------------------------------------------------------------------
# 校验
# ---------------------------------------------------------------------------
def validate_sql(sql: str) -> tuple[str, str | None]:
    """校验 SQL。

    返回 (sql, error)：
    - 通过：sql 为「去注释 + 必要时补 LIMIT 200」后的可执行 SQL，error 为 None
    - 不通过：sql 为清洗后的 SQL，error 为人话原因
    """
    cleaned = clean_sql(sql)
    if not cleaned:
        return "", "SQL 为空"

    code = _strip_comments(cleaned).strip()
    while code.endswith(";"):
        code = code[:-1].rstrip()
    if not code:
        return "", "SQL 为空（去掉注释后没有内容）"

    masked = _mask_strings(code)

    if ";" in masked:
        return code, "只允许单条 SQL 语句（不能在语句中间出现分号）"

    if not _START_RE.match(masked):
        return code, "只允许 SELECT 或 WITH 开头的查询语句"

    bad = _FORBIDDEN_RE.search(masked)
    if bad:
        word = bad.group(1).upper()
        return code, f"SQL 包含禁止的关键字 {word}（只允许只读查询）"

    if not _has_top_level_limit(masked):
        code = f"{code} LIMIT {MAX_ROWS}"

    return code, None


# ---------------------------------------------------------------------------
# 执行
# ---------------------------------------------------------------------------
def _json_safe(value):
    """把 SQLite 返回的值转成 JSON 安全的值（str / int / float / None）。"""
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (bytes, bytearray, memoryview)):
        return bytes(value).decode("utf-8", errors="replace")
    return str(value)


def run_query(
    sql: str,
    timeout_seconds: float = TIMEOUT_SECONDS,
    max_rows: int | None = None,
) -> tuple[list[str], list[list], str | None]:
    """在只读连接上执行 SQL，返回 (columns, rows, error)。

    - 只读：`?mode=ro`，写操作会被 SQLite 直接拒绝
    - 超时：progress handler 每 1000 条 VM 指令检查一次，超时返回 1 中断查询
    - rows：list[list]，值已转成 JSON 安全类型（None / int / float / str）
    """
    conn: sqlite3.Connection | None = None
    try:
        conn = db.connect_ro()
        deadline = time.monotonic() + max(0.05, float(timeout_seconds))

        def _progress() -> int:
            return 1 if time.monotonic() > deadline else 0

        conn.set_progress_handler(_progress, 1000)
        cursor = conn.execute(sql)
        columns = [d[0] for d in cursor.description] if cursor.description else []
        raw_rows = cursor.fetchmany(max_rows) if max_rows else cursor.fetchall()
        rows = [[_json_safe(v) for v in row] for row in raw_rows]
        return columns, rows, None
    except sqlite3.OperationalError as exc:
        msg = str(exc)
        low = msg.lower()
        if "interrupted" in low:
            return [], [], f"查询超时（超过 {timeout_seconds:g} 秒），已被中断，请缩小查询范围。"
        if "readonly" in low or "read-only" in low or "attempt to write" in low:
            return [], [], "只允许只读查询：数据库连接是只读的，写操作已被拒绝。"
        if "unable to open database file" in low:
            return [], [], "数据库文件不存在或无法打开，请先运行 scripts/seed.py 初始化演示数据。"
        return [], [], f"SQL 执行出错：{msg}"
    except sqlite3.Error as exc:
        return [], [], f"SQL 执行出错：{exc}"
    except Exception as exc:  # 兜底：任何意外都转成人话 error，不往上抛
        return [], [], f"SQL 执行出错：{exc}"
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
