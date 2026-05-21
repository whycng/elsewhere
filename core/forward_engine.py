"""
forward_engine.py — 前向推演引擎

对应设计文档中的核心诉求：
"你说下周答辩 → 三天后她问你是不是快到时间了 → 当天问紧张吗 → 结束后问怎么样"

这让她不再是"只记得过去的人"，而是"会期待你的未来"的人。
"""

from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict
from data.database import (
    get_upcoming_events,
    get_connection,
    get_relationship,
)


class ForwardEngine:
    """前向推演引擎。

    追踪用户说过的未来事件，在合适的时间主动提起。

    时间窗口：
    - 事件前 1 天 → "明天是不是要…了？"
    - 事件当天 → "现在紧张吗？怎么样了？"
    - 事件后 1 天 → "结束了吗！怎么样！"
    - 事件后 3 天 → 如果还没提过，轻柔地问"上次那个…怎么样了"
    - 超过 7 天 → 不再主动提，除非用户自己提起
    """

    def __init__(self):
        self.today = datetime.now(timezone.utc).date()

    def check_events(self) -> List[Dict]:
        """检查所有未解决的事件，返回当天需要关注的事件列表。

        每个事件附带：
        - event: 原始事件数据
        - window: 'upcoming' | 'today' | 'follow_up' | 'late_follow_up'
        - days_until: 距离事件的天数
        - expression: 自然的关注表达
        """
        events = get_upcoming_events()
        if not events:
            return []

        results = []
        for event in events:
            info = self._evaluate_event(event)
            if info:
                results.append(info)

        return results

    def _evaluate_event(self, event: Dict) -> Optional[Dict]:
        """计算一个事件当前应该处于什么关注窗口。

        Args:
            event: 事件数据（含 target_date, status 等）

        Returns:
            如果事件在关注窗口内，返回带表达的 dict；否则返回 None
        """
        target_str = event.get("target_date")
        if not target_str:
            return None

        try:
            target_date = datetime.fromisoformat(target_str).date()
        except (ValueError, TypeError):
            return None

        delta = (target_date - self.today).days

        # 已经解决的事件不再关注
        if event.get("resolved"):
            return None

        result = {
            "event": event,
            "days_until": delta,
            "target_date": target_date.isoformat(),
        }

        # 事件前 1 天
        if delta == 1:
            result["window"] = "upcoming"
            result["expression"] = self._upcoming_expression(event)
            return result

        # 事件当天
        if delta == 0:
            result["window"] = "today"
            result["expression"] = self._today_expression(event)
            return result

        # 事件后 1 天
        if delta == -1:
            result["window"] = "follow_up"
            result["expression"] = self._follow_up_expression(event)
            return result

        # 事件后 2-3 天（还没回的话轻柔再问一次）
        if -3 <= delta <= -2:
            result["window"] = "late_follow_up"
            result["expression"] = self._late_follow_up_expression(event)
            return result

        # 其他情况不触发
        return None

    # ---- 各窗口的自然表达 ----

    def _upcoming_expression(self, event: Dict) -> str:
        """事件前 1 天：提前关注。"""
        title = event.get("title", "")
        category = event.get("category", "")
        valence = event.get("emotional_valence", 0)

        # 不同情绪极性不同表达
        if valence <= -2:
            # 负面事件（如考试、手术）
            templates = [
                f"明天是不是要{title}了？还好吗",
                f"明天{title}，别太紧张",
                f"明天{title}对吧，放轻松",
            ]
        elif valence >= 3:
            # 正面事件（如面试、旅行）
            templates = [
                f"明天{title}，紧张吗还是期待",
                f"明天是不是要{title}了呀",
                f"明天{title}，加油～",
            ]
        else:
            # 中性事件
            templates = [
                f"明天是不是{title}？",
                f"你明天{title}对吧",
                f"明天{title}了，怎么样",
            ]

        import random
        return random.choice(templates)

    def _today_expression(self, event: Dict) -> str:
        """事件当天：正在发生中。"""
        title = event.get("title", "")
        valence = event.get("emotional_valence", 0)

        if valence <= -2:
            templates = [
                f"今天{title}吧，还好吗",
                f"今天{title}，怎么样",
                f"现在是不是在{title}？",
            ]
        elif valence >= 3:
            templates = [
                f"今天{title}！加油加油",
                f"今天{title}诶，感觉怎么样",
                f"今天{title}了吧，顺利吗",
            ]
        else:
            templates = [
                f"今天{title}？怎么样",
                f"今天{title}了对吧",
                f"今天是不是{title}的日子",
            ]

        import random
        return random.choice(templates)

    def _follow_up_expression(self, event: Dict) -> str:
        """事件后 1 天：关心结果。"""
        title = event.get("title", "")
        valence = event.get("emotional_valence", 0)

        if valence <= -2:
            templates = [
                f"昨天的{title}怎么样了",
                f"昨天{title}结果怎么样",
                f"昨天{title}还好吗",
            ]
        elif valence >= 3:
            templates = [
                f"昨天的{title}怎么样！顺利吗",
                f"昨天{title}结果怎么样呀",
                f"昨天{title}如何，快说说",
            ]
        else:
            templates = [
                f"昨天{title}怎么样了",
                f"对了，昨天{title}结果呢",
                f"昨天{title}怎么样",
            ]

        import random
        return random.choice(templates)

    def _late_follow_up_expression(self, event: Dict) -> str:
        """事件后 2-3 天：轻柔再问一次。"""
        title = event.get("title", "")
        templates = [
            f"对了，{title}那件事怎么样了",
            f"之前说的{title}，后来呢",
            f"上次{title}，结果好吗",
        ]
        import random
        return random.choice(templates)

    # ---- 结果闭环 ----

    def resolve_event(self, event_id: int):
        """标记事件为已解决，不再追踪。"""
        conn = get_connection()
        conn.execute("UPDATE events SET resolved = 1 WHERE id = ?", (event_id,))
        conn.commit()
        conn.close()

    def resolve_by_title(self, title_substr: str):
        """通过标题关键词解决事件。"""
        conn = get_connection()
        conn.execute(
            "UPDATE events SET resolved = 1 WHERE title LIKE ? AND resolved = 0",
            (f"%{title_substr}%",),
        )
        conn.commit()
        conn.close()

    # ---- 关系阶段的表达差异 ----

    def get_foreword(self) -> Optional[str]:
        """生成适合当前关系阶段的"前奏"。

        ？？她不会直接问，而是根据关系阶段有不同"切入"方式。
        """
        rel = get_relationship()
        stage = rel.get("stage", "stranger")

        # 只有有关注的事件时才需要前奏
        events_to_check = self.check_events()
        if not events_to_check:
            return None

        # 阶段不同，切入方式不同
        intros = {
            "stranger": [
                "突然想到",
                "对了问一下",
            ],
            "acquainted": [
                "突然想起来",
                "诶对了",
                "话说",
            ],
            "close": [
                "突然想到一件事",
                "诶对了",
                "话说回来",
            ],
            "deep": [
                "突然想到",
                "对了",
                "诶",
            ],
        }

        templates = intros.get(stage, intros["stranger"])
        import random
        return random.choice(templates)


