"""
database.py — 关系档案数据库

所有的记忆、事件、消息都存储在此。
relationship.db 是一个可导出、可迁移、可导入的独立文件，
这是"数字永生"的载体。
"""

import sqlite3
import os
from datetime import datetime, timezone
from typing import Optional

DB_PATH = os.path.join(os.path.dirname(__file__), "relationship.db")


def get_connection() -> sqlite3.Connection:
    """获取数据库连接，自动提交。"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    """初始化所有表结构。如果数据库已存在则跳过。"""
    if os.path.exists(DB_PATH):
        return

    conn = get_connection()
    cursor = conn.cursor()

    # 关系元信息 — 只有一行
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS relationship (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            start_date TEXT NOT NULL,
            stage TEXT NOT NULL DEFAULT 'stranger',
            total_days INTEGER DEFAULT 0,
            last_interaction TEXT,
            user_name TEXT DEFAULT '你',
            her_name TEXT DEFAULT '她',
            timezone_offset INTEGER DEFAULT 8
        )
    """)

    # 用户人生事件 — 自传 + 日常对话中提取
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            title TEXT NOT NULL,
            category TEXT DEFAULT 'other',
            emotional_valence INTEGER DEFAULT 0,
            status TEXT DEFAULT 'happened',
            target_date TEXT,
            detail TEXT,
            resolved INTEGER DEFAULT 0
        )
    """)

    # 回忆种子 — 自动从对话中提取的"值得记住的事"
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            content TEXT NOT NULL,
            emotional_tag TEXT DEFAULT '中性',
            weight REAL DEFAULT 1.0,
            mention_count INTEGER DEFAULT 1,
            last_mentioned TEXT,
            source_event_id INTEGER REFERENCES events(id)
        )
    """)

    # 习惯模式 — 自动学习的用户行为规律
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS habits (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pattern_type TEXT NOT NULL,
            pattern_data TEXT NOT NULL,
            confidence REAL DEFAULT 0.0,
            updated_at TEXT NOT NULL
        )
    """)

    # 消息存档 — 完整对话记录
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant', 'system')),
            content TEXT NOT NULL,
            metadata TEXT DEFAULT '{}'
        )
    """)

    # 里程碑 — 关系中的关键节点
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS milestones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            achieved INTEGER DEFAULT 0
        )
    """)

    conn.commit()
    conn.close()


def init_relationship(her_name: str = "她", user_name: str = "你"):
    """初始化关系记录（第一次运行时调用）。"""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT OR IGNORE INTO relationship (id, start_date, stage, last_interaction, her_name, user_name)
           VALUES (1, ?, 'stranger', ?, ?, ?)""",
        (now, now, her_name, user_name),
    )
    conn.commit()
    conn.close()


# ----- 关系元信息操作 -----

def get_relationship() -> dict:
    """获取当前关系状态。"""
    conn = get_connection()
    row = conn.execute("SELECT * FROM relationship WHERE id = 1").fetchone()
    conn.close()
    return dict(row) if row else {}


def update_stage(stage: str):
    """推进关系阶段。"""
    conn = get_connection()
    conn.execute("UPDATE relationship SET stage = ? WHERE id = 1", (stage,))
    conn.commit()
    conn.close()


def update_last_interaction():
    """更新最后互动时间。"""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    conn.execute("UPDATE relationship SET last_interaction = ? WHERE id = 1", (now,))
    conn.commit()
    conn.close()


# ----- 消息操作 -----

def save_message(role: str, content: str, metadata: Optional[dict] = None):
    """保存一条消息到存档。"""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    import json
    meta_str = json.dumps(metadata or {}, ensure_ascii=False)
    conn.execute(
        "INSERT INTO messages (timestamp, role, content, metadata) VALUES (?, ?, ?, ?)",
        (now, role, content, meta_str),
    )
    conn.commit()
    conn.close()


def get_recent_messages(limit: int = 20, offset: int = 0) -> list:
    """获取最近的消息记录。"""
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM messages ORDER BY id DESC LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    conn.close()
    return [dict(r) for r in reversed(rows)]


# ----- 事件操作 -----

