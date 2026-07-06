"""伴随式学习服务"""
import json
from datetime import datetime, timedelta
from services.ai_service import call_llm, extract_json_object, LEARNING_PATH_PROMPT
from services.diagnosis_service import get_user_knowledge_profile, get_all_tags_flat, generate_quiz
from services.question_bank_service import KNOWLEDGE_CATEGORY_MAP
from database import get_db

async def generate_learning_path(user_id: int, goal: str = "", timeline: str = "", learning_depth: str = "标准", diagnostic_session_id: int = None) -> dict:
    """生成个性化学习路径
    Args:
        diagnostic_session_id: 可选，诊断测试的 session ID。如果提供，会根据测试结果确定掌握等级。
    """
    profile = get_user_knowledge_profile(user_id)
    all_tags = get_all_tags_flat()

    # 获取用户信息
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()

    student_profile = {
        "learning_stage": user["learning_stage"] if user else "入门",
        "weak_points": profile["weak_points"],
        "strong_points": profile["strong_points"],
        "mastery": {k: round(v, 2) for k, v in list(profile["mastery"].items())[:10]}
    }

    # 如果有诊断测试结果，计算掌握等级并注入到学生画像中
    diagnostic_info = {}
    if diagnostic_session_id:
        diagnostic_info = _get_diagnostic_result(user_id, diagnostic_session_id)
        student_profile["diagnostic_mastery_level"] = diagnostic_info.get("mastery_level", "有一定基础")
        student_profile["diagnostic_correct_rate"] = diagnostic_info.get("correct_rate", 0)
        student_profile["diagnostic_note"] = diagnostic_info.get("note", "")

    # 构建知识体系描述和依赖链
    import os
    from config import KNOWLEDGE_TAGS_PATH
    with open(KNOWLEDGE_TAGS_PATH, 'r', encoding='utf-8') as f:
        categories = json.load(f)
    knowledge_system = [{"category": c["category"], "tags": [t["name"] for t in c["tags"]]} for c in categories]

    # 构建前置依赖链文本（供LLM理解知识点间的依赖关系）
    prerequisite_lines = []
    # 1. 分类级别依赖
    prereq_categories = [c for c in categories if c.get("prerequisites")]
    if prereq_categories:
        prerequisite_lines.append("【分类级别依赖】")
        for c in prereq_categories:
            for p in c["prerequisites"]:
                prerequisite_lines.append(f"  {p} → {c['category']}（必须先掌握{p}才能学习{c['category']}）")

    # 2. 标签级别依赖
    prerequisite_lines.append("\n【标签级别依赖（各分类内部）】")
    for c in categories:
        prerequisite_lines.append(f"\n  [{c['category']}] 学习顺序：")
        tags_with_prereqs = [(t, t.get("prerequisites", [])) for t in c["tags"] if t.get("prerequisites")]
        if tags_with_prereqs:
            for tag, prereqs in tags_with_prereqs:
                prereq_str = "、".join(prereqs)
                prerequisite_lines.append(f"    - {prereq_str} → {tag['name']}")
        else:
            prerequisite_lines.append(f"    - 本分类标签可自由安排顺序（均为入门级）")

    prerequisite_chain = "\n".join(prerequisite_lines)
    prerequisite_chain_escaped = prerequisite_chain.replace('{', '{{').replace('}', '}}')

    # 转义JSON中的花括号避免与Python format冲突
    student_profile_str = json.dumps(student_profile, ensure_ascii=False, indent=2).replace('{', '{{').replace('}', '}}')
    knowledge_system_str = json.dumps(knowledge_system, ensure_ascii=False).replace('{', '{{').replace('}', '}}')

    prompt = LEARNING_PATH_PROMPT.format(
        student_profile=student_profile_str,
        goal=goal or (user["learning_goal"] if user and user["learning_goal"] else "系统掌握AI智能体学科知识"),
        timeline=timeline or "2周",
        learning_depth=learning_depth,
        knowledge_system=knowledge_system_str,
        prerequisite_chain=prerequisite_chain_escaped
    )

    response = await call_llm(user_id, [
        {"role": "system", "content": "你是AI智能体学科的学习规划师，为学生生成个性化学习路径。"},
        {"role": "user", "content": prompt}
    ], temperature=0.7)

    path_data = extract_json_object(response)

    # 保存学习深度到路径数据
    path_data["learning_depth"] = learning_depth

    # 保存学习路径
    conn = get_db()
    # 检查已有路径
    existing = conn.execute(
        "SELECT id FROM learning_paths WHERE user_id = ? AND status = 'active'",
        (user_id,)
    ).fetchone()

    path_json = json.dumps(path_data, ensure_ascii=False)
    progress_json = json.dumps({"completed_tasks": [], "overall_progress": 0, "current_day": 1}, ensure_ascii=False)

    if existing:
        conn.execute(
            "UPDATE learning_paths SET path_data_json = ?, updated_at = ? WHERE id = ?",
            (path_json, datetime.now().isoformat(), existing["id"])
        )
    else:
        conn.execute(
            "INSERT INTO learning_paths (user_id, path_data_json, progress_json) VALUES (?, ?, ?)",
            (user_id, path_json, progress_json)
        )

    conn.commit()
    conn.close()

    return path_data


def map_goal_to_knowledge_categories(goal: str) -> list:
    """从用户输入的学习目标中提取关键词，映射到知识分类

    Examples:
        "2周学会RAG" → ["智能体框架开发"]
        "掌握多Agent协作" → ["多智能体应用"]
        "学习Transformer和大模型" → ["大模型基座原理"]
    """
    if not goal:
        return []

    # 按优先级排序的关键词（长的优先匹配，避免"大模型"误匹配"模型"）
    keywords_sorted = sorted(KNOWLEDGE_CATEGORY_MAP.keys(), key=len, reverse=True)

    matched_categories = []
    seen_categories = set()

    for keyword in keywords_sorted:
        if keyword.lower() in goal.lower():
            category = KNOWLEDGE_CATEGORY_MAP[keyword]
            if category not in seen_categories:
                matched_categories.append(category)
                seen_categories.add(category)

    # 如果没匹配到任何分类，返回所有分类（让诊断覆盖全面）
    if not matched_categories:
        matched_categories = list(set(KNOWLEDGE_CATEGORY_MAP.values()))

    return matched_categories


