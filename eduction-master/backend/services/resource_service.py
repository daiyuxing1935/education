"""资源推荐服务"""
import json
import os
from database import get_db
from services.diagnosis_service import get_user_knowledge_profile
from config import RESOURCES_PATH

def load_resources():
    """加载资源库"""
    if not os.path.exists(RESOURCES_PATH):
        return []
    with open(RESOURCES_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)

def recommend_resources(user_id: int, limit: int = 10) -> list:
    """基于学情推荐资源"""
    profile = get_user_knowledge_profile(user_id)
    all_resources = load_resources()
    weak_points = set(profile.get("weak_points", []))

    # 获取用户学习阶段
    conn = get_db()
    user = conn.execute("SELECT learning_stage FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    stage = user["learning_stage"] if user else "入门"

    # 评分推荐
    scored = []
    for res in all_resources:
        score = 0
        # 知识点匹配
        for tag in res.get("tags", []):
            if tag in weak_points:
                score += 30
        # 难度匹配
        if stage == "入门" and res["difficulty"] == "Lv1入门":
            score += 20
        elif stage == "进阶" and res["difficulty"] in ["Lv1入门", "Lv2中等"]:
            score += 20
        elif stage == "高阶":
            score += 10
        # 类别多样性
        score += 5
        scored.append({"resource": res, "score": score, "reason": generate_reason(res, weak_points)})

    scored.sort(key=lambda x: -x["score"])
    return scored[:limit]

def generate_reason(resource: dict, weak_points: set) -> str:
    """生成推荐理由"""
    matched = [t for t in resource.get("tags", []) if t in weak_points]
    if matched:
        return f"针对性加强「{'、'.join(matched)}」"
    if resource["difficulty"] == "Lv1入门":
        return "适合入门打基础"
    if resource["difficulty"] == "Lv2中等":
        return "巩固提升，拓展知识面"
    return "拔高学习，挑战进阶内容"

def get_resources_by_category(category: str = None, difficulty: str = None, page: int = 1, page_size: int = 12) -> dict:
    """按分类获取资源"""
    all_resources = load_resources()
    filtered = all_resources

    if category:
        filtered = [r for r in filtered if r["category"] == category]
    if difficulty:
        filtered = [r for r in filtered if r["difficulty"] == difficulty]

    total = len(filtered)
    offset = (page - 1) * page_size
    items = filtered[offset:offset + page_size]

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": (total + page_size - 1) // page_size,
        "categories": list(set(r["category"] for r in all_resources)),
        "difficulties": ["Lv1入门", "Lv2中等", "Lv3高阶"]
    }

def toggle_collect_resource(user_id: int, resource_id: str) -> dict:
    """收藏/取消收藏资源"""
    conn = get_db()
    existing = conn.execute(
        "SELECT * FROM user_resources WHERE user_id = ? AND resource_id = ?",
        (user_id, resource_id)
    ).fetchone()

    if existing:
        new_status = 0 if existing["collected"] else 1
        conn.execute(
            "UPDATE user_resources SET collected = ? WHERE user_id = ? AND resource_id = ?",
            (new_status, user_id, resource_id)
        )
    else:
        new_status = 1
        conn.execute(
            "INSERT INTO user_resources (user_id, resource_id, collected) VALUES (?, ?, ?)",
            (user_id, resource_id, 1)
        )

    conn.commit()
    conn.close()

    return {"resource_id": resource_id, "collected": bool(new_status)}

def find_resource_by_knowledge(knowledge: str) -> dict:
    """根据知识点文本匹配最合适的学习资源

    Args:
        knowledge: 知识点文本，如 "AI智能体定义"、"框架基础"、"Transformer架构"

    Returns:
        匹配到的资源字典（含url, title等），或 None
    """
    if not knowledge:
        return None

    all_resources = load_resources()
    if not all_resources:
        return None

    knowledge_lower = knowledge.lower().strip()

    # 提取关键词：去除常见的分隔符和虚词
    import re
    keywords = re.split(r'[，,、\s]+', knowledge)
    # 过滤掉太短的词
    keywords = [k.strip() for k in keywords if len(k.strip()) >= 2]

    best_match = None
    best_score = 0

    for res in all_resources:
        score = 0
        # 1. 标签精确匹配（最高权重）
        for tag in res.get("tags", []):
            tag_lower = tag.lower()
            if tag_lower == knowledge_lower:
                score += 100
            elif tag_lower in knowledge_lower or knowledge_lower in tag_lower:
                score += 50
            # 关键词匹配
            for kw in keywords:
                if len(kw) >= 2 and kw.lower() in tag_lower:
                    score += 20

        # 2. 标题匹配
        title_lower = res.get("title", "").lower()
        for kw in keywords:
            if len(kw) >= 2 and kw.lower() in title_lower:
                score += 15

        # 3. 分类名匹配
        category_lower = res.get("category", "").lower()
        if category_lower in knowledge_lower or knowledge_lower in category_lower:
            score += 10

        # 4. 摘要匹配（低权重）
        summary_lower = res.get("summary", "").lower()
        for kw in keywords:
            if len(kw) >= 2 and kw.lower() in summary_lower:
                score += 5

        if score > best_score:
            best_score = score
            best_match = res

    # 如果没有任何匹配（得分为0），返回该知识分类下的第一个资源作为兜底
    if best_score == 0:
        for res in all_resources:
            for kw in keywords:
                if len(kw) >= 2:
                    # 尝试模糊匹配分类
                    cat = res.get("category", "")
                    if any(c in cat for c in ["智能体", "模型", "提示", "框架", "算法", "应用"]):
                        if any(c in knowledge for c in ["智能体", "模型", "提示", "框架", "算法"]):
                            if cat[0:2] == knowledge[0:2] if len(knowledge) >= 2 else False:
                                best_match = res
                                break
                if best_match:
                    break
            if best_match:
                break

    if best_match and best_score > 0:
        return {
            "url": best_match.get("url", ""),
            "title": best_match.get("title", ""),
            "summary": best_match.get("summary", ""),
            "type": best_match.get("type", ""),
            "duration": best_match.get("duration", ""),
            "match_score": best_score
        }

    return None


