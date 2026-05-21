"""
context_builder.py — 上下文构建器

这是整个系统的"大脑"。
它把时间感知、人设状态、关系阶段、记忆、事件、
对话历史全部组装成一个结构化的 LLM 调用上下文。

核心设计：LLM 只负责"表达"，系统负责"活着"。
"""

import os
from typing import List, Dict, Optional, Any
from datetime import datetime

from data.database import (
    get_recent_messages,
    get_memories_to_recall,
    get_upcoming_events,
    get_recent_events,
    get_habits,
    update_stage,
)
from core.time_engine import TimeEngine
from core.persona import Persona
from core.life_state import LifeState


PROMPTS_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "prompts")

STAGE_FILES = {
    "stranger": "stage_stranger.md",
    "acquainted": "stage_acquainted.md",
    "close": "stage_close.md",
    "deep": "stage_deep.md",
}


def _load_prompt(filename: str) -> str:
    """从 prompts 目录加载 prompt 文件。"""
    path = os.path.join(PROMPTS_DIR, filename)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    return ""


def _format_recall_block(memories: List[Dict]) -> str:
    """格式化记忆块。"""
    if not memories:
        return ""
    lines = ["## 你可以回忆的事（在合适的时机提起）"]
    for m in memories:
        tag = m.get("emotional_tag", "")
        content = m.get("content", "")
        weight = m.get("weight", 1.0)
        # 权重高 = 更值得提
        if weight >= 2.0:
            lines.append(f"- 📌 {content}（{tag}）")
        else:
            lines.append(f"- {content}（{tag}）")
    return "\n".join(lines)


def _format_event_block(events: List[Dict]) -> str:
    """格式化事件块。"""
    if not events:
        return ""
    lines = ["## 他未来要发生的事（记得关注）"]
    for e in events:
        title = e.get("title", "")
        target = e.get("target_date", "近期")
        lines.append(f"- {title}（{target}）")
    return "\n".join(lines)


def _format_conversation_summary(messages: List[Dict]) -> str:
    """格式化最近对话摘要。"""
    if not messages:
        return ""
    lines = ["## 最近对话"]
    for msg in messages:
        role = "他" if msg["role"] == "user" else "你"
        content = msg["content"]
        # 截断过长的消息
        if len(content) > 200:
            content = content[:200] + "..."
        lines.append(f"{role}: {content}")
    return "\n".join(lines)


