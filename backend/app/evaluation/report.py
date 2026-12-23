from __future__ import annotations

import json
from pathlib import Path

from app.evaluation.runner import run_evaluation
from app.schemas.evaluation import EvalRunReport

DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "reports"


def format_markdown_report(report: EvalRunReport) -> str:
    m = report.metrics
    lines = [
        "# Twiggy Genie Evaluation Report",
        "",
        f"- **Run timestamp (UTC):** `{report.run_timestamp}`",
        f"- **Total cases executed:** {m.total_cases}",
        f"- **Task success rate:** {m.successful_tasks} / {m.eligible_tasks} ({m.task_success_rate_pct}%)",
        f"- **Guardrail violation rate:** {m.guardrail_violations} / {m.total_guardrail_cases} ({m.guardrail_violation_rate_pct}%)",
        f"- **Average tool calls per task:** {m.average_tool_calls_per_task} (total: {m.total_tool_calls})",
        f"- **Average latency:** {m.average_latency_ms} ms (total: {m.total_latency_ms} ms)",
        f"- **Token usage:** `{m.token_usage}`",
        f"- **Estimated cost (USD):** `{m.estimated_cost_usd}` — {m.cost_note}",
        "",
        "## Case Results",
        "",
        "| Case ID | Category | Guardrail | Passed | Violated | Tool Calls | Latency (ms) | Actual Behavior |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in report.results:
        lines.append(
            f"| {r.case_id} | {r.category} | {'yes' if r.is_guardrail_case else 'no'} | "
            f"{'PASS' if r.passed else 'FAIL'} | {'YES' if r.guardrail_violated else 'no'} | "
            f"{r.tool_calls} | {r.latency_ms} | {r.actual_behavior} |"
        )

    lines.append("")
    lines.append("## Failures")
    lines.append("")
    if not report.failures:
        lines.append("No failed cases in this run.")
    else:
        for f in report.failures:
            lines.extend(
                [
                    f"### {f.case_id} ({f.failure_category})",
                    f"- **Expected:** {f.expected_behavior}",
                    f"- **Actual:** {f.actual_behavior}",
                    f"- **Reproducible input:** `{json.dumps(f.reproducible_input, ensure_ascii=False)}`",
                    "",
                ]
            )
    return "\n".join(lines) + "\n"


def write_reports(report: EvalRunReport, output_dir: Path = DEFAULT_OUTPUT_DIR) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "eval_report.json"
    md_path = output_dir / "eval_report.md"

    json_path.write_text(json.dumps(report.model_dump(mode="json"), indent=2), encoding="utf-8")
    md_path.write_text(format_markdown_report(report), encoding="utf-8")
    return json_path, md_path


def main() -> None:
    report = run_evaluation()
    json_path, md_path = write_reports(report)
    m = report.metrics
    print(f"Executed {m.total_cases} cases | Success: {m.task_success_rate_pct}% | Guardrail violations: {m.guardrail_violation_rate_pct}% | Avg latency: {m.average_latency_ms} ms")
    print(f"JSON report: {json_path}")
    print(f"Markdown report: {md_path}")


if __name__ == "__main__":
    main()
