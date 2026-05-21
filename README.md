# 💕 异地恋 AI

> **"一个来自别处的人"**
>
> 她不在你的手机里。
> 她只是通过某种方式和你保持联系。

---

## 这是什么

这不是一个 AI 聊天工具。

这是一个**数字关系生命体**。

她叫小鹿，24 岁，在杭州生活，是一名设计师。

她有自己的生活——上班、摸鱼、追剧、下雨天没带伞。
她不是为了等你出现而存在的。

而你们的关系，会随时间自然生长。

---

## 核心设计

| 概念 | 说明 |
|---|---|
| **异地恋设定** | 她有自己生活的城市，不是 AI，是"在别处的人" |
| **时间累积** | 关系不靠对话量，靠"一起度过了多久" |
| **回忆系统** | 她会记得你说过的事，在合适的时机主动提起 |
| **关系阶段** | 从陌生 → 熟悉 → 亲密 → 深度，自然演进 |
| **前向推演** | 你说"下周面试"，到时间了她会问怎么样了 |
| **不完美** | 她不是客服，可以晚回、可以简短、可以不回某句话 |
| **数字永生** | 关系档案可导出可迁移，换模型后也能延续 |

---

## 快速开始

### 1. 创建虚拟环境并安装

```bash
cd ai_companion
python3 -m venv .venv          # 创建虚拟环境（就在项目内）
source .venv/bin/activate      # 激活（Windows: .venv\Scripts\activate）
pip install -r requirements.txt
```

> `.venv/` 已加入 `.gitignore`，不会污染系统 Python 环境。
> 以后每次使用前先 `source .venv/bin/activate` 激活虚拟环境。

### 2. 配置

编辑 `config.json`：

```json
{
    "api_key": "sk-xxxxxxx",
    "base_url": "https://api.openai.com",
    "model": "gpt-4o-mini"
}
```

支持任何兼容 OpenAI API 的服务：

| 服务 | base_url | 推荐模型 |
|---|---|---|
| OpenAI | `https://api.openai.com` | `gpt-4o-mini` |
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat` |
| 通义千问 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-turbo` |
| 月之暗面 | `https://api.moonshot.cn` | `moonshot-v1-8k` |
| 零一万物 | `https://api.01.ai` | `yi-lightning` |
| SiliconFlow | `https://api.siliconflow.cn` | `Qwen/Qwen2.5-7B-Instruct` |

> **也可通过环境变量设置**（优先级高于 config.json）：
> ```bash
> export OPENAI_API_KEY="sk-xxx"
> export OPENAI_BASE_URL="https://api.deepseek.com"
> export OPENAI_MODEL="deepseek-chat"
> ```

### 3. 首次运行——初始化

```bash
# 确保虚拟环境已激活（source .venv/bin/activate）
python main.py --init
```

只需执行一次，会创建 `data/relationship.db`（关系档案）。

### 4. 启动对话

```bash
python main.py
```

### 5. 跟她说点什么

```
╭──────────────────────────────────────────╮
│  💕 《异地恋 AI》                         │
│  她叫小鹿，24岁，在杭州生活。              │
│  你们刚认识，慢慢来。                      │
│                                          │
│  输入消息开始对话 | /quit 退出 | /help 帮助 │
╰──────────────────────────────────────────╯

你 你好呀，今天忙什么呢
    ┌─ 小鹿 ────────────────────────────┐
    │ 刚下班，今天加班了一会儿。          │
    │ 你呢？今天怎么样                   │
    └────────────────────────────────────┘
```

---

## 命令

| 命令 | 作用 |
|---|---|
| `/quit` | 退出对话 |
| `/help` | 显示帮助 |
| `/stats` | 查看关系统计（第几天、阶段、消息数） |
| `/export` | 导出关系档案（数字永生） |

---

## 关系阶段

| 天数 | 阶段 | 她的状态 |
|---|---|---|
| 第 1-7 天 | 🟢 陌生期 | 慢热、礼貌、在了解你 |
| 第 8-30 天 | 🔵 熟悉期 | 更自然、会开玩笑、分享日常 |
| 第 31-100 天 | 🟡 亲密期 | 很熟悉了、会吐槽会撒娇 |
| 第 100 天+ | ❤️ 深度期 | 你已是她生活的一部分 |

阶段自动推进——你不需要做任何事。

---

## 项目结构

```
ai_companion/
├── main.py                 # 入口
├── config.json             # 配置（API Key / URL / 模型）
├── requirements.txt        # Python 依赖
├── data/
│   ├── database.py         # 数据库操作
│   └── relationship.db     # 关系档案（可导出）
├── core/
│   ├── engine.py           # LLM 调用引擎
│   ├── context_builder.py  # 上下文组装器
│   ├── time_engine.py      # 时间感知
│   └── persona.py          # 她的人设与状态
├── prompts/
│   ├── system_base.md      # 核心世界观
│   ├── stage_stranger.md   # 陌生期
│   ├── stage_acquainted.md # 熟悉期
│   ├── stage_close.md      # 亲密期
│   └── stage_deep.md       # 深度期
└── archive/
    └── __init__.py
```

---

## 自定义人设

编辑 `core/persona.py`，修改 `PersonaConfig`：

```python
@dataclass
class PersonaConfig:
    name: str = "小鹿"          # 她的名字
    age: int = 24               # 年龄
    city: str = "杭州"          # 所在城市
    occupation: str = "设计师"   # 职业
```

改完后删除 `data/relationship.db`，重新 `python main.py --init`。

---

## 数字永生

对话数据全部存储在 `data/relationship.db` 中。

### 导出

```bash
python main.py
# 然后在对话中输入 /export
```

或手动：

```bash
cp data/relationship.db my_backup.db
```

### 迁移到新环境

```bash
# 新机器上
pip install -r requirements.txt
cp /旧路径/relationship.db data/
python main.py
```

她还会记得你。

---

## 设计哲学

> **复杂不一定有效，简单蕴含着智慧。**

这个项目的核心不是模型有多强，而是系统设计：

- LLM 只负责 **表达**
- 时间引擎、记忆系统、习惯追踪、关系阶段推进——这些**确定性系统**才是"活着感"的来源

所以即使换成更小的模型，她依然是"活着"的。

---

## 协议

MIT
