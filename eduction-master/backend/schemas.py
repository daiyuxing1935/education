"""Pydantic请求/响应模型"""
from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime

# ===== Auth =====
class UserRegister(BaseModel):
    username: str = Field(..., min_length=3, max_length=50)
    password: str = Field(..., min_length=6)
    nickname: Optional[str] = ""
    grade: Optional[str] = ""
    learning_stage: Optional[str] = "入门"
    learning_goal: Optional[str] = ""

class UserLogin(BaseModel):
    username: str
    password: str

class UserUpdate(BaseModel):
    nickname: Optional[str] = None
    grade: Optional[str] = None
    learning_stage: Optional[str] = None
    learning_goal: Optional[str] = None

class UserResponse(BaseModel):
    id: int
    username: str
    nickname: str
    grade: str
    learning_stage: str
    learning_goal: str
    avatar: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse

# ===== Diagnosis =====
class QuizGenerateRequest(BaseModel):
    stage: str = "入门"
    count: int = Field(default=10, ge=1, le=50)
    focus_knowledge: Optional[List[str]] = None
    use_timer: bool = False
    timer_minutes: int = Field(default=30, ge=1, le=180)

class QuizAnswer(BaseModel):
    question_id: str
    user_answer: str

class QuizSubmitRequest(BaseModel):
    session_id: int
    answers: List[QuizAnswer]

class QuizQuestion(BaseModel):
    question_id: str
    question: str
    options: Optional[List[str]] = None
    question_type: str
    difficulty: str
    knowledge_tag: str

class QuizReport(BaseModel):
    score: float
    total: int
    correct_rate: float
    knowledge_analysis: Dict[str, Any]
    weak_points: List[str]
    strong_points: List[str]
    suggestions: List[str]

# ===== Q&A =====
class QARequest(BaseModel):
    question: str
    question_type: str = "text"  # text, code, algorithm
    explanation_level: str = "standard"  # beginner, standard, advanced
    context: Optional[str] = ""

class QAResponse(BaseModel):
    id: int
    question: str
    answer: str
    knowledge_tags: str
    created_at: str

# ===== Learning Path =====
class LearningPathGenerateRequest(BaseModel):
    goal: str = ""
    timeline: str = ""
    learning_depth: str = Field(default="标准")  # 基础/标准/深入
    diagnostic_session_id: Optional[int] = None

class DiagnosticTestRequest(BaseModel):
    goal: str = ""
    count: int = Field(default=10, ge=5, le=30)

class TaskUpdate(BaseModel):
    completed: int = 1

class TaskQuizRequest(BaseModel):
    task_day: int = Field(..., ge=1)
    count: int = Field(default=10, ge=1, le=50)

class CodeExecuteRequest(BaseModel):
    task_day: int = Field(..., ge=1)
    code: str = Field(..., min_length=1)

# ===== Stats =====
class StatsResponse(BaseModel):
    total_study_duration: int
    total_questions: int
    avg_correct_rate: float
    knowledge_mastery: Dict[str, float]
    weekly_stats: List[Dict[str, Any]]
    recent_records: List[Dict[str, Any]]

# ===== LLM Config =====
class LLMConfigRequest(BaseModel):
    provider: Optional[str] = "openai"
    api_key: Optional[str] = ""
    base_url: Optional[str] = "https://api.openai.com"
    model_name: Optional[str] = "gpt-4o"
    temperature: Optional[float] = 0.7
    max_tokens: Optional[int] = 4096

class LLMConfigResponse(BaseModel):
    provider: str = "openai"
    api_key: str = ""  # masked: "sk-a...b1f2"
    base_url: str = "https://api.openai.com"
    model_name: str = "gpt-4o"
    temperature: float = 0.7
    max_tokens: int = 4096
    is_configured: bool = False  # whether user has set a custom config

# ===== Common =====
class APIResponse(BaseModel):
    code: int = 200
    message: str = "success"
    data: Any = None