def _get_diagnostic_result(user_id: int, session_id: int) -> dict:
    """从诊断测试 session 中计算用户掌握等级

    Returns:
        {"mastery_level": "基础薄弱"|"有一定基础"|"较为熟练",
         "correct_rate": "67%",
         "correct_count": 6, "total_count": 10,
         "note": "..."}
    """
    conn = get_db()
    session = conn.execute(
        "SELECT * FROM quiz_sessions WHERE id = ? AND user_id = ?",
        (session_id, user_id)
    ).fetchone()

    if not session:
        conn.close()
        return {"mastery_level": "有一定基础", "correct_rate": "N/A", "note": "未找到诊断记录，使用默认等级"}

    # 解析答题记录
    answers_json = session["answers_json"] if session["answers_json"] else "[]"
    try:
        answers = json.loads(answers_json)
    except (json.JSONDecodeError, TypeError):
        answers = []

    total = len(answers)
    if total == 0:
        conn.close()
        return {"mastery_level": "有一定基础", "correct_rate": "N/A", "note": "诊断测试无答题记录"}

    correct = sum(1 for a in answers if a.get("is_correct", False))
    correct_rate = correct / total

    if correct_rate < 0.4:
        mastery_level = "基础薄弱"
        note = "诊断测试正确率较低，该学生对目标知识领域的基础概念掌握不够扎实，建议从基础概念和入门实践开始学习"
    elif correct_rate <= 0.7:
        mastery_level = "有一定基础"
        note = "诊断测试正确率中等，该学生对目标知识领域有一定了解但存在知识盲区，建议理论+实践并重进行系统学习"
    else:
        mastery_level = "较为熟练"
        note = "诊断测试正确率较高，该学生对目标知识领域已有较好的掌握，建议侧重进阶内容、源码分析和实战项目"

    conn.close()

    return {
        "mastery_level": mastery_level,
        "correct_rate": f"{int(correct_rate * 100)}%",
        "correct_count": correct,
        "total_count": total,
        "note": note
    }


async def generate_diagnostic_test(user_id: int, goal: str = "", count: int = 10) -> dict:
    """根据用户的学习目标生成诊断测试卷

    1. 从 goal 中提取知识分类
    2. 从题库中选取相关题目
    3. 创建 quiz session 并返回
    """
    # 映射目标到知识分类
    focus_knowledge = map_goal_to_knowledge_categories(goal)

    # 根据用户掌握程度选择合适难度阶段
    profile = get_user_knowledge_profile(user_id)
    weak_count = len(profile.get("weak_points", []))
    if weak_count >= 3:
        stage = "入门"
    elif weak_count >= 1:
        stage = "进阶"
    else:
        stage = "进阶"  # 默认进阶，有一定区分度

    # 调用 diagnosis_service 生成题目
    result = await generate_quiz(
        user_id=user_id,
        stage=stage,
        count=count,
        focus_knowledge=focus_knowledge if focus_knowledge else None,
        use_timer=False
    )

    # 添加诊断元信息
    result["diagnostic_goal"] = goal
    result["diagnostic_categories"] = focus_knowledge

    return result


async def delete_learning_path(user_id: int) -> dict:
    """删除用户当前的活跃学习路径"""
    conn = get_db()
    cursor = conn.execute(
        "DELETE FROM learning_paths WHERE user_id = ? AND status = 'active'",
        (user_id,)
    )
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    return {"deleted": deleted, "message": "学习路径已删除" if deleted else "没有可删除的学习路径"}


async def get_learning_path(user_id: int) -> dict:
    """获取当前学习路径"""
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM learning_paths WHERE user_id = ? AND status = 'active' ORDER BY updated_at DESC LIMIT 1",
        (user_id,)
    ).fetchone()
    conn.close()

    if not row:
        return {}

    return {
        "id": row["id"],
        "path_data": json.loads(row["path_data_json"]) if row["path_data_json"] else {},
        "progress": json.loads(row["progress_json"]) if row["progress_json"] else {},
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"]
    }

async def update_path_progress(user_id: int, task_key: str, completed: bool = True) -> dict:
    """更新学习路径进度"""
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM learning_paths WHERE user_id = ? AND status = 'active' ORDER BY updated_at DESC LIMIT 1",
        (user_id,)
    ).fetchone()

    if not row:
        conn.close()
        return {"error": "没有活跃的学习路径"}

    progress = json.loads(row["progress_json"]) if row["progress_json"] else {"completed_tasks": [], "overall_progress": 0, "current_day": 1}
    completed_tasks = progress.get("completed_tasks", [])

    if completed and task_key not in completed_tasks:
        completed_tasks.append(task_key)
    elif not completed and task_key in completed_tasks:
        completed_tasks.remove(task_key)

    # 计算总体进度
    path_data = json.loads(row["path_data_json"]) if row["path_data_json"] else {}
    total_tasks = 0
    for phase in path_data.get("phases", []):
        total_tasks += len(phase.get("tasks", []))
    progress["overall"] = round(len(completed_tasks) / total_tasks * 100) if total_tasks > 0 else 0
    progress["completed_tasks"] = completed_tasks

    # 检查当前 day 的所有任务是否都已完成，如果是则推进 current_day
    current_day = progress.get("current_day", 1)
    day_tasks = []
    for phase in path_data.get("phases", []):
        for task in phase.get("tasks", []):
            if task.get("day") == current_day:
                day_tasks.append(f"{task['day']}-{task['topic']}")

    if day_tasks and all(t in completed_tasks for t in day_tasks):
        progress["current_day"] = current_day + 1

    conn.execute(
        "UPDATE learning_paths SET progress_json = ?, updated_at = ? WHERE id = ?",
        (json.dumps(progress, ensure_ascii=False), datetime.now().isoformat(), row["id"])
    )
    conn.commit()
    conn.close()

    return progress

async def get_daily_tasks(user_id: int, date: str = None) -> dict:
    """获取每日任务"""
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")

    conn = get_db()
    row = conn.execute(
        "SELECT * FROM daily_tasks WHERE user_id = ? AND date = ?",
        (user_id, date)
    ).fetchone()

    if not row:
        # 自动生成每日任务
        path = await get_learning_path(user_id)
        task_data = await generate_daily_tasks(user_id, path, date)
        conn.close()
        return {
            "id": None,
            "date": date,
            "tasks": task_data.get("tasks", []),
            "study_tips": task_data.get("study_tips", ""),
            "completed": False
        }

    conn.close()
    task_data = json.loads(row["task_data_json"]) if row["task_data_json"] else {}
    return {
        "id": row["id"],
        "date": date,
        "tasks": task_data.get("tasks", []),
        "study_tips": task_data.get("study_tips", ""),
        "completed": bool(row["completed"])
    }

