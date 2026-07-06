"""智能答疑服务"""
import json
from services.ai_service import (
    call_llm, extract_json_object,
    QA_BEGINNER_PROMPT, QA_STANDARD_PROMPT, QA_ADVANCED_PROMPT
)
from database import get_db

async def answer_question(user_id: int, question: str, question_type: str = "text",
                          explanation_level: str = "standard", context: str = "") -> dict:
    """AI答疑"""
    # 选择Prompt模板
    if explanation_level == "beginner":
        prompt_template = QA_BEGINNER_PROMPT
    elif explanation_level == "advanced":
        prompt_template = QA_ADVANCED_PROMPT
    else:
        prompt_template = QA_STANDARD_PROMPT

    prompt = prompt_template.format(
        question=question,
        question_type=question_type,
        context=context or "无额外上下文"
    )

    # 构建system prompt
    system_prompt = """你是AI智能体学科的专属辅导老师，专注于以下领域：
- 智能体基础概念：AI智能体定义、特征、分类、与大模型区别
- 大模型基座原理：LLM上下文窗口、参数能力、推理机制
- 提示词工程：零样本/少样本提示、思维链、角色提示、Prompt优化
- 智能体框架开发：Agent运行机制、工具调用、记忆模块、规划模块
- 智能体算法逻辑：自主决策、反思迭代、任务拆解、推理链路
- 多智能体应用：多Agent协作、分工机制、场景落地

回答必须专业、准确、贴合AI智能体学科，不可泛化到其他领域。"""

    response = await call_llm(user_id, [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt}
    ], temperature=0.7, max_tokens=4096)

    # 识别涉及的知识点
    knowledge_tags = identify_knowledge_tags(question)

    # 保存到问答历史
    conn = get_db()
    conn.execute(
        "INSERT INTO qa_history (user_id, question, answer, question_type, knowledge_tags, explanation_level) VALUES (?, ?, ?, ?, ?, ?)",
        (user_id, question, response, question_type, json.dumps(knowledge_tags, ensure_ascii=False), explanation_level)
    )
    conn.commit()
    qa_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]

    # 记录学习行为
    conn.execute(
        "INSERT INTO learning_records (user_id, knowledge_tag, action_type, result_json) VALUES (?, ?, 'qa', ?)",
        (user_id, ",".join(knowledge_tags), json.dumps({"question": question[:100]}, ensure_ascii=False))
    )
    conn.commit()
    conn.close()

    return {
        "id": qa_id,
        "question": question,
        "answer": response,
        "knowledge_tags": knowledge_tags,
        "explanation_level": explanation_level
    }

def identify_knowledge_tags(text: str) -> list:
    """根据问题文本识别涉及的知识点"""
    keyword_map = {
        "智能体": ["智能体基础概念"],
        "agent": ["智能体基础概念"],
        "大模型": ["大模型基座原理"],
        "LLM": ["大模型基座原理"],
        "上下文": ["大模型基座原理"],
        "参数": ["大模型基座原理"],
        "transformer": ["大模型基座原理"],
        "提示词": ["提示词工程"],
        "prompt": ["提示词工程"],
        "思维链": ["提示词工程"],
        "少样本": ["提示词工程"],
        "零样本": ["提示词工程"],
        "框架": ["智能体框架开发"],
        "工具调用": ["智能体框架开发"],
        "记忆": ["智能体框架开发"],
        "规划": ["智能体框架开发"],
        "算法": ["智能体算法逻辑"],
        "决策": ["智能体算法逻辑"],
        "推理": ["智能体算法逻辑"],
        "协作": ["多智能体应用"],
        "多智能体": ["多智能体应用"],
        "多agent": ["多智能体应用"],
        "冲突": ["多智能体应用"],
    }
    matched = set()
    text_lower = text.lower()
    for keyword, tags in keyword_map.items():
        if keyword.lower() in text_lower:
            for tag in tags:
                matched.add(tag)
    return list(matched) if matched else ["综合"]

async def get_qa_history(user_id: int, page: int = 1, page_size: int = 20) -> dict:
    """获取问答历史"""
    conn = get_db()
    total = conn.execute(
        "SELECT COUNT(*) FROM qa_history WHERE user_id = ?", (user_id,)
    ).fetchone()[0]

    offset = (page - 1) * page_size
    rows = conn.execute(
        "SELECT id, question, answer, question_type, knowledge_tags, explanation_level, created_at FROM qa_history WHERE user_id = ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (user_id, page_size, offset)
    ).fetchall()
    conn.close()

    history = []
    for r in rows:
        d = dict(r)
        d["knowledge_tags"] = json.loads(d["knowledge_tags"]) if d["knowledge_tags"] else []
        history.append(d)

    return {
        "items": history,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size
    }
