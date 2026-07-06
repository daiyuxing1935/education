"""题库服务 — 从新版综合题库(question_bank_diverse.json)加载题目并提供抽题功能

新版题库已包含所有题型（单选/填空/简答等）并经过质量过滤，
无需再分别加载过滤版和完整版数据集。"""
import json
import os
import random
import re
import uuid
from typing import Optional

# 题库文件路径（项目根目录下的dataset/dataset文件夹）
DATASET_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "dataset", "dataset"
)
QUESTION_BANK_PATH = os.path.join(DATASET_DIR, "question_bank_diverse.json")
FILTERED_BANK_PATH = os.path.join(DATASET_DIR, "question_bank_diverse_filtered.json")

# 数据集难度 → 测评难度映射
DIFFICULTY_MAP = {
    "easy": "Lv1入门",
    "medium": "Lv2中等",
    "hard": "Lv3高阶"
}

# 数据集题型 → 测评题型映射
TYPE_MAP = {
    "structure": "简答",
    "definition": "简答",
    "summary": "简答",
    "comparison": "简答",
    "method": "简答",
    "principle": "简答",
    "application": "简答",
    "reason": "简答",
    "pros_cons": "简答",
    "enumeration": "简答",
    "example": "简答",
    "process": "简答",
    "multiple_choice": "单选",
    "fill_in_blank": "填空",
}

# 知识点分类（section → category 映射关键词）
KNOWLEDGE_CATEGORY_MAP = {
    # 完整 section 名称精确匹配（优先级高于部分关键词匹配）
    "大模型基座原理": "大模型基座原理",
    "提示词工程": "提示词工程",
    "智能体基础概念": "智能体基础概念",
    "智能体框架开发": "智能体框架开发",
    "多智能体应用": "多智能体应用",
    "智能体算法逻辑": "智能体算法逻辑",
    # 部分关键词匹配
    "多智能体": "多智能体应用",
    "LLM": "大模型基座原理",
    "提示": "提示词工程",
    "Prompt": "提示词工程",
    "Agent": "智能体基础概念",
    "智能体": "智能体基础概念",
    "框架": "智能体框架开发",
    "MCP": "智能体框架开发",
    "A2A": "多智能体应用",
    "协作": "多智能体应用",
    "工具": "智能体框架开发",
    "记忆": "智能体算法逻辑",
    "规划": "智能体算法逻辑",
    "决策": "智能体算法逻辑",
    "推理": "智能体算法逻辑",
    "评估": "智能体算法逻辑",
    "部署": "智能体框架开发",
    "安全": "多智能体应用",
    "伦理": "智能体基础概念",
    "模型": "大模型基座原理",
    "大模型": "大模型基座原理",
    "训练": "大模型基座原理",
    "RAG": "智能体框架开发",
    "检索": "智能体框架开发",
    "工作流": "智能体框架开发",
    "流程": "智能体框架开发",
    "对话": "多智能体应用",
    "交互": "多智能体应用",
    "协议": "智能体框架开发",
    "API": "智能体框架开发",
    "插件": "智能体框架开发",
    "调用": "智能体框架开发",
    "扣子": "智能体框架开发",
    "Coze": "智能体框架开发",
}

_question_bank_cache: Optional[list] = None
_distractor_pool_cache: Optional[dict] = None  # 用于选择题干扰项


def _is_bad_answer(answer: str, question: str = "") -> bool:
    """判断答案是否质量过低（目录、过长、已清理等）"""
    if not answer or len(answer.strip()) < 1:
        return True
    answer_stripped = answer.strip()
    # 答案已被清理/脱敏处理
    cleaned_markers = [
        "(内容已清理)", "(答案已清理)", "(内容已删除)", "(答案已删除)",
        "（内容已清理）", "（答案已清理）", "（内容已删除）", "（答案已删除）",
    ]
    if answer_stripped in cleaned_markers:
        return True
    # 纯目录/页码内容
    toc_patterns = [
        r'^目\s*录', r'^[IVX]+[\s\|\d]+', r'^\d+\.\d+\.\d+\s',
        r'\.{10,}', r'\.{5,}\s*\d+$', r'^\s*$',
    ]
    for pat in toc_patterns:
        if re.search(pat, answer_stripped):
            return True
    # 答案太长（大概率是目录或大段文本）
    if len(answer_stripped) > 500:
        return True
    # 答案全是页码和点的组合
    if re.match(r'^[\d\s\.\|IVXLCDM\-—…]+$', answer_stripped):
        return True
    # 问题不完整/截断
    if question and len(question.strip()) < 5:
        return True
    return False


