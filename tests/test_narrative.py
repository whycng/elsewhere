"""
test_narrative.py — 初始自传系统测试

验证：
- 首次会话检测
- 开场白生成
- 画像提取（年龄/职业/地点/兴趣）
- 画像存储与读取
- 自动提取入口
"""

import pytest
import json


class TestFirstSession:
    """首次会话检测测试。"""

    def test_empty_db_is_first_session(self, temp_db):
        """验证空数据库判定为首次会话。"""
        from core.narrative import NarrativeSystem
        assert NarrativeSystem.is_first_session() is True

    def test_after_one_message_is_first(self, temp_db):
        """验证只有一条消息仍是首次会话。"""
        from core.narrative import NarrativeSystem
        from data.database import save_message

        save_message("user", "你好")
        assert NarrativeSystem.is_first_session() is True

    def test_after_two_messages_not_first(self, temp_db):
        """验证两条以上消息不是首次会话。"""
        from core.narrative import NarrativeSystem
        from data.database import save_message

        save_message("user", "你好")
        save_message("assistant", "你好呀")
        assert NarrativeSystem.is_first_session() is False


class TestOpeners:
    """开场白测试。"""

    def test_opener_not_empty(self):
        """验证开场白非空。"""
        from core.narrative import NarrativeSystem
        opener = NarrativeSystem.get_first_opener()
        assert opener
        assert len(opener) > 5

    def test_opener_not_robotic(self):
        """验证开场白没有 AI 感。"""
        from core.narrative import NarrativeSystem
        opener = NarrativeSystem.get_first_opener()
        ai_phrases = ["你好，我是AI", "我是助手", "有什么可以帮助"]
        for phrase in ai_phrases:
            assert phrase not in opener

    def test_follow_up_not_empty(self):
        """验证引导语非空。"""
        from core.narrative import NarrativeSystem
        fu = NarrativeSystem.get_follow_up()
        assert fu and len(fu) > 0

    def test_wrap_up_not_empty(self):
        """验证收尾语非空。"""
        from core.narrative import NarrativeSystem
        wu = NarrativeSystem.get_wrap_up()
        assert wu and len(wu) > 0


class TestProfileExtraction:
    """画像提取测试。"""

    def test_extract_age(self):
        """验证年龄提取。"""
        from core.narrative import NarrativeSystem

        profile = NarrativeSystem.extract_profile_from_history([
            {"role": "user", "content": "你好，我今年26岁，是一名程序员"},
        ])
        assert profile is not None
        assert profile["age"] == 26

    def test_extract_location(self):
        """验证地点提取。"""
        from core.narrative import NarrativeSystem

        profile = NarrativeSystem.extract_profile_from_history([
            {"role": "user", "content": "我在上海市工作，做产品经理"},
        ])
        assert profile is not None
        assert profile["location"] is not None
        assert "上海" in profile["location"]

    def test_extract_interests(self):
        """验证兴趣提取。"""
        from core.narrative import NarrativeSystem

        profile = NarrativeSystem.extract_profile_from_history([
            {"role": "user", "content": "平时喜欢打游戏和看电影"},
        ])
        assert profile is not None
        assert "打游戏" in str(profile["interests"]) or "喜欢" in str(profile["interests"])

    def test_extract_from_multiple_messages(self):
        """验证多条消息合并提取。"""
        from core.narrative import NarrativeSystem

        profile = NarrativeSystem.extract_profile_from_history([
            {"role": "user", "content": "我在深圳工作"},
            {"role": "assistant", "content": "哦深圳"},
            {"role": "user", "content": "今年28岁，做设计的"},
        ])
        assert profile is not None
        # 至少提取到年龄或地点
        assert profile["age"] == 28 or profile["location"] is not None

    def test_empty_input_returns_none(self):
        """验证空输入返回 None。"""
        from core.narrative import NarrativeSystem
        profile = NarrativeSystem.extract_profile_from_history([])
        assert profile is None


class TestProfilePersistence:
    """画像持久化测试。"""

    def test_save_and_load(self, temp_db):
        """验证画像能存储并读取。"""
        from core.narrative import NarrativeSystem

        profile = {
            "name": None,
            "age": 28,
            "location": "北京",
            "job": None,
            "interests": ["打游戏", "看电影"],
            "personality_notes": ["提到工作"],
            "extracted_at": "2026-01-01T00:00:00",
        }

        NarrativeSystem.save_profile(profile)
        loaded = NarrativeSystem.load_profile()
        assert loaded is not None
        assert loaded["age"] == 28
        assert "北京" in loaded["location"]

    def test_overwrite_old_profile(self, temp_db):
        """验证新画像覆盖旧画像。"""
        from core.narrative import NarrativeSystem

        NarrativeSystem.save_profile({"age": 25, "location": "上海"})
        NarrativeSystem.save_profile({"age": 26, "location": "北京"})

        loaded = NarrativeSystem.load_profile()
        assert loaded["age"] == 26
        assert loaded["location"] == "北京"

    def test_summary_generation(self, temp_db):
        """验证画像摘要生成。"""
        from core.narrative import NarrativeSystem

        NarrativeSystem.save_profile({
            "age": 26,
            "location": "上海",
            "interests": ["打游戏", "看电影"],
        })
        summary = NarrativeSystem.get_profile_summary()
        assert summary is not None
        assert "26岁" in summary
        assert "上海" in summary

    def test_no_profile_returns_none(self, temp_db):
        """验证无画像时返回 None。"""
        from core.narrative import NarrativeSystem
        assert NarrativeSystem.load_profile() is None
        assert NarrativeSystem.get_profile_summary() is None
