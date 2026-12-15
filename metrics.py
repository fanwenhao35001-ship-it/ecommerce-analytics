from __future__ import annotations
import math
from dataclasses import asdict, dataclass
from typing import Any

@dataclass(frozen=True)
class MetricDefinition:
    id: str
    label: str
    aliases: tuple[str, ...]
    unit: str
    direction: str
    required: bool
    scale_with_gmv: bool = False


@dataclass
class QualityIssue:
    severity: str
    code: str
    message: str
    shop_name: str | None = None
    metric_id: str | None = None
    raw_value: Any = None
    normalized_value: Any = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _parse_numeric(value: Any) -> float | int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return None
        return value
    text = str(value).strip().replace(",", "").replace("，", "")
    multiplier = 1.0
    if text.endswith("万"):
        multiplier = 10000.0
        text = text[:-1]
    text = text.rstrip("元")
    if text.endswith("%"):
        return float(text[:-1]) / 100.0
    return float(text) * multiplier


def _normalize_value(
    raw_value: Any,
    metric: MetricDefinition,
    shop_name: str,
    auto_fix_percentage_scale: bool,
) -> tuple[float | int | None, list[QualityIssue]]:
    issues: list[QualityIssue] = []
    try:
        value = _parse_numeric(raw_value)
    except (TypeError, ValueError):
        return None, [QualityIssue(
            severity="high",
            code="INVALID_NUMBER",
            message=f"{metric.label} 无法解析为数值",
            shop_name=shop_name,
            metric_id=metric.id,
            raw_value=raw_value,
        )]
    if value is None:
        return None, issues
    numeric = float(value)
    if not math.isfinite(numeric):
        raise ValueError("请输入有限数值")
    if numeric < 0:
        return None, [QualityIssue(
            severity="high",
            code="NEGATIVE_VALUE",
            message=f"{metric.label} 不应为负数，已拦截",
            shop_name=shop_name,
            metric_id=metric.id,
            raw_value=raw_value,
        )]
    if metric.unit == "rate" and numeric > 1:
        if auto_fix_percentage_scale and numeric <= 100:
            fixed = numeric / 100.0
            issues.append(QualityIssue(
                severity="high",
                code="PERCENT_SCALE_FIXED",
                message=f"{metric.label} 疑似把百分数写成普通数，已按 ÷100 标准化",
                shop_name=shop_name,
                metric_id=metric.id,
                raw_value=raw_value,
                normalized_value=fixed,
            ))
            numeric = fixed
        else:
            return None, [QualityIssue(
                severity="high",
                code="RATE_OUT_OF_RANGE",
                message=f"{metric.label} 超出 0–100% 合理范围，已拦截",
                shop_name=shop_name,
                metric_id=metric.id,
                raw_value=raw_value,
            )]
    if metric.unit == "count" and not math.isclose(numeric, round(numeric), abs_tol=1e-9):
        rounded = int(math.floor(numeric + 0.5))
        issues.append(QualityIssue(
            severity="medium",
            code="COUNT_ROUNDED",
            message=f"{metric.label} 是人数/次数但包含小数，已四舍五入",
            shop_name=shop_name,
            metric_id=metric.id,
            raw_value=raw_value,
            normalized_value=rounded,
        ))
        return rounded, issues
    if metric.unit == "count":
        return int(math.floor(numeric + 0.5)), issues
    return numeric, issues
