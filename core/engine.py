"""
engine.py — 主引擎

负责：
1. 调用 LLM API（流式输出）
2. 保存对话记录
3. 后处理：从对话中提取记忆和事件
4. 错误处理和重试

设计原则：引擎不知道"她"是谁，只管调用和存储。
所有的"个性"都在 context_builder 和 prompts 里。
"""

import os
import json
import sys
from typing import Optional, Generator, List, Dict

from openai import OpenAI

from data.database import save_message, add_memory, add_event
from core.context_builder import ContextBuilder

# 默认配置
DEFAULT_MODEL = "gpt-4o-mini"
DEFAULT_TEMPERATURE = 0.85
DEFAULT_MAX_TOKENS = 500


class Engine:
    """AI 伴侣引擎。

    使用方式：
        engine = Engine(api_key="sk-...")
        for chunk in engine.chat("今天忙什么"):
            print(chunk, end="", flush=True)
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None,
        model: str = DEFAULT_MODEL,
        temperature: float = DEFAULT_TEMPERATURE,
        max_tokens: int = DEFAULT_MAX_TOKENS,
    ):
        self.model = model
        self.temperature = temperature
        self.max_tokens = max_tokens

        # 从环境变量读取默认
        api_key = api_key or os.getenv("OPENAI_API_KEY")
        base_url = base_url or os.getenv("OPENAI_BASE_URL")

        if not api_key:
            print("⚠️  未设置 API Key！")
            print("   请设置环境变量 OPENAI_API_KEY")
            print("   或传入 api_key 参数")
            print("   自定义接口地址可设置 OPENAI_BASE_URL")

        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.context = ContextBuilder()

    def chat(self, user_input: str) -> Generator[str, None, None]:
        """接收用户输入，返回流式响应。

        这是一个生成器，yield 每个文本块。
        """
        # 1. 构建完整上下文（先不存消息，避免 context_builder 读到刚存的同一条）
        messages = self.context.build(user_input)

        # 2. 保存用户输入到历史
        save_message("user", user_input)

        # 3. 调用 LLM
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                max_tokens=self.max_tokens,
                stream=True,
            )

            full_response = ""
            for chunk in response:
                if chunk.choices and len(chunk.choices) > 0:
                    delta = chunk.choices[0].delta
                    if delta and delta.content:
                        content = delta.content
                        full_response += content
                        yield content

            # 4. 保存助手回复
            if full_response.strip():
                save_message("assistant", full_response)

                # 5. 后处理：尝试提取记忆
                self._post_process(full_response, user_input)

            return full_response

        except Exception as e:
            error_msg = f"\n[系统] 调用出错了: {str(e)}"
            yield error_msg
            save_message("assistant", error_msg)
            return ""

    def generate_follow_ups(self, last_response: str, user_input: str) -> List[str]:
        """在主要回复之后，生成她追发的消息。

        这样她可以连续说多条，而不是一句到底。

        Returns:
            追发消息文本列表（每条是一条短消息）
        """
        from core.conversation_driver import ConversationDriver

        driver = ConversationDriver()
        count = driver.how_many_follow_ups()
        if count == 0:
            return []

        results = []
        for i in range(count):
            prompt = (
                f"你刚刚说了：{last_response}\n\n"
                f"现在自然地补一句，简短点。"
                f"不要说'另外'、'还有'、'对了'这类开头。"
                f"就像聊天时突然想到的补充。"
            )
            try:
                response = self.client.chat.completions.create(
                    model=self.model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.85,
                    max_tokens=150,
                )
                text = response.choices[0].message.content.strip()
                if text:
                    save_message("assistant", text)
                    results.append(text)
                    last_response = text  # 下一条追发的语境基于上一条
            except Exception:
                pass  # 追发失败不影响主流程

        return results

    def chat_sync(self, user_input: str) -> str:
        """同步版本，直接返回完整文本。"""
        return "".join(self.chat(user_input))

    def _post_process(self, response: str, user_input: str):
        """后处理：从对话中提取值得记忆的内容。

        用 LLM 做一次轻量提取，异步进行。
        这里简化处理：超过一定长度或明显是重要事件时才提取。
        """
        # 简单启发式：如果用户输入包含重要信号
        trigger_words = [
            "我", "我的", "今天", "昨天", "明天", "下周",
            "工作", "考试", "面试", "体检", "报告", "结果",
            "难过", "开心", "生气", "焦虑",
        ]

        should_extract = any(w in user_input for w in trigger_words)

        if should_extract and len(user_input) > 10:
            try:
                self._extract_memories(user_input, response)
            except Exception:
                pass  # 提取失败不影响主流程

    def _extract_memories(self, user_input: str, response: str):
        """尝试从对话中提取可记忆的内容。

        使用 LLM 进行结构化提取。
        """
        extract_prompt = (
            "从下面的对话中提取值得记住的信息。\n"
            "只提取：\n"
            "1. 用户说的重要事件（未来或过去）\n"
            "2. 用户表达的情绪状态\n"
            "3. 用户提到的个人特征或偏好\n\n"
            "以 JSON 格式输出，格式：\n"
            '{"memories": [{"content": "...", "emotional_tag": "温暖/难过/有趣/中性"}],\n'
            ' "events": [{"title": "...", "category": "工作/健康/家庭/感情/生活",\n'
            '   "status": "upcoming/happened", "target_date": "..."}]}\n\n'
            f"用户说：{user_input}\n"
            f"你回复：{response}"
        )

        try:
            result = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": "你是一个记忆提取器。只输出 JSON。不要解释。"},
                    {"role": "user", "content": extract_prompt},
                ],
                temperature=0.3,
                max_tokens=300,
            )

            text = result.choices[0].message.content.strip()
            # 清理可能的 markdown 代码块
            text = text.replace("```json", "").replace("```", "").strip()

            data = json.loads(text)

            # 保存提取出的记忆
            for m in data.get("memories", []):
                add_memory(
                    content=m["content"],
                    emotional_tag=m.get("emotional_tag", "中性"),
                    weight=1.0,
                )

            # 保存提取出的事件
            for e in data.get("events", []):
                add_event(
                    title=e["title"],
                    category=e.get("category", "生活"),
                    status=e.get("status", "happened"),
                    target_date=e.get("target_date"),
                )

        except (json.JSONDecodeError, KeyError, Exception):
            # 提取失败静默处理
            pass


# ---- 交互式 REPL ----

def run_interactive():
    """启动交互式对话。"""
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    from rich.live import Live
    from rich.text import Text

    console = Console()

    # 检查 API Key
    if not os.getenv("OPENAI_API_KEY"):
        api_key = console.input("[yellow]请输入你的 API Key: [/]").strip()
        if api_key:
            os.environ["OPENAI_API_KEY"] = api_key
        else:
            console.print("[red]需要 API Key 才能运行。退出。[/]")
            return

    # 检查自定义接口
    base_url = os.getenv("OPENAI_BASE_URL")

    # 选择模型
    model = os.getenv("OPENAI_MODEL", DEFAULT_MODEL)

    engine = Engine(model=model)

    # 欢迎信息
    console.clear()
    console.print(Panel.fit(
        "[bold cyan]💕 《异地恋 AI》[/]\n\n"
        "[dim]她叫小鹿，24岁，在杭州生活。[/]\n"
        "[dim]你们刚认识，慢慢来。[/]\n\n"
        "[green]输入消息开始对话[/] | [red]/quit 退出[/] | /help 帮助",
        border_style="cyan",
    ))

    # 启动时：显示她离线期间发来的消息
    from core.conversation_driver import get_startup_messages as _get_offline
    offline_msgs = _get_offline()
    if offline_msgs:
        console.print(f"\n[dim]💌 她发来了 {len(offline_msgs)} 条消息[/]")
        import time as _time
        for msg in offline_msgs:
            console.print(
                Panel(msg, title="[cyan]小鹿[/]", border_style="cyan", padding=(0, 1))
            )
            _time.sleep(0.4)

    while True:
        try:
            # 主动消息检查：不等用户说话，她先开口
            _show_proactive_messages(console)

            # 用户输入
            user_input = console.input("\n[bold yellow]你[/] ").strip()

            if not user_input:
                continue

            if user_input == "/quit":
                console.print("[cyan]她: 嗯，那先这样。[/]")
                break

            if user_input == "/help":
                console.print("[dim]/quit 退出  |  /export 导出关系档案  |  /stats 查看关系数据[/]")
                continue

            if user_input == "/stats":
                _show_stats(console)
                continue

            if user_input == "/export":
                _export_archive(console)
                continue

            # 她正在输入...
            console.print("[dim]她正在输入...[/]")

            # 流式输出
            full_text = ""
            with Live("", refresh_per_second=10, console=console) as live:
                for chunk in engine.chat(user_input):
                    full_text += chunk
                    # 用 Markdown 渲染
                    live.update(
                        Panel(
                            Markdown(full_text),
                            title="[cyan]小鹿[/]",
                            border_style="cyan",
                            padding=(0, 1),
                        )
                    )

            # 追发：她可能连续说好几条
            follow_ups = engine.generate_follow_ups(full_text, user_input)
            for fu_text in follow_ups:
                console.print(
                    Panel(fu_text, title="[cyan]小鹿[/]", border_style="cyan", padding=(0, 1))
                )

        except KeyboardInterrupt:
            console.print("\n[cyan]她: 嗯，先这样吧。[/]")
            break

    console.print("\n[dim]💾 对话已保存[/]")


def _show_stats(console):
    """显示关系统计数据。"""
    from data.database import get_relationship, get_db_size
    from core.time_engine import TimeEngine

    time_engine = TimeEngine()
    ctx = time_engine.build_time_context()
    rel = get_relationship()

    console.print(Panel(
        f"[bold]📊 关系数据[/]\n\n"
        f"认识第 {ctx['day_count']} 天\n"
        f"关系阶段: {rel.get('stage', 'stranger')}\n"
        f"上次说话: {ctx.get('absence_note', '刚刚') or '刚刚'}\n"
        f"数据库大小: {get_db_size() / 1024:.1f} KB",
        border_style="green",
    ))


def _export_archive(console):
    """导出关系档案。"""
    import time
    from data.database import export_db

    timestr = time.strftime("%Y%m%d_%H%M%S")
    filename = f"relationship_archive_{timestr}.db"
    path = export_db(filename)
    console.print(f"[green]✅ 关系档案已导出: {path}[/]")


def _show_proactive_messages(console):
    """在用户输入前，显示她主动发来的消息。

    效果：不等用户说话，她先弹出一条或多条消息。
    """
    from core.trigger_detector import get_proactive_messages

    msgs = get_proactive_messages()
    if not msgs:
        return

    import time as _time
    for msg in msgs:
        console.print(
            Panel(
                msg,
                title="[cyan]小鹿[/]",
                border_style="cyan",
                padding=(0, 1),
            )
        )
        _time.sleep(0.5)  # 模拟真实打字的间隔


if __name__ == "__main__":
    run_interactive()
