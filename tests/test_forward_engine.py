"""
test_forward_engine.py — 前向推演引擎测试

验证：
- 事件时间窗口计算
- 不同窗口的自然表达
- 结果闭环
- 关系阶段影响
- 无事件时返回空
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch


class TestEventEvaluation:
    """事件评估测试。"""

    def test_event_tomorrow_is_upcoming(self, temp_db):
        """验证明天的事件触发 upcoming 窗口。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
        add_event("面试", category="工作", status="upcoming",
                   target_date=tomorrow, valence=3)

        engine = ForwardEngine()
        events = engine.check_events()
        assert len(events) == 1
        assert events[0]["window"] == "upcoming"
        assert events[0]["days_until"] == 1

    def test_event_today_triggers(self, temp_db):
        """验证今天的事件触发 today 窗口。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        today = datetime.now(timezone.utc).date().isoformat()
        add_event("体检", category="健康", status="upcoming",
                   target_date=today)

        engine = ForwardEngine()
        events = engine.check_events()
        assert len(events) == 1
        assert events[0]["window"] == "today"
        assert events[0]["days_until"] == 0

    def test_yesterday_is_follow_up(self, temp_db):
        """验证昨天的事件触发 follow_up 窗口。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        add_event("考试", category="工作", status="upcoming",
                   target_date=yesterday, valence=-3)

        engine = ForwardEngine()
        events = engine.check_events()
        assert len(events) == 1
        assert events[0]["window"] == "follow_up"
        assert events[0]["days_until"] == -1

    def test_two_days_ago_is_late_follow_up(self, temp_db):
        """验证 2 天前的事件触发 late_follow_up 窗口。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        two_days_ago = (datetime.now(timezone.utc) - timedelta(days=2)).date().isoformat()
        add_event("交报告", category="工作", status="upcoming",
                   target_date=two_days_ago)

        engine = ForwardEngine()
        events = engine.check_events()
        assert len(events) == 1
        assert events[0]["window"] == "late_follow_up"

    def test_far_future_no_trigger(self, temp_db):
        """验证太远的事件不触发。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        far = (datetime.now(timezone.utc) + timedelta(days=7)).date().isoformat()
        add_event("旅行", category="生活", status="upcoming",
                   target_date=far)

        engine = ForwardEngine()
        events = engine.check_events()
        assert len(events) == 0

    def test_old_event_no_trigger(self, temp_db):
        """验证太旧的事件不触发。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        old = (datetime.now(timezone.utc) - timedelta(days=10)).date().isoformat()
        add_event("旧事", category="生活", status="upcoming",
                   target_date=old)

        engine = ForwardEngine()
        events = engine.check_events()
        assert len(events) == 0

    def test_resolved_event_ignored(self, temp_db):
        """验证已解决的事件不再触发。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        eid = add_event("已完成的事", category="工作", status="upcoming",
                         target_date=yesterday)

        # 先解决
        engine = ForwardEngine()
        engine.resolve_event(eid)

        events = engine.check_events()
        assert len(events) == 0


class TestMultipleEvents:
    """多事件场景测试。"""

    def test_multiple_events_return_all(self, temp_db):
        """验证多个事件同时触发。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        today = datetime.now(timezone.utc).date().isoformat()
        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()

        add_event("体检", category="健康", status="upcoming", target_date=today)
        add_event("面试", category="工作", status="upcoming", target_date=tomorrow)

        engine = ForwardEngine()
        events = engine.check_events()
        assert len(events) == 2

    def test_no_events_returns_empty(self, temp_db):
        """验证没有事件时返回空。"""
        from core.forward_engine import ForwardEngine

        engine = ForwardEngine()
        events = engine.check_events()
        assert events == []


class TestExpressions:
    """自然表达测试。"""

    def test_upcoming_expression_contains_title(self, temp_db):
        """验证 upcoming 表达包含事件标题。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
        add_event("面试", category="工作", status="upcoming",
                   target_date=tomorrow, valence=3)

        engine = ForwardEngine()
        events = engine.check_events()
        assert "面试" in events[0]["expression"]

    def test_today_expression_contains_title(self, temp_db):
        """验证 today 表达包含事件标题。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        today = datetime.now(timezone.utc).date().isoformat()
        add_event("做PPT", category="工作", status="upcoming",
                   target_date=today)

        engine = ForwardEngine()
        events = engine.check_events()
        assert "PPT" in events[0]["expression"]

    def test_follow_up_expression_contains_title(self, temp_db):
        """验证 follow_up 表达包含事件标题。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        add_event("考试", category="工作", status="upcoming",
                   target_date=yesterday)

        engine = ForwardEngine()
        events = engine.check_events()
        assert "考试" in events[0]["expression"]


class TestResolve:
    """结果闭环测试。"""

    def test_resolve_by_title(self, temp_db):
        """验证按标题解决事件。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        add_event("面试", category="工作", status="upcoming",
                   target_date=yesterday)

        ForwardEngine().resolve_by_title("面试")
        events = ForwardEngine().check_events()
        assert len(events) == 0

    def test_resolve_only_matching(self, temp_db):
        """验证只解决匹配的事件。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        add_event("面试", category="工作", status="upcoming",
                   target_date=yesterday)
        add_event("体检", category="健康", status="upcoming",
                   target_date=yesterday)

        ForwardEngine().resolve_by_title("面试")
        events = ForwardEngine().check_events()
        # 只有体检还在
        assert len(events) == 1
        assert "体检" in events[0]["event"]["title"]


class TestGetForwardReminders:
    """便捷函数测试。"""

    def test_reminders_contain_expressions(self, temp_db):
        """验证 get_forward_reminders 返回表达列表。"""
        from data.database import add_event
        from core.forward_engine import get_forward_reminders

        today = datetime.now(timezone.utc).date().isoformat()
        add_event("签约", category="工作", status="upcoming",
                   target_date=today)

        reminders = get_forward_reminders()
        assert len(reminders) >= 1
        assert "签约" in reminders[0]

    def test_no_reminders_when_empty(self, temp_db):
        """验证无事件时返回空列表。"""
        from core.forward_engine import get_forward_reminders
        assert get_forward_reminders() == []
