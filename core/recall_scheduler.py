"""
recall_scheduler.py — 回忆调度器

对应设计文档的核心诉求：
"她会主动提起过去的事，形成共同历史。"

设计要点：
- 每次对话评估是否适合提起回忆
- 权重系统：被提起越多、情绪越强 → 越可能被 recall
- 时机多样：沉默重启/话题相关/软触发/里程碑
- 表达多样：同一记忆有不同说法
- 回忆链：一件事引出另一件
"""

import random
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Tuple
from dataclasses import dataclass

from data.database import (
    get_memories_to_recall,
    update_memory_mention,
    get_relationship,
    get_recent_messages,
    get_connection,
)


@dataclass
class RecallContext:
    """回忆触发时的上下文，影响表达方式。"""
    # 沉默多久后触发
    absence_hours: float = 0.0
    # 今天第几轮对话
    turn_count: int = 0
    # 当前关系阶段
    stage: str = "stranger"
    # 第几天
    day_count: int = 1
    # 用户最后一条消息的关键词（用于话题关联）
    user_keywords: list = None

    def __post_init__(self):
        if self.user_keywords is None:
            self.user_keywords = []


class RecallScheduler:
    """回忆调度器。

    每次对话前调用 should_recall() 判断是否该提起回忆。
    如果应该，用 pick_memory() 选一条，用 format_recall() 生成表达。
    """

    def __init__(self):
        self._rng = random.Random()

    # ---- 触发判断 ----

    def should_recall(self, ctx: RecallContext) -> Tuple[bool, str]:
        """判断当前是否适合提起回忆。

        Returns:
            (should_trigger, trigger_reason)
        """
        reasons = []

        # 1. 沉默回归触发
        if ctx.absence_hours > 12:
            reasons.append("absence_return")

        # 2. 里程碑触发（特定天数自动触发）
        if ctx.day_count in [7, 14, 30, 60, 100, 183, 365]:
            reasons.append("milestone")

        # 3. 软触发：每 3-5 轮随机一次
        if ctx.turn_count > 0 and ctx.turn_count % 4 == 0:
            if self._rng.random() < 0.4:
                reasons.append("periodic")

        # 4. 第 1 轮对话，有一定概率
        if ctx.turn_count <= 1 and self._rng.random() < 0.15:
            reasons.append("first_turn")

        if not reasons:
            return (False, "")

        return (True, self._rng.choice(reasons))

    # ---- 记忆筛选 ----

    def pick_memory(self, ctx: RecallContext, max_candidates: int = 5) -> Optional[Dict]:
        """从数据库中选一条最适合当前语境的回忆。

        策略：
        1. 先取权重最高的 N 条
        2. 按触发原因做二次筛选
        3. 有话题关联优先
        """
        candidates = get_memories_to_recall(limit=max_candidates)
        if not candidates:
            return None

        # 如果有用户关键词，尝试匹配
        if ctx.user_keywords:
            matched = self._match_by_keywords(candidates, ctx.user_keywords)
            if matched:
                return matched

        # 按权重随机选择（权重越高概率越高）
        return self._weighted_pick(candidates)

    def _match_by_keywords(self, candidates: List[Dict], keywords: List[str]) -> Optional[Dict]:
        """根据关键词匹配回忆。"""
        for mem in candidates:
            content = mem.get("content", "")
            for kw in keywords:
                if kw in content:
                    return mem
        return None

    def _weighted_pick(self, candidates: List[Dict]) -> Dict:
        """按权重随机选择。"""
        weights = [max(m.get("weight", 1.0), 0.1) for m in candidates]
        total = sum(weights)
        if total == 0:
            return candidates[0]

        r = self._rng.uniform(0, total)
        cumulative = 0
        for i, w in enumerate(weights):
            cumulative += w
            if r <= cumulative:
                return candidates[i]

        return candidates[-1]

    # ---- 表达生成 ----

    def format_recall(self, memory: Dict, trigger_reason: str, ctx: RecallContext) -> str:
        """根据触发原因和关系阶段，生成自然的回忆表达。"""
        content = memory.get("content", "")
        tag = memory.get("emotional_tag", "中性")
        mention_count = memory.get("mention_count", 1)
        mid = memory.get("id")

        stage = ctx.stage
        is_first_mention = mention_count <= 1

        # 根据触发原因选择不同的"切入点"
        opener = self._get_opener(trigger_reason, stage, is_first_mention)

        # 根据情绪标签选择表达方式
        expression = self._get_expression(content, tag, stage, is_first_mention)

        # 标记已提过
        if mid:
            update_memory_mention(mid)

        return f"{opener}，{expression}"

    def _get_opener(self, reason: str, stage: str, is_first: bool) -> str:
        """生成回忆的"开头"。"""
        openers = {
            "absence_return": {
                "stranger": ["突然想到", "对了"],
                "acquainted": ["突然想起来", "诶对了", "话说"],
                "close": ["突然想到一件事", "诶对了", "说起来"],
                "deep": ["突然想到", "对了", "诶说起这个"],
            },
            "milestone": {
                "stranger": ["今天突然想到", "对了"],
                "acquainted": ["今天想起来", "话说今天"],
                "close": ["诶今天突然想到", "说起来今天"],
                "deep": ["突然想到今天", "诶"],
            },
            "periodic": {
                "stranger": ["突然想到", "对了"],
                "acquainted": ["突然想起来", "诶"],
                "close": ["说到这个我想起来", "诶对了"],
                "deep": ["说到这个", "诶说到"],
            },
            "first_turn": {
                "stranger": ["对了", "那个"],
                "acquainted": ["诶对了", "话说"],
                "close": ["诶", "哦对了"],
                "deep": ["对了", "诶说到"],
            },
        }

        stage_map = openers.get(reason, openers["periodic"])
        templates = stage_map.get(stage, stage_map["stranger"])
        return self._rng.choice(templates)

    def _get_expression(self, content: str, tag: str,
                        stage: str, is_first: bool) -> str:
        """生成回忆的具体表达。"""
        if is_first:
            # 第一次提 → 正式一点
            templates_first = {
                "温暖": [
                    f"之前你说{content}，一直记得",
                    f"还记得你说过{content}",
                    f"你之前说的{content}，印象挺深的",
                ],
                "难过": [
                    f"之前你说{content}，现在好点了吗",
                    f"还记得你之前说{content}",
                    f"你之前说的{content}，现在怎么样了",
                ],
                "有趣": [
                    f"之前你说{content}，好好笑",
                    f"还记得你说{content}，笑死",
                    f"你之前说的{content}，想起来就好玩",
                ],
                "中性": [
                    f"之前你说{content}",
                    f"还记得你之前说过{content}",
                    f"你之前说的{content}",
                ],
            }
        else:
            # 再次提 → 更随意
            templates_repeat = {
                "温暖": [
                    f"又想到你说的{content}",
                    f"还是觉得你说的{content}很好",
                    f"说起{content}",
                ],
                "难过": [
                    f"又想到你说的{content}了",
                    f"之前你说{content}的事，现在呢",
                    f"说起{content}",
                ],
                "有趣": [
                    f"又想到你说的{content}了哈哈",
                    f"还是觉得{content}好笑",
                    f"说起{content}",
                ],
                "中性": [
                    f"又想到你说的{content}",
                    f"说起{content}",
                    f"你之前说的那个{content}",
                ],
            }

        templates = templates_first if is_first else templates_repeat
        pool = templates.get(tag, templates["中性"])
        return self._rng.choice(pool)

    # ---- 回忆链 ----

    def get_recall_chain(self, memory: Dict, max_depth: int = 2) -> List[Dict]:
        """获取与某条记忆相关的其他记忆，形成回忆链。

        简单实现：找同情绪标签或同权重区间的其他记忆。
        """
        tag = memory.get("emotional_tag")
        mem_id = memory.get("id")

        conn = get_connection()
        rows = conn.execute(
            """SELECT * FROM memories
               WHERE emotional_tag = ? AND id != ?
               ORDER BY weight DESC
               LIMIT ?""",
            (tag, mem_id, max_depth),
        ).fetchall()
        conn.close()

        return [dict(r) for r in rows]

    # ---- 完整调用 ----

    def get_recall(self, ctx: RecallContext) -> Optional[str]:
        """完整流程：判断 → 筛选 → 表达。

        用户只需调用这一个方法。
        """
        should, reason = self.should_recall(ctx)
        if not should:
            return None

        memory = self.pick_memory(ctx)
        if not memory:
            return None

        recall_text = self.format_recall(memory, reason, ctx)

        # 是否带回忆链（概率性）
        if self._rng.random() < 0.2:
            chain = self.get_recall_chain(memory)
            if chain:
                chain_memory = chain[0]
                chain_text = self._get_expression(
                    chain_memory["content"],
                    chain_memory.get("emotional_tag", "中性"),
                    ctx.stage,
                    chain_memory.get("mention_count", 1) <= 1,
                )
                recall_text += f"。哦对了，{chain_text}"

        return recall_text


