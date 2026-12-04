"""核心数据结构定义。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Review:
    """一条评论及其上下文。各专家智能体按需取用字段。"""

    text: str
    rating: float | None = None        # 1~5 星评分
    user_id: str | None = None
    product_id: str | None = None
    timestamp: float | None = None     # Unix 时间戳（用于时序智能体）
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise TypeError("Review.text 必须是字符串")
