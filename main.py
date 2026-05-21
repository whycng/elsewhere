#!/usr/bin/env python3
"""
main.py — 《异地恋 AI》CLI 入口

使用方式：
    python main.py                  # 交互式对话
    python main.py --model gpt-4    # 指定模型
    python main.py --once "你好"     # 单次对话

配置文件：
    config.json                     # API Key / URL / 模型（自动加载）
    环境变量优先级高于配置文件
"""

import sys
import os
import json
import argparse

# 确保能正确导入 core 包
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)


def load_config():
    """加载 config.json（如果存在），设置环境变量。
    
    优先级（从低到高）：
    config.json < 环境变量 < 命令行参数
    """
    config_path = os.path.join(PROJECT_ROOT, "config.json")
    if not os.path.exists(config_path):
        return

    try:
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)

        # 仅当环境变量未设置时才从 config 读取
        if not os.getenv("OPENAI_API_KEY") and config.get("api_key"):
            if config["api_key"] != "sk-你的API密钥":
                os.environ["OPENAI_API_KEY"] = config["api_key"]
            else:
                print("⚠️  检测到 config.json 中的 api_key 仍为默认值，请先填入真实密钥")

        if not os.getenv("OPENAI_BASE_URL") and config.get("base_url"):
            os.environ["OPENAI_BASE_URL"] = config["base_url"]

        if not os.getenv("OPENAI_MODEL") and config.get("model"):
            os.environ["OPENAI_MODEL"] = config["model"]

    except (json.JSONDecodeError, KeyError) as e:
        print(f"⚠️  config.json 解析出错: {e}")


def main():
    # 1. 加载配置文件（自动设置环境变量）
    load_config()

    parser = argparse.ArgumentParser(
        description="💕 《异地恋 AI》—— 一个在另一个城市生活的人",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python main.py                          # CLI 交互模式
  python main.py --web                   # Web UI 模式
  python main.py --model gpt-4o           # 指定模型
  python main.py --once "你好"             # 单次对话
  python main.py --init                   # 初始化数据库
        """,
    )
    parser.add_argument(
        "--model", "-m",
        default=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        help="模型名称（默认 gpt-4o-mini，也可通过 OPENAI_MODEL 环境变量设置）",
    )
    parser.add_argument(
        "--once", "-o",
        type=str,
        help="单次对话模式：输入一条消息后退出",
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help="初始化数据库（首次使用需运行一次）",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="启动 Web UI（浏览器访问）",
    )

    args = parser.parse_args()

    # 初始化数据库（仅在需要时）
    if args.init or not os.path.exists("data/relationship.db"):
        from data.database import init_db, init_relationship, init_milestones
        init_db()
        init_relationship()
        init_milestones()
        print("✅ 数据库已初始化")

    if args.init:
        return

    # 设置环境变量
    if args.model:
        os.environ["OPENAI_MODEL"] = args.model

    # Web UI 模式
    if args.web:
        from webui.main import start_webui
        port = int(os.getenv("PORT", "8765"))
        start_webui(port=port)
        return

    # 单次对话模式
    if args.once:
        from core.engine import Engine
        engine = Engine()
        response = engine.chat_sync(args.once)
        print(response)
        return

    # 交互模式
    from core.engine import run_interactive
    run_interactive()


if __name__ == "__main__":
    main()
