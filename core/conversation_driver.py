"""
conversation_driver.py — 对话驱动引擎

她不再是"等用户说话才回应"。
她会：
1. 离线期间也"发消息"——你打开程序时看到累积的消息
2. 对话中多发几条——不是一句到底，而是连发
3. 主动换话题、追问、分享自己
"""

import random
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict
from dataclasses import dataclass

from data.database import (
    get_recent_messages,
    get_relationship,
    save_message,
    get_connection,
)
from core.time_engine import TimeEngine
from core.persona import Persona


class ConversationDriver:
    """对话驱动引擎。

    管理她的主动发言行为：
    - 离线消息（你不在时她发的）
    - 追发（对话中连续多条）
    """

    def __init__(self):
        self.time = TimeEngine()
        self.persona = Persona()
        self._rng = random.Random()

    # ============================================================
    # 离线消息
    # ============================================================

    def get_offline_messages(self) -> List[str]:
        """检测沉默时长，生成她离线期间"发来的消息"。

        只在程序启动时调用一次。
        返回的消息列表会直接在 CLI 显示，然后存入 DB。

        Returns:
            消息文本列表，按时间顺序（最早的在前）
        """
        hours = self.time.hours_since_last_message
        if hours is None or hours < 2:
            return []

        # 基于沉默时长选择不同的消息模板
        if hours < 6:
            return self._generate_short_absence_messages()
        elif hours < 24:
            return self._generate_day_absence_messages()
        elif hours < 72:
            return self._generate_multi_day_messages()
        else:
            return self._generate_long_absence_messages()

    def _generate_short_absence_messages(self) -> List[str]:
        """2-6 小时没说话：简单问候。"""
        hour = self.time.now.hour
        pool = []

        # 时间相关问候
        if 8 <= hour <= 10:
            pool.append("早啊~")
        elif 12 <= hour <= 14:
            pool.append("中午好")
        elif 18 <= hour <= 20:
            pool.append("晚上好")
        elif hour >= 22 or hour <= 3:
            pool.append("还没睡吗")

        pool.extend([
            "刚忙完",
            "你在干嘛",
        ])

        return self._pick_messages(pool, min_count=1, max_count=2)

    def _generate_day_absence_messages(self) -> List[str]:
        """6-24 小时没说话：一天没见了。"""
        pool = [
            "今天好像没怎么见到你",
            "你在忙吗",
            "我今天……嗯也没什么事",
        ]

        # 加入生活碎片
        life_notes = self._get_life_snippets(count=2)
        pool.extend(life_notes)

        # 加入一个自然收尾
        hour = self.time.now.hour
        if hour >= 21:
            pool.append("我先睡了，明天聊")
        elif hour >= 17:
            pool.append("你先忙")
        else:
            pool.append("那等你空了再说吧")

        return self._pick_messages(pool, min_count=2, max_count=4)

    def _generate_multi_day_messages(self) -> List[str]:
        """1-3 天没说话：开始担心了。"""
        pool = [
            "好几天没见了",
            "你还好吗",
            "这两天有点安静",
        ]

        life_notes = self._get_life_snippets(count=2)
        pool.extend(life_notes)

        # 第二天的追问
        pool.append("（隔了一段时间）")
        pool.append("看到消息回我一下")

        # 晚上的收尾
        pool.append("好吧今天也没等到你，我先睡了")

        return self._pick_messages(pool, min_count=3, max_count=6)

    def _generate_long_absence_messages(self) -> List[str]:
        """超过 3 天没说话：好久不见。"""
        pool = [
            "好久没联系了",
            "不知道你最近怎么样",
        ]

        # 回忆一下之前聊过的
        msgs = get_recent_messages(limit=30)
        user_topics = [
            m["content"] for m in msgs
            if m["role"] == "user" and len(m.get("content", "")) > 5
        ]
        if user_topics:
            topic = self._rng.choice(user_topics)
            pool.append(f"之前你说{topic[:20]}，后来怎么样了")

        life_notes = self._get_life_snippets(count=3)
        pool.extend(life_notes)

        pool.extend([
            "好吧我自言自语了",
            "看到消息回我",
            "等你",
        ])

        return self._pick_messages(pool, min_count=4, max_count=8)

    def _get_life_snippets(self, count: int = 2) -> List[str]:
        """生成她的生活碎片——让她看起来在正常生活。"""
        state = self.persona.get_current_state()
        snippets = []

        activity = state.get("current_activity", "")
        if activity:
            snippets.append(f"我今天{activity}")

        weather = state.get("weather", "")
        if weather:
            snippets.append(weather)

        note = state.get("today_note", "")
        if note:
            snippets.append(note)

        # 通用碎片
        general = [
            "刚吃完饭",
            "今天有点困",
            "外面天气挺好的",
            "今天好忙",
            "没什么特别的事",
        ]
        while len(snippets) < count:
            snippets.append(self._rng.choice(general))

        return snippets[:count]

    def _pick_messages(self, pool: List[str],
                       min_count: int = 1,
                       max_count: int = 3) -> List[str]:
        """从模板池里选取消息，打乱后取子集。

        支持同一模板池内的随机选取和排列。
        """
        result = []
        temp_pool = pool.copy()
        self._rng.shuffle(temp_pool)

        # 决定发几条
        count = self._rng.randint(min_count, min(len(temp_pool), max_count))

        for msg in temp_pool[:count]:
            if msg == "（隔了一段时间）":
                continue  # 标记，仅用于分隔
            result.append(msg)

        return result

    # ============================================================
    # 追发（对话中连续多条）
    # ============================================================

    def should_follow_up(self) -> bool:
        """判断当前是否应该追发消息。

        Returns:
            True = 她应该再发一条
        """
        roll = self._rng.random()
        if roll < 0.40:
            # 40% → 不发，到此为止
            return False
        elif roll < 0.70:
            # 30% → 再发 1 条
            return True
        elif roll < 0.90:
            # 20% → 再发 2 条
            return True
        else:
            # 10% → 再发 3 条
            return True

    def how_many_follow_ups(self) -> int:
        """决定这次要追发几条。"""
        roll = self._rng.random()
        if roll < 0.40:
            return 0
        elif roll < 0.70:
            return 1
        elif roll < 0.90:
            return 2
        else:
            return 3

    def get_follow_up_context(self, conversation_history: List[Dict],
                                last_response: str,
                                turn_number: int) -> str:
        """生成追发用的 prompt 指令。

        追发消息不需要重新调用 LLM——它只需要告诉 LLM
        "你刚才说了 X，继续说一个自然的后续"。

        这个方法返回一段 system prompt 片段，
        engine.py 会用这段 prompt 再调一次 LLM。
        """
        return (
            "你刚才说了上面那句话。现在自然地再说一句，"
            "不要重复刚才的内容，也不要总结。"
            "可以是：\n"
            "- 突然想到的补充\n"
            "- 换个角度继续说\n"
            "- 问他一个相关的问题\n"
            "- 分享一个相关的小事\n\n"
            "一句话就好，简短自然。"
        )


# ============================================================
# 便捷函数
# ============================================================

def get_startup_messages() -> List[str]:
    """程序启动时调用，获取她离线期间发来的消息。"""
    driver = ConversationDriver()
    return driver.get_offline_messages()


if __name__ == "__main__":
    print("=" * 50)
    print("💬 对话驱动引擎测试")
    print("=" * 50)

    driver = ConversationDriver()

    # 模拟不同沉默时长
    for label, hours in [("刚离开(1h)", 1), ("半天(6h)", 6),
                          ("一天(24h)", 24), ("三天(72h)", 72),
                          ("一周(168h)", 168)]:
        print(f"\n📌 {label}:")
        # 手动改 last_interaction
        from data.database import get_connection
        conn = get_connection()
        past = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (past,))
        conn.commit()
        conn.close()

        msgs = driver.get_offline_messages()
        for m in msgs:
            print(f"  💬 {m}")

        # 恢复
        conn = get_connection()
        now = datetime.now(timezone.utc).isoformat()
        conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (now,))
        conn.commit()
        conn.close()
