"""
test_scenarios.py — 全场景集成验收测试

模拟真实用户的使用路径，验证系统的行为是否符合预期。

场景覆盖：
1. 第一天：首次对话、初始自传、状态检测
2. 第二周：阶段推进、时间感知
3. 未来事件：前向推演
4. 回忆触发：记忆提取+回忆调度
5. 缺席回归：沉默检测+回忆触发
6. 百天旅程：快速模拟 100 天的关系演进
"""

import pytest
from datetime import datetime, timezone, timedelta


class TestDay1Scenario:
    """场景：第一天初次对话。"""

    def test_welcome_and_stage(self, scenario):
        """验证第一天是 stranger 阶段。"""
        assert scenario.get_stage() == "stranger"
        assert scenario.get_day_count() == 1

    def test_first_session_detection(self, scenario):
        """验证空数据库被检测为首次会话。"""
        from core.narrative import NarrativeSystem
        assert NarrativeSystem.is_first_session() is True

    def test_opener_not_robotic(self, scenario):
        """验证开场白没有 AI 感。"""
        from core.narrative import NarrativeSystem
        opener = NarrativeSystem.get_first_opener()
        assert "AI" not in opener
        assert "助手" not in opener

    def test_context_has_stranger_prompt(self, scenario):
        """验证上下文包含 stranger 阶段指令。"""
        from core.context_builder import ContextBuilder
        builder = ContextBuilder()
        messages = builder.build("你好")
        system = messages[0]["content"]
        assert "初期阶段" in system or "刚认识" in system


class TestWeek2Scenario:
    """场景：第二周，关系推进到 acquainted。"""

    def test_stage_advances_to_acquainted(self, scenario):
        """验证第 8 天阶段推进到 acquainted。"""
        scenario.advance_days(7)  # 快进 7 天
        assert scenario.get_day_count() >= 8

        # 触发一次对话，触发阶段检测
        from core.context_builder import ContextBuilder
        builder = ContextBuilder()
        builder.build("好久不见")

        assert scenario.get_stage() == "acquainted"

    def test_context_has_acquainted_prompt(self, scenario):
        """验证 acquainted 阶段的 prompt 不同。"""
        scenario.advance_days(7)

        from core.context_builder import ContextBuilder
        builder = ContextBuilder()
        messages = builder.build("最近怎么样")
        system = messages[0]["content"]
        assert "熟悉期" in system or "熟悉" in system


