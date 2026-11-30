"""运行时的单一校验入口。

当前实现只是 `product/plan_rules.py` 的薄包装；后续按
`docs/ARCHITECTURE_REVIEW.md` 把规则搬进约束引擎后，workflow 不需要再改调用点。
"""

from __future__ import annotations

from typing import Any

from product.plan_rules import validate_plan


def validate_runtime(days: Any, evidence: list[dict[str, Any]],
                     constraints: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """校验模型排期，返回问题列表；空列表表示可以直接执行。"""
    return validate_plan(days, evidence, constraints)
