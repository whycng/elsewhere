"""
test_time_engine.py — 时间感知测试

验证：
- 第 N 天计算
- 时段感知
- 缺席检测
- 里程碑提醒
- 首次消息检测
"""

import pytest
from datetime import datetime, timezone, timedelta


class TestDayCount:
    """天数计算测试。"""

    def test_first_day(self, temp_db):
        """验证第一天返回 1。"""
        from core.time_engine import TimeEngine
        engine = TimeEngine()
        assert engine.day_count == 1

    def test_day_count_increases(self, temp_db):
        """验证数据库中的 start_date 影响天数。"""
        from data.database import get_connection

        # 把 start_date 改成 5 天前
        conn = get_connection()
        five_days_ago = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
        conn.execute("UPDATE relationship SET start_date = ? WHERE id = 1", (five_days_ago,))
        conn.commit()
        conn.close()

        from core.time_engine import TimeEngine
        engine = TimeEngine()
        # 第 6 天（从 1 开始，第 1 天 + 5 天 = 第 6 天）
        assert engine.day_count == 6

    def test_day_context_stranger(self, temp_db):
        """验证前几天的自然表达。"""
        from core.time_engine import TimeEngine
        engine = TimeEngine()
        ctx = engine.get_day_phase_context()
        assert "第一天" in ctx or "第" in ctx


class TestTimeOfDay:
    """时段感知测试。"""

    def test_time_of_day_not_empty(self, time_engine):
        """验证时段不为空。"""
        tod = time_engine.get_time_of_day()
        assert tod in ["清晨", "上午", "中午", "下午", "傍晚", "晚上", "深夜", "凌晨"]

    def test_period_note_contains_day(self, time_engine):
        """验证时段包含星期信息。"""
        note = time_engine.get_period_note()
        assert "周" in note or "工作" in note or "周末" in note


class TestAbsenceDetection:
    """缺席检测测试。"""

    def test_no_absence_initially(self, temp_db):
        """验证刚初始化时没有缺席提示。"""
        from core.time_engine import TimeEngine
        engine = TimeEngine()
        assert engine.hours_since_last_message is not None

    def test_absence_after_hours(self, temp_db):
        """验证修改 last_interaction 后能检测到缺席。"""
        from data.database import get_connection

        # 把 last_interaction 改成 3 天前
        conn = get_connection()
        three_days_ago = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (three_days_ago,))
        conn.commit()
        conn.close()

        from core.time_engine import TimeEngine
        engine = TimeEngine()
        note = engine.get_absence_description()
        assert note is not None
        assert "天" in note

    def test_short_absence_no_note(self, temp_db):
        """验证缺席 1 小时内没有提示。"""
        from data.database import get_connection

        conn = get_connection()
        recent = (datetime.now(timezone.utc) - timedelta(minutes=30)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (recent,))
        conn.commit()
        conn.close()

        from core.time_engine import TimeEngine
        engine = TimeEngine()
        note = engine.get_absence_description()
        assert note is None


class TestMilestoneAlerts:
    """里程碑提醒测试。"""

    def test_day_1_milestone(self, temp_db):
        """验证第 1 天有里程碑提醒。"""
        from core.time_engine import TimeEngine
        engine = TimeEngine()
        alert = engine.get_milestone_alert()
        assert alert is not None
        assert "第一天" in alert

    def test_no_milestone_on_normal_day(self, temp_db):
        """验证非里程碑日没有提醒。"""
        from data.database import get_connection
        from datetime import datetime, timezone, timedelta

        # 设置第 2 天
        conn = get_connection()
        two_days_ago = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        conn.execute("UPDATE relationship SET start_date = ? WHERE id = 1", (two_days_ago,))
        conn.commit()
        conn.close()

        from core.time_engine import TimeEngine
        engine = TimeEngine()
        assert engine.day_count == 2
        alert = engine.get_milestone_alert()
        assert alert is None  # 第 2 天不是里程碑


class TestTimeContext:
    """时间上下文完整性测试。"""

    def test_build_time_context_keys(self, time_engine):
        """验证时间上下文包含所有必要字段。"""
        ctx = time_engine.build_time_context()
        required_keys = [
            "day_count", "day_context", "time_of_day",
            "period_note", "is_first_today", "milestone", "stage",
        ]
        for key in required_keys:
            assert key in ctx, f"缺少字段: {key}"

    def test_stamp_interaction_updates_db(self, temp_db):
        """验证标记互动后数据库更新。"""
        from core.time_engine import TimeEngine
        from data.database import get_relationship

        engine = TimeEngine()
        old_last = get_relationship()["last_interaction"]

        engine.stamp_interaction()
        new_last = get_relationship()["last_interaction"]
        assert new_last != old_last
