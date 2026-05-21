"""
habit_learner.py — 习惯学习系统

她注意到你的习惯——"你每次都是这个点来"、"你最近好像经常熬夜"。

核心设计：
- 从消息时间戳学习活跃时段
- 从消息内容学习话题偏好
- 追踪情绪趋势
- 所有数据持久化到 habits 表
- 需要至少 N 天数据才形成可靠模式
"""

import json
import re
from datetime import datetime, timezone, timedelta
from collections import Counter, defaultdict
from typing import Optional, List, Tuple, Dict

from data.database import (
    get_recent_messages,
    save_habit,
    get_habits,
    get_connection,
)

# 话题分类关键词
TOPIC_KEYWORDS = {
    "工作": ["工作", "上班", "加班", "开会", "项目", "同事", "老板", "辞职", "升职",
             "面试", "出差", "报告", "KPI", "甲方", "乙方"],
    "游戏": ["游戏", "打游戏", "开黑", "吃鸡", "王者", "原神", "LOL", "DOTA",
             "Steam", "主机", "显卡", "电竞"],
    "电影": ["电影", "电视剧", "追剧", "美剧", "日剧", "动漫", "番", "影院", "Netflix"],
    "音乐": ["音乐", "听歌", "唱歌", "演唱会", "耳机", "歌单", "专辑"],
    "美食": ["吃", "吃饭", "做饭", "外卖", "餐厅", "美食", "探店", "奶茶", "咖啡",
             "火锅", "烧烤", "日料"],
    "健康": ["跑步", "健身", "运动", "锻炼", "体检", "医院", "生病", "感冒", "失眠",
             "熬夜", "健康", "瑜伽"],
    "旅行": ["旅行", "旅游", "出去玩", "周末", "假期", "景点", "酒店", "机票"],
    "家庭": ["家", "父母", "爸妈", "家人", "亲戚", "回家", "家里", "妈妈", "爸爸"],
    "感情": ["喜欢", "爱", "想", "想念", "孤单", "孤独", "难受", "开心", "难过",
             "焦虑", "压力", "烦"],
}

# 情绪关键词（正/负）
POSITIVE_WORDS = ["开心", "高兴", "快乐", "不错", "顺利", "成功", "棒", "好",
                  "喜欢", "期待", "满意"]
NEGATIVE_WORDS = ["难过", "烦", "累", "焦虑", "压力", "难受", "生气", "失望",
                  "崩溃", "无聊", "没意思", "烦死了", "无语", "痛苦"]