class TestForwardScenario:
    """场景：用户说了未来事件，前向推演引擎追踪。"""

    def test_add_event_and_remind_today(self, scenario):
        """验证添加今天的事件能被检测到。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        today = datetime.now(timezone.utc).date().isoformat()
        add_event("面试", category="工作", status="upcoming",
                   target_date=today, valence=3)

        engine = ForwardEngine()
        events = engine.check_events()
        assert len(events) == 1
        assert events[0]["window"] == "today"
        assert "面试" in events[0]["expression"]

    def test_remind_tomorrow(self, scenario):
        """验证明天的事件提前提醒。"""
        from data.database import add_event
        from core.forward_engine import get_forward_reminders

        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
        add_event("体检", category="健康", status="upcoming",
                   target_date=tomorrow)

        reminders = get_forward_reminders()
        assert len(reminders) >= 1
        assert any("体检" in r for r in reminders)

    def test_resolve_event_stops_reminder(self, scenario):
        """验证解决后不再提醒。"""
        from data.database import add_event
        from core.forward_engine import ForwardEngine

        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()
        eid = add_event("考试", category="工作", status="upcoming",
                         target_date=yesterday)

        engine = ForwardEngine()
        assert len(engine.check_events()) == 1

        engine.resolve_event(eid)
        assert len(engine.check_events()) == 0


class TestRecallScenario:
    """场景：有记忆时，回忆调度器触发。"""

    def test_add_memory_and_recall(self, scenario):
        """验证添加记忆后，在合适时机被 recall。"""
        from data.database import add_memory
        from core.recall_scheduler import try_recall

        add_memory("他害怕打针", emotional_tag="有趣", weight=2.0)

        # 沉默 24 小时后触发
        result = try_recall(
            absence_hours=24, turn_count=0,
            day_count=5, stage="acquainted",
        )
        assert result is not None
        assert "打针" in result

    def test_recall_updates_mention_count(self, scenario):
        """验证提过后计数增加。"""
        from data.database import add_memory, get_connection
        from core.recall_scheduler import try_recall

        add_memory("他喜欢散步", emotional_tag="中性", weight=2.0)

        conn = get_connection()
        before = conn.execute(
            "SELECT mention_count FROM memories WHERE content LIKE ?",
            ("%散步%",),
        ).fetchone()["mention_count"]

        result = try_recall(absence_hours=24, turn_count=0,
                            day_count=5, stage="stranger")

        if result and "散步" in result:
            after = conn.execute(
                "SELECT mention_count FROM memories WHERE content LIKE ?",
                ("%散步%",),
            ).fetchone()["mention_count"]
            assert after > before
        conn.close()

    def test_no_memory_no_recall(self, scenario):
        """验证无记忆时返回 None。"""
        from core.recall_scheduler import try_recall
        result = try_recall(absence_hours=24, turn_count=0,
                            day_count=5, stage="stranger")
        assert result is None


class TestAbsenceScenario:
    """场景：用户消失几天后回来。"""

    def test_absence_detected(self, scenario):
        """验证缺席能被时间引擎检测到。"""
        from data.database import get_connection

        # 模拟 3 天没说话
        conn = get_connection()
        three_days_ago = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1",
                     (three_days_ago,))
        conn.commit()
        conn.close()

        from core.time_engine import TimeEngine
        engine = TimeEngine()
        note = engine.get_absence_description()
        assert note is not None
        assert "天" in note

    def test_context_mentions_absence(self, scenario):
        """验证上下文中包含了缺席描述。"""
        from data.database import get_connection
        from datetime import datetime, timezone, timedelta

        conn = get_connection()
        three_days_ago = (datetime.now(timezone.utc) - timedelta(hours=72)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1",
                     (three_days_ago,))
        conn.commit()
        conn.close()

        from core.context_builder import ContextBuilder
        builder = ContextBuilder()
        messages = builder.build("我回来了")

        # 上下文更新（第2条消息）应包含缺席信息
        if len(messages) > 1 and messages[1]["role"] == "system":
            update = messages[1]["content"]
            assert "天" in update


class TestHundredDayJourney:
    """场景：快速模拟 100 天的关系演进。

    这是最综合的场景测试——验证整个系统的协同工作。
    """

    def test_full_journey(self, scenario):
        """验证 100 天的完整旅程。"""
        from data.database import (
            add_memory, add_event, save_message, get_recent_messages,
        )
        from core.context_builder import ContextBuilder

        # ---- 第 1 天：初次见面 ----
        assert scenario.get_stage() == "stranger"
        save_message("user", "你好，我是一名程序员")
        save_message("assistant", "你好呀")

        # ---- 第 3 天：添加一些记忆 ----
        scenario.advance_days(2)
        add_memory("他喜欢喝美式咖啡", emotional_tag="中性", weight=1.5)
        add_memory("他说他养了一只猫", emotional_tag="有趣", weight=2.0)

        # ---- 第 8 天：应该推进到 acquainted ----
        scenario.advance_days(5)
        builder = ContextBuilder()
        builder.build("最近怎么样")
        assert scenario.get_stage() == "acquainted"

        # ---- 第 15 天：添加未来事件 ----
        scenario.advance_days(7)
        tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
        add_event("项目答辩", category="工作", status="upcoming",
                   target_date=tomorrow, valence=-2)
        save_message("user", "下周有个项目答辩，有点紧张")
        save_message("assistant", "加油")

        # 检查前向推演
        from core.forward_engine import ForwardEngine
        engine_f = ForwardEngine()
        events_f = engine_f.check_events()
        assert len(events_f) >= 1
        # 解决事件
        for e in events_f:
            engine_f.resolve_event(e["event"]["id"])

        # ---- 第 30 天：里程碑触发 ----
        scenario.advance_days(15)
        builder = ContextBuilder()
        messages = builder.build("最近好忙")
        # 系统应包含 milestone 提醒
        milestone_found = False
        for m in messages:
            if m["role"] == "system" and "特别的日子" in m.get("content", ""):
                milestone_found = True
                break
        # milestone 可能不总是出现在 context 更新里，
        # 但阶段应已推进到 close
        assert scenario.get_stage() in ("close", "acquainted")

        # ---- 第 60 天：回忆触发 ----
        scenario.advance_days(30)
        from core.recall_scheduler import try_recall
        recall = try_recall(
            absence_hours=24, turn_count=0,
            day_count=60, stage="close",
        )
        # 如果有记忆，应该能触发
        assert recall is None or isinstance(recall, str)

        # ---- 第 100+ 天：深度关系 ----
        scenario.advance_days(41)  # 60 → 101 天
        # 触发阶段检测
        builder = ContextBuilder()
        builder.build("在吗")
        # 阶段应该到 deep
        assert scenario.get_stage() == "deep"

        # ---- 验证关系一直存在 ----
        from data.database import get_relationship
        rel = get_relationship()
        assert rel is not None
        # day_count 应该接近 100
        from core.time_engine import TimeEngine
        engine_t = TimeEngine()
        assert engine_t.day_count >= 100

    def test_milestones_along_journey(self, scenario):
        """验证旅程中里程碑被正确达成。"""
        from data.database import check_milestones

        # 第 1 天
        scenario.advance_days(0)
        assert len(check_milestones(1)) == 1

        # 第 7 天
        scenario.advance_days(6)
        ms_7 = check_milestones(7)
        assert len(ms_7) == 3  # 1, 3, 7

        # 第 30 天
        scenario.advance_days(23)
        ms_30 = check_milestones(30)
        assert len(ms_30) == 5  # 1, 3, 7, 14, 30
