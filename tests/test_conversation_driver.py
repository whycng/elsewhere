"""
test_conversation_driver.py — 对话驱动引擎测试

验证：
- 离线消息生成（不同沉默时长有不同的消息数量和内容）
- 短时间沉默不触发离线消息
- 追发决策逻辑（概率分布）
- 追发次数分布
"""

import pytest
from datetime import datetime, timezone, timedelta


class TestOfflineMessages:
    """离线消息测试。"""

    def test_no_messages_when_recent(self, temp_db):
        """验证短时间沉默不生成离线消息。"""
        from core.conversation_driver import ConversationDriver

        # 最近有互动
        driver = ConversationDriver()
        msgs = driver.get_offline_messages()
        assert msgs == []

    def test_messages_after_6h(self, temp_db):
        """验证沉默 6 小时后生成离线消息。"""
        from data.database import get_connection
        from core.conversation_driver import ConversationDriver

        conn = get_connection()
        past = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (past,))
        conn.commit()
        conn.close()

        driver = ConversationDriver()
        msgs = driver.get_offline_messages()
        assert len(msgs) >= 1
        assert all(isinstance(m, str) for m in msgs)

    def test_messages_after_24h(self, temp_db):
        """验证沉默 24 小时后有更多消息。"""
        from data.database import get_connection
        from core.conversation_driver import ConversationDriver

        conn = get_connection()
        past = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (past,))
        conn.commit()
        conn.close()

        driver = ConversationDriver()
        msgs = driver.get_offline_messages()
        assert len(msgs) >= 2

    def test_messages_after_72h(self, temp_db):
        """验证沉默 72 小时后消息更多更长。"""
        from data.database import get_connection
        from core.conversation_driver import ConversationDriver

        conn = get_connection()
        past = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (past,))
        conn.commit()
        conn.close()

        driver = ConversationDriver()
        msgs = driver.get_offline_messages()
        assert len(msgs) >= 3

    def test_messages_not_empty_strings(self, temp_db):
        """验证离线消息不是空字符串。"""
        from data.database import get_connection
        from core.conversation_driver import ConversationDriver

        conn = get_connection()
        past = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (past,))
        conn.commit()
        conn.close()

        driver = ConversationDriver()
        msgs = driver.get_offline_messages()
        for m in msgs:
            assert len(m.strip()) > 0


class TestFollowUp:
    """追发逻辑测试。"""

    def test_should_follow_up_returns_bool(self):
        """验证 should_follow_up 返回布尔值。"""
        from core.conversation_driver import ConversationDriver

        driver = ConversationDriver()
        result = driver.should_follow_up()
        assert isinstance(result, bool)

    def test_how_many_in_range(self):
        """验证追发数量在合理范围内。"""
        from core.conversation_driver import ConversationDriver

        driver = ConversationDriver()
        for _ in range(50):
            count = driver.how_many_follow_ups()
            assert 0 <= count <= 3

    def test_follow_up_distribution(self):
        """验证追发概率分布大致合理。"""
        from core.conversation_driver import ConversationDriver

        driver = ConversationDriver()
        counts = {0: 0, 1: 0, 2: 0, 3: 0}
        n = 1000
        for _ in range(n):
            counts[driver.how_many_follow_ups()] += 1

        # 0 应该最多（约 40%）
        assert counts[0] > counts[1]
        # 3 应该最少（约 10%）
        assert counts[3] < counts[0]
        assert counts[3] < counts[1]

    def test_follow_up_context_not_empty(self):
        """验证追发 prompt 非空。"""
        from core.conversation_driver import ConversationDriver

        driver = ConversationDriver()
        ctx = driver.get_follow_up_context([], "你好", 1)
        assert len(ctx) > 0
        assert isinstance(ctx, str)


class TestStartupMessages:
    """启动消息便捷函数测试。"""

    def test_get_startup_messages_empty_when_active(self, temp_db):
        """验证活跃时启动无消息。"""
        from core.conversation_driver import get_startup_messages

        msgs = get_startup_messages()
        assert msgs == []

    def test_get_startup_messages_after_absence(self, temp_db):
        """验证离线后有启动消息。"""
        from data.database import get_connection
        from core.conversation_driver import get_startup_messages

        conn = get_connection()
        past = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (past,))
        conn.commit()
        conn.close()

        msgs = get_startup_messages()
        assert len(msgs) >= 2
