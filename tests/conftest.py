"""
conftest.py — 测试基础设施

提供所有测试共享的 fixture：
- 临时数据库（每次测试独立，互不干扰）
- LLM Mock（替代真实 API 调用）
- 时间引擎 / 人设 / 上下文构建器 实例
- 场景快速推进工具

使用方式：
    cd ai_companion
    pip install pytest         # 首次
    python -m pytest tests/    # 跑全部测试
    python -m pytest tests/ -v # 详细输出
"""

import os
import sys
import json
import tempfile
import shutil
from unittest.mock import MagicMock, patch
from datetime import datetime, timezone, timedelta
from typing import Optional, Generator, List, Dict

import pytest

# 确保 core/data 包可导入
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from data.database import (
    init_db, init_relationship, init_milestones,
    get_connection, DB_PATH as REAL_DB_PATH,
)


# ============================================================
# Fixture：临时数据库
# ============================================================

@pytest.fixture
def temp_db():
    """创建一个临时数据库，测试结束后自动清理。

    每次测试获得一个全新的 relationship.db，互不干扰。
    """
    # 保存真实 DB 路径，替换为临时路径
    tmp_dir = tempfile.mkdtemp()
    tmp_db = os.path.join(tmp_dir, "relationship.db")

    # 备份真实路径并替换
    original_db_path = REAL_DB_PATH

    import data.database as db_module
    db_module.DB_PATH = tmp_db

    # 初始化
    init_db()
    init_relationship()
    init_milestones()

    yield tmp_db

    # 清理
    db_module.DB_PATH = original_db_path
    shutil.rmtree(tmp_dir, ignore_errors=True)


# ============================================================
# Fixture：LLM Mock
# ============================================================

class MockLLMChunk:
    """模拟 LLM 流式返回的一个 chunk。"""
    def __init__(self, content: str, finish_reason: Optional[str] = None):
        self.choices = [
            MagicMock(
                delta=MagicMock(content=content),
                finish_reason=finish_reason,
            )
        ]


class MockLLMResponse:
    """模拟 LLM 非流式返回（用于记忆提取等二次调用）。"""
    def __init__(self, content: str):
        self.choices = [
            MagicMock(
                message=MagicMock(content=content),
                finish_reason="stop",
            )
        ]


def make_mock_stream(responses: list):
    """生成模拟的流式响应迭代器。

    Args:
        responses: 字符串列表，每个元素作为一个 chunk 返回

    Yields:
        MockLLMChunk
    """
    chunks = []
    for i, text in enumerate(responses):
        is_last = (i == len(responses) - 1)
        chunks.append(MockLLMChunk(
            content=text,
            finish_reason="stop" if is_last else None,
        ))
    # 最后一个空 chunk 表示结束
    chunks.append(MockLLMChunk(content=None, finish_reason="stop"))
    return iter(chunks)


@pytest.fixture
def mock_llm():
    """Mock OpenAI 客户端，所有调用返回预设内容。

    默认返回："嗯，今天也还好吧。你呢？"
    可以通过 mock_llm.set_responses() 改变返回值。
    """
    default_responses = ["嗯，今天也还好吧。你呢？"]
    default_extract = json.dumps({
        "memories": [],
        "events": [],
    })

    class MockLLMContext:
        def __init__(self):
            self.stream_responses = default_responses
            self.extract_response = default_extract
            self.call_count = 0
            self.last_messages = None

        def set_stream(self, responses: list):
            """设置流式返回的文本块。"""
            self.stream_responses = responses

        def set_extract(self, json_str: str):
            """设置记忆提取的返回 JSON。"""
            self.extract_response = json_str

    ctx = MockLLMContext()

    def mock_create(*args, **kwargs):
        ctx.call_count += 1
        ctx.last_messages = kwargs.get("messages", [])

        # 检查是否是提取调用（通过 prompt 内容判断）
        messages = kwargs.get("messages", [])
        stream = kwargs.get("stream", False)  # OpenAI 默认 stream=False

        if stream:
            # 流式：对话回复
            return make_mock_stream(ctx.stream_responses)
        else:
            # 非流式：记忆提取 / 其他辅助调用
            return MockLLMResponse(ctx.extract_response)

    # patch engine.py 里 import 的 OpenAI，而非 openai 包本身
    patcher = patch("core.engine.OpenAI")
    mock_client = patcher.start()
    mock_instance = mock_client.return_value
    mock_instance.chat.completions.create = mock_create

    yield ctx

    patcher.stop()


# ============================================================
# Fixture：核心模块实例
# ============================================================

@pytest.fixture
def time_engine():
    """时间引擎实例。"""
    from core.time_engine import TimeEngine
    return TimeEngine()


@pytest.fixture
def persona():
    """人设实例。"""
    from core.persona import Persona, PersonaConfig
    return Persona()


@pytest.fixture
def context_builder(temp_db):
    """上下文构建器实例。"""
    from core.context_builder import ContextBuilder
    return ContextBuilder()


# ============================================================
# 工具：场景快速推进
# ============================================================

class ScenarioRunner:
    """测试场景推进器。

    可以快速模拟时间流逝和多轮对话，
    用于行为验收测试。

    用法：
        runner = ScenarioRunner(temp_db)
        runner.advance_days(5)          # 快进 5 天
        runner.chat("你好")              # 模拟一次对话
        runner.assert_memory_exists("...")
    """

    def __init__(self, db_path: str):
        self.db_path = db_path

    def advance_days(self, days: int):
        """快进 N 天：修改数据库中的 start_date 和 last_interaction。"""
        from data.database import get_relationship
        conn = get_connection()

        rel = get_relationship()
        if rel:
            old_start = datetime.fromisoformat(rel["start_date"])
            new_start = old_start - timedelta(days=days)
            conn.execute(
                "UPDATE relationship SET start_date = ?, last_interaction = ? WHERE id = 1",
                (new_start.isoformat(), new_start.isoformat()),
            )
        conn.commit()
        conn.close()

    def chat(self, message: str):
        """模拟一次对话（不调 LLM，只存消息）。"""
        from data.database import save_message
        save_message("user", message)
        save_message("assistant", "嗯，今天也还好吧。你呢？")

    def assert_memory_exists(self, content_substr: str):
        """断言数据库中存在包含指定文本的记忆。"""
        from data.database import get_connection
        conn = get_connection()
        row = conn.execute(
            "SELECT * FROM memories WHERE content LIKE ?",
            (f"%{content_substr}%",),
        ).fetchone()
        conn.close()
        assert row is not None, f"记忆未找到: {content_substr}"

    def assert_event_exists(self, title_substr: str):
        """断言数据库中存在包含指定文本的事件。"""
        from data.database import get_connection
        conn = get_connection()
        row = conn.execute(
            "SELECT * FROM events WHERE title LIKE ?",
            (f"%{title_substr}%",),
        ).fetchone()
        conn.close()
        assert row is not None, f"事件未找到: {title_substr}"

    def get_stage(self) -> str:
        """获取当前关系阶段。"""
        from data.database import get_relationship
        return get_relationship().get("stage", "unknown")

    def get_day_count(self) -> int:
        """获取当前第几天。"""
        from core.time_engine import TimeEngine
        return TimeEngine().day_count


# ============================================================
# Fixture：场景推进器
# ============================================================

@pytest.fixture
def scenario(temp_db) -> ScenarioRunner:
    """场景推进器实例。"""
    return ScenarioRunner(temp_db)
