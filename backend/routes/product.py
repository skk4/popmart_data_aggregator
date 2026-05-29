"""
产品发布日历 API 路由。
支持 CRUD 操作，数据存储在 JSON 文件中。
"""
import json
import uuid
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, HTTPException

from backend.config import DATA_DIR
from backend.models.schemas import ApiResponse, ProductEvent, ProductEventCreate

router = APIRouter(prefix="/api/products", tags=["Products"])

PRODUCTS_FILE = DATA_DIR / "products.json"


def _read_products() -> List[dict]:
    if not PRODUCTS_FILE.exists():
        return []
    with open(PRODUCTS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def _write_products(products: List[dict]):
    with open(PRODUCTS_FILE, "w", encoding="utf-8") as f:
        json.dump(products, f, ensure_ascii=False, indent=2)


@router.get("")
async def list_products(
    category: Optional[str] = None,
    ip_name: Optional[str] = None,
):
    """获取产品发布日历（可按分类/IP 筛选）。"""
    products = _read_products()
    if category:
        products = [p for p in products if p.get("category") == category]
    if ip_name:
        products = [p for p in products if p.get("ip_name") == ip_name]
    # 按日期倒序排序（最新的在前）
    products.sort(key=lambda x: x.get("date", ""), reverse=True)
    return ApiResponse(data=products, message=f"共 {len(products)} 个事件")


@router.post("")
async def create_product(event: ProductEventCreate):
    """新增产品发布事件。"""
    products = _read_products()
    new_event = event.model_dump()
    new_event["id"] = f"evt_{uuid.uuid4().hex[:8]}"
    new_event["date"] = str(new_event["date"])
    products.append(new_event)
    _write_products(products)
    return ApiResponse(data=new_event, message="创建成功")


@router.put("/{event_id}")
async def update_product(event_id: str, event: ProductEventCreate):
    """更新产品发布事件。"""
    products = _read_products()
    for i, p in enumerate(products):
        if p["id"] == event_id:
            updated = event.model_dump()
            updated["id"] = event_id
            updated["date"] = str(updated["date"])
            products[i] = updated
            _write_products(products)
            return ApiResponse(data=updated, message="更新成功")
    raise HTTPException(status_code=404, detail=f"事件 {event_id} 不存在")


@router.delete("/{event_id}")
async def delete_product(event_id: str):
    """删除产品发布事件。"""
    products = _read_products()
    new_products = [p for p in products if p["id"] != event_id]
    if len(new_products) == len(products):
        raise HTTPException(status_code=404, detail=f"事件 {event_id} 不存在")
    _write_products(new_products)
    return ApiResponse(message="删除成功")
