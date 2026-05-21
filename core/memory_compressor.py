"""
memory_compressor.py — 长期记忆压缩器

这是整个系统的"长期记忆"核心。

问题：messages 表无限增长，LLM 上下文窗口有限。
方案：旧对话压缩为叙述摘要，保留关键信息，丢弃冗余细节。

压缩策略：
- 每新增 100 条消息触发检查
- 对 30 天前的旧消息，按周分组摘要
- 摘要存入 summaries 表
- 压缩后的原始消息标记为已压缩（可删除）

这样她永远"记得"过去，但不需要记住每一句废话。
"""

import json
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict
from collections import defaultdict

from data.database import (
    get_connection,
    get_recent_messages,
    add_memory,
)


# summarie s表在 database.py 中初始化，确保存在
SUMMARIES_TABLE = """
CREATE TABLE IF NOT EXISTS summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    summary TEXT NOT NULL,
    emotional_trend TEXT DEFAULT 'neutral',
    key_topics TEXT DEFAULT '[]',
    word_count INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
)
"""


def ensure_summaries_table():
    """确保 summaries 表存在。"""
    conn = get_connection()
    conn.execute(SUMMARIES_TABLE)
    conn.commit()
    conn.close()


class MemoryCompressor:
    """长期记忆压缩器。

    用法：
        compressor = MemoryCompressor(llm_client)
        if compressor.should_compress():
            count = compressor.compress()
            print(f"压缩了 {count} 个周期")
    """

    # 触发压缩的消息数阈值
    TRIGGER_THRESHOLD = 200
    # 保留最近多少天的完整消息（不压缩）
    KEEP_DAYS = 30
    # 每次压缩最多处理多少个周期
    MAX_PERIODS = 10

    def __init__(self, llm_client=None):
        """llm_client: OpenAI 客户端，用于生成摘要。为 None 时用规则摘要。"""
        self.client = llm_client
        ensure_summaries_table()

    # ---- 触发检查 ----

    def should_compress(self) -> bool:
        """检查是否需要执行压缩。"""
        conn = get_connection()
        row = conn.execute("SELECT COUNT(*) as cnt FROM messages").fetchone()
        conn.close()
        return row["cnt"] >= self.TRIGGER_THRESHOLD

    def get_message_count(self) -> int:
        """获取总消息数。"""
        conn = get_connection()
        row = conn.execute("SELECT COUNT(*) as cnt FROM messages").fetchone()
        conn.close()
        return row["cnt"]

    # ---- 执行压缩 ----

    def compress(self) -> int:
        """执行压缩，返回创建的摘要数。"""
        if not self.should_compress():
            return 0

        # 获取需要压缩的旧消息（超过 KEEP_DAYS 天）
        cutoff = datetime.now(timezone.utc) - timedelta(days=self.KEEP_DAYS)
        cutoff_str = cutoff.isoformat()

        conn = get_connection()
        rows = conn.execute(
            """SELECT * FROM messages
               WHERE timestamp < ? AND role IN ('user', 'assistant')
               AND (metadata IS NULL OR metadata NOT LIKE '%"compressed": true%')
               ORDER BY timestamp ASC""",
            (cutoff_str,),
        ).fetchall()
        conn.close()

        if not rows:
            return 0

        # 按周分组
        weekly = defaultdict(list)
        for row in rows:
            try:
                ts = datetime.fromisoformat(row["timestamp"])
                # 计算所在周的周一
                week_start = ts - timedelta(days=ts.weekday())
                week_key = week_start.strftime("%Y-%m-%d")
                weekly[week_key].append(dict(row))
            except (ValueError, TypeError):
                continue

        # 取最早的 N 个周期（避免一次处理太多）
        sorted_weeks = sorted(weekly.keys())[:self.MAX_PERIODS]
        summary_count = 0

        for week_key in sorted_weeks:
            msgs = weekly[week_key]
            if len(msgs) < 5:  # 消息太少不值得压缩
                continue

            summary = self._summarize_week(week_key, msgs)
            if summary:
                self._save_summary(week_key, msgs, summary)
                self._mark_compressed(msgs)
                summary_count += 1

        return summary_count

    def _summarize_week(self, week_key: str, messages: List[Dict]) -> Optional[str]:
        """对一个周的消息生成摘要。

        优先用 LLM，不可用时用规则摘要。
        """
        if self.client:
            return self._llm_summarize(week_key, messages)
        return self._rule_summarize(week_key, messages)

    def _llm_summarize(self, week_key: str, messages: List[Dict]) -> Optional[str]:
        """用 LLM 生成周摘要。"""
        # 拼接对话文本
        conversation = []
        for m in messages:
            role = "用户" if m["role"] == "user" else "她"
            conversation.append(f"{role}: {m.get('content', '')}")

        text = "\n".join(conversation)
        # 截断避免超出上下文
        if len(text) > 4000:
            text = text[:2000] + "\n...（中间省略）...\n" + text[-2000:]

        prompt = (
            f"以下是 {week_key} 这一周的对话记录。\n\n"
            f"{text}\n\n"
            f"请生成一段简洁的摘要（中文，100字以内），包含：\n"
            f"1. 这周主要聊了什么\n"
            f"2. 用户的状态和情绪\n"
            f"3. 有没有重要的事情\n\n"
            f"摘要："
        )

        try:
            response = self.client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.5,
                max_tokens=300,
            )
            summary = response.choices[0].message.content.strip()
            return summary if summary else None
        except Exception:
            return self._rule_summarize(week_key, messages)

    def _rule_summarize(self, week_key: str, messages: List[Dict]) -> str:
        """不用 LLM 的规则摘要（降级方案）。"""
        user_msgs = [m for m in messages if m["role"] == "user"]
        assistant_msgs = [m for m in messages if m["role"] == "assistant"]

        # 统计字数
        total_words = sum(len(m.get("content", "")) for m in messages)

        # 提取关键主题（简单词频）
        from collections import Counter
        words = []
        for m in user_msgs:
            content = m.get("content", "")
            # 简单分词：按标点和空格切
            import re
            parts = re.split(r'[，。！？、\s]', content)
            words.extend([w for w in parts if len(w) >= 2])

        word_freq = Counter(words)
        top_words = [w for w, _ in word_freq.most_common(5)]

        # 情绪倾向
        positive = sum(1 for m in user_msgs for w in ["开心", "好", "不错", "顺利", "喜欢"] if w in m.get("content", ""))
        negative = sum(1 for m in user_msgs for w in ["烦", "累", "难过", "焦虑", "压力"] if w in m.get("content", ""))

        if positive > negative * 2:
            mood = "偏积极"
        elif negative > positive * 2:
            mood = "偏消极"
        else:
            mood = "平稳"

        summary = (
            f"{week_key}这周，用户发了{len(user_msgs)}条消息，"
            f"整体情绪{mood}。"
            f"主要提到：{'、'.join(top_words[:3])}。"
        )
        return summary

    def _save_summary(self, week_key: str, messages: List[Dict], summary: str):
        """保存摘要到数据库。"""
        # 计算这周的结束日期（周日）
        week_start = datetime.strptime(week_key, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        week_end = week_start + timedelta(days=6)

        # 情感趋势
        total_mood = 0
        for m in messages:
            if m["role"] == "user":
                content = m.get("content", "")
                pos = sum(1 for w in ["开心", "好", "不错", "顺利", "喜欢", "开心"] if w in content)
                neg = sum(1 for w in ["烦", "累", "难过", "焦虑", "压力", "生气"] if w in content)
                total_mood += (pos - neg)

        if total_mood > 3:
            mood = "positive"
        elif total_mood < -3:
            mood = "negative"
        else:
            mood = "neutral"

        # 关键词
        from collections import Counter
        import re
        words = []
        for m in messages:
            content = m.get("content", "")
            parts = re.split(r'[，。！？、\s]', content)
            words.extend([w for w in parts if len(w) >= 2])
        top_topics = [w for w, _ in Counter(words).most_common(5)]

        conn = get_connection()
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """INSERT INTO summaries
               (period_start, period_end, summary, emotional_trend, key_topics, word_count, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                week_start.isoformat(),
                week_end.isoformat(),
                summary,
                mood,
                json.dumps(top_topics, ensure_ascii=False),
                sum(len(m.get("content", "")) for m in messages),
                now,
            ),
        )
        conn.commit()
        conn.close()

        # 同时也作为记忆存入
        add_memory(
            content=f"{week_key}这一周：{summary}",
            emotional_tag=mood,
            weight=0.8,  # 摘要类记忆权重稍低
        )

    def _mark_compressed(self, messages: List[Dict]):
        """标记消息为已压缩。"""
        conn = get_connection()
        ids = [m["id"] for m in messages if m.get("id")]
        if ids:
            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"UPDATE messages SET metadata = json_set(COALESCE(metadata, '{{}}'), '$.compressed', 'true') WHERE id IN ({placeholders})",
                ids,
            )
        conn.commit()
        conn.close()

    # ---- 获取摘要上下文 ----

    def get_summary_context(self, limit: int = 5) -> str:
        """获取最近的摘要文本，供 context_builder 使用。

        Args:
            limit: 返回最近多少条摘要

        Returns:
            摘要文本，空字符串表示无摘要
        """
        conn = get_connection()
        rows = conn.execute(
            "SELECT * FROM summaries ORDER BY period_start DESC LIMIT ?",
            (limit,),
        ).fetchall()
        conn.close()

        if not rows:
            return ""

        parts = []
        for r in rows:
            period = r["period_start"][:10]
            summary = r["summary"]
            mood = r["emotional_trend"]
            mood_cn = {"positive": "😊", "negative": "😔", "neutral": ""}.get(mood, "")
            parts.append(f"[{period}] {mood_cn} {summary}")

        return "过去的记忆：\n" + "\n".join(parts)

    # ---- 统计 ----

    def get_stats(self) -> Dict:
        """获取压缩统计。"""
        conn = get_connection()
        summary_count = conn.execute("SELECT COUNT(*) as cnt FROM summaries").fetchone()["cnt"]
        total_msgs = conn.execute("SELECT COUNT(*) as cnt FROM messages").fetchone()["cnt"]
        compressed_msgs = conn.execute(
            "SELECT COUNT(*) as cnt FROM messages WHERE metadata LIKE '%compressed%'"
        ).fetchone()["cnt"]
        conn.close()

        return {
            "total_messages": total_msgs,
            "compressed_messages": compressed_msgs,
            "summary_count": summary_count,
            "should_compress": self.should_compress(),
            "compression_ratio": round(compressed_msgs / max(total_msgs, 1) * 100, 1),
        }


def auto_compress(llm_client=None) -> int:
    """便捷函数：自动检查并执行压缩。"""
    compressor = MemoryCompressor(llm_client=llm_client)
    return compressor.compress()


if __name__ == "__main__":
    from data.database import save_message

    print("=" * 50)
    print("🧠 长期记忆压缩器测试")
    print("=" * 50)

    # 检查是否需要压缩
    compressor = MemoryCompressor()
    count = compressor.get_message_count()
    print(f"\n当前消息数: {count}")
    print(f"需要压缩: {compressor.should_compress()}")

    if compressor.should_compress():
        n = compressor.compress()
        print(f"压缩完成: 创建了 {n} 条摘要")
        print(f"\n最近摘要:")
        print(compressor.get_summary_context())

    print(f"\n统计: {compressor.get_stats()}")
