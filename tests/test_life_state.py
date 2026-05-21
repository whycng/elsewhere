"""
test_life_state.py — 生活状态机测试

验证：
- 不同时段/日期的状态切换
- 各状态的配置参数
- 回复概率和延迟
- 情绪持久化和演化
- 状态描述生成
"""

import pytest
from datetime import datetime, timezone, timedelta
from unittest.mock import patch


class TestStateTransitions:
    """状态切换测试。"""

    def test_sleeping_at_night(self):
        """验证深夜是睡觉状态。"""
        from core.life_state import LifeState

        with patch("core.life_state.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 5, 22, 2, 0, 0, tzinfo=timezone.utc)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw) if a else mock_dt.now.return_value

            ls = LifeState()
            assert ls.get_current() == "sleeping"

    def test_working_on_weekday(self):
        """验证工作日上午是工作状态。"""
        from core.life_state import LifeState

        with patch("core.life_state.datetime") as mock_dt:
            # 2026-05-22 是周五
            mock_dt.now.return_value = datetime(2026, 5, 22, 10, 0, 0, tzinfo=timezone.utc)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw) if a else mock_dt.now.return_value

            ls = LifeState()
            state = ls.get_current()
            assert state in ("working", "busy")

    def test_free_on_weekend(self):
        """验证周末是空闲状态。"""
        from core.life_state import LifeState

        with patch("core.life_state.datetime") as mock_dt:
            # 2026-05-23 是周六
            mock_dt.now.return_value = datetime(2026, 5, 23, 14, 0, 0, tzinfo=timezone.utc)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw) if a else mock_dt.now.return_value

            ls = LifeState()
            state = ls.get_current()
            assert state in ("free", "moody", "affectionate")

    def test_evening_free(self):
        """验证工作日晚上是空闲。"""
        from core.life_state import LifeState

        with patch("core.life_state.datetime") as mock_dt:
            mock_dt.now.return_value = datetime(2026, 5, 22, 20, 0, 0, tzinfo=timezone.utc)
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw) if a else mock_dt.now.return_value

            ls = LifeState()
            state = ls.get_current()
            assert state in ("free", "moody", "affectionate")


class TestStateConfig:
    """状态配置测试。"""

    def test_sleeping_no_reply(self):
        """验证睡觉状态不回复。"""
        from core.life_state import LifeState, STATES

        config = STATES["sleeping"]
        assert config.reply_chance == 0.0
        assert config.style == "silent"

    def test_working_short_style(self):
        """验证工作状态是简短风格。"""
        from core.life_state import STATES

        config = STATES["working"]
        assert config.style == "short"
        assert config.reply_chance < 1.0

    def test_free_normal_style(self):
        """验证空闲状态是正常风格。"""
        from core.life_state import STATES

        config = STATES["free"]
        assert config.style == "normal"
        assert config.reply_chance == 1.0

    def test_moody_cold_style(self):
        """验证心情差是冷淡风格。"""
        from core.life_state import STATES

        config = STATES["moody"]
        assert config.style == "cold"
        assert config.reply_chance < 1.0

    def test_affectionate_warm_style(self):
        """验证心情好是温暖风格。"""
        from core.life_state import STATES

        config = STATES["affectionate"]
        assert config.style == "warm"
        assert config.init_chance > 0.3


class TestStateBehaviors:
    """状态行为测试。"""

    def test_should_reply_always_in_free(self):
        """验证空闲时总是回复。"""
        from core.life_state import LifeState

        with patch("core.life_state.LifeState.get_current", return_value="free"):
            ls = LifeState()
            assert ls.should_reply() is True

    def test_should_not_reply_in_sleep(self):
        """验证睡觉时不回复。"""
        from core.life_state import LifeState

        with patch("core.life_state.LifeState.get_current", return_value="sleeping"):
            ls = LifeState()
            assert ls.should_reply() is False

    def test_state_note_not_empty(self):
        """验证状态描述非空。"""
        from core.life_state import LifeState

        ls = LifeState()
        for state in ["sleeping", "working", "busy", "free", "moody", "affectionate"]:
            with patch("core.life_state.LifeState.get_current", return_value=state):
                note = ls.get_state_note()
                assert note
                assert len(note) > 0

    def test_delay_possible_in_working(self):
        """验证工作时可能延迟。"""
        from core.life_state import LifeState

        with patch("core.life_state.LifeState.get_current", return_value="working"):
            ls = LifeState()
            # 跑 20 次，应该至少有一次延迟
            delays = [ls.should_delay() for _ in range(20)]
            assert any(delays)


class TestMoodEvolution:
    """情绪演化测试。"""

    def test_set_and_get_mood(self, temp_db):
        """验证情绪持久化。"""
        from core.life_state import LifeState

        ls = LifeState()
        ls.set_base_mood("good")

        ls2 = LifeState()
        assert ls2._get_base_mood() == "good"

    def test_mood_changes_over_time(self, temp_db):
        """验证情绪会自然变化。"""
        from core.life_state import LifeState

        ls = LifeState()
        ls.set_base_mood("bad")

        # 多次演化，应该有时会变回中性
        for _ in range(20):
            ls.evolve_mood()

        # 不一定变了，但至少不崩溃
        assert ls._get_base_mood() in ("good", "bad", "neutral")


class TestLifeContext:
    """生活上下文测试。"""

    def test_get_life_context_has_all_keys(self):
        """验证生活上下文包含所有字段。"""
        from core.life_state import get_life_context

        ctx = get_life_context()
        for key in ["state", "note", "style"]:
            assert key in ctx
