"""评测打分口径的唯一实现。

所有对外/内部数字都从这里取公式，报告只负责展示。改口径时同时改
`SCORE_VERSION`，旧 records 可用新版本离线重算。
"""

from typing import Any

SCORE_VERSION = "v3"

# 门槛检查：失败不直接判 0，但会封顶综合分（signal 口径）。
GATE_CHECKS = frozenset({"complete", "day_count", "evidence_ok", "unique_titles"})


def hard_pass_rate(checks: dict[str, bool]) -> float:
    """确定性检查的通过比例，供打分与 RL 奖励使用。"""
    if not checks:
        return 0.0
    return sum(1 for value in checks.values() if value) / len(checks)


def signal_checks(checks: dict[str, bool]) -> dict[str, bool]:
    """去掉门槛检查后剩下的信号检查。"""
    return {name: value for name, value in checks.items() if name not in GATE_CHECKS}


def signal_pass_rate(checks: dict[str, bool]) -> float | None:
    """信号检查的通过比例；没有信号检查时返回 None。"""
    values = list(signal_checks(checks).values())
    if not values:
        return None
    return sum(1 for value in values if value) / len(values)


def combined_score(checks: dict[str, bool], rubric: Any, fabrication: bool = False) -> Any:
    """0–1 综合分（v1 口径）：硬约束 60% + rubric 40%，编造再扣 0.2。"""
    if rubric is None:
        return None
    score = 0.6 * hard_pass_rate(checks) + 0.4 * float(rubric) - (0.2 if fabrication else 0.0)
    return round(max(0.0, min(1.0, score)), 3)


def combined_score_v2(checks: dict[str, bool], rubric: Any, fabrication: bool = False) -> Any:
    """信号分（v2 口径）：门槛只做封顶，分数由信号检查与 rubric 决定。"""
    if rubric is None:
        return None
    rate = signal_pass_rate(checks)
    if rate is None:
        return None
    score = 0.6 * rate + 0.4 * float(rubric) - (0.2 if fabrication else 0.0)
    if not all(checks.get(gate, True) for gate in GATE_CHECKS):
        score = min(score, 0.2)
    return round(max(0.0, min(1.0, score)), 3)


def is_deliverable(record: dict[str, Any]) -> bool | None:
    """可交付（v3）：全部硬检查过且裁判未标编造。

    rubric 不参与判定——校准发现单条 rubric 基本是噪声。
    裁判没跑时返回 None（未判），不能当成“不可交付”。
    """
    checks = record.get("checks") or {}
    judge = record.get("judge") or {}
    if not checks or not all(checks.values()):
        return False
    if judge.get("rubric") is None:
        return None
    return not judge.get("fabrication")
