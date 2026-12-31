"""AskData FastAPI 入口。

路由（docs/api.md）：
- GET  /api/health
- GET  /api/datasets
- GET  /api/samples
- POST /api/ask
- POST /api/ask/stream   （SSE：meta / delta / done / error）

静态资源：web/dist 存在时挂到 /（API 路由先注册，再做挂载）；不存在则跳过。
启动：在 server 目录下执行  .venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, db, llm, nl2sql
from .schemas import AskRequest

ALLOWED_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
WEB_DIST = (db.SERVER_DIR.parent / "web" / "dist").resolve()
SAMPLE_QUESTIONS = nl2sql.SAMPLE_QUESTIONS

app = FastAPI(
    title="AskData API",
    version=__version__,
    description="自然语言数据分析台后端：提问 → SQL（只读校验）→ 执行 → 结论",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _json(data: Any, status_code: int = 200) -> JSONResponse:
    return JSONResponse(content=data, status_code=status_code, media_type="application/json; charset=utf-8")


def _log(message: str) -> None:
    print(f"[api] {message}", file=sys.stderr)


# ---------------------------------------------------------------------------
# API 路由（必须在静态挂载之前注册）
# ---------------------------------------------------------------------------
@app.get("/api/health")
def health() -> JSONResponse:
    return _json(
        {
            "status": "ok",
            "llm": llm.source_name(),
            "db": db.DB_PATH.name,
            "version": __version__,
        }
    )


@app.get("/api/datasets")
def datasets() -> JSONResponse:
    try:
        items = db.list_datasets()
    except Exception as exc:
        _log(f"/api/datasets 读取失败: {exc!r}")
        items = [{"table": t, "label": l, "rows": 0, "columns": []} for t, l in db.DATASETS]
    return _json({"datasets": items})


@app.get("/api/samples")
def samples() -> JSONResponse:
    return _json({"samples": SAMPLE_QUESTIONS})


@app.post("/api/ask")
def ask(req: AskRequest) -> JSONResponse:
    history = [turn.model_dump() for turn in req.history]
    try:
        result = nl2sql.answer(req.question, history)
    except Exception as exc:  # nl2sql.answer 内部已兜底，这里再保险一层
        _log(f"/api/ask 未捕获异常: {exc!r}")
        result = nl2sql.fail_response(req.question, "后端处理出错了，请稍后再试。")
    return _json(result)


@app.post("/api/ask/stream")
def ask_stream(req: AskRequest) -> StreamingResponse:
    history = [turn.model_dump() for turn in req.history]
    generator = nl2sql.answer_stream(req.question, history)
    return StreamingResponse(
        generator,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ---------------------------------------------------------------------------
# 静态站点（web/dist）
# ---------------------------------------------------------------------------
class SPAStaticFiles(StaticFiles):
    """静态站点挂载：找不到的路径回退到 index.html（/api 开头的路径除外）。"""

    async def get_response(self, path: str, scope):  # type: ignore[override]
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and not str(path).lstrip("/").startswith("api"):
                return await super().get_response("index.html", scope)
            raise


def mount_static(target_app: FastAPI, dist_dir: Path | str = WEB_DIST) -> bool:
    """web/dist 存在时挂到 /；返回是否挂载成功。"""
    dist = Path(dist_dir)
    if dist.is_dir() and (dist / "index.html").is_file():
        target_app.mount("/", SPAStaticFiles(directory=str(dist), html=True), name="web")
        return True
    return False


mount_static(app)


if __name__ == "__main__":  # pragma: no cover
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8000, reload=True)