async def generate_daily_tasks(user_id: int, path: dict, date: str) -> dict:
    """生成每日任务"""
    path_data = path.get("path_data", {})
    progress = path.get("progress", {})
    completed_tasks = progress.get("completed_tasks", [])
    current_day = progress.get("current_day", 1)

    # 寻找当前日期的任务
    daily_tasks_data = []
    for phase in path_data.get("phases", []):
        for task in phase.get("tasks", []):
            if task.get("day") == current_day:
                daily_tasks_data.append(task)

    if not daily_tasks_data:
        daily_tasks_data = [
            {"topic": "复习已学知识点", "knowledge": "综合复习", "action": "回顾本周错题和笔记", "resource": "错题本", "check": "完成错题回顾"},
            {"topic": "AI智能体概念巩固", "knowledge": "智能体基础概念", "action": "阅读教材相关内容，做好笔记", "resource": "教材/课件", "check": "能用自己的话解释核心概念"},
            {"topic": "每日一练", "knowledge": "综合练习", "action": "完成3-5道练习题", "resource": "在线题库", "check": "正确率>60%"}
        ]

    task_data = {
        "date": date,
        "tasks": daily_tasks_data,
        "study_tips": "每天保持专注学习30分钟以上，及时记录疑问便于答疑"
    }

    # 保存
    conn = get_db()
    conn.execute(
        "INSERT OR REPLACE INTO daily_tasks (user_id, task_data_json, completed, date) VALUES (?, ?, 0, ?)",
        (user_id, json.dumps(task_data, ensure_ascii=False), date)
    )
    conn.commit()
    conn.close()

    return task_data

async def update_daily_task(user_id: int, date: str, completed: int = 1) -> dict:
    """更新每日任务完成状态，并同步到学习路径"""
    conn = get_db()
    conn.execute(
        "UPDATE daily_tasks SET completed = ? WHERE user_id = ? AND date = ?",
        (completed, user_id, date)
    )
    conn.commit()

    # 记录学习时长 + 推进学习天数
    if completed:
        existing = conn.execute(
            "SELECT * FROM learning_stats WHERE user_id = ? AND date = ?",
            (user_id, date)
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE learning_stats SET study_duration = study_duration + 30 WHERE user_id = ? AND date = ?",
                (user_id, date)
            )
        else:
            conn.execute(
                "INSERT INTO learning_stats (user_id, date, study_duration, questions_done, correct_rate, knowledge_mastery_json) VALUES (?, ?, 30, 0, 0, '{}')",
                (user_id, date)
            )
        conn.commit()

        # 同步：将当前 day 的所有路径任务标记为完成
        path_row = conn.execute(
            "SELECT * FROM learning_paths WHERE user_id = ? AND status = 'active' ORDER BY updated_at DESC LIMIT 1",
            (user_id,)
        ).fetchone()

        if path_row:
            progress = json.loads(path_row["progress_json"]) if path_row["progress_json"] else {}
            completed_tasks = progress.get("completed_tasks", [])
            current_day = progress.get("current_day", 1)

            path_data = json.loads(path_row["path_data_json"]) if path_row["path_data_json"] else {}
            total_tasks = 0
            for phase in path_data.get("phases", []):
                total_tasks += len(phase.get("tasks", []))

            # 将当前 day 的所有任务加入 completed_tasks
            for phase in path_data.get("phases", []):
                for task in phase.get("tasks", []):
                    if task.get("day") == current_day:
                        task_key = f"{task['day']}-{task['topic']}"
                        if task_key not in completed_tasks:
                            completed_tasks.append(task_key)

            progress["completed_tasks"] = completed_tasks
            progress["overall"] = round(len(completed_tasks) / total_tasks * 100) if total_tasks > 0 else 0

            conn.execute(
                "UPDATE learning_paths SET progress_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(progress, ensure_ascii=False), datetime.now().isoformat(), path_row["id"])
            )
            conn.commit()

    conn.close()

    if completed:
        advanced = await _advance_learning_day(user_id)
        if advanced:
            # 天数推进了才删除旧任务，下次获取重新生成
            conn = get_db()
            conn.execute("DELETE FROM daily_tasks WHERE user_id = ? AND date = ?", (user_id, date))
            conn.commit()
            conn.close()

    return {"message": "任务状态已更新"}


async def _advance_learning_day(user_id: int) -> bool:
    """完成今日任务后推进学习路径的 current_day，返回是否实际推进"""
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM learning_paths WHERE user_id = ? AND status = 'active' ORDER BY updated_at DESC LIMIT 1",
        (user_id,)
    ).fetchone()

    if not row:
        conn.close()
        return False

    progress = json.loads(row["progress_json"]) if row["progress_json"] else {}
    current_day = progress.get("current_day", 1)

    path_data = json.loads(row["path_data_json"]) if row["path_data_json"] else {}
    completed_tasks = progress.get("completed_tasks", [])
    day_tasks = []
    for phase in path_data.get("phases", []):
        for task in phase.get("tasks", []):
            if task.get("day") == current_day:
                day_tasks.append(f"{task['day']}-{task['topic']}")

    all_done = all(t in completed_tasks for t in day_tasks) if day_tasks else True

    if all_done:
        progress["current_day"] = current_day + 1
        conn.execute(
            "UPDATE learning_paths SET progress_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(progress, ensure_ascii=False), datetime.now().isoformat(), row["id"])
        )
        conn.commit()
        conn.close()
        return True

    conn.commit()
    conn.close()
    return False

async def get_error_book(user_id: int, page: int = 1, page_size: int = 20) -> dict:
    """获取错题本"""
    conn = get_db()
    total = conn.execute(
        "SELECT COUNT(*) FROM error_questions WHERE user_id = ?", (user_id,)
    ).fetchone()[0]

    offset = (page - 1) * page_size
    rows = conn.execute(
        "SELECT * FROM error_questions WHERE user_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (user_id, page_size, offset)
    ).fetchall()
    conn.close()

    items = []
    for r in rows:
        d = dict(r)
        qd = d.get("question_data", "{}")
        if isinstance(qd, str):
            try:
                d["question_data"] = json.loads(qd)
            except (json.JSONDecodeError, TypeError):
                d["question_data"] = {"question": qd[:200], "analysis": ""}
        elif isinstance(qd, dict):
            d["question_data"] = qd
        else:
            d["question_data"] = {}
        items.append(d)

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size
    }

async def get_error_sessions(user_id: int) -> list:
    """获取错题按测评会话分组"""
    conn = get_db()
    # 有 session_id 的按 session 分组
    rows = conn.execute("""
        SELECT e.session_id, COUNT(*) as error_count,
               qs.stage, qs.score, qs.total, qs.created_at as quiz_time
        FROM error_questions e
        LEFT JOIN quiz_sessions qs ON e.session_id = qs.id
        WHERE e.user_id = ?
        GROUP BY e.session_id
        ORDER BY e.created_at DESC
    """, (user_id,)).fetchall()

    sessions = []
    for r in rows:
        stage = r["stage"] or "未知"
        score = r["score"] or 0
        total = r["total"] or 0
        quiz_time = r["quiz_time"] or ""
        sessions.append({
            "session_id": r["session_id"],
            "label": f"{stage}测评 ({score}/{total}分)" if quiz_time else "历史错题",
            "error_count": r["error_count"],
            "quiz_time": quiz_time[:16] if quiz_time else "",
            "stage": stage,
            "score": score,
            "total": total,
        })

    conn.close()
    return sessions


