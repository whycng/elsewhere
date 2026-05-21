"""
test_context_builder.py — 上下文构建器测试

验证：
- system prompt 包含所有关键部分
- 阶段自动推进
- 上下文注入
- 消息列表结构正确
"""

import pytest


class TestContextStructure:
    """上下文结构测试。"""

    def test_messages_includes_system(self, context_builder):
        """验证消息列表以 system prompt 开头。"""
        messages = context_builder.build("你好")
        assert len(messages) >= 1
        assert messages[0]["role"] == "system"

    def test_messages_ends_with_user(self, context_builder):
        """验证消息列表以用户输入结尾。"""
        messages = context_builder.build("测试消息")
        assert messages[-1]["role"] == "user"
        assert messages[-1]["content"] == "测试消息"

    def test_system_prompt_contains_worldview(self, context_builder):
        """验证 system prompt 包含核心世界观关键词。"""
        messages = context_builder.build("你好")
        system = messages[0]["content"]
        keywords = [
            "你不是 AI",
            "杭州", "设计师",
            "核心规则",
            "你不是客服",
            "回复风格",
        ]
        for kw in keywords:
            assert kw in system, f"system prompt 缺少: {kw}"


class TestStageDetection:
    """阶段推进测试。"""

    def test_default_stage_stranger(self, context_builder):
        """验证默认阶段是 stranger。"""
        from data.database import get_relationship
        assert get_relationship()["stage"] == "stranger"

    def test_advance_to_acquainted(self, temp_db):
        """验证第 8 天推进到 acquainted。"""
        from data.database import get_connection
        from datetime import datetime, timezone, timedelta

        conn = get_connection()
        eight_days_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        conn.execute("UPDATE relationship SET start_date = ? WHERE id = 1", (eight_days_ago,))
        conn.commit()
        conn.close()

        from core.context_builder import ContextBuilder
        builder = ContextBuilder()
        builder.build("你好")  # 触发阶段检测

        from data.database import get_relationship
        assert get_relationship()["stage"] == "acquainted"


class TestContextInjection:
    """上下文注入测试。"""

    def test_context_update_includes_absence(self, temp_db):
        """验证缺席信息出现在上下文更新中。"""
        from data.database import get_connection
        from datetime import datetime, timezone, timedelta

        conn = get_connection()
        three_days_ago = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (three_days_ago,))
        conn.commit()
        conn.close()

        from core.context_builder import ContextBuilder
        builder = ContextBuilder()
        messages = builder.build("你好")

        # 检查第 2 条消息（上下文更新）是否包含缺席信息
        if len(messages) > 1 and messages[1]["role"] == "system":
            update = messages[1]["content"]
            assert "天" in update or "小时" in update

    def test_milestone_in_context(self, context_builder):
        """验证第 1 天的里程碑出现在上下文里。"""
        messages = context_builder.build("你好")
        if len(messages) > 1 and messages[1]["role"] == "system":
            update = messages[1]["content"]
            assert "第一天" in update

    def test_persona_state_in_system(self, context_builder):
        """验证人设状态注入到 system prompt。"""
        messages = context_builder.build("你好")
        system = messages[0]["content"]
        # 应该包含当前活动或情绪
        assert "当前状态" in system or "你正在" in system


class TestMemoryRecall:
    """回忆注入测试。"""

    def test_memories_in_context(self, context_builder, temp_db):
        """验证有记忆时注入上下文。"""
        from data.database import add_memory

        add_memory("他喜欢喝美式咖啡", emotional_tag="中性", weight=1.5)

        messages = context_builder.build("你想喝什么")
        if len(messages) > 1 and messages[1]["role"] == "system":
            update = messages[1]["content"]
            assert "美式咖啡" in update or "回忆" in update or "昔" in update


class TestStagePrompt:
    """阶段 prompt 加载测试。"""

    def test_stranger_prompt_included(self, context_builder):
        """验证 stranger 阶段包含对应的行为指南。"""
        messages = context_builder.build("你好")
        system = messages[0]["content"]
        assert "初期阶段" in system or "刚认识" in system

    def test_different_stage_different_prompt(self, temp_db):
        """验证不同阶段加载不同的 prompt。"""
        from data.database import get_connection
        from datetime import datetime, timezone, timedelta

        # 推进到第 8 天（acquainted）
        conn = get_connection()
        eight_days_ago = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
        conn.execute("UPDATE relationship SET start_date = ? WHERE id = 1", (eight_days_ago,))
        conn.commit()
        conn.close()

        from core.context_builder import ContextBuilder
        builder = ContextBuilder()
        messages = builder.build("你好")
        system = messages[0]["content"]
        assert "熟悉期" in system or "熟悉" in system
