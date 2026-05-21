"""
trigger_detector.py — 主动触发系统

她不再只等你来找她——她会在合适的时机主动开口。

核心检测维度：
1. 沉默触发器：超过常规活跃时段、超过 24h/48h/7 天
2. 异常触发器：反常出现时间、话题突变
3. 周期性问候：晨间/深夜/周末等自然时机

所有触发有频率控制，不会变成骚扰。
"""

import random
import json
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict
from collections import defaultdict

from data.database import (
    get_recent_messages,
    get_relationship,
    get_connection,
    get_habits,
    save_habit,
)
from core.habit_learner import HabitLearner
from core.time_engine import TimeEngine


class TriggerDetector:
    """主动触发检测器。

    每次用户发消息前调用 get_triggers()，
    获取她应该主动说的事情列表。
    """

    def __init__(self):
        self.time = TimeEngine()
        self.habit_learner = HabitLearner()
        self._today = datetime.now(timezone.utc).date()

        # 频率控制（每日上限）
        self.max_daily_triggers = 3
        self._rng = random.Random()

    # ---- 主入口 ----

    def get_triggers(self) -> List[Dict]:
        """获取所有应该触发的主动消息。

        Returns:
            触发消息列表，按优先级排序。每个元素：
            {
                "type": "silence" | "anomaly" | "greeting",
                "priority": 1-5 (5最高),
                "message": "自然语言的主动消息",
            }

        空列表 = 没有需要触发的内容。
        """
        triggers = []

        # 检查今日触发次数
        if self._daily_trigger_count() >= self.max_daily_triggers:
            return []

        triggers.extend(self._check_silence_triggers())
        triggers.extend(self._check_anomaly_triggers())
        triggers.extend(self._check_greeting_triggers())

        # 按优先级排序，取未超限的数量
        triggers.sort(key=lambda t: t.get("priority", 0), reverse=True)
        max_allowed = self.max_daily_triggers - self._daily_trigger_count()
        result = triggers[:max_allowed]

        # 记录触发
        for t in result:
            self._record_trigger(t["type"])

        return result

    # ---- 沉默触发 ----

    def _check_silence_triggers(self) -> List[Dict]:
        """检测沉默/缺席触发。"""
        hours = self.time.hours_since_last_message
        if hours is None:
            return []

        results = []

        # 获取用户习惯的活跃时段
        habits = get_habits()
        active_hour_data = None
        for h in habits:
            if h["pattern_type"] == "active_hour" and h["confidence"] >= 0.4:
                try:
                    active_hour_data = json.loads(h["pattern_data"])
                except (json.JSONDecodeError, TypeError):
                    pass

        # 常规缺席（基于习惯的活跃时段）
        if active_hour_data and active_hour_data.get("status") == "ready":
            peak_hour = active_hour_data.get("peak_hour")
            regularity = active_hour_data.get("regularity", 0)
            now_hour = self.time.now.hour

            # 如果在用户常出现的时间他没来
            if regularity > 0.5 and peak_hour is not None:
                if hours > 1 and abs(now_hour - peak_hour) <= 2:
                    messages = [
                        f"今天没在平时那个点出现",
                        f"还以为你会来",
                    ]
                    results.append({
                        "type": "silence",
                        "priority": 4,
                        "message": self._rng.choice(messages),
                    })

        # 绝对沉默时间触发
        if 12 <= hours < 24:
            results.append({
                "type": "silence",
                "priority": 2,
                "message": self._rng.choice(["今天没怎么说话", "今天好安静"]),
            })
        elif 24 <= hours < 48:
            results.append({
                "type": "silence",
                "priority": 4,
                "message": self._rng.choice(["昨天到今天都没怎么说话", "消失一整天了"]),
            })
        elif 48 <= hours < 72:
            results.append({
                "type": "silence",
                "priority": 5,
                "message": self._rng.choice(["两天没怎么联系了", "你在忙吗"]),
            })
        elif hours >= 168:  # 7 天
            results.append({
                "type": "silence",
                "priority": 5,
                "message": self._rng.choice(["好久没联系了，还好吗", "好几天没你消息了"]),
            })

        return results

    # ---- 异常触发 ----

    def _check_anomaly_triggers(self) -> List[Dict]:
        """检测异常行为触发。

        今天出现的时间和平时不一样 → 她会注意到。
        """
        # 获取最近消息
        msgs = get_recent_messages(limit=20)
        if len(msgs) < 2:
            return []

        # 获取用户习惯
        habits = get_habits()
        active_hour_data = None
        for h in habits:
            if h["pattern_type"] == "active_hour" and h["confidence"] >= 0.5:
                try:
                    active_hour_data = json.loads(h["pattern_data"])
                except (json.JSONDecodeError, TypeError):
                    pass

        if not active_hour_data or active_hour_data.get("status") != "ready":
            return []

        peak_hour = active_hour_data.get("peak_hour")
        top_hours = active_hour_data.get("top_hours", [])
        now_hour = self.time.now.hour

        results = []

        # 反常时间出现
        if peak_hour is not None and top_hours:
            if now_hour not in top_hours:
                # 只在有足够规律时才有意义
                regularity = active_hour_data.get("regularity", 0)
                if regularity > 0.6:
                    # 不同的时间差不同的表达
                    if abs(now_hour - peak_hour) >= 6:
                        messages = [
                            f"今天这么早",
                            f"今天这个点出现，难得",
                        ]
                        results.append({
                            "type": "anomaly",
                            "priority": 3,
                            "message": self._rng.choice(messages),
                        })

                    # 深夜检测
                    if now_hour >= 23 or now_hour <= 4:
                        if not active_hour_data.get("is_night_owl", False):
                            results.append({
                                "type": "anomaly",
                                "priority": 3,
                                "message": self._rng.choice(["这么晚还不睡", "熬夜了"]),
                            })

        return results

    # ---- 周期性问候 ----

    def _check_greeting_triggers(self) -> List[Dict]:
        """周期性问候触发。

        在合适的自然时机主动开口，但不要太频繁。
        """
        now = self.time.now
        hour = now.hour
        weekday = now.weekday()
        is_weekend = weekday >= 5
        is_first_today = self.time.is_first_message_today

        results = []

        # 晨间问候（每天首次对话时触发）
        if is_first_today:
            if 6 <= hour <= 9:
                results.append({
                    "type": "greeting",
                    "priority": 2,
                    "message": self._rng.choice(["早啊~", "早上好"]),
                })
            elif 10 <= hour <= 12:
                results.append({
                    "type": "greeting",
                    "priority": 1,
                    "message": self._rng.choice(["上午好", "来啦"]),
                })

        # 周末问候
        if is_weekend and is_first_today:
            results.append({
                "type": "greeting",
                "priority": 1,
                "message": self._rng.choice(["周末啦", "周末好呀"]),
            })

        # 深夜提醒（只在不是习惯性熬夜时才触发）
        if (hour >= 23 or hour <= 3) and not is_first_today:
            # 检查是否经常熬夜
            habits = get_habits()
            is_night_owl = False
            for h in habits:
                if h["pattern_type"] == "active_hour":
                    try:
                        data = json.loads(h["pattern_data"])
                        if data.get("is_night_owl", False):
                            is_night_owl = True
                    except (json.JSONDecodeError, TypeError):
                        pass

            if not is_night_owl and self._rng.random() < 0.3:
                results.append({
                    "type": "greeting",
                    "priority": 2,
                    "message": self._rng.choice(["还不睡吗", "早点休息"]),
                })

        return results

    # ---- 频率控制 ----

    def _daily_trigger_count(self) -> int:
        """获取今日已触发的主动消息数。"""
        conn = get_connection()
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        ).isoformat()
        row = conn.execute(
            """SELECT COUNT(*) as cnt FROM messages
               WHERE content LIKE '[trigger:%' AND timestamp >= ?""",
            (today_start,),
        ).fetchone()
        conn.close()
        return row["cnt"] if row else 0

    def _record_trigger(self, trigger_type: str):
        """记录一次主动触发。"""
        conn = get_connection()
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'system', ?, ?)",
            (now, f"[trigger:{trigger_type}]", '{"trigger": true}'),
        )
        conn.commit()
        conn.close()

    # ---- 获取可读的主动消息 ----

    def get_trigger_messages(self) -> List[str]:
        """获取所有应触发的主动消息文本列表。

        这是外部调用的便捷接口。
        """
        triggers = self.get_triggers()
        return [t["message"] for t in triggers]