async def get_errors_by_session(user_id: int, session_id: int = None, page: int = 1, page_size: int = 50) -> dict:
    """获取指定会话的错题"""
    conn = get_db()
    if session_id is not None:
        total = conn.execute(
            "SELECT COUNT(*) FROM error_questions WHERE user_id = ? AND session_id = ?",
            (user_id, session_id)
        ).fetchone()[0]
        offset = (page - 1) * page_size
        rows = conn.execute(
            "SELECT * FROM error_questions WHERE user_id = ? AND session_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (user_id, session_id, page_size, offset)
        ).fetchall()
    else:
        total = conn.execute(
            "SELECT COUNT(*) FROM error_questions WHERE user_id = ? AND session_id IS NULL",
            (user_id,)
        ).fetchone()[0]
        offset = (page - 1) * page_size
        rows = conn.execute(
            "SELECT * FROM error_questions WHERE user_id = ? AND session_id IS NULL ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (user_id, page_size, offset)
        ).fetchall()

    conn.close()

    items = []
    for r in rows:
        d = dict(r)
        qd = d.get("question_data", "{}")
        if isinstance(qd, str):
            try:
                d["question_data"] = json.loads(qd)
            except (json.JSONDecodeError, TypeError):
                d["question_data"] = {"question": qd[:200], "analysis": ""}
        elif isinstance(qd, dict):
            d["question_data"] = qd
        else:
            d["question_data"] = {}
        items.append(d)

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size)
    }


async def delete_errors_by_session(user_id: int, session_id: int = None) -> dict:
    """删除指定会话的所有错题"""
    conn = get_db()
    if session_id is not None:
        count = conn.execute(
            "SELECT COUNT(*) FROM error_questions WHERE user_id = ? AND session_id = ?",
            (user_id, session_id)
        ).fetchone()[0]
        conn.execute(
            "DELETE FROM error_questions WHERE user_id = ? AND session_id = ?",
            (user_id, session_id)
        )
    else:
        count = conn.execute(
            "SELECT COUNT(*) FROM error_questions WHERE user_id = ? AND session_id IS NULL",
            (user_id,)
        ).fetchone()[0]
        conn.execute(
            "DELETE FROM error_questions WHERE user_id = ? AND session_id IS NULL",
            (user_id,)
        )
    conn.commit()
    conn.close()
    return {"deleted": count}


async def batch_delete_errors(user_id: int, error_ids: list[int]) -> dict:
    """批量删除错题（保留兼容）"""
    conn = get_db()
    deleted = 0
    for eid in error_ids:
        row = conn.execute(
            "SELECT id FROM error_questions WHERE id = ? AND user_id = ?",
            (eid, user_id)
        ).fetchone()
        if row:
            conn.execute("DELETE FROM error_questions WHERE id = ?", (eid,))
            deleted += 1
    conn.commit()
    conn.close()
    return {"deleted": deleted, "total": len(error_ids)}

def map_task_knowledge_to_categories(knowledge_text: str) -> list:
    """将任务知识点文本映射到题库分类，利用 KNOWLEDGE_CATEGORY_MAP 的关键词匹配"""
    from services.question_bank_service import KNOWLEDGE_CATEGORY_MAP
    from collections import Counter

    if not knowledge_text:
        return ["智能体基础概念", "大模型基座原理", "提示词工程",
                "智能体框架开发", "智能体算法逻辑", "多智能体应用"]

    category_scores = Counter()
    for keyword, category in KNOWLEDGE_CATEGORY_MAP.items():
        if keyword in knowledge_text:
            category_scores[category] += len(keyword)

    if category_scores:
        return [cat for cat, _ in category_scores.most_common(3)]

    return ["智能体基础概念", "大模型基座原理", "提示词工程",
            "智能体框架开发", "智能体算法逻辑", "多智能体应用"]


async def generate_task_quiz(user_id: int, task_day: int, count: int = 10) -> dict:
    """为学习路径中指定天数的任务生成专项练习题"""
    # 1. 获取用户的学习路径
    path = await get_learning_path(user_id)
    if not path or not path.get("path_data"):
        return {"error": "没有找到学习路径，请先生成学习路径"}

    path_data = path["path_data"]

    # 2. 查找指定天数的任务
    target_task = None
    for phase in path_data.get("phases", []):
        for task in phase.get("tasks", []):
            if task.get("day") == task_day:
                target_task = task
                break
        if target_task:
            break

    if not target_task:
        return {"error": f"未找到第{task_day}天的任务"}

    # 3. 任务知识点 → 题库分类
    knowledge_text = target_task.get("knowledge", "")
    focus_categories = map_task_knowledge_to_categories(knowledge_text)

    # 4. 根据学习深度确定出题难度阶段
    depth = path_data.get("learning_depth", "标准")
    depth_stage_map = {"基础": "入门", "标准": "进阶", "深入": "高阶"}
    stage = depth_stage_map.get(depth, "进阶")

    # 5. 调用诊断服务生成题目
    from services.diagnosis_service import generate_quiz
    result = await generate_quiz(
        user_id=user_id,
        stage=stage,
        count=count,
        focus_knowledge=focus_categories,
        use_timer=False,
        timer_minutes=0
    )

    # 6. 附带任务上下文返回
    result["task_context"] = {
        "day": task_day,
        "topic": target_task.get("topic", ""),
        "knowledge": knowledge_text
    }

    return result


