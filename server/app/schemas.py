"""Pydantic 模型：请求体、模型输出契约、图表规格与降级。"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, field_validator

CHART_TYPES: tuple[str, ...] = ("bar", "line", "pie", "table", "number")
CATEGORY_CHART_TYPES: tuple[str, ...] = ("bar", "line", "pie")


# ---------------------------------------------------------------------------
# 请求 / 响应
# ---------------------------------------------------------------------------
class HistoryTurn(BaseModel):
    """一轮历史对话（只带 question + sql 即可）。"""

    question: str = ""
    sql: str | None = None

    @field_validator("question", mode="before")
    @classmethod
    def _coerce_question(cls, v: Any) -> str:
        return "" if v is None else str(v)

    @field_validator("sql", mode="before")
    @classmethod
    def _coerce_sql(cls, v: Any) -> str | None:
        return None if v is None else str(v)


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000)
    history: list[HistoryTurn] = Field(default_factory=list)

    @field_validator("question", mode="before")
    @classmethod
    def _strip_question(cls, v: Any) -> str:
        return "" if v is None else str(v).strip()

    @field_validator("history", mode="before")
    @classmethod
    def _normalize_history(cls, v: Any) -> list[Any]:
        if v is None:
            return []
        if isinstance(v, (HistoryTurn, dict)):
            v = [v]
        if not isinstance(v, (list, tuple)):
            return []
        out: list[Any] = []
        for item in v:
            if isinstance(item, HistoryTurn):
                out.append(item)
            elif isinstance(item, dict):
                q = item.get("question")
                if q is None or not str(q).strip():
                    continue
                out.append({"question": str(q), "sql": item.get("sql")})
        return out[-3:]  # 只保留最近 3 轮


class ChartSpec(BaseModel):
    """图表规格：type ∈ bar/line/pie/table/number；x 为分类轴，y 为数值字段数组。"""

    type: str = "table"
    x: str | None = None
    y: list[str] = Field(default_factory=list)

    @field_validator("type", mode="before")
    @classmethod
    def _coerce_type(cls, v: Any) -> str:
        if isinstance(v, str) and v.strip():
            return v.strip().lower()
        return "table"

    @field_validator("x", mode="before")
    @classmethod
    def _coerce_x(cls, v: Any) -> str | None:
        if isinstance(v, str) and v.strip():
            return v.strip()
        return None

    @field_validator("y", mode="before")
    @classmethod
    def _coerce_y(cls, v: Any) -> list[str]:
        if v is None:
            return []
        if isinstance(v, str):
            return [v.strip()] if v.strip() else []
        if isinstance(v, (list, tuple)):
            out: list[str] = []
            for item in v:
                if isinstance(item, (str, int, float)) and not isinstance(item, bool):
                    text = str(item).strip()
                    if text:
                        out.append(text)
            return out
        return []


class AnswerPlan(BaseModel):
    """模型输出契约：{sql, title, chart}。"""

    sql: str
    title: str = ""
    chart: ChartSpec = Field(default_factory=ChartSpec)


class AskResponse(BaseModel):
    """POST /api/ask 成功响应（字段与 docs/api.md 一致）。"""

    ok: bool = True
    question: str
    sql: str | None = None
    title: str = ""
    chart: ChartSpec | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    summary: str = ""
    source: str = "mock"
    elapsed_ms: int = 0


# ---------------------------------------------------------------------------
# 图表规格校验 / 降级
# ---------------------------------------------------------------------------
def table_chart() -> ChartSpec:
    return ChartSpec(type="table", x=None, y=[])


def sanitize_chart(raw: Any, columns: list[str]) -> ChartSpec:
    """校验图表规格，不合规就降级为 table，绝不抛异常。

    - type 不在 {bar, line, pie, table, number} → table
    - bar/line/pie：x 必须存在于 columns，y 非空且每个字段都存在于 columns，否则 → table
    - number：x 强制为 null；y 只取第一个存在的字段，否则（仅一列时用该列）→ table
    - table：x 为 null，y 为空数组
    """
    try:
        if isinstance(raw, ChartSpec):
            spec = raw.model_copy(deep=True)
        elif isinstance(raw, dict):
            spec = ChartSpec.model_validate(raw)
        else:
            return table_chart()
    except Exception:
        return table_chart()

    cols = [str(c) for c in (columns or [])]

    if spec.type not in CHART_TYPES:
        return table_chart()

    if spec.type == "table":
        return table_chart()

    if spec.type == "number":
        valid_y = [c for c in spec.y if c in cols]
        if not valid_y:
            if len(cols) == 1:
                valid_y = [cols[0]]
            else:
                return table_chart()
        return ChartSpec(type="number", x=None, y=[valid_y[0]])

    # bar / line / pie
    if not spec.x or spec.x not in cols:
        return table_chart()
    if not spec.y or any(c not in cols for c in spec.y):
        return table_chart()
    y: list[str] = []
    for c in spec.y:
        if c not in y:
            y.append(c)
    return ChartSpec(type=spec.type, x=spec.x, y=y)
