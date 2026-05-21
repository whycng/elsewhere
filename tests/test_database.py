"""
test_database.py — 数据库 CRUD 测试

验证所有核心数据操作的正确性：
- 关系初始化
- 消息增删查
- 事件操作
- 记忆操作
- 里程碑
- 导出/导入
"""

import pytest
from datetime import datetime


class TestRelationship:
    """关系元信息测试。"""

    def test_init_relationship(self, temp_db):
        """验证关系表能正确初始化。"""
        from data.database import get_relationship
        rel = get_relationship()
        assert rel is not None
        assert rel["stage"] == "stranger"
        assert rel["her_name"] == "她"
        assert rel["user_name"] == "你"
        assert rel["id"] == 1

    def test_update_stage(self, temp_db):
        """验证关系阶段可以更新。"""
        from data.database import update_stage, get_relationship
        update_stage("acquainted")
        rel = get_relationship()
        assert rel["stage"] == "acquainted"

    def test_stage_transitions(self, temp_db):
        """验证所有阶段可正常过渡。"""
        from data.database import update_stage, get_relationship
        for stage in ["stranger", "acquainted", "close", "deep"]:
            update_stage(stage)
            assert get_relationship()["stage"] == stage


class TestMessages:
    """消息存档测试。"""

    def test_save_and_retrieve(self, temp_db):
        """验证消息能正确存入并读出。"""
        from data.database import save_message, get_recent_messages

        save_message("user", "你好")
        save_message("assistant", "嗨，今天怎么样")

        msgs = get_recent_messages(limit=10)
        assert len(msgs) == 2
        assert msgs[0]["role"] == "user"
        assert msgs[0]["content"] == "你好"
        assert msgs[1]["role"] == "assistant"
        assert msgs[1]["content"] == "嗨，今天怎么样"

    def test_message_ordering(self, temp_db):
        """验证消息按时间正序返回。"""
        from data.database import save_message, get_recent_messages

        save_message("user", "第一条")
        save_message("user", "第二条")
        save_message("user", "第三条")

        msgs = get_recent_messages(limit=10)
        assert len(msgs) == 3
        assert [m["content"] for m in msgs] == ["第一条", "第二条", "第三条"]

    def test_message_limit(self, temp_db):
        """验证 limit 参数生效。"""
        from data.database import save_message, get_recent_messages

        for i in range(10):
            save_message("user", f"消息{i}")

        msgs = get_recent_messages(limit=3)
        assert len(msgs) == 3
        assert msgs[-1]["content"] == "消息9"  # 最新的

    def test_message_with_metadata(self, temp_db):
        """验证 metadata 能正确存储。"""
        from data.database import save_message, get_recent_messages

        save_message("user", "测试", metadata={"mood": "happy", "from": "test"})
        msgs = get_recent_messages(limit=1)
        assert msgs[0]["content"] == "测试"
        import json
        meta = json.loads(msgs[0]["metadata"])
        assert meta["mood"] == "happy"


class TestEvents:
    """事件操作测试。"""

    def test_add_event(self, temp_db):
        """验证事件能正常添加。"""
        from data.database import add_event, get_recent_events

        eid = add_event("下周二面试", category="工作", status="upcoming",
                         target_date="2026-05-28")
        assert eid > 0

        events = get_recent_events()
        assert len(events) == 1
        assert events[0]["title"] == "下周二面试"
        assert events[0]["status"] == "upcoming"

    def test_upcoming_events(self, temp_db):
        """验证未来事件的查询。"""
        from data.database import add_event, get_upcoming_events

        add_event("过去的考试", category="工作", status="happened")
        add_event("未来的面试", category="工作", status="upcoming",
                   target_date="2026-06-01")
        add_event("未来的体检", category="健康", status="upcoming",
                   target_date="2026-06-15")

        upcoming = get_upcoming_events()
        assert len(upcoming) == 2
        assert all(e["status"] == "upcoming" for e in upcoming)

    def test_event_valence(self, temp_db):
        """验证情绪极性存储。"""
        from data.database import add_event, get_recent_events

        add_event("升职了", category="工作", valence=5)
        add_event("感冒了", category="健康", valence=-3)

        events = get_recent_events()
        # DESC 排序，最近添加的在最前
        assert events[0]["emotional_valence"] == -3  # 感冒了（后加）
        assert events[1]["emotional_valence"] == 5   # 升职了（先加）