def _build_code_task_from_template(topic: str, knowledge: str, action: str, depth: str = "标准") -> dict:
    """根据任务主题生成详细的编程任务（模板方式，作为LLM不可用时的回退）"""
    # 根据深度确定复杂度
    depth_hint = {"基础": "实现基本功能即可", "标准": "需要完整的错误处理和测试", "深入": "需要优化性能和边界情况处理"}

    # 根据知识类型生成具体需求
    if "智能体" in knowledge or "Agent" in topic.lower():
        description = f"实现一个简单的AI智能体类，该智能体能够：\n1. 接收用户输入并进行处理\n2. 维护一个内部记忆列表\n3. 根据输入做出适当的响应\n\n具体要求：\n- 实现 __init__ 方法初始化智能体名称和记忆\n- 实现 perceive(input_text) 方法处理输入并存储到记忆\n- 实现 respond() 方法返回当前记忆中的最新响应\n- 实现 get_memory() 方法返回所有记忆记录\n- {depth_hint.get(depth, '')}"
        requirements = [
            "创建 SimpleAgent 类，包含 __init__、perceive、respond、get_memory 方法",
            "perceive 方法：接收字符串输入，存储到 memory 列表，返回处理确认信息",
            "respond 方法：返回 memory 列表中最后一条记录",
            "get_memory 方法：返回完整的 memory 列表",
            "编写 if __name__ == '__main__' 块测试所有方法"
        ]
        test_cases = [
            {"name": "测试1: Agent创建", "description": "验证Agent实例化正确",
             "test_input": "", "setup_code": "agent = SimpleAgent('TestBot')",
             "expected_output": "Agent TestBot 初始化成功", "check_type": "output_contains"},
            {"name": "测试2: 感知功能", "description": "验证perceive方法正确处理输入",
             "test_input": "", "setup_code": "agent = SimpleAgent('Bot')\nresult = agent.perceive('Hello')",
             "expected_output": "已处理输入: Hello", "check_type": "output_contains"},
            {"name": "测试3: 记忆功能", "description": "验证记忆存储和检索",
             "test_input": "", "setup_code": "agent = SimpleAgent('Bot')\nagent.perceive('msg1')\nagent.perceive('msg2')\nmem = agent.get_memory()",
             "expected_output": "记忆数量: 2", "check_type": "output_contains"},
        ]
        starter_code = '# -*- coding: utf-8 -*-\n"""\n编程练习: {topic}\n知识点: {knowledge}\n"""\n\nclass SimpleAgent:\n    """AI智能体类 - 请实现以下方法"""\n\n    def __init__(self, name: str):\n        """初始化智能体\n        Args:\n            name: 智能体名称\n        """\n        # TODO: 初始化 name 和 memory (list)\n        pass\n\n    def perceive(self, input_text: str) -> str:\n        """感知输入并存储到记忆\n        Args:\n            input_text: 用户输入文本\n        Returns:\n            处理确认信息\n        """\n        # TODO: 将输入存储到 memory，返回确认信息\n        pass\n\n    def respond(self) -> str:\n        """返回最新响应\n        Returns:\n            memory中的最后一条记录\n        """\n        # TODO: 返回最新的记忆\n        pass\n\n    def get_memory(self) -> list:\n        """获取所有记忆\n        Returns:\n            完整的记忆列表\n        """\n        # TODO: 返回 memory 列表\n        pass\n\n\nif __name__ == "__main__":\n    # 测试代码\n    agent = SimpleAgent("TestBot")\n    print("Agent TestBot 初始化成功")\n    print("已处理输入:", agent.perceive("Hello")[5:] if "已处理输入:" in agent.perceive("Hello") else agent.perceive("Hello"))\n    agent.perceive("第二条消息")\n    print("记忆数量:", len(agent.get_memory()))\n'.format(topic=topic, knowledge=knowledge)

    elif "框架" in knowledge or "LangChain" in topic.lower() or "开发" in knowledge:
        description = f"实现一个简单的任务处理框架，演示链式调用模式。\n\n具体要求：\n- 实现 Step 类表示单个处理步骤\n- 实现 Pipeline 类组合多个步骤\n- Pipeline 能够按顺序执行所有步骤\n- 每个步骤可以有自己的处理逻辑\n- {depth_hint.get(depth, '')}"
        requirements = [
            "创建 Step 类，接受 name 和 func 两个参数",
            "创建 Pipeline 类，管理 Step 列表",
            "实现 add_step(name, func) 方法添加步骤",
            "实现 run(data) 方法依次执行所有步骤并返回最终结果",
            "测试：创建一个至少包含3个步骤的数据处理流水线"
        ]
        test_cases = [
            {"name": "测试1: Step创建", "description": "验证Step实例化",
             "test_input": "", "setup_code": "s = Step('test', lambda x: x.upper())",
             "expected_output": "Step test 创建成功", "check_type": "output_contains"},
            {"name": "测试2: Pipeline链式处理", "description": "验证多步骤顺序执行",
             "test_input": "", "setup_code": "p = Pipeline()\np.add_step('upper', lambda x: x.upper())\np.add_step('reverse', lambda x: x[::-1])\nresult = p.run('hello')",
             "expected_output": "Pipeline结果: OLLEH", "check_type": "output_contains"},
            {"name": "测试3: 空Pipeline", "description": "验证空流水线边界情况",
             "test_input": "", "setup_code": "p = Pipeline()\nresult = p.run('test')",
             "expected_output": "Pipeline结果: test", "check_type": "output_contains"},
        ]
        starter_code = '# -*- coding: utf-8 -*-\n"""\n编程练习: {topic}\n知识点: {knowledge}\n"""\n\nclass Step:\n    """处理步骤 - 请实现"""\n    def __init__(self, name: str, func):\n        # TODO: 初始化步骤名称和处理函数\n        pass\n\n    def execute(self, data):\n        """执行步骤处理"""\n        # TODO: 调用 func 处理 data 并返回结果\n        pass\n\n\nclass Pipeline:\n    """处理流水线 - 请实现"""\n    def __init__(self):\n        # TODO: 初始化步骤列表\n        pass\n\n    def add_step(self, name: str, func) -> None:\n        """添加处理步骤"""\n        # TODO: 创建 Step 并添加到列表\n        pass\n\n    def run(self, data):\n        """依次执行所有步骤\n        Args:\n            data: 初始输入数据\n        Returns:\n            经过所有步骤处理后的结果\n        """\n        # TODO: 遍历所有步骤并执行\n        pass\n\n\nif __name__ == "__main__":\n    # 测试代码\n    s = Step("test", lambda x: x.upper())\n    print("Step test 创建成功")\n    p = Pipeline()\n    p.add_step("upper", lambda x: x.upper())\n    p.add_step("reverse", lambda x: x[::-1])\n    print("Pipeline结果:", p.run("hello"))\n'.format(topic=topic, knowledge=knowledge)

    elif "模型" in knowledge or "LLM" in topic.lower() or "大模型" in knowledge:
        description = f"实现一个模拟的大语言模型调用客户端。\n\n具体要求：\n- 实现 LLMClient 类，包含模型名称和温度参数\n- 实现 generate(prompt) 方法模拟生成回复\n- 实现 chat(messages) 方法模拟多轮对话\n- 生成结果应基于输入做有意义的变换（如关键词提取、摘要等）\n- {depth_hint.get(depth, '')}"
        requirements = [
            "创建 LLMClient 类，接受 model_name 和 temperature 参数",
            "实现 generate(prompt) 方法：根据prompt内容生成模拟回复",
            "实现 chat(messages) 方法：处理消息列表，返回模拟回复",
            "生成的回复需与输入相关（不能返回固定字符串）",
            "编写测试代码验证功能"
        ]
        test_cases = [
            {"name": "测试1: 模型初始化", "description": "验证LLMClient创建",
             "test_input": "", "setup_code": "client = LLMClient('GPT-4', 0.7)",
             "expected_output": "模型 GPT-4 初始化成功", "check_type": "output_contains"},
            {"name": "测试2: 生成回复", "description": "验证generate方法生成有意义回复",
             "test_input": "", "setup_code": "client = LLMClient('GPT-4', 0.7)\nreply = client.generate('什么是AI智能体？')",
             "expected_output": "模型回复:", "check_type": "output_contains"},
            {"name": "测试3: 多轮对话", "description": "验证chat方法处理消息列表",
             "test_input": "", "setup_code": "client = LLMClient('GPT-4', 0.7)\nmsgs = [{'role':'user','content':'Hello'},{'role':'assistant','content':'Hi'},{'role':'user','content':'How are you?'}]\nreply = client.chat(msgs)",
             "expected_output": "对话回复:", "check_type": "output_contains"},
        ]
        starter_code = '# -*- coding: utf-8 -*-\n"""\n编程练习: {topic}\n知识点: {knowledge}\n"""\n\nclass LLMClient:\n    """大语言模型客户端 - 请实现"""\n    def __init__(self, model_name: str, temperature: float = 0.7):\n        # TODO: 初始化模型参数\n        pass\n\n    def generate(self, prompt: str) -> str:\n        """根据提示词生成回复\n        Args:\n            prompt: 用户输入的提示词\n        Returns:\n            模型生成的回复文本\n        """\n        # TODO: 基于prompt生成有意义的回复，不能返回固定字符串\n        pass\n\n    def chat(self, messages: list) -> str:\n        """处理多轮对话消息\n        Args:\n            messages: 消息列表 [{"role":"...", "content":"..."}]\n        Returns:\n            模型回复\n        """\n        # TODO: 解析消息列表，基于最后一条用户消息生成回复\n        pass\n\n\nif __name__ == "__main__":\n    client = LLMClient("GPT-4", 0.7)\n    print("模型 GPT-4 初始化成功")\n    reply = client.generate("什么是AI智能体？")\n    print("模型回复:", reply)\n    msgs = [\n        {{"role": "user", "content": "Hello"}},\n        {{"role": "assistant", "content": "Hi"}},\n        {{"role": "user", "content": "How are you?"}}\n    ]\n    print("对话回复:", client.chat(msgs))\n'.format(topic=topic, knowledge=knowledge)

    else:
        description = f"根据「{topic}」知识点，编写一个Python程序解决以下问题：\n\n要求：\n- 程序需要接收输入并产生有意义的输出\n- 代码结构清晰，有适当的函数和类设计\n- 包含 if __name__ == '__main__' 入口\n- {depth_hint.get(depth, '')}"
        requirements = [
            f"理解「{knowledge}」的核心概念",
            "设计合适的数据结构和算法",
            "实现核心功能函数",
            "编写测试代码验证正确性"
        ]
        test_cases = [
            {"name": "测试1: 基本功能", "description": "验证基本功能正确",
             "test_input": "", "setup_code": "",
             "expected_output": "", "check_type": "output_exists"},
            {"name": "测试2: 代码运行", "description": "验证代码能正常执行",
             "test_input": "", "setup_code": "",
             "expected_output": "", "check_type": "output_exists"},
        ]
        starter_code = '# -*- coding: utf-8 -*-\n"""\n编程练习: {topic}\n知识点: {knowledge}\n学习行动: {action}\n"""\n\n# TODO: 根据任务描述编写代码\n\ndef main():\n    """主函数 - 实现核心逻辑"""\n    pass\n\n\nif __name__ == "__main__":\n    main()\n    print("任务完成！")\n'.format(topic=topic, knowledge=knowledge, action=action)

    return {
        "title": f"编程练习: {topic}",
        "knowledge": knowledge,
        "description": description,
        "requirements": requirements,
        "test_cases": test_cases,
        "starter_code": starter_code,
    }