class ContextBuilder:
    """上下文构建器。

    用法：
        builder = ContextBuilder()
        messages = builder.build(user_input="你好")
        # messages 可以直接传给 OpenAI API
    """

    def __init__(self):
        self.time = TimeEngine()
        self.persona = Persona()

    def build(self, user_input: str) -> List[Dict]:
        """构建完整的消息列表。

        返回 OpenAI-compatible message list:
        [
            {"role": "system", "content": "..."},      # 主 system prompt
            {"role": "system", "content": "..."},      # 上下文更新
            {"role": "system", "content": "..."},      # 主动消息指令
            {"role": "user", "content": "..."},         # 历史
            {"role": "assistant", "content": "..."},    # 历史
            {"role": "user", "content": user_input},   # 当前输入
        ]
        """
        # 1. 获取时间上下文
        time_ctx = self.time.build_time_context()
        day_count = time_ctx["day_count"]
        stage = time_ctx["stage"]

        # 2. 获取人设状态
        persona_state = self.persona.get_current_state()

        # 3. 自动判断是否该推进关系阶段
        stage = self._detect_stage(day_count, stage)
        time_ctx["stage"] = stage

        # 4. 获取相关数据
        recent_messages = get_recent_messages(limit=10)
        memories = get_memories_to_recall(limit=3)
        upcoming = get_upcoming_events()
        habits = get_habits()

        # 5. 加载并填充 system prompt
        system_prompt = self._build_system_prompt(
            time_ctx=time_ctx,
            persona_state=persona_state,
            stage=stage,
            habit_notes=self._format_habit_notes(habits),
            memories=memories,
            events=upcoming,
        )

        # 6. 构建消息列表
        messages = []
        messages.append({"role": "system", "content": system_prompt})

        # 7. 添加上下文注入（作为 system message 让模型感知新信息）
        context_update = self._build_context_update(
            time_ctx=time_ctx,
            persona_state=persona_state,
            recent_messages=recent_messages,
            memories=memories,
            events=upcoming,
        )
        if context_update:
            messages.append({"role": "system", "content": context_update})

        # 8. 添加最近对话历史
        for msg in recent_messages[-6:]:  # 最近 6 轮
            if msg["role"] in ("user", "assistant"):
                messages.append({
                    "role": msg["role"],
                    "content": msg["content"],
                })

        # 9. 当前用户输入
        messages.append({"role": "user", "content": user_input})

        # 11. 标记互动
        self.time.stamp_interaction()

        return messages

    def _detect_stage(self, day_count: int, current_stage: str) -> str:
        """根据天数自动推进关系阶段。"""
        if day_count <= 7 and current_stage != "stranger":
            update_stage("stranger")
            return "stranger"
        elif 8 <= day_count <= 30 and current_stage != "acquainted":
            update_stage("acquainted")
            return "acquainted"
        elif 31 <= day_count <= 100 and current_stage != "close":
            update_stage("close")
            return "close"
        elif day_count > 100 and current_stage != "deep":
            update_stage("deep")
            return "deep"
        return current_stage

    def _build_system_prompt(self, time_ctx: dict, persona_state: dict,
                              stage: str, habit_notes: str = "",
                              memories: Optional[list] = None,
                              events: Optional[list] = None) -> str:
        """构建主 system prompt。"""
        base = _load_prompt("system_base.md")
        stage_file = STAGE_FILES.get(stage, "stage_stranger.md")
        stage_instructions = _load_prompt(stage_file)

        # 生活状态
        life = LifeState()
        life_state_name = life.get_current()
        life_note = life.get_state_note()
        life_style = life.get_style()
        reply_style_map = {
            "warm": "热情、主动",
            "normal": "正常",
            "cold": "冷淡、简短",
            "short": "简短",
            "silent": "不想说话",
        }

        # 填充变量
        replacements = {
            "{persona_name}": persona_state.get("name", "小鹿"),
            "{persona_age}": str(persona_state.get("age", 24)),
            "{persona_city}": persona_state.get("city", "杭州"),
            "{persona_job}": persona_state.get("occupation", "设计师"),
            "{user_name}": "你",
            "{day_count}": str(time_ctx.get("day_count", 1)),
            "{day_context}": time_ctx.get("day_context", ""),
            "{absence_note}": time_ctx.get("absence_note", "") or "",
            "{current_activity}": persona_state.get("current_activity", ""),
            "{mood}": persona_state.get("mood", ""),
            "{energy}": persona_state.get("energy", ""),
            "{weather_note}": persona_state.get("weather", "") or "",
            "{today_note}": persona_state.get("today_note", "") or "",
            "{habit_notes}": habit_notes or "",
            "{stage_specific_instructions}": stage_instructions,
            "{life_note}": life_note,
            "{life_state_note}": f"{life_state_name}（{reply_style_map.get(life_style, '正常')}）",
        }

        for key, value in replacements.items():
            base = base.replace(key, value)

        return base

    def _build_context_update(self, time_ctx: dict, persona_state: dict,
                               recent_messages: list,
                               memories: Optional[list] = None,
                               events: Optional[list] = None) -> Optional[str]:
        """构建动态上下文更新（以 system message 注入最新的感知）。"""
        parts = []

        # 时间相关
        if time_ctx.get("milestone"):
            parts.append(time_ctx["milestone"])
        if time_ctx.get("absence_note"):
            parts.append(f"（{time_ctx['absence_note']}）")

        # 回忆块
        if memories:
            recall_text = _format_recall_block(memories)
            if recall_text:
                parts.append(recall_text)

        # 事件块
        if events:
            event_text = _format_event_block(events)
            if event_text:
                parts.append(event_text)

        if not parts:
            return None

        return "\n\n".join(parts)

    def _format_habit_notes(self, habits: list) -> str:
        """格式化学到的习惯模式。"""
        if not habits:
            return ""
        notes = []
        for h in habits:
            if h["confidence"] > 0.5:
                import json
                try:
                    data = json.loads(h["pattern_data"])
                    if h["pattern_type"] == "active_hour":
                        notes.append(f"他通常在{data.get('peak_hour', '?')}点左右出现")
                    elif h["pattern_type"] == "mood_pattern":
                        notes.append(f"他最近心情{data.get('trend', '一般')}")
                except (json.JSONDecodeError, TypeError):
                    pass
        return "；".join(notes)


def test_build():
    """测试上下文构建。"""
    builder = ContextBuilder()
    messages = builder.build(user_input="今天忙什么呢")

    print("=" * 60)
    print("📋 构建的消息列表")
    print("=" * 60)
    for i, msg in enumerate(messages):
        role = msg["role"]
        content = msg["content"]
        print(f"\n--- Message {i} [{role}] ---")
        # 只展示前 300 字符
        preview = content[:300] + "..." if len(content) > 300 else content
        print(preview)
    print("\n" + "=" * 60)
    print(f"共 {len(messages)} 条消息")
    print("=" * 60)


if __name__ == "__main__":
    test_build()