def add_event(title: str, category: str = "other",
              valence: int = 0, status: str = "happened",
              target_date: Optional[str] = None,
              detail: Optional[str] = None) -> int:
    """添加一个用户人生事件。"""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    cursor = conn.execute(
        """INSERT INTO events (created_at, title, category, emotional_valence, status, target_date, detail)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (now, title, category, valence, status, target_date, detail),
    )
    conn.commit()
    conn.close()
    return cursor.lastrowid


def get_upcoming_events() -> list:
    """获取未发生的未来事件。"""
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM events WHERE status = 'upcoming' AND resolved = 0 ORDER BY target_date ASC"
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_recent_events(limit: int = 10, status: Optional[str] = None) -> list:
    """获取近期事件。

    Args:
        limit: 返回条数
        status: 筛选状态 None=全部 'happened' 'upcoming'
    """
    conn = get_connection()
    if status:
        rows = conn.execute(
            "SELECT * FROM events WHERE status = ? ORDER BY created_at DESC LIMIT ?",
            (status, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM events ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ----- 记忆操作 -----

def add_memory(content: str, emotional_tag: str = "中性",
               weight: float = 1.0, source_event_id: Optional[int] = None):
    """添加一段记忆。"""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """INSERT INTO memories (created_at, content, emotional_tag, weight, source_event_id)
           VALUES (?, ?, ?, ?, ?)""",
        (now, content, emotional_tag, weight, source_event_id),
    )
    conn.commit()
    conn.close()


def get_memories_to_recall(limit: int = 5) -> list:
    """获取适合在当前时机提起的记忆。
    
    优先选：权重高 + 很久没提的。
    """
    conn = get_connection()
    rows = conn.execute(
        """SELECT * FROM memories
           ORDER BY
             last_mentioned IS NOT NULL ASC,
             weight DESC,
             mention_count ASC
           LIMIT ?""",
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def update_memory_mention(memory_id: int):
    """更新记忆的提及次数和时间。"""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    conn.execute(
        """UPDATE memories
           SET mention_count = mention_count + 1,
               last_mentioned = ?
           WHERE id = ?""",
        (now, memory_id),
    )
    conn.commit()
    conn.close()


# ----- 习惯操作 -----

def save_habit(pattern_type: str, pattern_data: dict, confidence: float = 0.0):
    """保存或更新一个习惯模式。"""
    conn = get_connection()
    now = datetime.now(timezone.utc).isoformat()
    import json
    data_str = json.dumps(pattern_data, ensure_ascii=False)
    existing = conn.execute(
        "SELECT id FROM habits WHERE pattern_type = ?", (pattern_type,)
    ).fetchone()
    if existing:
        conn.execute(
            "UPDATE habits SET pattern_data = ?, confidence = ?, updated_at = ? WHERE id = ?",
            (data_str, confidence, now, existing["id"]),
        )
    else:
        conn.execute(
            "INSERT INTO habits (pattern_type, pattern_data, confidence, updated_at) VALUES (?, ?, ?, ?)",
            (pattern_type, data_str, confidence, now),
        )
    conn.commit()
    conn.close()


def get_habits() -> list:
    """获取所有习惯模式。"""
    conn = get_connection()
    rows = conn.execute("SELECT * FROM habits ORDER BY confidence DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ----- 里程碑操作 -----

def init_milestones():
    """初始化里程碑列表。"""
    milestones = [
        (1, "初次相遇", "你们第一次说话"),
        (3, "三天之约", "连续三天都在"),
        (7, "第一周", "一周的陪伴"),
        (14, "两周", "开始熟悉彼此"),
        (30, "满月", "认识一个月了"),
        (60, "两个月", "已经变成习惯"),
        (100, "百日", "一百天，不短了"),
        (183, "半年", "半年时光"),
        (365, "一年", "一周年"),
    ]
    conn = get_connection()
    for day, title, desc in milestones:
        conn.execute(
            "INSERT OR IGNORE INTO milestones (day, title, description) VALUES (?, ?, ?)",
            (day, title, desc),
        )
    conn.commit()
    conn.close()


def check_milestones(current_day: int) -> list:
    """检查当前应该触发的里程碑。"""
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM milestones WHERE day <= ? AND achieved = 0 ORDER BY day ASC",
        (current_day,),
    ).fetchall()
    return [dict(r) for r in rows]


def achieve_milestone(milestone_id: int):
    """标记里程碑为已达成。"""
    conn = get_connection()
    conn.execute("UPDATE milestones SET achieved = 1 WHERE id = ?", (milestone_id,))
    conn.commit()
    conn.close()


# ----- 导出/导入 -----

def export_db(target_path: str) -> str:
    """导出关系数据库到指定路径。"""
    import shutil
    shutil.copy2(DB_PATH, target_path)
    return target_path


def import_db(source_path: str) -> bool:
    """从备份导入关系数据库。"""
    if not os.path.exists(source_path):
        return False
    import shutil
    shutil.copy2(source_path, DB_PATH)
    return True


def get_db_size() -> int:
    """获取数据库文件大小（字节）。"""
    if os.path.exists(DB_PATH):
        return os.path.getsize(DB_PATH)
    return 0


if __name__ == "__main__":
    # 首次运行：初始化
    init_db()
    init_relationship()
    init_milestones()
    print(f"✅ 数据库已初始化: {DB_PATH}")
    print(f"   关系起始: {get_relationship().get('start_date')}")
    print(f"   里程碑: 9 个")