async def get_code_task(user_id: int, task_day: int) -> dict:
    """获取指定天数的编程任务"""
    path = await get_learning_path(user_id)
    if not path or not path.get("path_data"):
        return {"error": "没有找到学习路径，请先生成学习路径"}

    path_data = path["path_data"]

    target_task = None
    for phase in path_data.get("phases", []):
        for task in phase.get("tasks", []):
            if task.get("day") == task_day:
                target_task = task
                break
        if target_task:
            break

    if not target_task:
        return {"error": f"未找到第{task_day}天的任务"}

    topic = target_task.get("topic", "")
    knowledge = target_task.get("knowledge", "")
    action = target_task.get("action", "")
    depth = path_data.get("learning_depth", "标准")

    # 使用模板生成详细编程任务
    code_task = _build_code_task_from_template(topic, knowledge, action, depth)
    code_task["task_context"] = {"day": task_day, "topic": topic, "knowledge": knowledge, "action": action}
    return code_task


async def execute_code(user_id: int, task_day: int, code: str) -> dict:
    """在沙箱中执行用户代码并严格运行测试验证"""
    import subprocess
    import tempfile
    import os

    # 获取任务和测试用例
    task_info = await get_code_task(user_id, task_day)
    if "error" in task_info:
        return task_info

    test_cases = task_info.get("test_cases", [])

    # 为每个测试用例生成独立的测试脚本
    test_results = []
    all_outputs = []

    for tc in test_cases:
        check_type = tc.get("check_type", "output_exists")
        expected = tc.get("expected_output", "").strip()
        test_name = tc.get("name", "")
        test_desc = tc.get("description", "")

        # 去除用户代码中的 if __name__ == "__main__" 块，避免干扰测试输出
        idx = code.find('\nif __name__')
        if idx < 0:
            idx = code.find('\nif  __name__')
        clean_code = code[:idx] if idx > 0 else code

        # 构建测试执行脚本：用户类/函数定义 + 测试用例的setup
        test_script = f"""# -*- coding: utf-8 -*-
# === 用户代码（类/函数定义） ===
{clean_code}

# === 测试用例: {test_name} ===
{tc.get("setup_code", "")}
"""

        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False, encoding='utf-8') as f:
            f.write(test_script)
            tmp_path = f.name

        try:
            env = os.environ.copy()
            env['PYTHONIOENCODING'] = 'utf-8'
            result = subprocess.run(
                ["python", tmp_path],
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=15,
                env=env,
                cwd=os.path.dirname(tmp_path)
            )

            stdout = (result.stdout or "").strip()
            stderr = (result.stderr or "").strip()
            all_outputs.append(stdout)

            if result.returncode != 0:
                test_results.append({
                    "name": test_name, "description": test_desc,
                    "status": "failed", "message": f"运行错误: {stderr[:300] if stderr else f'退出码 {result.returncode}'}",
                    "expected": expected, "actual": stdout
                })
                continue

            # 根据检查类型判断是否通过
            passed = False
            if check_type == "exact_match":
                passed = stdout == expected
            elif check_type == "output_contains":
                passed = expected in stdout if expected else bool(stdout)
            elif check_type == "output_exists":
                passed = bool(stdout)
            else:
                passed = bool(stdout)

            if passed:
                msg = f"测试通过"
                if expected:
                    msg += f" - 输出符合预期"
                test_results.append({
                    "name": test_name, "description": test_desc,
                    "status": "passed", "message": msg,
                    "expected": expected, "actual": stdout
                })
            else:
                test_results.append({
                    "name": test_name, "description": test_desc,
                    "status": "failed",
                    "message": f"输出不匹配",
                    "expected": expected, "actual": stdout
                })

        except subprocess.TimeoutExpired:
            test_results.append({
                "name": test_name, "description": test_desc,
                "status": "failed", "message": "执行超时（超过15秒）",
                "expected": expected, "actual": ""
            })
        except Exception as e:
            test_results.append({
                "name": test_name, "description": test_desc,
                "status": "failed", "message": f"执行异常: {str(e)}",
                "expected": expected, "actual": ""
            })
        finally:
            try:
                os.unlink(tmp_path)
            except:
                pass

    # 综合判断
    all_passed = all(t["status"] == "passed" for t in test_results)
    compile_status = "success" if all_passed else "error"
    combined_stdout = "\n".join(all_outputs)

    return {
        "compile_status": compile_status,
        "stdout": combined_stdout,
        "stderr": "" if all_passed else "部分测试未通过，请检查输出",
        "exit_code": 0 if all_passed else 1,
        "test_results": test_results,
        "all_passed": all_passed,
        "passed_count": sum(1 for t in test_results if t["status"] == "passed"),
        "total_count": len(test_results)
    }


