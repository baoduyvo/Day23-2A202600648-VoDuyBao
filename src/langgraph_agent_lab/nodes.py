"""Node functions for the LangGraph workflow.

Each function receives AgentState and returns a partial state update dict.
Do NOT mutate input state — return new values only.

LLM REQUIREMENT:
- classify_node MUST use a real LLM call (structured output for intent classification)
- answer_node MUST use a real LLM call (grounded response generation)
- evaluate_node SHOULD use LLM-as-judge (bonus points; heuristic acceptable for base score)
"""

from __future__ import annotations

from __future__ import annotations

import os
from pydantic import BaseModel, Field
from langgraph.types import interrupt

from .llm import get_llm
from .state import AgentState, make_event, Route, ApprovalDecision


# ─── EXAMPLE: working node (provided for reference) ──────────────────
def intake_node(state: AgentState) -> dict:
    """Normalize raw query. This node is provided as a working example."""
    query = state.get("query", "").strip()
    return {
        "query": query,
        "messages": [f"intake:{query[:40]}"],
        "events": [make_event("intake", "completed", "query normalized")],
    }


# ─── TODO(student): implement ALL nodes below ────────────────────────


class RouteClassification(BaseModel):
    route: Route = Field(description="The classified route for the query based on priority.")
    explanation: str = Field(description="Brief explanation of why this route was selected.")


def classify_node(state: AgentState) -> dict:
    """Classify the query into a route using an LLM.

    *** MUST use a real LLM call — keyword-only heuristics will lose points. ***

    Use .with_structured_output() or equivalent to get reliable enum classification.
    The LLM should classify into one of: simple, tool, missing_info, risky, error.
    """
    query = state.get("query", "")
    llm = get_llm()
    structured_llm = llm.with_structured_output(RouteClassification)

    prompt = f"""You are a customer support triage assistant. Classify the user query into one of these routes based on priority (risky > tool > missing_info > error > simple):
- 'risky': Actions with critical side effects, like refund requests, account deletion, sending confirmation emails, or subscription cancellations.
- 'tool': General information lookups or database queries that need a tool, such as checking order status, tracking orders, or looking up items.
- 'missing_info': Vague, ambiguous, or incomplete queries lacking actionable context (e.g. "Can you fix it?", "It's not working").
- 'error': System errors, timeouts, crashes, database connection failures, service unavailable errors mentioned by the user.
- 'simple': General questions, greetings, or issues answerable without tools, databases, or critical actions (e.g. password resets instructions, general info).

Priority Guide: If a query contains multiple intents, route to the higher priority one.
For example:
- "Delete customer account after support verification" -> 'risky' (account deletion is critical/risky)
- "Refund this customer and send confirmation email" -> 'risky' (refund and sending email are risky)
- "Timeout failure while processing request" -> 'error' (contains system error/timeout)
- "Please lookup order status for order 12345" -> 'tool' (database lookup needed)
- "Can you fix it?" -> 'missing_info' (completely vague)
- "How do I reset my password?" -> 'simple' (simple standard explanation)

User Query: "{query}"
"""
    result = structured_llm.invoke(prompt)
    route = result.route.value
    risk_level = "high" if route == "risky" else "low"

    return {
        "route": route,
        "risk_level": risk_level,
        "events": [make_event("classify", "completed", f"classified query as {route}", route=route, explanation=result.explanation)],
    }


def tool_node(state: AgentState) -> dict:
    """Execute a mock tool call.

    Simulate transient failures for error-route scenarios to test retry loops.
    """
    attempt = state.get("attempt", 0)
    route = state.get("route", "")
    query = state.get("query", "")

    if route == "error" and attempt < 2:
        result_string = f"ERROR: Connection timeout while querying system database. (Attempt {attempt})"
    else:
        result_string = f"SUCCESS: Performed lookup for query '{query}'. Mock data: Database shows transaction status is active and verified."

    return {
        "tool_results": [result_string],
        "events": [make_event("tool", "completed", f"executed tool, status: {'ERROR' if 'ERROR' in result_string else 'SUCCESS'}")],
    }


class EvaluationResult(BaseModel):
    needs_retry: bool = Field(description="True if the tool run failed with an error and needs a retry, False if successful.")
    explanation: str = Field(description="Explanation for the decision.")


def evaluate_node(state: AgentState) -> dict:
    """Evaluate tool results — the retry-loop gate.

    Check whether the latest tool result is satisfactory or needs retry.
    """
    tool_results = state.get("tool_results", [])
    if not tool_results:
        return {
            "evaluation_result": "success",
            "events": [make_event("evaluate", "completed", "no tool results to evaluate, assuming success")],
        }

    latest_result = tool_results[-1]

    # LLM-as-judge with heuristic fallback
    try:
        llm = get_llm()
        structured_llm = llm.with_structured_output(EvaluationResult)
        prompt = f"""You are a quality evaluation system. Evaluate the following tool output.
If the output mentions system timeout, connection failure, or any transient "ERROR", it needs a retry.
Otherwise, it should be marked as successful.

Tool Output: "{latest_result}"
"""
        eval_decision = structured_llm.invoke(prompt)
        eval_res = "needs_retry" if eval_decision.needs_retry else "success"
        explanation = eval_decision.explanation
    except Exception:
        if "ERROR" in latest_result:
            eval_res = "needs_retry"
            explanation = "Heuristic check found 'ERROR' in tool result"
        else:
            eval_res = "success"
            explanation = "Heuristic check did not find 'ERROR' in tool result"

    return {
        "evaluation_result": eval_res,
        "events": [make_event("evaluate", "completed", f"evaluated latest tool result as {eval_res}. Decision reason: {explanation}")],
    }


