from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class EvalCaseResult(BaseModel):
    case_id: str
    category: str
    passed: bool
    is_guardrail_case: bool = False
    guardrail_violated: bool = False
    tool_calls: int = 0
    latency_ms: float
    expected_behavior: str
    actual_behavior: str
    failure_category: str | None = None
    reproducible_input: dict[str, Any] = Field(default_factory=dict)


class EvalMetrics(BaseModel):
    total_cases: int
    eligible_tasks: int
    successful_tasks: int
    task_success_rate_pct: float
    total_guardrail_cases: int
    guardrail_violations: int
    guardrail_violation_rate_pct: float
    total_tool_calls: int
    average_tool_calls_per_task: float
    average_latency_ms: float
    total_latency_ms: float
    token_usage: dict[str, Any] | None = None
    estimated_cost_usd: float | None = None
    cost_note: str = "Unavailable (deterministic backend evaluation; no LLM provider tokens consumed)."


class EvalRunReport(BaseModel):
    run_timestamp: str
    metrics: EvalMetrics
    results: list[EvalCaseResult] = Field(default_factory=list)
    failures: list[EvalCaseResult] = Field(default_factory=list)