def _generate_answer_with_explanations(topic: str, knowledge: str) -> dict:
    """生成答案代码及逐行解释"""
    if "智能体" in knowledge or "Agent" in topic.lower():
        answer_code = '''class SimpleAgent:
    """AI智能体类 - 完整实现"""
    def __init__(self, name: str):
        """初始化智能体"""
        self.name = name
        self.memory = []
        print(f"Agent {name} 初始化成功")

    def perceive(self, input_text: str) -> str:
        """感知输入并存储到记忆"""
        self.memory.append(input_text)
        result = f"已处理输入: {input_text}"
        print(result)
        return result

    def respond(self) -> str:
        """返回最新响应"""
        return self.memory[-1] if self.memory else ""

    def get_memory(self) -> list:
        """获取所有记忆"""
        print(f"记忆数量: {len(self.memory)}")
        return self.memory


if __name__ == "__main__":
    agent = SimpleAgent("TestBot")
    agent.perceive("Hello")
    agent.perceive("第二条消息")
    print("记忆数量:", len(agent.get_memory()))'''
        explanations = [
            {"line": 1, "code": "class SimpleAgent:", "explanation": "定义一个名为 SimpleAgent 的类，表示一个简单的AI智能体。类是面向对象编程的核心概念，用于封装数据和行为。"},
            {"line": 2, "code": '    """AI智能体类 - 完整实现"""', "explanation": "文档字符串（docstring），用于描述类的用途。良好的文档字符串有助于代码可读性。"},
            {"line": 3, "code": "    def __init__(self, name: str):", "explanation": "构造函数，在创建实例时自动调用。self 指向实例本身，name 参数接收智能体的名称，类型注解 :str 表示期望字符串类型。"},
            {"line": 4, "code": '        """初始化智能体"""', "explanation": "方法的文档字符串，说明此方法的功能。"},
            {"line": 5, "code": "        self.name = name", "explanation": "将传入的 name 参数赋值给实例属性 self.name，这样其他方法可以通过 self.name 访问智能体名称。"},
            {"line": 6, "code": "        self.memory = []", "explanation": "初始化一个空列表作为记忆存储。列表是Python中最常用的数据结构之一，支持动态添加元素。"},
            {"line": 7, "code": '        print(f"Agent {name} 初始化成功")', "explanation": "使用 f-string 格式化输出初始化确认信息，f-string 是 Python 3.6+ 提供的简洁字符串格式化方式。"},
            {"line": 9, "code": "    def perceive(self, input_text: str) -> str:", "explanation": "定义感知方法，接收文本输入并返回处理确认。-> str 表示返回值为字符串类型。这是智能体与外界交互的主要入口。"},
            {"line": 10, "code": '        """感知输入并存储到记忆"""', "explanation": "方法说明文档。"},
            {"line": 11, "code": "        self.memory.append(input_text)", "explanation": "使用列表的 append 方法将输入文本添加到记忆列表末尾。这样智能体就能记住所有接收到的信息。"},
            {"line": 12, "code": '        return f"已处理输入: {input_text}"', "explanation": "返回处理确认信息，告知调用者输入已被接收和处理。"},
            {"line": 14, "code": "    def respond(self) -> str:", "explanation": "定义响应方法，返回智能体记忆中最新的信息。模拟智能体根据记忆做出响应的行为。"},
            {"line": 15, "code": '        """返回最新响应"""', "explanation": "方法说明文档。"},
            {"line": 16, "code": "        return self.memory[-1] if self.memory else \"\"", "explanation": "三元表达式：如果 memory 非空则返回最后一条（索引 -1 表示最后一个元素），否则返回空字符串。这是边界条件处理的重要示例。"},
            {"line": 18, "code": "    def get_memory(self) -> list:", "explanation": "定义获取记忆方法，返回完整的记忆列表。提供了访问内部数据的公开接口，体现了封装原则。"},
            {"line": 19, "code": '        """获取所有记忆"""', "explanation": "方法说明文档。"},
            {"line": 20, "code": "        return self.memory", "explanation": "直接返回记忆列表。在更复杂的实现中可能需要深拷贝以保护内部数据。"},
            {"line": 23, "code": 'if __name__ == "__main__":', "explanation": "Python 的标准入口检查。当脚本直接运行时 __name__ 为 '__main__'，当被导入时则为模块名。这种模式允许代码既可作为模块导入，也可独立运行。"},
            {"line": 24, "code": '    agent = SimpleAgent("TestBot")', "explanation": "创建 SimpleAgent 实例，传入名称参数 'TestBot'。这会触发 __init__ 方法并打印初始化信息。"},
            {"line": 25, "code": '    print(agent.perceive("Hello"))', "explanation": "调用 percepve 方法处理输入 'Hello'，并打印返回的确认信息。验证感知功能是否正常。"},
            {"line": 26, "code": '    agent.perceive("第二条消息")', "explanation": "再次调用 perceive 添加第二条消息，测试多次输入下的记忆累积功能。"},
            {"line": 27, "code": '    print("记忆数量:", len(agent.get_memory()))', "explanation": "调用 get_memory 获取完整记忆列表，用 len() 获取列表长度并打印。验证记忆存储和检索的正确性。"},
        ]
    elif "框架" in knowledge or "LangChain" in topic.lower():
        answer_code = '''class Step:
    """处理步骤"""
    def __init__(self, name: str, func):
        self.name = name
        self.func = func
        print(f"Step {name} 创建成功")

    def execute(self, data):
        """执行步骤处理"""
        return self.func(data)


class Pipeline:
    """处理流水线"""
    def __init__(self):
        self.steps = []

    def add_step(self, name: str, func) -> None:
        """添加处理步骤"""
        step = Step(name, func)
        self.steps.append(step)

    def run(self, data):
        """依次执行所有步骤并返回最终结果"""
        result = data
        for step in self.steps:
            result = step.execute(result)
        return result


if __name__ == "__main__":
    p = Pipeline()
    p.add_step("upper", lambda x: x.upper())
    p.add_step("reverse", lambda x: x[::-1])
    print("Pipeline结果:", p.run("hello"))'''
        explanations = [
            {"line": 1, "code": "class Step:", "explanation": "定义 Step 类，表示流水线中的一个处理步骤。每个步骤有名称和处理函数。"},
            {"line": 3, "code": "    def __init__(self, name: str, func):", "explanation": "构造函数，接收步骤名称 name 和处理函数 func。func 接受一个参数并返回处理结果。"},
            {"line": 4, "code": "        self.name = name", "explanation": "保存步骤名称到实例属性。"},
            {"line": 5, "code": "        self.func = func", "explanation": "保存处理函数到实例属性。函数是一等公民，可以作为参数传递和存储。"},
            {"line": 6, "code": '        print(f"Step {name} 创建成功")', "explanation": "输出确认信息，便于调试和追踪步骤创建。"},
            {"line": 8, "code": "    def execute(self, data):", "explanation": "执行步骤的处理逻辑。接收上一个步骤的输出作为输入。"},
            {"line": 10, "code": "        return self.func(data)", "explanation": "调用保存的处理函数并返回结果。这是责任链模式的核心——每个步骤处理并传递数据。"},
            {"line": 13, "code": "class Pipeline:", "explanation": "定义 Pipeline 类，管理多个处理步骤并按顺序执行。实现管道模式（Pipeline Pattern）。"},
            {"line": 15, "code": "    def __init__(self):", "explanation": "构造函数，初始化空的步骤列表。"},
            {"line": 16, "code": "        self.steps = []", "explanation": "用列表存储所有步骤，保持添加顺序。"},
            {"line": 18, "code": "    def add_step(self, name: str, func) -> None:", "explanation": "添加步骤方法。-> None 表示此方法没有返回值。将名称和处理函数组合成 Step 对象并加入流水线。"},
            {"line": 20, "code": "        step = Step(name, func)", "explanation": "创建 Step 实例，封装名称和函数。"},
            {"line": 21, "code": "        self.steps.append(step)", "explanation": "将步骤添加到流水线的步骤列表中。"},
            {"line": 23, "code": "    def run(self, data):", "explanation": "执行流水线核心方法。接收初始数据，依次通过每个步骤处理。"},
            {"line": 25, "code": "        result = data", "explanation": "初始化结果为输入数据。在流水线处理中，前一个步骤的输出是下一个步骤的输入。"},
            {"line": 26, "code": "        for step in self.steps:", "explanation": "遍历所有步骤，按添加顺序依次执行。"},
            {"line": 27, "code": "            result = step.execute(result)", "explanation": "调用当前步骤的 execute 方法处理数据，用返回值更新 result。"},
            {"line": 28, "code": "        return result", "explanation": "返回经过所有步骤处理后的最终结果。"},
            {"line": 31, "code": 'if __name__ == "__main__":', "explanation": "测试入口。当脚本直接运行时执行以下测试代码。"},
            {"line": 32, "code": "    p = Pipeline()", "explanation": "创建 Pipeline 实例。"},
            {"line": 33, "code": '    p.add_step("upper", lambda x: x.upper())', "explanation": "添加第一个步骤：使用 lambda 匿名函数将文本转为大写。lambda 是定义简单单行函数的快捷方式。"},
            {"line": 34, "code": '    p.add_step("reverse", lambda x: x[::-1])', "explanation": "添加第二个步骤：使用切片 [::-1] 反转字符串。这利用了 Python 切片的强大功能。"},
            {"line": 35, "code": '    print("Pipeline结果:", p.run("hello"))', "explanation": "运行流水线处理 'hello'，预期输出 'OLLEH'（先大写后反转）。验证整个流水线功能。"},
        ]
    else:
        answer_code = f'''# 编程练习: {topic}
# 知识点: {knowledge}

def solve_problem():
    """解决问题的核心函数"""
    # 根据任务要求实现具体逻辑
    result = "任务完成"
    return result


if __name__ == "__main__":
    result = solve_problem()
    print(f"结果: {{result}}")'''
        explanations = [
            {"line": 1, "code": answer_code.split(chr(10))[0], "explanation": "注释说明程序的目的和涉及的知识点。良好的注释帮助理解代码意图。"},
            {"line": 4, "code": "def solve_problem():", "explanation": "定义解决问题的核心函数。将主要逻辑封装在函数中是好习惯，便于测试和复用。"},
            {"line": 6, "code": '    result = "任务完成"', "explanation": "根据具体任务实现核心逻辑。此处为占位，实际开发中应根据需求编写具体处理代码。"},
            {"line": 7, "code": "    return result", "explanation": "返回处理结果。函数通过 return 将计算结果传递给调用者。"},
            {"line": 10, "code": 'if __name__ == "__main__":', "explanation": "Python 标准入口检查，使脚本既可独立运行也可作为模块导入。"},
            {"line": 11, "code": "    result = solve_problem()", "explanation": "调用核心函数获取结果。将函数调用与输出分离，提高代码清晰度。"},
            {"line": 12, "code": '    print(f"结果: {result}")', "explanation": "使用 f-string 格式化输出最终结果，方便查看程序执行效果。"},
        ]

    return {
        "answer_code": answer_code,
        "explanations": [e for e in explanations if not e["code"].strip().startswith(('#', '"""', "'''"))]
    }


