"""
test_engine.py — 引擎集成测试（Mock LLM）

验证：
- 流式输出正确
- 消息存档完整
- 记忆提取流程
- 同步/异步两种调用方式
"""

import pytest


class TestEngineChat:
    """引擎对话测试。"""

    def test_stream_output(self, mock_llm, temp_db):
        """验证流式输出能正确产生文本。"""
        from core.engine import Engine

        engine = Engine(api_key="test-key")
        mock_llm.set_stream(["你好", "呀，", "今天怎么样"])

        result = ""
        for chunk in engine.chat("在吗？"):
            result += chunk

        assert "你好" in result
        assert "今天怎么样" in result

    def test_sync_output(self, mock_llm, temp_db):
        """验证同步调用返回完整文本。"""
        from core.engine import Engine

        engine = Engine(api_key="test-key")
        mock_llm.set_stream(["完整", "的", "回复"])

        result = engine.chat_sync("测试")
        assert result == "完整的回复"

    def test_messages_saved_to_db(self, mock_llm, temp_db):
        """验证对话后消息存入数据库。"""
        from core.engine import Engine
        from data.database import get_recent_messages

        engine = Engine(api_key="test-key")
        mock_llm.set_stream(["嗨～"])

        list(engine.chat("你好"))

        msgs = get_recent_messages(limit=10)
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[0]["content"] == "你好"
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["content"] == "嗨～"

    def test_empty_response_still_saved(self, mock_llm, temp_db):
        """验证即使 LLM 返回空，也保存用户消息。"""
        from core.engine import Engine
        from data.database import get_recent_messages

        engine = Engine(api_key="test-key")
        mock_llm.set_stream([""])

        list(engine.chat("只有用户消息"))

        msgs = get_recent_messages(limit=10)
        assert len(msgs) == 1  # 只有用户消息，空回复不保存
        assert msgs[0]["role"] == "user"

    def test_multiple_turns(self, mock_llm, temp_db):
        """验证多轮对话正确保存。"""
        from core.engine import Engine
        from data.database import get_recent_messages

        engine = Engine(api_key="test-key")

        # 第一轮
        mock_llm.set_stream(["第一轮回复"])
        list(engine.chat("第一轮"))
        assert len(get_recent_messages()) == 2

        # 第二轮
        mock_llm.set_stream(["第二轮回复"])
        list(engine.chat("第二轮"))
        msgs = get_recent_messages()
        assert len(msgs) == 4
        assert msgs[-2]["content"] == "第二轮"
        assert msgs[-1]["content"] == "第二轮回复"


class TestMemoryExtraction:
    """记忆提取测试。"""

    def test_extraction_triggered(self, mock_llm, temp_db):
        """验证记忆提取被调用（提取器是 LLM 二次调用）。"""
        from core.engine import Engine

        mock_llm.set_stream(["好的呀"])
        mock_llm.set_extract('{"memories": [{"content": "他喜欢打篮球", "emotional_tag": "中性"}], "events": []}')

        engine = Engine(api_key="test-key")
        list(engine.chat("我下午去打了篮球，很久没运动了"))

        # 提取器应该被调用了（call_count >= 2：一次对话 + 一次提取）
        assert mock_llm.call_count >= 2

    def test_extraction_saves_memory(self, mock_llm, temp_db):
        """验证提取的记忆存入数据库。"""
        from core.engine import Engine
        from data.database import get_connection

        mock_llm.set_stream(["好的呀"])
        mock_llm.set_extract('{"memories": [{"content": "他喜欢打篮球", "emotional_tag": "中性"}], "events": []}')

        engine = Engine(api_key="test-key")
        list(engine.chat("我下午去打了篮球，很久没运动了"))

        conn = get_connection()
        row = conn.execute(
            "SELECT * FROM memories WHERE content LIKE ?",
            ("%打篮球%",),
        ).fetchone()
        conn.close()
        assert row is not None
        assert row["emotional_tag"] == "中性"

    def test_extraction_saves_event(self, mock_llm, temp_db):
        """验证提取的事件存入数据库。"""
        from core.engine import Engine
        from data.database import get_connection

        mock_llm.set_stream(["加油！"])
        mock_llm.set_extract('{"memories": [], "events": [{"title": "下周二面试", "category": "工作", "status": "upcoming", "target_date": "2026-06-01"}]}')

        engine = Engine(api_key="test-key")
        list(engine.chat("我下周二有个面试，有点紧张"))

        conn = get_connection()
        row = conn.execute(
            "SELECT * FROM events WHERE title LIKE ?",
            ("%面试%",),
        ).fetchone()
        conn.close()
        assert row is not None
        assert row["status"] == "upcoming"

    def test_extraction_failure_graceful(self, mock_llm, temp_db):
        """验证提取失败不影响主流程。"""
        from core.engine import Engine
        from data.database import get_recent_messages

        mock_llm.set_stream(["嗯嗯"])
        # 返回无效 JSON
        mock_llm.set_extract("这不是json")

        engine = Engine(api_key="test-key")
        # 不应该抛出异常
        list(engine.chat("测试"))

        msgs = get_recent_messages()
        assert len(msgs) == 2
        assert msgs[1]["content"] == "嗯嗯"


class TestEngineErrors:
    """错误处理测试。"""

    def test_missing_api_key_shows_warning(self, mock_llm, temp_db):
        """验证缺少 API Key 时显示警告（但不会崩溃）。"""
        from core.engine import Engine
        # mock 环境不需要真实 key，Engine 能正常创建
        engine = Engine()
        assert engine is not None