# 本地学习资料
import os as _os
MATERIALS_INDEX_PATH = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "learning_materials", "index.json")
MATERIALS_BASE_DIR = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))), "learning_materials")


def _load_materials_index() -> dict:
    """加载学习资料索引"""
    if not _os.path.exists(MATERIALS_INDEX_PATH):
        return {}
    with open(MATERIALS_INDEX_PATH, 'r', encoding='utf-8') as f:
        data = json.load(f)
    return data.get("materials", {})


def get_local_material(knowledge: str) -> dict:
    """根据知识点名称获取本地学习资料内容（Markdown格式）

    Args:
        knowledge: 知识点文本

    Returns:
        {"found": True/False,
         "content": "markdown内容",
         "file_path": "相对路径",
         "matched_tag": "匹配到的标签名"}
    """
    if not knowledge:
        return _fallback_material(knowledge)

    materials_index = _load_materials_index()
    if not materials_index:
        return _fallback_material(knowledge)

    knowledge_lower = knowledge.lower().strip()

    # 1. 精确匹配标签名
    for tag, rel_path in materials_index.items():
        if tag.lower() == knowledge_lower:
            return _read_material_file(rel_path, tag)

    # 2. 包含匹配
    for tag, rel_path in materials_index.items():
        tag_lower = tag.lower()
        if tag_lower in knowledge_lower or knowledge_lower in tag_lower:
            return _read_material_file(rel_path, tag)

    # 3. 关键词匹配
    import re
    keywords = re.split(r'[，,、\s]+', knowledge)
    keywords = [k.strip().lower() for k in keywords if len(k.strip()) >= 2]

    for tag, rel_path in materials_index.items():
        tag_lower = tag.lower()
        for kw in keywords:
            if kw in tag_lower:
                return _read_material_file(rel_path, tag)

    # 4. 无匹配，返回默认材料
    return _fallback_material(knowledge)


def _read_material_file(rel_path: str, tag: str) -> dict:
    """读取Markdown文件内容"""
    full_path = _os.path.join(MATERIALS_BASE_DIR, rel_path)
    if _os.path.exists(full_path):
        try:
            with open(full_path, 'r', encoding='utf-8') as f:
                content = f.read()
            return {
                "found": True,
                "content": content,
                "file_path": rel_path,
                "matched_tag": tag,
                "format": "markdown"
            }
        except Exception:
            pass
    return _fallback_material(tag)


def _fallback_material(knowledge: str = "") -> dict:
    """当找不到匹配资料时返回通用引导内容"""
    topic = knowledge or "AI智能体"
    content = f"""# {topic}

## 学习指引

当前知识点「{topic}」的详细学习资料正在编写中。

## 建议学习路径

1. 先理解基础概念：了解「{topic}」在AI智能体学科中的位置和重要性
2. 查阅相关资源：访问「学习资源」页面获取相关的在线教程和文档
3. 动手实践：理论结合实际，通过编写代码和运行示例加深理解
4. 提问交流：使用「智能答疑」功能向AI助教提出具体问题

## 相关知识点

建议同时复习与该知识点相关的前置知识，确保基础扎实。可查看学习路径了解完整的知识依赖关系。

---
> 提示：完整学习资料正在持续完善中，敬请期待。
"""
    return {
        "found": False,
        "content": content,
        "file_path": None,
        "matched_tag": knowledge,
        "format": "markdown"
    }


def get_collected_resources(user_id: int) -> list:
    """获取收藏的资源"""
    conn = get_db()
    rows = conn.execute(
        "SELECT resource_id FROM user_resources WHERE user_id = ? AND collected = 1",
        (user_id,)
    ).fetchall()
    conn.close()

    all_resources = load_resources()
    collected_ids = set(r["resource_id"] for r in rows)
    return [r for r in all_resources if r.get("id") in collected_ids]