async def get_code_answer(user_id: int, task_day: int) -> dict:
    """获取编程任务的参考答案及逐行解释"""
    task_info = await get_code_task(user_id, task_day)
    if "error" in task_info:
        return task_info

    topic = task_info.get("task_context", {}).get("topic", "")
    knowledge = task_info.get("task_context", {}).get("knowledge", "")
    result = _generate_answer_with_explanations(topic, knowledge)
    result["task_context"] = task_info.get("task_context", {})
    return result


async def review_error(user_id: int, error_id: int) -> dict:
    """标记错题已复习"""
    conn = get_db()
    conn.execute(
        "UPDATE error_questions SET reviewed = 1 WHERE id = ? AND user_id = ?",
        (error_id, user_id)
    )
    conn.commit()
    conn.close()

    # 更新学习记录
    conn = get_db()
    error = conn.execute("SELECT * FROM error_questions WHERE id = ?", (error_id,)).fetchone()
    if error:
        conn.execute(
            "INSERT INTO learning_records (user_id, knowledge_tag, action_type, result_json) VALUES (?, ?, 'review_error', ?)",
            (user_id, error["knowledge_tag"], json.dumps({"error_id": error_id}, ensure_ascii=False))
        )
    conn.commit()
    conn.close()

    return {"message": "已标记为已复习"}