def load_question_bank() -> list:
    """加载题库（带缓存和质量过滤，新版综合题库已包含所有题型并经过质量过滤）"""
    global _question_bank_cache, _distractor_pool_cache
    if _question_bank_cache is not None:
        return _question_bank_cache

    seen_questions = {}  # key -> q
    total_raw = 0
    import random as _random

    # 1. 加载新版综合题库（已质量过滤，包含所有题型：单选/填空/简答等）
    if os.path.exists(QUESTION_BANK_PATH):
        with open(QUESTION_BANK_PATH, 'r', encoding='utf-8') as f:
            diverse_data = json.load(f)
        all_pairs = diverse_data.get("qa_pairs", [])
        for q in all_pairs:
            answer = q.get("answer", "")
            question = q.get("question", "")
            if _is_bad_answer(answer, question):
                continue
            key = question.strip()
            if key not in seen_questions:
                seen_questions[key] = q
            else:
                # 同一题目被标注为多种类型（如同时为fill_in_blank和multiple_choice）
                # 随机选择保留哪个类型，保证题型分布均衡
                existing = seen_questions[key]
                existing_type = existing.get("type", "")
                new_type = q.get("type", "")
                if existing_type != new_type and {existing_type, new_type}.issubset({"fill_in_blank", "multiple_choice"}):
                    if _random.random() < 0.5:
                        seen_questions[key] = q
        total_raw += len(all_pairs)
        print(f"[OK] 综合题库加载: {len(all_pairs)} 题 (所有题型，已质量过滤)")

    # 2. 补充加载过滤版题库（仅补充综合题库中不存在的题目）
    if os.path.exists(FILTERED_BANK_PATH):
        with open(FILTERED_BANK_PATH, 'r', encoding='utf-8') as f:
            filtered_data = json.load(f)
        filtered_pairs = filtered_data.get("qa_pairs", [])
        total_raw += len(filtered_pairs)
        supplement_count = 0
        for q in filtered_pairs:
            answer = q.get("answer", "")
            question = q.get("question", "")
            if _is_bad_answer(answer, question):
                continue
            key = question.strip()
            if key not in seen_questions:
                seen_questions[key] = q
                supplement_count += 1
        if supplement_count > 0:
            print(f"[OK] 过滤版题库补充: {supplement_count} 题")
        else:
            print(f"[OK] 过滤版题库无需补充 (所有题目已在综合题库中)")

    merged = list(seen_questions.values())

    bad_filtered = total_raw - len(merged)
    if bad_filtered > 0:
        print(f"[OK] 题库去重过滤: {total_raw} → {len(merged)} (移除 {bad_filtered} 条重复/低质量题目)")

    _question_bank_cache = merged

    # 构建干扰项词库（按section分组，用于选择题生成选项）
    _distractor_pool_cache = {}
    for q in merged:
        qtype = q.get("type", "")
        section = q.get("section", "__global__")
        answer = q.get("answer", "").strip()
        # 只收集短答案（适合作为选择题选项）
        if qtype in ("fill_in_blank", "multiple_choice") and 1 <= len(answer) <= 50:
            if section not in _distractor_pool_cache:
                _distractor_pool_cache[section] = []
            _distractor_pool_cache[section].append(answer)
        # 也收集全局短答案
        if 1 <= len(answer) <= 50:
            if "__global__" not in _distractor_pool_cache:
                _distractor_pool_cache["__global__"] = []
            _distractor_pool_cache["__global__"].append(answer)

    # 统计
    easy_c = sum(1 for q in merged if q.get('difficulty') == 'easy')
    med_c = sum(1 for q in merged if q.get('difficulty') == 'medium')
    hard_c = sum(1 for q in merged if q.get('difficulty') == 'hard')
    mc_c = sum(1 for q in merged if q.get('type') == 'multiple_choice')
    fib_c = sum(1 for q in merged if q.get('type') == 'fill_in_blank')
    other_c = len(merged) - mc_c - fib_c

    print(f"[OK] 最终题库: {len(merged)} 题 (难度: easy={easy_c}, medium={med_c}, hard={hard_c})")
    print(f"[OK] 题型: 单选={mc_c}, 填空={fib_c}, 简答={other_c}")
    return _question_bank_cache


