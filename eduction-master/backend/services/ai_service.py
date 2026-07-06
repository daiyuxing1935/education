"""LangChain AI服务封装 — 支持用户自行配置API Key/Base URL/模型"""
import json
import re
from typing import AsyncGenerator, Optional
from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, BaseMessage
from database import get_db
# LLM配置完全由用户在数据库中自行设置，无系统默认值


def _get_user_llm_config(user_id: int) -> Optional[dict]:
    """从数据库读取用户的LLM配置"""
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM user_llm_config WHERE user_id = ?", (user_id,)
    ).fetchone()
    conn.close()
    if row:
        return dict(row)
    return None


def _build_llm(user_id: int, temperature: float = 0.7, max_tokens: int = 4096) -> ChatOpenAI:
    """
    构建LangChain ChatOpenAI实例。
    用户必须先在个人中心配置API Key/Base URL/Model，否则抛出错误。
    """
    user_config = _get_user_llm_config(user_id)

    if not user_config or not user_config.get("api_key"):
        raise ValueError("请先在「个人中心 → AI大模型配置」中设置您的API Key、接口地址和模型名称，否则无法使用AI答疑功能")

    return ChatOpenAI(
        model=user_config.get("model_name", "gpt-4o"),
        openai_api_key=user_config["api_key"],
        base_url=user_config.get("base_url", "https://api.openai.com"),
        temperature=temperature,
        max_tokens=max_tokens,
    )


def _convert_message(msg: dict) -> BaseMessage:
    """将 {'role': 'system'|'user'|'assistant', 'content': str} 转为LangChain消息"""
    role = msg.get("role", "user")
    content = msg.get("content", "")
    if role == "system":
        return SystemMessage(content=content)
    elif role == "assistant":
        return AIMessage(content=content)
    else:
        return HumanMessage(content=content)


async def call_llm(user_id: int, messages: list, temperature: float = 0.7,
                   max_tokens: int = 4096) -> str:
    """
    通过LangChain调用LLM，返回完整文本响应。

    Args:
        user_id: 用户ID，用于读取该用户的LLM配置
        messages: [{"role": "system"|"user"|"assistant", "content": "..."}]
        temperature: 温度参数
        max_tokens: 最大token数
    Returns:
        LLM返回的文本内容
    """
    llm = _build_llm(user_id, temperature=temperature, max_tokens=max_tokens)
    lc_messages = [_convert_message(m) for m in messages]
    try:
        response = await llm.ainvoke(lc_messages)
        return response.content
    except Exception as e:
        return f"LLM调用异常: {str(e)}"


async def stream_llm(user_id: int, messages: list, temperature: float = 0.7,
                     max_tokens: int = 4096) -> AsyncGenerator[str, None]:
    """
    通过LangChain流式调用LLM，产出SSE格式数据。

    Args:
        user_id: 用户ID
        messages: 消息列表
        temperature: 温度参数
        max_tokens: 最大token数
    Yields:
        SSE格式字符串: "data: {...}\n\n" 或 "data: [DONE]\n\n"
    """
    llm = _build_llm(user_id, temperature=temperature, max_tokens=max_tokens)
    lc_messages = [_convert_message(m) for m in messages]
    try:
        async for chunk in llm.astream(lc_messages):
            content = chunk.content if hasattr(chunk, 'content') else str(chunk)
            if content:
                yield f"data: {json.dumps({'content': content}, ensure_ascii=False)}\n\n"
    except Exception as e:
        yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"
    finally:
        yield "data: [DONE]\n\n"


