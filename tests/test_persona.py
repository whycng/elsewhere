"""
test_persona.py — 人设系统测试

验证：
- 人设基本信息
- 每日状态生成
- 时段变化
- 情绪一致性
"""

import pytest


class TestPersonaConfig:
    """人设基础信息测试。"""

    def test_persona_has_basic_info(self, persona):
        """验证人设包含基本信息。"""
        summary = persona.get_persona_summary()
        assert "小鹿" in summary
        assert "24岁" in summary
        assert "杭州" in summary
        assert "设计师" in summary

    def test_persona_summary_includes_traits(self, persona):
        """验证人设摘要包含性格特点。"""
        summary = persona.get_persona_summary()
        assert "慢热" in summary or "观察力" in summary

    def test_custom_config(self):
        """验证自定义人设生效。"""
        from core.persona import Persona, PersonaConfig
        config = PersonaConfig(
            name="小星",
            age=22,
            city="成都",
            occupation="插画师",
            personality_traits=["活泼", "话多"],
            likes=["吃火锅", "看漫画"],
            hates=["熬夜"],
        )
        p = Persona(config=config)
        summary = p.get_persona_summary()
        assert "小星" in summary
        assert "成都" in summary
        assert "插画师" in summary


class TestPersonaState:
    """每日状态测试。"""

    def test_state_has_required_fields(self, persona):
        """验证状态包含所有必要字段。"""
        state = persona.get_current_state()
        required = ["name", "age", "city", "occupation",
                     "current_activity", "mood", "energy", "response_style"]
        for key in required:
            assert key in state, f"缺少字段: {key}"

    def test_energy_varies_by_hour(self, persona):
        """验证不同时段精力不同。"""
        morning = persona.get_current_state(hour=9)
        midnight = persona.get_current_state(hour=3)

        # 早上精力高，凌晨精力低
        assert morning["energy"] != midnight["energy"] or morning["response_style"] != midnight["response_style"]

    def test_activity_changes_by_time(self, persona):
        """验证不同时段活动不同。"""
        work_hour = persona.get_current_state(hour=10, is_weekend=False)
        sleep_hour = persona.get_current_state(hour=3, is_weekend=False)

        assert work_hour["current_activity"] != sleep_hour["current_activity"]

    def test_weekend_activity_different(self, persona):
        """验证周末和工作日活动不同。"""
        weekday = persona.get_current_state(hour=10, is_weekend=False)
        weekend = persona.get_current_state(hour=10, is_weekend=True)
        # 不一定每次不同（有随机），但至少有一次不同
        weekday_acts = set()
        weekend_acts = set()
        for _ in range(20):
            weekday_acts.add(persona.get_current_state(hour=10, is_weekend=False)["current_activity"])
            weekend_acts.add(persona.get_current_state(hour=10, is_weekend=True)["current_activity"])

        # 周末和工作日的活动集合有差异
        assert weekday_acts != weekend_acts


class TestPersonaDailyLife:
    """日常生成测试。"""

    def test_today_note_varies(self, persona):
        """验证每日笔记有时有有时无。"""
        notes = set()
        for _ in range(30):
            note = persona.life.get_today_note()
            notes.add(note)
        # 应该既有 None 也有实际内容
        assert None in notes
        assert len(notes) > 1

    def test_weather_note_optional(self, persona):
        """验证天气笔记是可选出现的。"""
        weathers = set()
        for _ in range(20):
            w = persona.life.get_weather_note()
            weathers.add(w)
        assert None in weathers  # 有时不提天气

    def test_mood_consistent_same_day(self, persona):
        """验证同一天内情绪基本一致（种子相同）。"""
        # 重新创建让种子一致
        from core.persona import Persona
        p1 = Persona()
        p2 = Persona()
        mood1 = p1.life.get_mood(15)
        mood2 = p2.life.get_mood(15)
        assert mood1 == mood2  # 同一天、同一时段情绪相同


class TestResponseStyle:
    """回复风格测试。"""

    def test_style_mapped_from_mood(self, persona):
        """验证情绪正确映射到回复风格。"""
        state = persona.get_current_state()
        style = state["response_style"]
        assert style in ["简短", "迷糊", "松散", "懒散", "平淡", "正常", "活跃"]

    def test_low_energy_styles(self, persona):
        """验证低精力时回复风格偏短。"""
        state = persona.get_current_state(hour=3)
        assert state["energy"] == "低"
        assert state["response_style"] in ["简短", "迷糊"]