class HabitLearner:
    """习惯学习系统。

    分析用户的消息模式，形成可用的习惯数据。
    """

    def __init__(self):
        self._today = datetime.now(timezone.utc).date()

    # ---- 活跃时段学习 ----

    def learn_active_hours(self, days: int = 14) -> dict:
        """分析用户最近 N 天的活跃时段。

        Returns:
            包含活跃时段分析的 dict
        """
        msgs = get_recent_messages(limit=200)
        if not msgs:
            return {"status": "insufficient_data"}

        # 按小时统计
        hourly_counts = Counter()
        daily_presence = set()

        for msg in msgs:
            if msg["role"] != "user":
                continue
            try:
                ts = datetime.fromisoformat(msg["timestamp"])
                hourly_counts[ts.hour] += 1
                daily_presence.add(ts.date())
            except (ValueError, TypeError):
                continue

        if not hourly_counts:
            return {"status": "insufficient_data"}

        total_days = len(daily_presence)
        total_messages = sum(hourly_counts.values())

        # 找高峰时段
        peak_hour = hourly_counts.most_common(1)[0][0]
        top_3_hours = [h for h, _ in hourly_counts.most_common(3)]

        # 判断是否熬夜型
        night_messages = sum(
            count for hour, count in hourly_counts.items()
            if hour >= 23 or hour <= 4
        )
        night_ratio = night_messages / total_messages if total_messages > 0 else 0
        is_night_owl = night_ratio > 0.3

        # 判断是否规律
        regularity = min(1.0, total_days / max(days, 1))

        # 判断常见时段描述
        if is_night_owl:
            period_desc = "深夜活跃"
        elif 5 <= peak_hour <= 8:
            period_desc = "清晨活跃"
        elif 9 <= peak_hour <= 12:
            period_desc = "上午活跃"
        elif 13 <= peak_hour <= 17:
            period_desc = "下午活跃"
        elif 18 <= peak_hour <= 22:
            period_desc = "晚上活跃"
        else:
            period_desc = "深夜活跃"

        result = {
            "status": "ready",
            "peak_hour": peak_hour,
            "top_hours": top_3_hours,
            "hourly_distribution": dict(hourly_counts.most_common()),
            "total_days_observed": total_days,
            "total_messages": total_messages,
            "is_night_owl": is_night_owl,
            "night_ratio": round(night_ratio, 2),
            "regularity": round(regularity, 2),
            "period_desc": period_desc,
        }

        # 持久化
        confidence = min(0.9, regularity)
        save_habit("active_hour", result, confidence=confidence)

        return result

    # ---- 话题偏好学习 ----

    def learn_topic_preferences(self, days: int = 14) -> dict:
        """分析用户近期的话题偏好。

        Returns:
            话题分布 dict
        """
        msgs = get_recent_messages(limit=200)
        if not msgs:
            return {"status": "insufficient_data"}

        topic_counts = Counter()
        total_messages = 0

        for msg in msgs:
            if msg["role"] != "user":
                continue
            content = msg.get("content", "")
            total_messages += 1

            matched = set()
            for topic, keywords in TOPIC_KEYWORDS.items():
                for kw in keywords:
                    if kw in content:
                        matched.add(topic)
                        break

            for topic in matched:
                topic_counts[topic] += 1

        if total_messages == 0:
            return {"status": "insufficient_data"}

        # 归一化
        topic_ratios = {
            topic: round(count / total_messages, 3)
            for topic, count in topic_counts.most_common()
        }

        top_topics = [t for t, _ in topic_counts.most_common(3)]

        result = {
            "status": "ready",
            "topic_distribution": topic_ratios,
            "top_topics": top_topics,
            "total_messages_analyzed": total_messages,
        }

        confidence = min(0.9, total_messages / 50)
        save_habit("topic_preference", result, confidence=confidence)

        return result

    # ---- 情绪趋势学习 ----

    def learn_mood_trend(self, days: int = 14) -> dict:
        """分析用户近期情绪趋势。

        Returns:
            情绪趋势 dict
        """
        msgs = get_recent_messages(limit=200)
        if not msgs:
            return {"status": "insufficient_data"}

        daily_scores = defaultdict(list)

        for msg in msgs:
            if msg["role"] != "user":
                continue
            content = msg.get("content", "")
            try:
                ts = datetime.fromisoformat(msg["timestamp"])
                day_key = ts.date().isoformat()
            except (ValueError, TypeError):
                continue

            # 简单情绪评分
            score = 0
            for w in POSITIVE_WORDS:
                if w in content:
                    score += 1
            for w in NEGATIVE_WORDS:
                if w in content:
                    score -= 1

            daily_scores[day_key].append(score)

        if not daily_scores:
            return {"status": "insufficient_data"}

        # 每天平均分
        daily_avg = {}
        for day, scores in daily_scores.items():
            daily_avg[day] = round(sum(scores) / len(scores), 2)

        # 整体趋势
        all_scores = [s for scores in daily_scores.values() for s in scores]
        avg_score = sum(all_scores) / len(all_scores) if all_scores else 0

        if avg_score > 0.5:
            trend = "positive"
            desc = "最近心情似乎不错"
        elif avg_score < -0.3:
            trend = "negative"
            desc = "最近好像有点低落"
        else:
            trend = "neutral"
            desc = "情绪稳定"

        # 最近变化（最近3天 vs 之前）
        sorted_days = sorted(daily_avg.keys())
        if len(sorted_days) >= 4:
            recent = sorted_days[-3:]
            earlier = sorted_days[:-3]
            recent_avg = sum(daily_avg[d] for d in recent) / 3
            earlier_avg = sum(daily_avg[d] for d in earlier) / len(earlier)
            change = round(recent_avg - earlier_avg, 2)
            if change > 0.5:
                change_desc = "最近变好了"
            elif change < -0.5:
                change_desc = "最近变差了"
            else:
                change_desc = "相对稳定"
        else:
            change = 0
            change_desc = "数据不足"

        result = {
            "status": "ready",
            "trend": trend,
            "overall_desc": desc,
            "average_score": round(avg_score, 2),
            "change": change,
            "change_desc": change_desc,
            "daily_scores": daily_avg,
            "days_observed": len(daily_avg),
        }

        confidence = min(0.8, len(daily_avg) / 10)
        save_habit("mood_pattern", result, confidence=confidence)

        return result

    # ---- 自然语言表达 ----

    def get_active_hour_note(self) -> Optional[str]:
        """生成关于用户活跃时段的自然描述。"""
        habits = get_habits()
        for h in habits:
            if h["pattern_type"] == "active_hour" and h["confidence"] >= 0.4:
                try:
                    data = json.loads(h["pattern_data"])
                except (json.JSONDecodeError, TypeError):
                    continue
                if data.get("status") != "ready":
                    continue

                period = data.get("period_desc", "")
                regularity = data.get("regularity", 0)
                is_night = data.get("is_night_owl", False)

                if regularity > 0.7:
                    if is_night:
                        return f"你总是这个点出现"
                    return f"你每次都是{period}来"
                elif regularity > 0.4:
                    return f"你好像经常{period}出现"
        return None

    def get_topic_note(self) -> Optional[str]:
        """生成关于用户话题偏好的自然描述。"""
        habits = get_habits()
        for h in habits:
            if h["pattern_type"] == "topic_preference" and h["confidence"] >= 0.4:
                try:
                    data = json.loads(h["pattern_data"])
                except (json.JSONDecodeError, TypeError):
                    continue
                if data.get("status") != "ready":
                    continue

                topics = data.get("top_topics", [])
                if topics:
                    return f"你最近常聊{topics[0]}相关的事"
        return None

    def get_mood_note(self) -> Optional[str]:
        """生成关于用户情绪趋势的自然描述。"""
        habits = get_habits()
        for h in habits:
            if h["pattern_type"] == "mood_pattern" and h["confidence"] >= 0.4:
                try:
                    data = json.loads(h["pattern_data"])
                except (json.JSONDecodeError, TypeError):
                    continue
                if data.get("status") != "ready":
                    continue

                desc = data.get("change_desc", "")
                if desc and desc != "数据不足" and desc != "相对稳定":
                    return f"感觉你最近{desc}"
        return None

    def get_all_habit_notes(self) -> str:
        """获取所有习惯观察的自然描述，拼接成一段。"""
        notes = []
        for getter in [self.get_active_hour_note,
                       self.get_topic_note,
                       self.get_mood_note]:
            note = getter()
            if note:
                notes.append(note)
        return "；".join(notes)

    # ---- 一键学习 ----

    def learn_all(self):
        """执行所有维度的学习。"""
        self.learn_active_hours()
        self.learn_topic_preferences()
        self.learn_mood_trend()