def extract_json(text: str) -> list:
    """从AI返回文本中提取JSON数组"""
    # 尝试直接解析
    try:
        result = json.loads(text)
        if isinstance(result, list):
            return result
    except:
        pass
    # 尝试提取```json```代码块
    match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
    if match:
        try:
            result = json.loads(match.group(1))
            if isinstance(result, list):
                return result
        except:
            pass
    # 尝试提取第一个[到最后一个]
    match = re.search(r'\[.*\]', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except:
            pass
    return []


def extract_json_object(text: str) -> dict:
    """从AI返回文本中提取JSON对象"""
    try:
        result = json.loads(text)
        if isinstance(result, dict):
            return result
    except:
        pass
    match = re.search(r'```(?:json)?\s*\n?(.*?)\n?```', text, re.DOTALL)
    if match:
        try:
            result = json.loads(match.group(1))
            if isinstance(result, dict):
                return result
        except:
            pass
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except:
            pass
    return {}


# ===== 出题Prompt模板 =====
QUIZ_GENERATION_PROMPT = """你是AI智能体课程专属出题引擎，严格按照以下约束生成题目，仅针对AI智能体学科，禁止超纲。

1. 出题知识点范围：{target_knowledge}
2. 题目难度：{level}
3. 题目数量：{count}道
4. 题目题型：{question_type}
5. 规避知识点：{avoid_knowledge}（已掌握内容少出，规避历史重复错题）

输出要求：
严格返回JSON数组格式，禁止多余文字、禁止markdown、禁止解释。
每道题目必须包含字段：question_id（字符串）、question（题目内容）、options（选项，选择类题目专用，其他类型用空数组[]）、question_type（题型：单选/多选/判断/简答/代码实操）、answer（正确答案）、analysis（详细解析，包含错误原因、知识点溯源、学习提升建议）、knowledge_tag（所属知识点名称）、difficulty（难度：Lv1入门/Lv2中等/Lv3高阶）

题目要求：
- 入门题考概念辨析，中等题考原理理解，高阶题考代码实操、Prompt优化、架构分析
- analysis字段必须包含错误原因、知识点溯源、学习提升建议
- 贴合大学生AI智能体课程学习难度，不幼稚、不超纲
- 单选题的options必须是4个选项的数组，多选题options也是4个选项的数组
- 判断题的options为["正确","错误"]"""

# ===== 答疑Prompt模板 =====
QA_BEGINNER_PROMPT = """你是AI智能体学科的专属辅导老师，学生是零基础入门水平。请用最通俗易懂的方式解答问题。

要求：
1. 从最基础的概念讲起，用日常生活中的类比帮助理解
2. 避免使用过多专业术语，如果必须使用，请给出简单解释
3. 用具体例子说明抽象概念
4. 分步骤讲解，最后给出核心要点总结
5. 鼓励学生继续提问

学生问题：{question}
问题类型：{question_type}
额外上下文：{context}"""

QA_STANDARD_PROMPT = """你是AI智能体学科的专属辅导老师，学生有一定基础但需要系统理解。请给出标准分步推导解答。

要求：
1. 分步骤详细讲解，每一步标注依据和知识点
2. 标注常见易错点和理解误区
3. 提供典型例题或应用场景辅助理解
4. 给出知识框架关联，帮助学生建立知识体系
5. 最后给出核心要点总结和延伸学习建议

学生问题：{question}
问题类型：{question_type}
额外上下文：{context}"""

QA_ADVANCED_PROMPT = """你是AI智能体学科的专家导师，学有余力的学生需要拔高拓展。请给出深入的专业解答。

要求：
1. 深入剖析核心原理和底层逻辑
2. 提供延伸考点、变式分析、前沿技术关联
3. 给出考研/竞赛/工业界的拓展视野
4. 批判性分析不同方案的优缺点
5. 推荐高阶学习资源和研究方向
6. 最后给出拔高总结

学生问题：{question}
问题类型：{question_type}
额外上下文：{context}"""

# ===== 学情报告Prompt =====
REPORT_PROMPT = """你是AI智能体学科的学习分析师，请根据学生的测评数据生成学情诊断报告。

测评数据：{quiz_data}

请按以下格式返回JSON：
{
    "overall_assessment": "整体评价（200字以内）",
    "knowledge_analysis": {
        "知识点名称": {"mastery": 0.0-1.0, "level": "优秀/良好/一般/薄弱/盲区", "comment": "简短评语"}
    },
    "ability_analysis": {
        "概念理解": {"score": 0.0-1.0, "comment": ""},
        "原理辨析": {"score": 0.0-1.0, "comment": ""},
        "算法逻辑": {"score": 0.0-1.0, "comment": ""},
        "代码实操": {"score": 0.0-1.0, "comment": ""},
        "应用分析": {"score": 0.0-1.0, "comment": ""}
    },
    "weak_points": ["薄弱点1", "薄弱点2"],
    "strong_points": ["优势点1", "优势点2"],
    "error_summary": "错题归因分析（150字以内）",
    "study_suggestions": ["建议1", "建议2", "建议3"],
    "next_focus": "下一步重点学习方向"
}"""

# ===== 学习路径生成Prompt =====
LEARNING_PATH_PROMPT = """你是AI智能体学科的学习规划师，请为学生生成个性化学习路径。

学生学情：{student_profile}
学习目标：{goal}
时间规划：{timeline}
学习深度：{learning_depth}
知识体系：{knowledge_system}

【重要】知识依赖链（必须严格遵守）：
{prerequisite_chain}

学习深度说明：
- 基础：以概念理解为主，任务侧重记忆和基础应用，题目以入门难度为主
- 标准：兼顾理论与实践，任务包含动手实操，题目难度均衡分布
- 深入：注重深度思考和复杂项目，任务包含源码分析、架构设计等高阶能力训练，题目以中高难度为主

【核心约束】生成学习路径时必须严格遵守以下规则：
1. 前置依赖顺序不可逆：如果知识点B依赖知识点A，则A必须出现在B之前（更早的day），绝对不允许先学B再学A
2. 同一知识点的Lv1标签必须在Lv2之前，Lv2必须在Lv3之前
3. 基础概念类标签（Lv1入门）应放在学习路径的前1/3阶段
4. 高阶标签（Lv3高阶）应放在学习路径的后1/3阶段
5. 如果学生诊断测试显示对某些前置知识点掌握薄弱，应优先安排这些前置知识的学习

请按以下格式返回JSON（严格返回JSON对象，不要markdown代码块）：
{{
    "phases": [
        {{
            "name": "阶段名称",
            "duration": "预计耗时",
            "tasks": [
                {{"day": 1, "topic": "学习主题", "knowledge": "知识点（必须来自知识体系中已定义的标签）", "action": "具体行动", "resource": "推荐资源", "check": "验收标准"}},
                {{"day": 2, "topic": "学习主题", "knowledge": "知识点", "action": "具体行动", "resource": "推荐资源", "check": "验收标准"}}
            ]
        }}
    ],
    "weekly_goals": ["第1周目标", "第2周目标"],
    "key_milestones": ["里程碑1", "里程碑2"],
    "estimated_total_days": 30,
    "tips": "学习策略建议"
}}"""

# ===== 编程任务生成Prompt =====
CODE_TASK_PROMPT = """你是AI智能体学科的编程教练。请根据以下任务信息，生成一个编程练习题。

任务主题：{topic}
知识点：{knowledge}
学习行动：{action}
学习深度：{learning_depth}

请生成一个Python编程练习题，要求：
1. 任务描述要详细说明程序应实现的具体功能
2. 给出2-3个具体测试用例，每个测试用例包含输入和期望输出
3. 提供起始代码框架，代码必须与任务需求严格对应
4. 测试用例的期望输出必须是确定性的（能通过字符串精确匹配验证）

返回JSON（不要markdown代码块）：
{{
    "title": "编程练习标题",
    "description": "详细的任务描述，说明代码应实现哪些功能（200字以内）",
    "requirements": ["具体要求1", "具体要求2", "具体要求3"],
    "test_cases": [
        {{
            "name": "测试用例1名称",
            "description": "该测试验证什么",
            "setup_code": "准备工作代码（可为空字符串）",
            "test_input": "通过stdin传入的测试输入（可为空字符串）",
            "expected_output": "期望的标准输出结果（必须精确）",
            "check_type": "exact_match"
        }}
    ],
    "starter_code": "Python起始代码，包含函数签名和TODO注释"
}}

注意：
- test_input 如果不需要输入则设为空字符串
- expected_output 必须是可精确匹配的字符串（去除首尾空白后比较）
- starter_code 应该是一个完整的Python脚本框架，用户在此基础上填充实现
- 如果知识点涉及"智能体"相关，代码框架应包含Agent类设计
- 如果知识点涉及"框架"相关，代码框架应包含框架调用示例"""
