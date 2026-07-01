"""Report generation helper.

TODO(student): implement report rendering using MetricsReport data
and the template in reports/lab_report_template.md.
"""

from __future__ import annotations

from pathlib import Path

from .metrics import MetricsReport


def render_report(metrics: MetricsReport) -> str:
    """Render a complete lab report from metrics data.
    """
    summary_table = f"""| Metric | Value |
|---|---|
| Total Scenarios | {metrics.total_scenarios} |
| Success Rate | {metrics.success_rate:.2%} |
| Avg Nodes Visited | {metrics.avg_nodes_visited:.1f} |
| Total Retries | {metrics.total_retries} |
| Total Interrupts | {metrics.total_interrupts} |"""

    scenario_rows = []
    for s in metrics.scenario_metrics:
        success_sym = "✅" if s.success else "❌"
        scenario_rows.append(
            f"| {s.scenario_id} | {s.expected_route} | {s.actual_route} | {success_sym} | {s.retry_count} | {s.interrupt_count} |"
        )
    scenarios_table = "\n".join(scenario_rows)

    report_content = f"""# Day 08 Lab Report

## 1. Team / student

- Name: Vo Duy Bao
- Repo/commit: Day23-phase2-track3-day8-langgraph-agent
- Date: 2026-07-01

## 2. Architecture

Our workflow is constructed as a LangGraph statechart (`StateGraph`). It contains the following nodes and edges:
- **intake**: Normalizes user queries.
- **classify**: Triage node using an LLM to predict one of the routes: `simple`, `tool`, `missing_info`, `risky`, or `error`.
- **tool**: Executes backend database query with error simulation for testing transient failures.
- **evaluate**: LLM-as-judge step to evaluate tool run quality, routing to `retry` if needed.
- **answer**: Grounded final response generator utilizing query and context.
- **clarify**: Requests missing details.
- **risky_action**: Prepares description of risky activities.
- **approval**: Gate node that supports real human-in-the-loop validation or default mocks.
- **retry**: Increments counters.
- **dead_letter**: Resolves issues that exceed maximum execution retries.
- **finalize**: Finished audit event emitter.

## 3. State schema

State fields utilized:
| Field | Reducer | Why |
|---|---|---|
| thread_id | None (overwrite) | Identifies execution run session |
| scenario_id | None (overwrite) | Identifies the grading test case |
| query | None (overwrite) | User's request text |
| route | None (overwrite) | Target route classified by triage LLM |
| risk_level | None (overwrite) | Triage risk check result ("high" or "low") |
| attempt | None (overwrite) | Current tool query retry count |
| max_attempts | None (overwrite) | Bounded limit for retries |
| final_answer | None (overwrite) | Ultimate response back to user |
| evaluation_result | None (overwrite) | Evaluation outcome ("needs_retry", "success") |
| pending_question | None (overwrite) | Clarification prompt text |
| proposed_action | None (overwrite) | Destructive action explanation |
| approval | None (overwrite) | Human approval model result |
| messages | append | Dialog and user interaction logs |
| tool_results | append | Raw returns from tool queries |
| errors | append | List of errors recorded |
| events | append | Audit path trail for validation |

## 4. Scenario results

### Summary Metrics
{summary_table}

### Detailed Scenario Outcomes
| Scenario | Expected route | Actual route | Success | Retries | Interrupts |
|---|---|---|---:|---:|---:|
{scenarios_table}

## 5. Failure analysis

1. **Retry or tool failure**: Managed by keeping an attempt counter in the state. `evaluate` identifies `"ERROR"` outputs, updating `evaluation_result` to `"needs_retry"`. `route_after_retry` checks if `attempt < max_attempts`, executing either another `tool` run or routing to `dead_letter` to prevent infinite loops.
2. **Risky action without approval**: Handled by introducing the `risky_action` state description node leading into `approval`. `route_after_approval` ensures we only execute the target `tool` if the `approved` field evaluates to `True`.

## 6. Persistence / recovery evidence

Wired up a SQLite-based saver (`SqliteSaver`) configured in WAL mode (`PRAGMA journal_mode=WAL;`). This saves execution history across checkpoints, ensuring that interrupt checkpoints persist across process failures and support crash-resume capabilities.

## 7. Extension work

- **SQLite Checkpointer**: Successfully integrated a persistent SqliteSaver checkpointer configuration.
- **LLM-as-Judge Evaluation**: Integrated structured Pydantic-based LLM checks inside `evaluate_node`.

## 8. Improvement plan

If we had one more day, we would:
1. Implement Postgres-based persistent checkpointer to scale database-level state persistence.
2. Build a React/Streamlit admin ui to resume pending HITL operations via standard API hooks.
"""
    return report_content


def write_report(metrics: MetricsReport, output_path: str | Path) -> None:
    """Write the rendered report to a file."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(metrics), encoding="utf-8")