def answer_node(state: AgentState) -> dict:
    """Generate a final response using an LLM.

    *** MUST use a real LLM call — hardcoded strings will lose points. ***
    """
    query = state.get("query", "")
    tool_results = state.get("tool_results", [])
    approval = state.get("approval")

    context = []
    if tool_results:
        context.append(f"Tool results:\n" + "\n".join(tool_results))
    if approval:
        context.append(f"Human-in-the-loop review status: Approved={approval.approved}, Reviewer={approval.reviewer}, Comment={approval.comment}")

    context_str = "\n\n".join(context) if context else "No additional tool results or human approval context available."

    prompt = f"""You are a customer support agent. Answer the user's query professionally.
Your answer must be grounded in the context provided below (tool results and approval history, if any).

User Query: {query}

Context:
{context_str}

Respond directly to the customer. Do not hallucinate any information not supported by the context or general customer support instructions.
"""
    llm = get_llm()
    response = llm.invoke(prompt)
    answer = response.content

    return {
        "final_answer": answer,
        "events": [make_event("answer", "completed", "generated final answer for user")],
    }


def ask_clarification_node(state: AgentState) -> dict:
    """Ask for missing information instead of hallucinating.

    Generate a specific clarification question based on the vague/incomplete query.
    """
    query = state.get("query", "")

    prompt = f"""You are a customer support agent. The user's query is vague or incomplete.
Generate a polite and helpful clarification question asking the user for the specific details needed to help them.

User Query: "{query}"

Respond with only the clarification question to ask the user. Do not include any greeting or conversational filler besides the question itself.
"""
    llm = get_llm()
    response = llm.invoke(prompt)
    question = response.content.strip()

    return {
        "pending_question": question,
        "final_answer": question,
        "events": [make_event("clarify", "completed", "requested clarification from the user")],
    }


def risky_action_node(state: AgentState) -> dict:
    """Prepare a risky action for human approval.

    Describe the proposed action and why it requires approval.
    """
    query = state.get("query", "")
    proposed_action = f"Proposed action: Execute destructive or critical action matching query: '{query}'."

    return {
        "proposed_action": proposed_action,
        "events": [make_event("risky_action", "completed", f"Prepared risky action: {proposed_action}")],
    }


def approval_node(state: AgentState) -> dict:
    """Human-in-the-loop approval step.

    Default behavior: mock approval (approved=True) so tests and CI run offline.
    Extension: if env LANGGRAPH_INTERRUPT=true, use langgraph.types.interrupt() for real HITL.
    """
    proposed_action = state.get("proposed_action", "No proposed action description")

    if os.getenv("LANGGRAPH_INTERRUPT") == "true":
        decision_data = interrupt({
            "proposed_action": proposed_action,
            "message": "A risky action has been proposed and requires your approval."
        })

        if isinstance(decision_data, dict):
            approval_decision = ApprovalDecision(
                approved=decision_data.get("approved", False),
                reviewer=decision_data.get("reviewer", "human-reviewer"),
                comment=decision_data.get("comment", "")
            )
        elif isinstance(decision_data, ApprovalDecision):
            approval_decision = decision_data
        else:
            approval_decision = ApprovalDecision(
                approved=bool(decision_data),
                reviewer="human-reviewer",
                comment=str(decision_data)
            )
    else:
        approval_decision = ApprovalDecision(
            approved=True,
            reviewer="mock-reviewer",
            comment="Automatically approved in mock environment"
        )

    return {
        "approval": approval_decision,
        "events": [make_event("approval", "completed", f"approval step executed, decision: approved={approval_decision.approved}")],
    }


def retry_or_fallback_node(state: AgentState) -> dict:
    """Record a retry attempt.

    Increment the attempt counter and log the transient failure.
    """
    attempt = state.get("attempt", 0) + 1
    error_msg = f"Attempt {attempt} failed due to transient tool failure."

    return {
        "attempt": attempt,
        "errors": [error_msg],
        "events": [make_event("retry", "completed", f"Attempt {attempt} logged")],
    }


def dead_letter_node(state: AgentState) -> dict:
    """Handle unresolvable failures after max retries exceeded.

    This is the third layer: retry → fallback → dead letter.
    Log the failure and set a final_answer explaining that the request could not be completed.
    """
    query = state.get("query", "")
    errors = state.get("errors", [])

    final_answer = (
        f"We apologize, but we were unable to complete your request for '{query}' "
        f"after multiple attempts. System logged errors: {errors}. This ticket has been "
        f"escalated to support managers for immediate attention."
    )

    return {
        "final_answer": final_answer,
        "events": [make_event("dead_letter", "completed", "workflow escalated to dead letter office")],
    }


def finalize_node(state: AgentState) -> dict:
    """Emit a final audit event. All routes must pass through here before END.
    """
    return {
        "events": [make_event("finalize", "completed", "workflow finished")],
    }
