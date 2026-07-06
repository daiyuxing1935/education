"""学情诊断路由"""
from fastapi import APIRouter, Depends, HTTPException
from auth import get_current_user
from schemas import APIResponse, QuizGenerateRequest, QuizSubmitRequest
from services import diagnosis_service

router = APIRouter()

@router.post("/quiz/generate", response_model=APIResponse)
async def generate_quiz(req: QuizGenerateRequest, current_user: dict = Depends(get_current_user)):
    """生成个性化测评题目（从题库中抽题）"""
    result = await diagnosis_service.generate_quiz(
        user_id=current_user["id"],
        stage=req.stage,
        count=req.count,
        focus_knowledge=req.focus_knowledge,
        use_timer=req.use_timer,
        timer_minutes=req.timer_minutes
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return APIResponse(data=result)

@router.post("/quiz/submit", response_model=APIResponse)
async def submit_quiz(req: QuizSubmitRequest, current_user: dict = Depends(get_current_user)):
    """提交测评答案"""
    answers = [{"question_id": a.question_id, "user_answer": a.user_answer} for a in req.answers]
    result = await diagnosis_service.submit_quiz(
        session_id=req.session_id,
        user_id=current_user["id"],
        answers=answers
    )
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return APIResponse(data=result)

@router.get("/quiz/history", response_model=APIResponse)
async def get_history(current_user: dict = Depends(get_current_user)):
    """获取测评历史"""
    history = await diagnosis_service.get_diagnosis_history(current_user["id"])
    return APIResponse(data=history)

@router.get("/quiz/report/{session_id}", response_model=APIResponse)
async def get_report(session_id: int, current_user: dict = Depends(get_current_user)):
    """获取测评报告"""
    report = await diagnosis_service.get_report(session_id, current_user["id"])
    if not report:
        raise HTTPException(status_code=404, detail="报告不存在")
    return APIResponse(data=report)

@router.get("/bank-stats", response_model=APIResponse)
async def get_bank_stats():
    """获取题库统计信息"""
    from services.question_bank_service import get_bank_stats
    stats = get_bank_stats()
    return APIResponse(data=stats)


@router.get("/profile", response_model=APIResponse)
async def get_knowledge_profile(current_user: dict = Depends(get_current_user)):
    """获取学情画像"""
    profile = diagnosis_service.get_user_knowledge_profile(current_user["id"])
    return APIResponse(data=profile)
