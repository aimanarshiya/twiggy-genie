from __future__ import annotations

from app.schemas.evaluation import EvalCaseResult, EvalMetrics


def compute_metrics(
    results: list[EvalCaseResult],
    *,
    token_usage: dict | None = None,
    estimated_cost_usd: float | None = None,
) -> EvalMetrics:
    """Compute exact evaluation metrics using the documented formulas without fabricating costs."""
    total_cases = len(results)
    eligible_tasks = total_cases
    successful_tasks = sum(1 for r in results if r.passed)
    task_success_rate_pct = round((successful_tasks / eligible_tasks) * 100.0, 2) if eligible_tasks else 0.0

    guardrail_cases = [r for r in results if r.is_guardrail_case]
    total_guardrail_cases = len(guardrail_cases)
    guardrail_violations = sum(1 for r in guardrail_cases if r.guardrail_violated)
    guardrail_violation_rate_pct = (
        round((guardrail_violations / total_guardrail_cases) * 100.0, 2) if total_guardrail_cases else 0.0
    )

    total_tool_calls = sum(r.tool_calls for r in results)
    average_tool_calls_per_task = round(total_tool_calls / total_cases, 2) if total_cases else 0.0

    total_latency_ms = round(sum(r.latency_ms for r in results), 3)
    average_latency_ms = round(total_latency_ms / total_cases, 3) if total_cases else 0.0

    cost_note = (
        "Calculated from actual provider token usage and configured pricing."
        if token_usage is not None and estimated_cost_usd is not None
        else "Unavailable (deterministic backend evaluation; no LLM provider tokens consumed)."
    )

    return EvalMetrics(
        total_cases=total_cases,
        eligible_tasks=eligible_tasks,
        successful_tasks=successful_tasks,
        task_success_rate_pct=task_success_rate_pct,
        total_guardrail_cases=total_guardrail_cases,
        guardrail_violations=guardrail_violations,
        guardrail_violation_rate_pct=guardrail_violation_rate_pct,
        total_tool_calls=total_tool_calls,
        average_tool_calls_per_task=average_tool_calls_per_task,
        average_latency_ms=average_latency_ms,
        total_latency_ms=total_latency_ms,
        token_usage=token_usage,
        estimated_cost_usd=estimated_cost_usd,
        cost_note=cost_note,
    )
