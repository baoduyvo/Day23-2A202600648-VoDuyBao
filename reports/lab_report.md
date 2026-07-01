# Day 08 Lab Report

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
| Metric | Value |
|---|---|
| Total Scenarios | 7 |
| Success Rate | 100.00% |
| Avg Nodes Visited | 6.4 |
| Total Retries | 3 |
| Total Interrupts | 2 |

### Detailed Scenario Outcomes
| Scenario | Expected route | Actual route | Success | Retries | Interrupts |
|---|---|---|---:|---:|---:|
| S01_simple | simple | simple | ✅ | 0 | 0 |
| S02_tool | tool | tool | ✅ | 0 | 0 |
| S03_missing | missing_info | missing_info | ✅ | 0 | 0 |
| S04_risky | risky | risky | ✅ | 0 | 1 |
| S05_error | error | error | ✅ | 2 | 0 |
| S06_delete | risky | risky | ✅ | 0 | 1 |
| S07_dead_letter | error | error | ✅ | 1 | 0 |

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
