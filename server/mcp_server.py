"""AskData MCP 服务（可选，P6）。

把本地数据能力通过 MCP 暴露给 Claude Desktop / Cursor 等客户端：
- list_tables()      列出三张表、行数、字段
- run_sql(sql)       只读 SQL 校验后执行（最多 200 行）
- ask_data(question) 复用后端完整链路：问题 → SQL → 执行 → 图表规格 + 结论

依赖（本文件是唯一需要额外安装的包）：
    pip install mcp

运行（stdio 模式，日志全部走 stderr，不污染 stdio）：
    .venv/Scripts/python mcp_server.py

Claude Desktop 配置示例（claude_desktop_config.json）：
    {
      "mcpServers": {
        "askdata": {
          "command": "D:/26dtf/wb/server/.venv/Scripts/python.exe",
          "args": ["D:/26dtf/wb/server/mcp_server.py"]
        }
      }
    }
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="%(asctime)s [mcp] %(levelname)s %(message)s",
)
logger = logging.getLogger("askdata.mcp")

from app import db, nl2sql, sql_guard  # noqa: E402


def list_tables() -> list[dict]:
    """列出可查询的数据表：表名、中文名、实时行数、字段列表。"""
    return db.list_datasets()


def run_sql(sql: str) -> dict:
    """校验并执行一条只读 SQL（只允许单条 SELECT / WITH，自动补 LIMIT 200，5 秒超时）。"""
    final_sql, err = sql_guard.validate_sql(sql or "")
    if err:
        return {"ok": False, "error": err, "sql": None, "columns": [], "rows": [], "row_count": 0}
    columns, rows, query_err = sql_guard.run_query(final_sql)
    if query_err:
        return {"ok": False, "error": query_err, "sql": final_sql, "columns": [], "rows": [], "row_count": 0}
    return {"ok": True, "sql": final_sql, "columns": columns, "rows": rows, "row_count": len(rows)}


def ask_data(question: str) -> dict:
    """用自然语言提问本地数据，返回 SQL、表格数据、图表规格和一句话结论。"""
    try:
        return nl2sql.answer(question, [])
    except Exception as exc:  # 兜底：工具函数不抛异常
        logger.exception("ask_data 失败: %r", exc)
        return nl2sql.fail_response(str(question or ""), "后端处理出错了，请稍后再试。")


def main() -> None:
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError:
        print(
            "未安装 mcp 包：请先执行  pip install mcp  再运行本脚本（MCP 为可选功能，不影响 /api 服务）。",
            file=sys.stderr,
        )
        raise SystemExit(1)

    mcp = FastMCP("askdata")
    mcp.tool()(list_tables)
    mcp.tool()(run_sql)
    mcp.tool()(ask_data)
    logger.info("AskData MCP 服务启动（stdio），数据库：%s", db.DB_PATH)
    mcp.run()


if __name__ == "__main__":
    main()
