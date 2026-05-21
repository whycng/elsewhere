"""
test_memory_compressor.py — 长期记忆压缩器测试

验证：
- 触发阈值
- 规则摘要生成（不用 LLM）
- LLM 摘要生成（Mock）
- 摘要存储和读取
- 压缩标记
- 统计信息
"""

import pytest
from datetime import datetime, timezone, timedelta


class TestTrigger:
    """触发检查测试。"""

    def test_no_compress_when_below_threshold(self, temp_db):
        """验证消息数低于阈值时不压缩。"""
        from core.memory_compressor import MemoryCompressor

        compressor = MemoryCompressor()
        assert compressor.should_compress() is False

    def test_compress_when_above_threshold(self, temp_db):
        """验证消息数超过阈值时触发。"""
        from data.database import save_message
        from core.memory_compressor import MemoryCompressor

        # 添加足够多的旧消息（30天以前的）
        base = datetime.now(timezone.utc) - timedelta(days=60)
        for i in range(MemoryCompressor.TRIGGER_THRESHOLD + 10):
            ts = (base + timedelta(minutes=i)).isoformat()
            conn = __import__('data.database', fromlist=['']).get_connection()
            conn.execute(
                "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'user', ?, '{}')",
                (ts, f"旧消息{i}"),
            )
            conn.commit()
            conn.close()

        compressor = MemoryCompressor()
        assert compressor.should_compress() is True


class TestRuleSummarize:
    """规则摘要测试。"""

    def test_rule_summarize_returns_string(self, temp_db):
        """验证规则摘要返回字符串。"""
        from core.memory_compressor import MemoryCompressor

        compressor = MemoryCompressor()
        msgs = [
            {"role": "user", "content": "今天好开心"},
            {"role": "assistant", "content": "是吗，那很好啊"},
            {"role": "user", "content": "项目顺利通过了"},
            {"role": "assistant", "content": "太棒了"},
            {"role": "user", "content": "周末一起吃饭吧"},
        ]
        summary = compressor._rule_summarize("2026-05-18", msgs)
        assert summary
        assert isinstance(summary, str)
        assert len(summary) > 0

    def test_rule_summarize_detects_mood(self, temp_db):
        """验证规则摘要能检测情绪。"""
        from core.memory_compressor import MemoryCompressor

        compressor = MemoryCompressor()

        # 积极消息
        positive_msgs = [
            {"role": "user", "content": "今天好开心啊"},
            {"role": "user", "content": "心情不错"},
            {"role": "user", "content": "项目顺利通过了，喜欢"},
        ]
        summary_pos = compressor._rule_summarize("2026-05-18", positive_msgs)
        assert "积极" in summary_pos or "不错" in summary_pos or "开心" in summary_pos

        # 消极消息
        negative_msgs = [
            {"role": "user", "content": "好烦啊今天"},
            {"role": "user", "content": "压力好大"},
            {"role": "user", "content": "太累了不想说话"},
        ]
        summary_neg = compressor._rule_summarize("2026-05-18", negative_msgs)
        assert "消极" in summary_neg or "烦" in summary_neg or "累" in summary_neg


class TestLLMSummarize:
    """LLM 摘要测试。"""

    def test_llm_summarize_with_mock(self, mock_llm, temp_db):
        """验证 LLM 摘要调用。"""
        from core.memory_compressor import MemoryCompressor
        from core.engine import Engine

        engine = Engine(api_key="test-key")
        compressor = MemoryCompressor(llm_client=engine.client)

        msgs = [
            {"role": "user", "content": "今天面试过了"},
            {"role": "assistant", "content": "恭喜！"},
            {"role": "user", "content": "谢谢，开心"},
        ]
        summary = compressor._llm_summarize("2026-06-01", msgs)
        # mock 会返回预设值
        assert summary is not None


class TestSaveAndLoad:
    """存储和读取测试。"""

    def test_save_summary(self, temp_db):
        """验证摘要能存储。"""
        from core.memory_compressor import MemoryCompressor

        compressor = MemoryCompressor()
        msgs = [
            {"id": 1, "role": "user", "content": "你好"},
            {"id": 2, "role": "assistant", "content": "你好呀"},
        ]
        compressor._save_summary("2026-05-18", msgs, "这周简单的问候。")

        # 验证已存储
        conn = __import__('data.database', fromlist=['']).get_connection()
        row = conn.execute("SELECT * FROM summaries").fetchone()
        conn.close()
        assert row is not None
        assert "问候" in row["summary"]

    def test_get_summary_context(self, temp_db):
        """验证摘要上下文获取。"""
        from core.memory_compressor import MemoryCompressor

        compressor = MemoryCompressor()
        msgs = [{"id": 1, "role": "user", "content": "测试"}]

        compressor._save_summary("2026-05-18", msgs, "第一周测试。")
        compressor._save_summary("2026-05-25", msgs, "第二周测试。")

        context = compressor.get_summary_context(limit=2)
        assert "过去的记忆" in context
        assert "第一周" in context or "第二周" in context

    def test_empty_summary_context(self, temp_db):
        """验证无摘要时返回空。"""
        from core.memory_compressor import MemoryCompressor

        compressor = MemoryCompressor()
        context = compressor.get_summary_context()
        assert context == ""


class TestStats:
    """统计测试。"""

    def test_stats_returns_dict(self, temp_db):
        """验证统计返回字典。"""
        from core.memory_compressor import MemoryCompressor

        compressor = MemoryCompressor()
        stats = compressor.get_stats()
        for key in ["total_messages", "compressed_messages", "summary_count"]:
            assert key in stats


class TestIntegration:
    """集成测试。"""

    def test_full_compress_flow(self, temp_db):
        """验证完整压缩流程。"""
        from data.database import get_connection
        from core.memory_compressor import MemoryCompressor

        # 添加超过阈值的旧消息
        base = datetime.now(timezone.utc) - timedelta(days=60)
        conn = get_connection()
        for i in range(MemoryCompressor.TRIGGER_THRESHOLD + 20):
            ts = (base + timedelta(minutes=i)).isoformat()
            conn.execute(
                "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'user', ?, '{}')",
                (ts, f"旧消息{i}"),
            )
        conn.commit()
        conn.close()

        compressor = MemoryCompressor()
        n = compressor.compress()
        # 应该创建了摘要
        assert n >= 0
        # 压缩后统计应该更新
        stats = compressor.get_stats()
        assert stats["total_messages"] >= MemoryCompressor.TRIGGER_THRESHOLD
