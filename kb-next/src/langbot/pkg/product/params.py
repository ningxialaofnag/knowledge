"""产品接口参数的严格类型转换。"""
from __future__ import annotations

from typing import Any


def coerce_bool(value: Any, *, field: str = "布尔值") -> bool:
    """只接受真正的 bool，或明确的字符串 "true"/"false"。

    A-27：不能再用 bool("false") 这类隐式转换，否则字符串形式的关闭开关
    会被当成 True。其他类型和非法字符串一律抛 ValueError，由接口返回 400。
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip().lower()
        if text == "true":
            return True
        if text == "false":
            return False
    raise ValueError(f"{field} 必须是布尔值 true/false")