def try_recall(absence_hours: float = 0, turn_count: int = 0,
               day_count: int = 1, stage: str = "stranger",
               user_keywords: list = None) -> Optional[str]:
    """便捷函数：一句话获取回忆。"""
    ctx = RecallContext(
        absence_hours=absence_hours,
        turn_count=turn_count,
        stage=stage,
        day_count=day_count,
        user_keywords=user_keywords or [],
    )
    scheduler = RecallScheduler()
    return scheduler.get_recall(ctx)


if __name__ == "__main__":
    from data.database import add_memory, get_connection

    print("=" * 50)
    print("💭 回忆调度器测试")
    print("=" * 50)

    # 添加测试记忆
    add_memory("他喜欢喝美式咖啡", emotional_tag="中性", weight=1.5)
    add_memory("他第一次说喜欢我", emotional_tag="温暖", weight=2.5)
    add_memory("他被老板骂了很难过", emotional_tag="难过", weight=2.0)
    add_memory("他养了一只猫叫年糕", emotional_tag="有趣", weight=1.8)

    # 测试不同场景
    scenarios = [
        ("沉默回归", RecallContext(absence_hours=24, turn_count=0, stage="close", day_count=30)),
        ("里程碑", RecallContext(absence_hours=0, turn_count=0, stage="acquainted", day_count=30)),
        ("软触发", RecallContext(absence_hours=0, turn_count=4, stage="close", day_count=60)),
        ("首轮", RecallContext(absence_hours=0, turn_count=0, stage="stranger", day_count=1)),
        ("话题关联", RecallContext(absence_hours=0, turn_count=2, stage="close",
                                    day_count=45, user_keywords=["咖啡"])),
    ]

    for name, ctx in scenarios:
        result = try_recall(
            absence_hours=ctx.absence_hours,
            turn_count=ctx.turn_count,
            day_count=ctx.day_count,
            stage=ctx.stage,
            user_keywords=ctx.user_keywords,
        )
        print(f"\n📌 {name}:")
        print(f"  💬 {result or '(无回忆触发)'}")