def _infer_knowledge_category(section: str) -> str:
    """根据section名称推断知识点分类"""
    for keyword, category in KNOWLEDGE_CATEGORY_MAP.items():
        if keyword.lower() in section.lower():
            return category
    return "智能体基础概念"


def _map_difficulty(difficulty: str) -> str:
    """映射难度等级"""
    return DIFFICULTY_MAP.get(difficulty, "Lv2中等")


def _map_question_type(qtype: str) -> str:
    """映射题型"""
    return TYPE_MAP.get(qtype, "简答")


def _generate_distractors(correct_answer: str, section: str, count: int = 3) -> list:
    """为选择题生成干扰选项"""
    global _distractor_pool_cache
    if not _distractor_pool_cache:
        return []

    ca = correct_answer.strip()

    # 优先从同section找干扰项，不够再从全局补
    candidates = []
    section_pool = _distractor_pool_cache.get(section, [])
    global_pool = _distractor_pool_cache.get("__global__", [])

    # 从section pool中筛选
    for ans in section_pool:
        if ans != ca and ans not in candidates:
            candidates.append(ans)
    random.shuffle(candidates)

    # 如果不够，从global补充
    if len(candidates) < count:
        for ans in global_pool:
            if ans != ca and ans not in candidates:
                candidates.append(ans)
            if len(candidates) >= count * 3:  # 多收集一些再随机
                break

    # 随机选取
    selected = random.sample(candidates, min(count, len(candidates))) if candidates else []
    return selected


def _generate_options(correct_answer: str, question_type: str, section: str = "") -> list:
    """为题目生成选项"""
    if question_type == "单选":
        # 生成4个选项（1正确 + 3干扰）
        distractors = _generate_distractors(correct_answer, section, 3)
        options = [correct_answer.strip()] + distractors
        random.shuffle(options)
        return options
    elif question_type == "判断":
        return ["正确", "错误"]
    elif question_type == "多选":
        # 暂不生成多选选项
        return []
    else:
        return []


def _generate_analysis(question: str, answer: str, knowledge_category: str, difficulty: str, qtype: str = "") -> str:
    """生成简单的题目解析"""
    if qtype == "填空":
        return f"本题考察{knowledge_category}知识点。正确答案应填入: {answer}。建议复习{knowledge_category}相关内容，加深对关键概念的记忆。"
    elif qtype == "单选":
        return f"本题考察{knowledge_category}知识点。正确答案: {answer}。建议复习{knowledge_category}相关内容，理解各选项之间的区别。"
    return f"本题考察{knowledge_category}知识点。正确答案: {answer}。建议复习{knowledge_category}相关内容，深入理解相关概念和原理。"


def _clean_question_text(question: str, qtype: str) -> str:
    """清理题目文本"""
    q = question.strip()
    # 对于填空和选择题，将 ____ 替换为更友好的占位符
    if qtype in ("填空", "单选"):
        q = re.sub(r'_+', '（  ）', q)
    return q


