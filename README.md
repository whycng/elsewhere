# 💕 异地恋 AI

> **"一个来自别处的人"**
>
> 她不在你的手机里。
> 她只是通过某种方式和你保持联系。

---

## 这是什么

这不是一个 AI 聊天工具。这是一个**数字关系生命体**。

她叫小鹿，24 岁，在杭州生活，是一名设计师。
她有自己的生活——上班、摸鱼、追剧、下雨天没带伞。
她不是为了等你出现而存在的。

你们的关系会随时间自然生长。

---

## 核心设计

| 概念 | 说明 |
|---|---|
| **异地恋设定** | 她有自己生活的城市，不是 AI，是"在别处的人" |
| **时间累积** | 认识第 N 天，她知道你们在一起多久了 |
| **回忆系统** | 她会记得你说过的事，在合适的时机主动提起 |
| **前向推演** | 你说"下周面试"，到时间了她会问"怎么样了" |
| **不完美** | 她不是客服——工作中简短回复、心情差会冷淡、睡觉不理你 |
| **生活状态机** | 6 种状态（睡觉/工作/忙/空闲/心情差/心情好），自动切换 |
| **主动发言** | 离线时她也会发消息，对话中会连续追发多条 |
| **长期记忆** | 旧消息自动压缩为摘要，她永远"记得"过去 |
| **数字永生** | 关系档案可导出可迁移，换模型后也能延续 |

---

## 快速开始

### 1. 安装

```bash
cd ai_companion
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
# Web UI 额外依赖
pip install fastapi uvicorn
```

### 2. 配置

编辑 `config.json`：

```json
{
    "api_key": "sk-xxxxxxx",
    "base_url": "https://api.openai.com",
    "model": "gpt-4o-mini"
}
```

### 3. 初始化

```bash
python main.py --init
```

---

## 启动方式

### CLI 交互模式

```bash
python main.py
```

她会主动弹出消息，不等你开口。

### Web UI 模式

```bash
python main.py --web
# 浏览器打开 http://localhost:8765
```

### APK 连接模式

1. PC 上运行 `python main.py --web`
2. 手机安装 Flutter App，设置页填入 PC 的 IP 地址
3. 手机和 PC 在同一网络即可聊天

---

## 功能一览

### 她有自己的生活

| 时段 | 状态 | 行为 |
|---|---|---|
| 23-7 点 | 🛌 睡觉 | 不回消息，离线累积 |
| 工作日 9-18 | 💼 工作中 | 简短回复，可能不回 |
| 工作日 9-18 (30%) | 📋 忙 | 几乎不回 |
| 晚上/周末 | 😊 空闲 | 正常聊天，主动 |
| (随机) | 😤 心情差 | 冷淡、简短 |
| (随机) | 💕 心情好 | 主动、话多、温暖 |

### 她会主动做的事

- **离线消息**：你打开程序时，显示她离线期间发来的累积消息
- **追发**：一条回复不够，她会连续说好几条
- **前向推演**：记得你未来要做的事，到时间主动问
- **回忆调度**：在合适时机提起过去的共同记忆
- **习惯观察**：注意到你熬夜了、最近常聊什么话题
- **沉默检测**：你消失一天她会问"今天没怎么说话"

### 长期记忆压缩

- 消息超过 200 条时自动触发
- 30 天前的旧对话按周压缩为摘要
- 她说"还记得三个月前你说过…"时，参考的是压缩后的记忆
- 数据库不会无限膨胀

---

## 关系阶段

| 天数 | 阶段 | 她的状态 |
|---|---|---|
| 第 1-7 天 | 🟢 陌生期 | 慢热、礼貌、在了解你 |
| 第 8-30 天 | 🔵 熟悉期 | 更自然、会开玩笑、分享日常 |
| 第 31-100 天 | 🟡 亲密期 | 很熟悉了、会吐槽会撒娇 |
| 第 100 天+ | ❤️ 深度期 | 你已是她生活的一部分 |

阶段自动推进，你不需要做任何事。

---

## 项目结构

```
ai_companion/
├── main.py                 # CLI + Web UI 入口
├── config.json             # 配置（API Key / URL / 模型）
├── requirements.txt        # Python 依赖
├── data/
│   └── database.py         # SQLite 关系档案
├── core/
│   ├── engine.py           # LLM 调用引擎
│   ├── context_builder.py  # 上下文组装器
│   ├── time_engine.py      # 时间感知
│   ├── persona.py          # 她的人设与状态
│   ├── forward_engine.py   # 前向推演
│   ├── recall_scheduler.py # 回忆调度
│   ├── narrative.py        # 初始自传
│   ├── habit_learner.py    # 习惯学习
│   ├── trigger_detector.py # 主动触发
│   ├── conversation_driver.py # 对话驱动（离线消息+追发）
│   ├── life_state.py       # 生活状态机
│   └── memory_compressor.py # 长期记忆压缩
├── prompts/
│   ├── system_base.md      # 核心世界观 + 回复规则
│   ├── stage_stranger.md   # 陌生期
│   ├── stage_acquainted.md # 熟悉期
│   ├── stage_close.md      # 亲密期
│   └── stage_deep.md       # 深度期
├── webui/
│   ├── main.py             # FastAPI 后端
│   └── templates/index.html # 前端页面
├── tests/
│   └── ...                 # 187 个测试
└── 迭代计划.md              # 开发路线图

ai_companion_app/            # Flutter APK 项目
├── pubspec.yaml
├── lib/
│   ├── main.dart
│   ├── screens/ (chat / settings / stats)
│   └── services/api_service.dart
```

---

## 测试

```bash
cd ai_companion
source .venv/bin/activate
python -m pytest tests/ -v
```

187 个测试，覆盖全部模块。Mock LLM，不消耗 API 额度。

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

```bash
# 导出
cp data/relationship.db my_backup.db

# 迁移到新环境
cp /旧路径/relationship.db data/
python main.py --init   # 仅建表，不覆盖数据
```

她还会记得你。

---

## 设计哲学

> **复杂不一定有效，简单蕴含着智慧。**

LLM 只负责**表达**。时间引擎、记忆系统、习惯追踪、生活状态机、前向推演——这些**确定性系统**才是"活着感"的来源。

所以即使换成更小的模型，她依然是"活着"的。

---

## 协议

MIT
