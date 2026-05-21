"""
life_state.py — 她的生活状态机

她不是 24 小时在线的客服。
她有工作、有情绪、有自己的节奏。

这个模块管理她的"生活状态"：
- 工作中 → 简短回复，甚至不回
- 忙碌 → "在忙"，回得很慢
- 空闲 → 正常聊天
- 睡觉 → 不理你
- 心情差 → 冷淡、简短
- 心情好 → 主动、温暖

状态改变是连续的，不是每次都随机的。
"""

import random
import json
from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple, Dict
from dataclasses import dataclass, field

from data.database import get_relationship, get_connection


# ---- 状态定义 ----

@dataclass
class LifeStateConfig:
    """各个状态的参数配置。"""
    # 回复概率（0-1），1=必定回，0=必定不回
    reply_chance: float = 1.0
    # 回复风格
    style: str = "normal"  # warm | normal | cold | short | silent
    # 主动说话概率
    init_chance: float = 0.1
    # 延迟回复的概率（用于模拟"在忙"）
    delay_chance: float = 0.0
    # 状态描述（用于 prompt）
    description: str = ""


# 所有状态定义
STATES = {
    "sleeping": LifeStateConfig(
        reply_chance=0.0,
        style="silent",
        init_chance=0.0,
        delay_chance=0.0,
        description="在睡觉，不会看手机",
    ),
    "working": LifeStateConfig(
        reply_chance=0.6,
        style="short",
        init_chance=0.05,
        delay_chance=0.5,
        description="在上班，偶尔看一下手机",
    ),
    "busy": LifeStateConfig(
        reply_chance=0.3,
        style="short",
        init_chance=0.0,
        delay_chance=0.7,
        description="在忙，没空看手机",
    ),
    "free": LifeStateConfig(
        reply_chance=1.0,
        style="normal",
        init_chance=0.2,
        delay_chance=0.1,
        description="闲着，在看手机",
    ),
    "moody": LifeStateConfig(
        reply_chance=0.5,
        style="cold",
        init_chance=0.0,
        delay_chance=0.3,
        description="心情不太好",
    ),
    "affectionate": LifeStateConfig(
        reply_chance=1.0,
        style="warm",
        init_chance=0.4,
        delay_chance=0.0,
        description="心情不错，想聊天",
    ),
}


# ---- 状态管理器 ----