def select_questions(
    count: int = 10,
    stage: str = "入门",
    focus_knowledge: Optional[list] = None,
    avoid_topics: Optional[list] = None
) -> list:
    """
    从题库中选题

    Args:
        count: 题目数量
        stage: 学习阶段（入门/进阶/高阶），影响难度配比
        focus_knowledge: 重点关注的知识分类
        avoid_topics: 需要规避的section主题

    Returns:
        格式化后的题目列表
    """
    bank = load_question_bank()
    if not bank:
        return []

    # 难度配比
    if stage == "入门":
        difficulty_ratio = {"easy": 0.55, "medium": 0.35, "hard": 0.10}
    elif stage == "进阶":
        difficulty_ratio = {"easy": 0.25, "medium": 0.45, "hard": 0.30}
    else:  # 高阶
        difficulty_ratio = {"easy": 0.10, "medium": 0.40, "hard": 0.50}

    # 按难度分组
    by_difficulty = {"easy": [], "medium": [], "hard": []}
    for q in bank:
        diff = q.get("difficulty", "medium")
        if diff in by_difficulty:
            by_difficulty[diff].append(q)

    # 如果关注特定知识点，优先筛选
    if focus_knowledge:
        for diff in by_difficulty:
            filtered = []
            for q in by_difficulty[diff]:
                section = q.get("section", "")
                category = _infer_knowledge_category(section)
                if category in focus_knowledge:
                    filtered.append(q)
            if filtered:
                by_difficulty[diff] = filtered

    # 规避主题
    if avoid_topics:
        for diff in by_difficulty:
            by_difficulty[diff] = [
                q for q in by_difficulty[diff]
                if not any(t.lower() in q.get("section", "").lower() for t in avoid_topics)
            ]

    # 题型配比：入门阶段更多填空/选择题，高阶更多简答
    if stage == "入门":
        type_ratio = {"填空": 0.30, "单选": 0.35, "简答": 0.35}
    elif stage == "进阶":
        type_ratio = {"填空": 0.20, "单选": 0.25, "简答": 0.55}
    else:
        type_ratio = {"填空": 0.10, "单选": 0.15, "简答": 0.75}

    # 先按题型对bank分组
    by_type = {"填空": [], "单选": [], "简答": []}
    for q in bank:
        qtype = _map_question_type(q.get("type", "definition"))
        if qtype in by_type:
            by_type[qtype].append(q)

    # 对各题型的题目按难度筛选
    selected = []
    for qtype, type_count_ratio in type_ratio.items():
        type_needed = int(count * type_count_ratio)
        type_pool = list(by_type[qtype])  # copy

        # 从type_pool中按难度比例选
        for diff, ratio in difficulty_ratio.items():
            needed = int(type_needed * ratio)
            pool = [q for q in type_pool if q.get("difficulty", "medium") == diff]
            if pool:
                sample_size = min(needed, len(pool))
                sampled = random.sample(pool, sample_size)
                selected.extend(sampled)

    # 如果数量不够，从所有剩余题目补充
    if len(selected) < count:
        used_questions = {q.get("question", "") for q in selected}
        remaining = [q for q in bank if q.get("question", "") not in used_questions]
        additional = random.sample(remaining, min(count - len(selected), len(remaining)))
        selected.extend(additional)

    # 限制数量并打乱
    selected = selected[:count]
    random.shuffle(selected)

    # 格式化为测评题目格式
    formatted = []
    for i, q in enumerate(selected):
        original_type = q.get("type", "definition")
        question_type = _map_question_type(original_type)
        section = q.get("section", "未知章节")
        answer = q.get("answer", "请参考教材相关章节")
        difficulty_label = _map_difficulty(q.get("difficulty", "medium"))
        clean_question = _clean_question_text(q.get("question", ""), question_type)
        knowledge_category = _infer_knowledge_category(section)

        # 优先使用题库JSON中预定义的精选选项，否则自动生成干扰项
        pre_defined_options = q.get("options", [])
        if pre_defined_options and question_type == "单选":
            # 确保正确答案在选项中，且选项顺序随机
            raw_options = list(pre_defined_options)
            if answer.strip() not in [o.strip() for o in raw_options]:
                raw_options.append(answer.strip())
            random.shuffle(raw_options)
            final_options = raw_options
        else:
            final_options = _generate_options(answer, question_type, section)

        item = {
            "question_id": f"q_{uuid.uuid4().hex[:8]}",
            "question": clean_question,
            "options": final_options,
            "question_type": question_type,
            "answer": answer.strip(),
            "analysis": _generate_analysis(
                q.get("question", ""), answer, knowledge_category, difficulty_label, question_type
            ),
            "knowledge_tag": knowledge_category,
            "knowledge_category": knowledge_category,
            "difficulty": difficulty_label,
            "original_type": original_type
        }
        formatted.append(item)

    return formatted


def get_bank_stats() -> dict:
    """获取题库统计信息"""
    bank = load_question_bank()
    if not bank:
        return {"total": 0}

    difficulties = {"easy": 0, "medium": 0, "hard": 0}
    types = {}
    for q in bank:
        diff = q.get("difficulty", "medium")
        difficulties[diff] = difficulties.get(diff, 0) + 1
        qtype = q.get("type", "unknown")
        types[qtype] = types.get(qtype, 0) + 1

    # 映射后的题型分布
    mapped_types = {}
    for q in bank:
        mtype = _map_question_type(q.get("type", "unknown"))
        mapped_types[mtype] = mapped_types.get(mtype, 0) + 1

    return {
        "total": len(bank),
        "difficulty_distribution": difficulties,
        "type_distribution": types,
        "mapped_type_distribution": mapped_types
    }


def reload_bank():
    """强制重新加载题库"""
    global _question_bank_cache, _distractor_pool_cache
    _question_bank_cache = None
    _distractor_pool_cache = None
    return load_question_bank()
