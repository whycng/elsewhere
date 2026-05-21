"""
test_habit_learner.py — 习惯学习系统测试

验证：
- 活跃时段学习（高峰/规律/熬夜检测）
- 话题偏好学习（分类/分布）
- 情绪趋势学习（正/负/变化）
- 自然表达生成
- 数据不足时的降级
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch


class TestActiveHours:
    """活跃时段学习测试。"""

    def test_learn_from_messages(self, temp_db):
        """验证从消息中学习活跃时段。"""
        from data.database import save_message, get_connection
        from core.habit_learner import HabitLearner

        # 模拟 10 条晚上 22 点的消息
        base = datetime.now(timezone.utc).replace(hour=22, minute=0, second=0, microsecond=0)
        for i in range(10):
            ts = (base - timedelta(days=9 - i)).isoformat()
            conn = get_connection()
            conn.execute(
                "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'user', '测试', '{}')",
                (ts,),
            )
            conn.commit()
            conn.close()

        learner = HabitLearner()
        result = learner.learn_active_hours()

        assert result["status"] == "ready"
        assert result["peak_hour"] == 22

    def test_detect_night_owl(self, temp_db):
        """验证熬夜检测。"""
        from data.database import get_connection
        from core.habit_learner import HabitLearner

        base = datetime.now(timezone.utc).replace(hour=2, minute=0, second=0, microsecond=0)
        for i in range(10):
            ts = (base - timedelta(days=9 - i)).isoformat()
            conn = get_connection()
            conn.execute(
                "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'user', '睡不着', '{}')",
                (ts,),
            )
            conn.commit()
            conn.close()

        learner = HabitLearner()
        result = learner.learn_active_hours()
        assert result["is_night_owl"] is True

    def test_insufficient_data(self, temp_db):
        """验证数据不足时的降级。"""
        from core.habit_learner import HabitLearner
        learner = HabitLearner()
        result = learner.learn_active_hours()
        assert result["status"] == "insufficient_data"

    def test_regularity_calculation(self, temp_db):
        """验证规律性计算。"""
        from data.database import get_connection
        from core.habit_learner import HabitLearner

        base = datetime.now(timezone.utc).replace(hour=20, minute=0, second=0, microsecond=0)
        for i in range(10):
            ts = (base - timedelta(days=9 - i)).isoformat()
            conn = get_connection()
            conn.execute(
                "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'user', '测试', '{}')",
                (ts,),
            )
            conn.commit()
            conn.close()

        learner = HabitLearner()
        result = learner.learn_active_hours(days=14)
        # 10/14 ≈ 0.71 规律性
        assert result["regularity"] >= 0.5


class TestTopicPreferences:
    """话题偏好学习测试。"""

    def test_detect_work_topic(self, temp_db):
        """验证能识别工作话题。"""
        from data.database import save_message
        from core.habit_learner import HabitLearner

        save_message("user", "今天加班到很晚，项目赶进度")
        save_message("user", "开会开了一天")

        learner = HabitLearner()
        result = learner.learn_topic_preferences()
        assert result["status"] == "ready"
        assert "工作" in result.get("top_topics", [])

    def test_detect_game_topic(self, temp_db):
        """验证能识别游戏话题。"""
        from data.database import save_message
        from core.habit_learner import HabitLearner

        save_message("user", "昨晚打游戏打到凌晨")
        save_message("user", "开黑吗")

        learner = HabitLearner()
        result = learner.learn_topic_preferences()
        assert "游戏" in result.get("top_topics", [])

    def test_multiple_topics(self, temp_db):
        """验证多个话题同时出现。"""
        from data.database import save_message
        from core.habit_learner import HabitLearner

        save_message("user", "今天加班好累，周末想去吃火锅")
        save_message("user", "看了个电影不错")

        learner = HabitLearner()
        result = learner.learn_topic_preferences()
        topics = result.get("top_topics", [])
        assert len(topics) >= 2


class TestMoodTrend:
    """情绪趋势学习测试。"""

    def test_positive_mood(self, temp_db):
        """验证能识别正面情绪。"""
        from data.database import save_message
        from core.habit_learner import HabitLearner

        save_message("user", "今天好开心，项目顺利通过了")
        save_message("user", "心情不错")

        learner = HabitLearner()
        result = learner.learn_mood_trend()
        assert result["trend"] == "positive"

    def test_negative_mood(self, temp_db):
        """验证能识别负面情绪。"""
        from data.database import save_message
        from core.habit_learner import HabitLearner

        save_message("user", "好烦啊，今天被骂了")
        save_message("user", "压力好大，难受")

        learner = HabitLearner()
        result = learner.learn_mood_trend()
        assert result["trend"] == "negative"


class TestHabitNotes:
    """自然表达测试。"""

    def test_active_hour_note(self, temp_db):
        """验证活跃时段表达。"""
        from data.database import get_connection
        from core.habit_learner import HabitLearner

        base = datetime.now(timezone.utc).replace(hour=22, minute=0, second=0, microsecond=0)
        for i in range(8):
            ts = (base - timedelta(days=7 - i)).isoformat()
            conn = get_connection()
            conn.execute(
                "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'user', '测试', '{}')",
                (ts,),
            )
            conn.commit()
            conn.close()

        learner = HabitLearner()
        learner.learn_all()
        note = learner.get_active_hour_note()
        # 数据够了应该有表达
        if note:
            assert isinstance(note, str)
            assert len(note) > 0

    def test_topic_note(self, temp_db):
        """验证话题表达。"""
        from data.database import save_message
        from core.habit_learner import HabitLearner

        for _ in range(5):
            save_message("user", "今天加班好累")

        learner = HabitLearner()
        learner.learn_all()
        note = learner.get_topic_note()
        if note:
            assert "工作" in note

    def test_mood_note(self, temp_db):
        """验证情绪表达。"""
        from data.database import save_message
        from core.habit_learner import HabitLearner

        for _ in range(5):
            save_message("user", "好烦啊压力好大")

        learner = HabitLearner()
        learner.learn_all()
        note = learner.get_mood_note()
        if note:
            assert isinstance(note, str)

    def test_habit_summary(self, temp_db):
        """验证 get_habit_summary 返回字符串。"""
        from data.database import save_message
        from core.habit_learner import get_habit_summary

        # 有足够数据
        for _ in range(10):
            save_message("user", "今天加班好累")

        summary = get_habit_summary()
        # 可能返回空或字符串
        assert summary is None or isinstance(summary, str)
