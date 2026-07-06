"""资源推送路由"""
from fastapi import APIRouter, Depends
from auth import get_current_user
from schemas import APIResponse
from services import resource_service

router = APIRouter()

@router.get("/recommend", response_model=APIResponse)
async def get_recommendations(current_user: dict = Depends(get_current_user)):
    """获取个性化推荐资源"""
    resources = resource_service.recommend_resources(current_user["id"])
    return APIResponse(data=resources)

@router.get("/list", response_model=APIResponse)
async def list_resources(category: str = None, difficulty: str = None, page: int = 1, page_size: int = 12):
    """获取资源列表"""
    result = resource_service.get_resources_by_category(category, difficulty, page, page_size)
    return APIResponse(data=result)

@router.post("/collect/{resource_id}", response_model=APIResponse)
async def collect_resource(resource_id: str, current_user: dict = Depends(get_current_user)):
    """收藏/取消收藏资源"""
    result = resource_service.toggle_collect_resource(current_user["id"], resource_id)
    return APIResponse(data=result)

@router.get("/collected", response_model=APIResponse)
async def get_collected(current_user: dict = Depends(get_current_user)):
    """获取收藏资源"""
    resources = resource_service.get_collected_resources(current_user["id"])
    return APIResponse(data=resources)
