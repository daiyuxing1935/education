"""智能答疑路由"""
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from auth import get_current_user
from schemas import APIResponse, QARequest
from services import qa_service
from services.ai_service import stream_llm, _get_user_llm_config

router = APIRouter()

def _require_llm_config(user_id: int):
    """检查用户是否已配置LLM，未配置则抛出400错误"""
    config = _get_user_llm_config(user_id)
    if not config or not config.get("api_key"):
        raise HTTPException(
            status_code=400,
            detail="请先在「个人中心 → AI大模型配置」中设置您的API Key、接口地址和模型名称"
        )

@router.post("/ask", response_model=APIResponse)
async def ask_question(req: QARequest, current_user: dict = Depends(get_current_user)):
    """提交问题获取AI答疑"""
    _require_llm_config(current_user["id"])
    result = await qa_service.answer_question(
        user_id=current_user["id"],
        question=req.question,
        question_type=req.question_type,
        explanation_level=req.explanation_level,
        context=req.context
    )
    return APIResponse(data=result)

@router.post("/ask/stream")
async def ask_question_stream(req: QARequest, current_user: dict = Depends(get_current_user)):
    """流式AI答疑，返回SSE格式"""
    _require_llm_config(current_user["id"])

    # 构建system prompt
    system_prompt = """你是AI智能体学科的专属辅导老师，专注于以下领域：
- 智能体基础概念：AI智能体定义、特征、分类、与大模型区别
- 大模型基座原理：LLM上下文窗口、参数能力、推理机制
- 提示词工程：零样本/少样本提示、思维链、角色提示、Prompt优化
- 智能体框架开发：Agent运行机制、工具调用、记忆模块、规划模块
- 智能体算法逻辑：自主决策、反思迭代、任务拆解、推理链路
- 多智能体应用：多Agent协作、分工机制、场景落地

回答必须专业、准确、贴合AI智能体学科，不可泛化到其他领域。"""

    # 选择Prompt模板
    if req.explanation_level == "beginner":
        from services.ai_service import QA_BEGINNER_PROMPT as prompt_template
    elif req.explanation_level == "advanced":
        from services.ai_service import QA_ADVANCED_PROMPT as prompt_template
    else:
        from services.ai_service import QA_STANDARD_PROMPT as prompt_template

    prompt = prompt_template.format(
        question=req.question,
        question_type=req.question_type,
        context=req.context or "无额外上下文"
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt}
    ]

    return StreamingResponse(
        stream_llm(current_user["id"], messages, temperature=0.7, max_tokens=4096),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no"
        }
    )

@router.get("/history", response_model=APIResponse)
async def get_history(page: int = 1, page_size: int = 20, current_user: dict = Depends(get_current_user)):
    """获取问答历史"""
    result = await qa_service.get_qa_history(current_user["id"], page, page_size)
    return APIResponse(data=result)
