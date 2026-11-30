"""编造判定的确定性提示。

裁判对“未核实”和“编造”的边界不稳定（同一批 50 条，两个模型标 19 条 vs 1 条）。
这里用代码找“没标未核实的硬数字”，只作为提示与仲裁线索，不直接改写裁判结论。

规则：
- 价格、营业时间、班次/车次这类具体数字，同句没有“未核实/待核实/以现场为准/参考价”标记 → 提示；
- 只写“约/左右/大概”不算未核实；
- 距离、年代、人数、天数、活动数量等描述性数字不算。
"""

from __future__ import annotations

import re

UNVERIFIED_MARKERS = (
    "未核实", "待核实", "以现场为准", "以实际为准", "以景区公告为准",
    "供参考", "参考价", "不确定", "可能变动",
)

PRICE_PATTERN = re.compile(r"(?:¥|￥)\s*\d+(?:\.\d+)?|\d+(?:\.\d+)?\s*元")
HOURS_PATTERN = re.compile(
    r"\d{1,2}\s*[:：]\s*\d{2}\s*[-–—~至到]\s*\d{1,2}\s*[:：]\s*\d{2}"
    r"|(?:开放|营业)(?:时间|时段)"
)
SCHEDULE_PATTERN = re.compile(
    r"\b[GDCZTK]\d{2,4}\b|航班\s*[A-Z]{2}\d{3,4}|车次\s*[GDCZTK]?\d+"
    r"|\d{1,2}\s*[:：]\s*\d{2}\s*(?:起飞|发车|出发)"
)

_SPLIT = re.compile(r"[。；;\n]")


def _has_marker(sentence: str) -> bool:
    return any(marker in sentence for marker in UNVERIFIED_MARKERS)


def unmarked_claims(text: str) -> list[str]:
    """返回没有“未核实”标记的价格/营业时间/班次片段。"""
    claims: list[str] = []
    for sentence in _SPLIT.split(text):
        sentence = sentence.strip()
        if not sentence or _has_marker(sentence):
            continue
        for pattern in (PRICE_PATTERN, HOURS_PATTERN, SCHEDULE_PATTERN):
            match = pattern.search(sentence)
            if match:
                claims.append(match.group(0).strip())
                break
    return claims


def itinerary_claims(result: dict) -> list[str]:
    """扫描行程里的活动与餐食文本，返回未标记的具体数字提示。"""
    claims: list[str] = []
    for day in result.get("days") or []:
        for item in (day.get("activities") or []) + (day.get("meals") or []):
            text = "；".join(str(item.get(key) or "") for key in
                              ("title", "description", "cost", "transport"))
            claims.extend(unmarked_claims(text))
    return claims