class LifeState:
    """她的生活状态管理器。

    用法：
        state = LifeState()
        current = state.get_current()  # 当前状态名
        config = state.get_config()    # 当前状态参数
        note = state.get_state_note()  # "在上班，偶尔看一下手机"
    """

    def __init__(self):
        self._rng = random.Random()
        self._today = datetime.now(timezone.utc).date()

    def get_current(self) -> str:
        """根据当前时间和持久化的情绪状态，决定她的生活状态。"""
        now = datetime.now(timezone.utc)
        hour = now.hour
        weekday = now.weekday()  # 0=周一, 6=周日
        is_weekend = weekday >= 5

        # 持久化的情绪基调（影响 moody/affectionate 的基准概率）
        base_mood = self._get_base_mood()

        # 优先级判断
        # 1. 睡觉时段（23-7点）
        if hour >= 23 or hour <= 6:
            return "sleeping"

        # 2. 工作日工作时间（9-18点）
        if not is_weekend and 9 <= hour <= 18:
            # 工作时间内有一定概率忙碌
            if self._rng.random() < 0.3:
                return "busy"
            return "working"

        # 3. 非工作时间（晚上、周末）
        if is_weekend or hour >= 19 or hour <= 8:
            # 基础情绪基调影响
            if base_mood == "bad" and self._rng.random() < 0.4:
                return "moody"
            if base_mood == "good" and self._rng.random() < 0.4:
                return "affectionate"
            return "free"

        # 默认
        return "free"

    def get_config(self) -> LifeStateConfig:
        """获取当前状态的配置参数。"""
        state = self.get_current()
        return STATES.get(state, STATES["free"])

    def get_state_note(self) -> str:
        """生成状态的自然描述。"""
        state = self.get_current()
        config = STATES.get(state, STATES["free"])

        notes = {
            "sleeping": ["在睡觉", "已经睡了", "睡得很沉"],
            "working": ["在上班", "在工作", "在忙工作的事"],
            "busy": ["在忙", "有点忙", "在开会", "在做事"],
            "free": ["闲着", "在看手机", "没什么事"],
            "moody": ["心情不太好", "有点烦", "不想说话"],
            "affectionate": ["心情不错", "心情挺好", "想聊聊天"],
        }

        pool = notes.get(state, notes["free"])
        return self._rng.choice(pool)

    def should_reply(self) -> bool:
        """根据当前状态决定是否回复。"""
        config = self.get_config()
        return self._rng.random() < config.reply_chance

    def get_style(self) -> str:
        """获取当前回复风格。"""
        return self.get_config().style

    def should_delay(self) -> bool:
        """是否应该延迟回复（模拟在忙）。"""
        config = self.get_config()
        return self._rng.random() < config.delay_chance

    def get_init_chance(self) -> float:
        """获取主动说话的概率。"""
        return self.get_config().init_chance

    # ---- 持久化情绪 ----

    def _get_base_mood(self) -> str:
        """从数据库读取持久化的情绪基调。"""
        rel = get_relationship()
        if not rel:
            return "neutral"
        metadata = rel.get("stage", "stranger")
        # 使用 relationship 表的某字段存储情绪基调
        # 这里简化处理：从 events 表读取
        conn = get_connection()
        row = conn.execute(
            "SELECT detail FROM events WHERE title = '__mood_state__' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        conn.close()
        if row and row["detail"]:
            try:
                data = json.loads(row["detail"])
                return data.get("mood", "neutral")
            except (json.JSONDecodeError, TypeError):
                pass
        return "neutral"

    def set_base_mood(self, mood: str):
        """持久化情绪基调。

        Args:
            mood: "good" | "bad" | "neutral"
        """
        from data.database import get_connection
        conn = get_connection()
        # 删旧的
        conn.execute("DELETE FROM events WHERE title = '__mood_state__'")
        # 写新的
        conn.execute(
            "INSERT INTO events (created_at, title, category, detail, status) VALUES (?, '__mood_state__', 'system', ?, 'happened')",
            (datetime.now(timezone.utc).isoformat(), json.dumps({"mood": mood})),
        )
        conn.commit()
        conn.close()

    # ---- 情绪演化 ----

    def evolve_mood(self):
        """每次对话后，情绪可能自然变化。"""
        current = self._get_base_mood()
        if current == "neutral":
            # 中性 → 随机变好或变差
            if self._rng.random() < 0.3:
                new_mood = self._rng.choice(["good", "bad"])
                self.set_base_mood(new_mood)
        else:
            # 有情绪 → 逐渐回归中性
            if self._rng.random() < 0.4:
                self.set_base_mood("neutral")

    def get_reply_delay_description(self) -> Optional[str]:
        """如果她在忙/不想回，生成对应的借口。"""
        state = self.get_current()
        excuses = {
            "working": [
                "刚在忙工作",
                "刚才在开会",
                "手机放一边了",
            ],
            "busy": [
                "刚在忙",
                "才看到消息",
                "刚刚有事",
            ],
            "sleeping": [
                "刚醒",
                "昨天睡太早了",
            ],
            "moody": [
                "嗯",
                "刚看到",
            ],
        }
        pool = excuses.get(state, [])
        if pool and self._rng.random() < 0.3:
            return self._rng.choice(pool)
        return None


def get_life_context() -> Dict:
    """获取生活上下文，供 context_builder 使用。"""
    ls = LifeState()
    return {
        "state": ls.get_current(),
        "note": ls.get_state_note(),
        "style": ls.get_style(),
    }


if __name__ == "__main__":
    print("=" * 50)
    print("🌙 生活状态机测试")
    print("=" * 50)

    ls = LifeState()

    # 显示一天中各时段的状态变化
    print("\n一天中的状态变化:")
    test_times = [
        (2, False), (7, False), (9, False), (12, False),
        (15, False), (18, False), (21, False), (23, False),
        (10, True), (15, True), (20, True),
    ]
    for hour, weekend in test_times:
        # 手动模拟时间
        import unittest.mock as mock
        with mock.patch("core.life_state.datetime") as mock_dt:
            mock_now = datetime(2026, 5, 22, hour, 0, 0, tzinfo=timezone.utc)
            mock_dt.now.return_value = mock_now
            mock_dt.side_effect = lambda *a, **kw: datetime(*a, **kw) if a else mock_now

            day_type = "周末" if weekend else "工作日"
            state = ls.get_current()
            note = ls.get_state_note()
            config = STATES[state]
            print(f"  {hour:02d}:00 {day_type} → {state:15s} | {note:12s} | 回复:{config.reply_chance} | 风格:{config.style}")
