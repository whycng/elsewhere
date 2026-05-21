"""
webui/main.py — FastAPI 后端

提供：
- GET  /              → 主页面
- POST /chat          → 发送消息（SSE 流式返回）
- GET  /history       → 对话历史
- GET  /stats         → 关系统计
- POST /export        → 导出关系档案
- GET  /status        → 她的当前状态
"""

import sys
import os
import json
import asyncio
import threading
from pathlib import Path

# 确保能找到 core/ 包
sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from core.engine import Engine
from data.database import (
    get_recent_messages, get_relationship, get_db_size,
    export_db,
)
from core.time_engine import TimeEngine
from core.life_state import LifeState, get_life_context
from core.conversation_driver import get_startup_messages

app = FastAPI(title="异地恋 AI")

# 全局引擎（单例）
_engine = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        import os as _os
        _engine = Engine(
            model=_os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        )
    return _engine


# ---- API ----

@app.post("/chat")
async def chat(request: Request):
    """发送消息，SSE 流式返回。"""
    body = await request.json()
    message = body.get("message", "").strip()
    if not message:
        return {"error": "消息不能为空"}

    engine = get_engine()
    loop = asyncio.get_event_loop()
    queue = asyncio.Queue()

    def producer():
        """在后台线程运行同步的 chat() 生成器。"""
        try:
            for chunk in engine.chat(message):
                loop.call_soon_threadsafe(queue.put_nowait, ("chunk", chunk))
            for fu in engine._follow_ups:
                loop.call_soon_threadsafe(queue.put_nowait, ("fu", fu))
        except Exception as e:
            loop.call_soon_threadsafe(queue.put_nowait, ("error", str(e)))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, ("done", None))

    thread = threading.Thread(target=producer, daemon=True)
    thread.start()

    async def event_generator():
        while True:
            typ, data = await queue.get()
            if typ == "done":
                break
            elif typ == "error":
                yield {"event": "error", "data": data}
                break
            elif typ == "fu":
                yield {"event": "follow_up", "data": data}
            else:
                yield {"event": "message", "data": data}

    return EventSourceResponse(event_generator())


@app.get("/history")
async def history(limit: int = 50):
    """获取最近对话历史。"""
    msgs = get_recent_messages(limit=limit)
    return [
        {
            "id": m["id"],
            "role": m["role"],
            "content": m["content"],
            "timestamp": m["timestamp"],
        }
        for m in msgs
        if m["role"] in ("user", "assistant")
    ]


@app.get("/stats")
async def stats():
    """关系统计数据。"""
    rel = get_relationship()
    time_engine = TimeEngine()
    ctx = time_engine.build_time_context()
    life = LifeState()

    return {
        "day_count": ctx["day_count"],
        "stage": rel.get("stage", "stranger"),
        "stage_cn": {"stranger": "陌生期", "acquainted": "熟悉期",
                      "close": "亲密期", "deep": "深度期"}.get(
            rel.get("stage", ""), rel.get("stage", "")),
        "last_interaction": rel.get("last_interaction", ""),
        "absence_note": ctx.get("absence_note", "") or "刚刚",
        "db_size_kb": round(get_db_size() / 1024, 1),
        "life_state": life.get_current(),
        "life_state_note": life.get_state_note(),
        "life_style": life.get_style(),
    }


@app.post("/export")
async def export():
    """导出关系档案。"""
    import time
    timestr = time.strftime("%Y%m%d_%H%M%S")
    filename = f"relationship_archive_{timestr}.db"
    path = export_db(os.path.join(
        os.path.dirname(__file__), "..", "data", filename
    ))
    return {"path": path, "filename": filename}


@app.get("/status")
async def status():
    """她的实时状态（轻量，前端轮询用）。"""
    life = LifeState()
    ctx = get_life_context()
    return {
        "state": ctx["state"],
        "note": ctx["note"],
        "style": ctx["style"],
        "day_count": TimeEngine().day_count,
    }


@app.get("/offline")
async def offline_messages():
    """获取离线期间她发来的消息（启动时调用）。"""
    msgs = get_startup_messages()
    return {"messages": msgs}


# ---- 前端页面 ----

@app.get("/", response_class=HTMLResponse)
async def index():
    html_path = Path(__file__).parent / "templates" / "index.html"
    if html_path.exists():
        return HTMLResponse(html_path.read_text(encoding="utf-8"))
    return {"error": "index.html not found"}


def start_webui(port: int = 8765):
    """启动 Web UI 服务器。"""
    import uvicorn
    # 确保数据库已初始化
    from data.database import init_db, init_relationship, init_milestones
    init_db()
    init_relationship()
    init_milestones()

    print(f"🌐 Web UI: http://localhost:{port}")
    print(f"   按 Ctrl+C 停止")
    uvicorn.run(app, host="0.0.0.0", port=port)


if __name__ == "__main__":
    import uvicorn
    start_webui()
