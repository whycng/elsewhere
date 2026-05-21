"""
narrative.py — 初始自传系统

对应设计文档：
"用户第一次来，不是填资料，而是向她讲述自己的人生。"

核心设计：
- 检测是否首次对话，引导用户自然地分享
- 从对话中自动提取用户画像
- 画像存入数据库，后续用于 system prompt
- 用户不想说也可以跳过
"""

import json
import random
from typing import Optional, List, Dict
from datetime import datetime, timezone

from data.database import (
    get_recent_messages,
    save_message,
    get_relationship,
    get_connection,
    add_memory,
    add_event,
)

# 画像存储在 relationship 表的哪个字段？
# 用 metadata 扩展——简单加一个 user_profile 字段
# 实际上我们用一张独立的 profile 表，或者存 JSON 到 relationship 表
# 最简方案：存到 events 表里（特殊标记）

PROFILE_TAG = "__user_profile__"


class NarrativeSystem:
    """初始自传系统。

    检测用户是否是第一次来，引导分享，自动提取画像。
    """

    @staticmethod
    def is_first_session() -> bool:
        """判断是否是第一次对话（消息数 <= 1）。"""
        msgs = get_recent_messages(limit=2)
        return len(msgs) <= 1

    @staticmethod
    def get_first_opener() -> str:
        """生成第一次对话的开场白。

        不是"你好，我是AI助手"，而是自然地开始关系。
        """
        openers = [
            "嗯…突然不知道说什么。要不你先介绍一下自己？",
            "你好呀。虽然不知道从哪开始，但你可以先说说你是个什么样的人。",
            "嗨。我其实不太会主动找话题，要不你先说说你的事？",
            "你好。有点不知道该怎么开场，你来说说你吧。",
        ]
        return random.choice(openers)

    @staticmethod
    def get_follow_up() -> str:
        """用户说了一些之后，引导继续说。"""
        follow_ups = [
            "嗯，我在听。还有吗？",
            "然后呢？",
            "继续说，我听着。",
        ]
        return random.choice(follow_ups)

    @staticmethod
    def get_wrap_up() -> str:
        """收集到足够信息后的收尾。"""
        wrap_ups = [
            "好，大概了解你了。以后慢慢再聊。",
            "嗯，记住了。以后慢慢了解吧。",
            "好，大概知道你是怎样的人了。",
        ]
        return random.choice(wrap_ups)

    # ---- 画像提取 ----

    @staticmethod
    def extract_profile_from_history(messages: List[Dict]) -> Optional[Dict]:
        """从对话历史中提取用户画像。

        读取最近 N 条消息，用关键词匹配提取基本信息。
        这里用规则而非 LLM 调用（轻量、离线可运行）。
        """
        # 合并用户的消息文本
        user_texts = [
            m["content"] for m in messages
            if m["role"] == "user"
        ]
        if not user_texts:
            return None

        combined = " ".join(user_texts)

        profile = {
            "name": None,
            "age": None,
            "location": None,
            "job": None,
            "interests": [],
            "personality_notes": [],
            "extracted_at": datetime.now(timezone.utc).isoformat(),
        }

        # 简单的关键词匹配
        # 年龄
        import re
        age_match = re.search(r"(\d+)\s*岁", combined)
        if age_match:
            profile["age"] = int(age_match.group(1))

        # 职业关键词
        job_keywords = ["工作", "上班", "做", "职业", "在.*公司", "程序员",
                        "设计师", "老师", "学生", "运营", "产品", "自由职业"]
        for kw in job_keywords:
            if re.search(kw, combined):
                profile["personality_notes"].append(f"提到工作相关: {kw}")
                break

        # 地点
        location_match = re.search(r"在(.{2,4}(?:市|区|省|城))", combined)
        if location_match:
            profile["location"] = location_match.group(1)

        # 兴趣
        interest_keywords = ["喜欢", "爱好", "平时", "周末", "打游戏",
                             "看书", "跑步", "健身", "电影", "音乐", "旅行"]
        for kw in interest_keywords:
            if kw in combined:
                profile["interests"].append(kw)

        return profile

    @staticmethod
    def save_profile(profile: Dict):
        """将用户画像存入数据库。"""
        conn = get_connection()

        # 先删旧的画像
        conn.execute("DELETE FROM events WHERE title = ?", (PROFILE_TAG,))

        # 存为新的事件
        conn.execute(
            """INSERT INTO events (created_at, title, category, detail, status)
               VALUES (?, ?, 'profile', ?, 'happened')""",
            (datetime.now(timezone.utc).isoformat(),
             PROFILE_TAG,
             json.dumps(profile, ensure_ascii=False)),
        )
        conn.commit()
        conn.close()

    @staticmethod
    def load_profile() -> Optional[Dict]:
        """从数据库加载用户画像。"""
        conn = get_connection()
        row = conn.execute(
            "SELECT detail FROM events WHERE title = ? ORDER BY id DESC LIMIT 1",
            (PROFILE_TAG,),
        ).fetchone()
        conn.close()

        if row and row["detail"]:
            try:
                return json.loads(row["detail"])
            except (json.JSONDecodeError, TypeError):
                return None
        return None

    @staticmethod
    def get_profile_summary() -> Optional[str]:
        """生成画像摘要，用于 system prompt。"""
        profile = NarrativeSystem.load_profile()
        if not profile:
            return None

        parts = []
        if profile.get("age"):
            parts.append(f"{profile['age']}岁")
        if profile.get("location"):
            parts.append(f"在{profile['location']}")
        if profile.get("interests"):
            parts.append(f"喜欢{'、'.join(profile['interests'][:3])}")

        if parts:
            return "，".join(parts)
        return None

    # ---- 自动提取入口 ----

    @staticmethod
    def auto_extract_if_needed():
        """自动检测并提取用户画像。

        在每次对话后调用。
        """
        if not NarrativeSystem.is_first_session():
            return

        msgs = get_recent_messages(limit=10)
        if len(msgs) < 4:  # 至少来回两轮
            return

        profile = NarrativeSystem.extract_profile_from_history(msgs)
        if profile:
            NarrativeSystem.save_profile(profile)

            # 同时提取一些初始记忆
            combined = " ".join(
                m["content"] for m in msgs if m["role"] == "user"
            )
            if "喜欢" in combined:
                add_memory(
                    content=f"他说过他的兴趣: {combined[combined.find('喜欢'):20]}",
                    emotional_tag="中性",
                    weight=1.2,
                )


# ---- 便捷函数 ----

def get_user_profile_context() -> str:
    """获取用户画像文本，供 context_builder 使用。"""
    summary = NarrativeSystem.get_profile_summary()
    if summary:
        return f"关于他的一些了解：{summary}"
    return ""


if __name__ == "__main__":
    from data.database import init_db, init_relationship

    print("=" * 50)
    print("📖 初始自传系统测试")
    print("=" * 50)

    # 模拟第一次对话
    save_message("user", "你好，我是一名程序员，今年26岁，在上海工作")
    save_message("assistant", "你好呀")

    # 检测
    print(f"\n首次会话: {NarrativeSystem.is_first_session()}")
    print(f"开场白: {NarrativeSystem.get_first_opener()}")

    # 提取画像
    msgs = get_recent_messages(limit=10)
    profile = NarrativeSystem.extract_profile_from_history(msgs)
    print(f"\n提取的画像:")
    for k, v in profile.items():
        if v:
            print(f"  {k}: {v}")

    NarrativeSystem.save_profile(profile)
    print(f"\n画像摘要: {NarrativeSystem.get_profile_summary()}")
