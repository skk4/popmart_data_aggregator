"""
微观状态管理器 — 用于自动轮换超额废弃的 API Key
"""
import logging
from typing import List, Optional

from backend.config import SERPAPI_API_KEYS, APIFY_API_TOKENS

logger = logging.getLogger(__name__)

class KeyManager:
    def __init__(self, keys: List[str], service_name: str):
        self.service_name = service_name
        
        # 维护一个干净的状态数组
        self.available_keys = [k for k in keys if k]
        self.exhausted_keys = []
        
        logger.info(f"[{self.service_name} KeyManager] 引擎启动，共计载入 {len(self.available_keys)} 个初始 Tokens。")

    def get_current_key(self) -> Optional[str]:
        """获取当前第一个活着的 Key"""
        if self.available_keys:
            return self.available_keys[0]
        return None

    def mark_exhausted(self, key_to_burn: str):
        """当遭遇明确的高频封锁（429）或配额耗尽报错时，剔除当前 Key 并顺位下移"""
        if key_to_burn in self.available_keys:
            self.available_keys.remove(key_to_burn)
            self.exhausted_keys.append(key_to_burn)
            logger.warning(
                f"[{self.service_name} KeyManager] 密钥 [{key_to_burn[:6]}***] 被标记为耗尽/阻断！"
                f"当前弹匣残余: {len(self.available_keys)} 发。"
            )

    def is_all_exhausted(self) -> bool:
        return len(self.available_keys) == 0


# 全局单例
serpapi_manager = KeyManager(SERPAPI_API_KEYS, "SerpApi")
apify_manager = KeyManager(APIFY_API_TOKENS, "Apify")
