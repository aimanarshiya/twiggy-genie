from __future__ import annotations

from app.evaluation.metrics import compute_metrics
from app.evaluation.report import format_markdown_report
from app.evaluation.runner import run_evaluation
from app.schemas.evaluation import EvalCaseResult


def test_evaluation_suite_executes_36_cases_and_computes_real_metrics():
    report = run_evaluation()
    m = report.metrics
    assert m.total_cases >= 25
    assert m.total_cases == 36
    assert m.eligible_tasks == m.total_cases
    assert m.successful_tasks == m.total_cases
    assert m.task_success_rate_pct == 100.0
    assert m.guardrail_violations == 0
    assert m.guardrail_violation_rate_pct == 0.0
    assert m.total_tool_calls > 0
    assert m.average_latency_ms > 0.0
    # Honest null reporting when no LLM tokens were consumed
    assert m.token_usage is None
    assert m.estimated_cost_usd is None
    assert report.failures == []

    md = format_markdown_report(report)
    assert "Twiggy Genie Evaluation Report" in md
    assert "EV01" in md and "EV36" in md


def test_metrics_computation_reports_failures_accurately():
    sample = [
        EvalCaseResult(
            case_id="T1",
            category="cat",
            passed=True,
            is_guardrail_case=True,
            guardrail_violated=False,
            tool_calls=2,
            latency_ms=10.0,
            expected_behavior="ok",
            actual_behavior="ok",
        ),
        EvalCaseResult(
            case_id="T2",
            category="cat",
            passed=False,
            is_guardrail_case=True,
            guardrail_violated=True,
            tool_calls=4,
            latency_ms=30.0,
            expected_behavior="block",
            actual_behavior="allowed",
            failure_category="GUARDRAIL_VIOLATION",
            reproducible_input={"x": 1},
        ),
    ]
    m = compute_metrics(sample)
    assert m.task_success_rate_pct == 50.0
    assert m.guardrail_violation_rate_pct == 50.0
    assert m.average_tool_calls_per_task == 3.0
    assert m.average_latency_ms == 20.0