# ---- 关系惯性（连续性检测）----

class RelationshipInertia:
    """关系惯性检测——"你已经连续 N 天找我了"。"""

    def __init__(self):
        self.time = TimeEngine()

    def get_streak_days(self) -> int:
        """计算连续联系天数。"""
        msgs = get_recent_messages(limit=200)
        if not msgs:
            return 0

        days = set()
        for msg in msgs:
            if msg["role"] != "user":
                continue
            try:
                ts = datetime.fromisoformat(msg["timestamp"])
                days.add(ts.date())
            except (ValueError, TypeError):
                continue

        if not days:
            return 0

        # 计算连续天数（从今天往前数）
        streak = 0
        check_date = datetime.now(timezone.utc).date()
        while check_date in days:
            streak += 1
            check_date -= timedelta(days=1)

        return streak

    def get_inertia_note(self) -> Optional[str]:
        """生成关系惯性表达。"""
        streak = self.get_streak_days()
        if streak <= 1:
            return None

        messages = {
            2: ["连续两天了", "两天都来了"],
            3: ["连续三天了", "三天都在"],
            5: ["连续五天了，你已经变成习惯了", "第五天了"],
            7: ["已经连续一周了", "一周了，每天都在"],
            14: ["连续两周了", "半个月了，天天都在"],
            30: ["连续一个月了", "一个月了，每天都在"],
        }

        # 找到最近的里程碑
        milestone_days = sorted(messages.keys())
        closest = None
        for d in milestone_days:
            if streak >= d:
                closest = d

        if closest and closest in messages:
            return random.choice(messages[closest])
        return None

    def get_change_note(self) -> Optional[str]:
        """检测习惯变化。

        如果用户最近的行为模式和之前显著不同，生成表达。
        """
        msgs = get_recent_messages(limit=100)
        if len(msgs) < 20:
            return None

        # 把消息分成最近一半和之前一半
        half = len(msgs) // 2
        recent = msgs[:half]
        earlier = msgs[half:]

        def avg_hour(msg_list):
            hours = []
            for m in msg_list:
                if m["role"] != "user":
                    continue
                try:
                    ts = datetime.fromisoformat(m["timestamp"])
                    hours.append(ts.hour)
                except (ValueError, TypeError):
                    continue
            if not hours:
                return None
            return sum(hours) / len(hours)

        recent_avg = avg_hour(recent)
        earlier_avg = avg_hour(earlier)

        if recent_avg is not None and earlier_avg is not None:
            diff = recent_avg - earlier_avg
            if diff > 3:
                return "你最近好像睡得比以前晚了"
            elif diff < -3:
                return "你最近比以前早睡了"

        return None


# ---- 便捷函数 ----

def get_proactive_messages() -> List[str]:
    """获取所有应该主动发送的消息。

    组合了 TriggerDetector + RelationshipInertia。
    """
    msgs = []

    # 主动触发
    detector = TriggerDetector()
    msgs.extend(detector.get_trigger_messages())

    # 关系惯性
    inertia = RelationshipInertia()
    note = inertia.get_inertia_note()
    if note:
        msgs.append(note)

    # 习惯变化
    change = inertia.get_change_note()
    if change:
        msgs.append(change)

    return msgs


if __name__ == "__main__":
    print("=" * 50)
    print("🔔 主动触发系统测试")
    print("=" * 50)

    from data.database import save_message, init_db, init_relationship

    # 模拟一段时间前的消息
    base = datetime.now(timezone.utc) - timedelta(hours=48)
    for i in range(5):
        ts = (base + timedelta(hours=i * 2)).isoformat()
        conn = get_connection()
        conn.execute(
            "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'user', '测试', '{}')",
            (ts,),
        )
        conn.commit()
        conn.close()

    print(f"\n沉默时间: 48 小时+")
    triggers = get_proactive_messages()
    print(f"触发消息: {triggers}")