class TestMemories:
    """记忆操作测试。"""

    def test_add_memory(self, temp_db):
        """验证记忆能正常添加。"""
        from data.database import add_memory, get_memories_to_recall

        add_memory("他喜欢喝美式咖啡", emotional_tag="中性", weight=1.5)

        memories = get_memories_to_recall(limit=5)
        assert len(memories) >= 1
        assert memories[0]["content"] == "他喜欢喝美式咖啡"

    def test_memory_mention_count(self, temp_db):
        """验证提及次数更新。"""
        from data.database import add_memory, update_memory_mention, get_memories_to_recall

        add_memory("他害怕打针", emotional_tag="有趣")
        memories = get_memories_to_recall(limit=5)
        mid = memories[0]["id"]
        assert memories[0]["mention_count"] == 1

        update_memory_mention(mid)
        memories = get_memories_to_recall(limit=5)
        updated = [m for m in memories if m["id"] == mid][0]
        assert updated["mention_count"] == 2

    def test_memory_emotional_tags(self, temp_db):
        """验证不同情绪标签的记忆。"""
        from data.database import add_memory, get_memories_to_recall

        add_memory("他第一次说喜欢我", emotional_tag="温暖", weight=2.0)
        add_memory("他今天被老板骂了", emotional_tag="难过", weight=1.5)

        memories = get_memories_to_recall(limit=5)
        tags = [m["emotional_tag"] for m in memories]
        assert "温暖" in tags
        assert "难过" in tags


class TestMilestones:
    """里程碑测试。"""

    def test_init_milestones(self, temp_db):
        """验证里程碑表正确初始化。"""
        from data.database import get_connection

        conn = get_connection()
        rows = conn.execute("SELECT COUNT(*) as cnt FROM milestones").fetchone()
        conn.close()
        assert rows["cnt"] == 9  # 9 个里程碑

    def test_check_milestones(self, temp_db):
        """验证里程碑检测。"""
        from data.database import check_milestones, achieve_milestone

        # 第 1 天应触发 1 个
        milestones = check_milestones(1)
        assert len(milestones) == 1
        assert milestones[0]["day"] == 1

        # 第 7 天应触发 3 个（1, 3, 7）
        milestones = check_milestones(7)
        assert len(milestones) == 3

    def test_achieve_milestone(self, temp_db):
        """验证里程碑可以达成。"""
        from data.database import check_milestones, achieve_milestone

        ms = check_milestones(1)
        assert len(ms) == 1
        mid = ms[0]["id"]

        achieve_milestone(mid)
        remaining = check_milestones(1)
        assert len(remaining) == 0


class TestExportImport:
    """导出/导入测试。"""

    def test_export_size(self, temp_db):
        """验证导出后的文件存在且非空。"""
        from data.database import export_db, get_db_size

        # 写入一些数据
        from data.database import save_message
        for i in range(100):
            save_message("user", f"测试消息{i}")

        size = get_db_size()
        assert size > 0

        # 导出
        export_path = export_db("/tmp/test_export.db")
        import os
        assert os.path.exists(export_path)
        assert os.path.getsize(export_path) > 0
        os.remove(export_path)

    def test_import_restores_data(self, temp_db):
        """验证导入能恢复数据。"""
        from data.database import save_message, get_recent_messages, export_db, import_db

        # 写入数据
        save_message("user", "导入测试消息")

        # 导出
        export_path = export_db("/tmp/test_import.db")

        # 重建数据库
        import os, shutil
        from data.database import DB_PATH
        os.remove(DB_PATH)

        # 导入
        success = import_db(export_path)
        assert success

        # 验证数据恢复
        msgs = get_recent_messages(limit=10)
        assert len(msgs) == 1
        assert msgs[0]["content"] == "导入测试消息"

        os.remove(export_path)