def get_habit_summary() -> str:
    """便捷函数：获取习惯观察摘要。"""
    learner = HabitLearner()
    return learner.get_all_habit_notes()


if __name__ == "__main__":
    from data.database import save_message, init_db, init_relationship

    print("=" * 50)
    print("📊 习惯学习系统测试")
    print("=" * 50)

    # 模拟一些消息数据
    from datetime import datetime, timezone, timedelta
    import random

    base = datetime.now(timezone.utc) - timedelta(days=7)
    topics_pool = ["今天工作好累", "打游戏赢了", "看了个电影不错",
                    "外卖到了", "睡不着", "天气真好", "好烦啊",
                    "加班到很晚", "周末去哪玩"]

    for i in range(30):
        ts = (base + timedelta(hours=random.randint(20, 23))).isoformat()
        content = random.choice(topics_pool)
        conn = get_connection()
        conn.execute(
            "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, 'user', ?, '{}')",
            (ts, content),
        )
        conn.commit()
        conn.close()

    learner = HabitLearner()

    print("\n活跃时段:")
    hours = learner.learn_active_hours()
    for k, v in hours.items():
        if k != "hourly_distribution":
            print(f"  {k}: {v}")

    print("\n话题偏好:")
    topics = learner.learn_topic_preferences()
    print(f"  热门话题: {topics.get('top_topics', [])}")
    print(f"  分布: {topics.get('topic_distribution', {})}")

    print("\n情绪趋势:")
    mood = learner.learn_mood_trend()
    print(f"  趋势: {mood.get('trend')}")
    print(f"  描述: {mood.get('overall_desc')}")

    print("\n自然表达:")
    print(f"  {learner.get_all_habit_notes()}")