def get_forward_reminders() -> List[str]:
    """便捷函数：获取今天需要关注的所有事件提醒文本。

    返回一个字符串列表，每个字符串是一条完整的提醒。
    如果没有需要关注的事件，返回空列表。

    用法：
        reminders = get_forward_reminders()
        for r in reminders:
            print(r)
    """
    engine = ForwardEngine()
    events = engine.check_events()
    if not events:
        return []

    reminders = []
    for item in events:
        expression = item["expression"]
        foreword = engine.get_foreword()
        if foreword:
            reminders.append(f"{foreword}，{expression}")
        else:
            reminders.append(expression)

    return reminders


if __name__ == "__main__":
    # 测试前向推演
    from data.database import add_event

    print("=" * 50)
    print("📅 前向推演引擎测试")
    print("=" * 50)

    # 添加测试事件
    from datetime import timedelta
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date().isoformat()
    today = datetime.now(timezone.utc).date().isoformat()
    yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).date().isoformat()

    add_event("面试", category="工作", status="upcoming",
              target_date=tomorrow, valence=3)
    add_event("体检", category="健康", status="upcoming",
              target_date=today, valence=-1)
    add_event("考试", category="工作", status="upcoming",
              target_date=yesterday, valence=-3)

    engine = ForwardEngine()
    events = engine.check_events()
    print(f"\n找到 {len(events)} 个需要关注的事件:")
    for item in events:
        print(f"  [{item['window']}] day {item['days_until']}: {item['expression']}")
        print(f"    事件: {item['event']['title']}")

    print("\n提醒列表:")
    reminders = get_forward_reminders()
    for r in reminders:
        print(f"  💬 {r}")
