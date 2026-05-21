"""
time_engine.py — 时间流逝系统

她感知时间的方式。
不是冷冰冰的 timestamp，而是：
"第 N 天"、"已经 X 小时没说话了"、"你平时这个点早来了"。

这是"共同时间积累"的感知层。
"""

from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any
from zoneinfo import ZoneInfo

from data.database import get_relationship, update_last_interaction


class TimeEngine:
    """时间引擎 — 让"她"感知时间的流逝和节奏。"""

    def __init__(self, tz_offset: int = 8):
        self.tz_offset = tz_offset
        self.tz = timezone(timedelta(hours=tz_offset))
        self._load_relationship()

    def _load_relationship(self):
        rel = get_relationship()
        if rel:
            self.start_date = datetime.fromisoformat(rel["start_date"])
            self.last_interaction = (
                datetime.fromisoformat(rel["last_interaction"])
                if rel.get("last_interaction")
                else None
            )
            self.stage = rel.get("stage", "stranger")
            self.her_name = rel.get("her_name", "她")
            self.user_name = rel.get("user_name", "你")
        else:
            now = datetime.now(self.tz)
            self.start_date = now
            self.last_interaction = None
            self.stage = "stranger"

    @property
    def now(self) -> datetime:
        return datetime.now(self.tz)

    @property
    def day_count(self) -> int:
        """认识第 N 天（从 1 开始）。"""
        delta = self.now - self.start_date
        return max(1, delta.days + 1)

    @property
    def hours_since_last_message(self) -> Optional[float]:
        """距离上次消息的小时数。"""
        if self.last_interaction:
            delta = self.now - self.last_interaction
            return delta.total_seconds() / 3600
        return None

    @property
    def is_first_message_today(self) -> bool:
        """今天是否第一次对话。"""
        if not self.last_interaction:
            return True
        return self.last_interaction.date() != self.now.date()

    # ---- 自然语言表达 ----

    def get_time_of_day(self) -> str:
        """获取当前时段的中文表达。"""
        hour = self.now.hour
        if 5 <= hour < 8:
            return "清晨"
        elif 8 <= hour < 11:
            return "上午"
        elif 11 <= hour < 13:
            return "中午"
        elif 13 <= hour < 17:
            return "下午"
        elif 17 <= hour < 19:
            return "傍晚"
        elif 19 <= hour < 22:
            return "晚上"
        elif 22 <= hour < 24:
            return "深夜"
        else:
            return "凌晨"

    def get_absence_description(self) -> Optional[str]:
        """如果有一段时间没联系，生成一句关于"缺席"的自然表达。"""
        hours = self.hours_since_last_message
        if hours is None:
            return None

        # 小时级别的缺席
        if hours < 1:
            return None
        elif hours < 3:
            return None  # 太短，不提
        elif hours < 6:
            return "有一阵没说话了"
        elif hours < 12:
            return f"大半天没见到你了"
        elif hours < 24:
            return "今天好像安静了一整天"
        elif hours < 48:
            return "昨天到今天都没怎么说话"
        elif hours < 72:
            return "两天没怎么联系了"
        elif hours < 168:
            days = int(hours / 24)
            return f"{days}天没怎么说话了"
        else:
            days = int(hours / 24)
            return f"{days}天没联系了"

    def get_period_note(self) -> str:
        """生成当前时间段的氛围描述。"""
        hour = self.now.hour
        day_name = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][
            self.now.weekday()
        ]

        is_weekend = self.now.weekday() >= 5
        weekend_note = "周末" if is_weekend else "工作日"

        if hour < 6:
            return f"{day_name}凌晨，大部分人都在睡"
        elif hour < 9:
            return f"{day_name}早上，刚醒不久"
        elif hour < 12:
            return f"{day_name}上午，{weekend_note}"
        elif hour < 14:
            return f"{day_name}中午"
        elif hour < 18:
            return f"{day_name}下午，{weekend_note}"
        elif hour < 21:
            return f"{day_name}晚上"
        elif hour < 24:
            return f"{day_name}深夜"
        return f"{day_name}午夜"

    def get_day_phase_context(self) -> str:
        """生成"认识第几天"相关的自然表达。"""
        day = self.day_count

        if day == 1:
            return "这是第一天"
        elif day <= 3:
            return f"才第{day}天，还不太熟"
        elif day <= 7:
            return f"第{day}天，慢慢习惯彼此的存在"
        elif day <= 14:
            return f"认识{day}天了，开始有点熟悉了"
        elif day <= 30:
            return f"第{day}天，快一个月了"
        elif day <= 60:
            return f"{day}天，一个多月了"
        elif day == 100:
            return "100天，一个里程碑"
        elif day <= 183:
            return f"{day}天，好几个月了"
        elif day == 365:
            return "一周年"
        else:
            years = day // 365
            days_left = day % 365
            if years >= 1 and days_left > 0:
                return f"{years}年又{days_left}天"
            elif years >= 1:
                return f"{years}周年"
            return f"{day}天"

    def get_milestone_alert(self) -> Optional[str]:
        """检查是否有即将到来的里程碑，返回提示文本。"""
        day = self.day_count
        milestones = {
            1: ("第一天", "这是你们认识的第一天"),
            3: ("三天", "连续三天了"),
            7: ("一周", "一整周过去了"),
            14: ("两周", "两周了"),
            30: ("一个月", "满一个月"),
            60: ("两个月", "两个月"),
            100: ("一百天", "第一百天"),
            183: ("半年", "半年"),
            365: ("一周年", "一周年"),
        }
        if day in milestones:
            title, desc = milestones[day]
            return f"📅 今天是个特别的日子——{title}（{desc}）"
        return None

    # ---- 给 context builder 用的完整上下文 ----

    def build_time_context(self) -> Dict[str, Any]:
        """构建完整的时间上下文，供 context_builder 使用。

        返回结构化字典，包含所有时间感知信息。
        """
        hours_absent = self.hours_since_last_message
        return {
            "day_count": self.day_count,
            "day_context": self.get_day_phase_context(),
            "time_of_day": self.get_time_of_day(),
            "period_note": self.get_period_note(),
            "hours_since_last_message": hours_absent,
            "absence_note": self.get_absence_description(),
            "is_first_today": self.is_first_message_today,
            "milestone": self.get_milestone_alert(),
            "stage": self.stage,
            "now": self.now.isoformat(),
        }

    def stamp_interaction(self):
        """标记一次互动，更新数据库中的最后互动时间。"""
        update_last_interaction()
        self.last_interaction = self.now


if __name__ == "__main__":
    # 测试时间引擎
    import time

    engine = TimeEngine(tz_offset=8)
    ctx = engine.build_time_context()
    print("=" * 40)
    print("📅 时间引擎输出测试")
    print("=" * 40)
    for k, v in ctx.items():
        if v is not None:
            print(f"  {k}: {v}")
    print("=" * 40)
