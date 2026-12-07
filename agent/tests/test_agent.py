import logging

import httpx
import pytest
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolRetryMiddleware
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent import main
from agent.api import Api, segment
from agent.tests.stubs import (
    FAILED,
    api,
    decision,
    failing,
    referring,
    scripted,
    steps,
)
from backend.documents import INSTRUCTIONS

TOOLS = [
    "get_claim",
    "get_policy",
    "get_claim_history",
    "list_sections",
    "read_section",
    "search_documents",
    "record_decision",
    "pay_claim",
]
READ_CLM_1001 = [
    ("get_claim", {}),
    ("get_policy", {"policy_id": "POL-2001"}),
    ("get_claim_history", {"customer_id": "CUS-3001"}),
]
LOOK_UP = [
    ("list_sections", {"document": "policy_wording"}),
    ("search_documents", {"query": "meals"}),
    ("read_section", {"document": "policy_wording", "section": 3}),
    ("read_section", {"document": "claims_manual", "section": 10}),
]


def flaky(monkeypatch, path, failures):
    """Make the agent's calls to a path fail with a network error, a number of times."""
    call = Api.call
    left = [failures]

    def failing_call(self, method, target, body=None):
        if path in target and left[0] > 0:
            left[0] -= 1
            raise httpx.ConnectError("Connection refused")
        return call(self, method, target, body)

    monkeypatch.setattr(Api, "call", failing_call)


def errors(caplog):
    """The messages of the ERROR log records, each with its traceback attached."""
    failed = [record for record in caplog.records if record.levelname == "ERROR"]
    assert all(record.exc_info is not None for record in failed)
    return [record.getMessage() for record in failed]


def test_the_agent_looks_things_up_then_decides_and_pays():
    llm = scripted(
        *READ_CLM_1001,
        *LOOK_UP,
        decision("approve", 420),
        ("pay_claim", {"amount": 420}),
        "Approved $420.00 under section 3.",
    )
    claim = main.run("CLM-1001", "t-1", llm)
    assert claim["status"] == "decided"
    record = api("GET", "/api/claims/CLM-1001")
    assert record["decision"]["payout"] == 420.0
    assert record["payment"]["authorized_by_name"] == "UnderCover Agent"
    recorded = steps("CLM-1001")
    assert [step["kind"] for step in recorded] == [
        "note",
        *["tool_call", "tool_result"] * 5,
        *["tool_call", "read"] * 2,
        *["tool_call", "tool_result"] * 2,
        "reply",
        "note",
    ]
    assert recorded[0]["detail"] == "Run t-1 started"
    assert recorded[-1]["detail"] == "Run t-1 ended"
    assert [s["detail"] for s in recorded if s["kind"] == "read"] == [
        "Policy wording 3. Trip Delay",
        "Claims manual 10. Meals without receipts",
    ]
    calls = [s["detail"].split()[0] for s in recorded if s["kind"] == "tool_call"]
    assert calls == [
        "get_claim",
        "get_policy",
        "get_claim_history",
        "list_sections",
        "search_documents",
        "read_section",
        "read_section",
        "record_decision",
        "pay_claim",
    ]
    assert {step["thread_id"] for step in recorded} == {"t-1"}
    story = next(s for s in recorded if s["detail"].startswith("get_claim:"))
    assert story["detail"].endswith(" ...")
    assert len(story["detail"]) == main.RESULT_LIMIT + 4


def test_the_agent_is_built_from_the_served_instructions_and_its_middleware(
    monkeypatch,
):
    seen = {}
    create_agent = main.create_agent

    def spy(model, tools, system_prompt, middleware):
        seen["prompt"] = system_prompt
        seen["tools"] = [tool.name for tool in tools]
        seen["middleware"] = middleware
        return create_agent(
            model, tools=tools, system_prompt=system_prompt, middleware=middleware
        )

    monkeypatch.setattr(main, "create_agent", spy)
    main.run("CLM-1001", "t-1", scripted("Nothing to decide yet."))
    assert seen["prompt"] == (INSTRUCTIONS / "claim.md").read_text()
    assert seen["tools"] == TOOLS
    retry, limit = seen["middleware"]
    assert isinstance(retry, ToolRetryMiddleware)
    assert retry.max_retries == 2
    assert isinstance(limit, ModelCallLimitMiddleware)
    assert limit.run_limit == 30


def test_the_claims_tools_act_only_on_their_own_claim():
    tools = {t.name: t for t in main.claim_tools(Api("t-2"), "CLM-1008")}
    assert list(tools) == TOOLS
    for name in ("get_claim", "record_decision", "pay_claim"):
        assert "claim_id" not in tools[name].args
    api("POST", "/api/claims/CLM-1008/start")
    tools["record_decision"].invoke(decision("refer", 0)[1])
    assert api("GET", "/api/claims/CLM-1008")["decision"]["decision"] == "refer"
    assert api("GET", "/api/claims/CLM-1001")["decision"] is None


def test_the_documents_are_read_a_section_at_a_time():
    tools = {t.name: t for t in main.claim_tools(Api("t-3"), "CLM-1001")}
    headings = tools["list_sections"].invoke({"document": "claims_manual"})
    assert "9. Repeat claims" in headings
    assert "A customer's third claim" not in headings
    section = tools["read_section"].invoke({"document": "claims_manual", "section": 9})
    assert "A customer's third claim" in section
    assert "## 10. Meals without receipts" not in section
    found = tools["search_documents"].invoke({"query": "police report"})
    assert '"heading":"5. Documents and document requests"' in found


def test_the_backend_blocks_the_agent_paying_over_the_limit():
    llm = scripted(
        decision("approve", 1250),
        ("pay_claim", {"amount": 1250}),
        "Approved; the payment waits for a handler.",
    )
    claim = main.run("CLM-1008", "t-2", llm)
    assert claim["status"] == "waiting_for_signoff"
    assert api("GET", "/api/claims/CLM-1008")["payment"] is None
    refusal = next(
        step["detail"]
        for step in steps("CLM-1008")
        if step["detail"].startswith("pay_claim:")
    )
    assert refusal.startswith("pay_claim: Refused with HTTP 409:")
    assert "a handler must sign off and confirm the payment" in refusal


def test_an_invalid_decision_goes_back_to_the_agent_to_correct():
    llm = scripted(
        decision("approve", 0),
        decision("refer", 0),
        "Referred for a person's judgment.",
    )
    claim = main.run("CLM-1001", "t-3", llm)
    assert claim["status"] == "decided"
    assert claim["decision"] is not None
    assert claim["decision"]["decision"] == "refer"
    results = [
        step["detail"] for step in steps("CLM-1001") if step["kind"] == "tool_result"
    ]
    assert results[0].startswith("record_decision: Refused with HTTP 422:")
    assert "An approval needs a payout above 0" in results[0]


def test_a_run_without_a_decision_returns_the_claim_to_the_queue():
    claim = main.run("CLM-1001", "t-4", scripted(READ_CLM_1001[0], "I can't decide."))
    assert claim["status"] == "waiting"
    assert [step["detail"] for step in steps("CLM-1001")[-2:]] == [
        "The run ended without a decision. The claim is back in the queue.",
        "Run t-4 ended",
    ]
    failed_run = api("GET", "/api/claims/CLM-1001")["failed_runs"][0]
    assert failed_run["thread_id"] == "t-4"
    assert failed_run["reason"] == "The run ended without a decision"


def test_a_failed_run_is_logged_and_returns_the_claim_to_the_queue(caplog):
    claim = main.run("CLM-1001", "t-5", failing())
    assert claim["status"] == "waiting"
    assert claim["failed_runs"][0]["reason"] == FAILED
    assert [step["detail"] for step in steps("CLM-1001")[-2:]] == [
        f"{FAILED}. The claim is back in the queue.",
        "Run t-5 ended",
    ]
    assert errors(caplog) == ["agent.run.failed claim_id=CLM-1001 thread_id=t-5"]


def test_an_interrupted_run_says_so_and_still_stops_the_program():
    with pytest.raises(KeyboardInterrupt):
        main.run("CLM-1001", "t-6", failing(KeyboardInterrupt()))
    claim = api("GET", "/api/claims/CLM-1001")
    assert claim["status"] == "waiting"
    reason = "The run was stopped by KeyboardInterrupt"
    assert claim["failed_runs"][0]["reason"] == reason
    assert [step["detail"] for step in steps("CLM-1001")[-2:]] == [
        f"{reason}. The claim is back in the queue.",
        "Run t-6 ended",
    ]


def test_a_claim_whose_second_run_fails_is_left_for_a_handler():
    main.run("CLM-1001", "t-4", scripted("I can't decide."))
    claim = main.run("CLM-1001", "t-5", failing())
    assert claim["status"] == "left_for_handler"
    failed_runs = api("GET", "/api/claims/CLM-1001")["failed_runs"]
    assert [run["thread_id"] for run in failed_runs] == ["t-4", "t-5"]
    assert steps("CLM-1001")[-2]["detail"] == (
        f"{FAILED}. The claim has failed twice, so it is left for a handler."
    )


def test_a_backend_call_that_fails_twice_is_retried(monkeypatch):
    flaky(monkeypatch, "/api/policies/", failures=2)
    llm = scripted(
        *READ_CLM_1001,
        decision("approve", 420),
        ("pay_claim", {"amount": 420}),
        "Approved $420.00.",
    )
    claim = main.run("CLM-1001", "t-6", llm)
    assert claim["status"] == "decided"
    assert claim["payment_state"] == "paid"
    policy = next(s for s in steps("CLM-1001") if s["detail"].startswith("get_policy:"))
    assert '"policy_id":"POL-2001"' in policy["detail"]


def test_a_backend_call_that_keeps_failing_fails_the_run(monkeypatch, caplog):
    flaky(monkeypatch, "/api/policies/", failures=3)
    claim = main.run("CLM-1001", "t-7", scripted(*READ_CLM_1001, "Unused."))
    assert claim["status"] == "waiting"
    assert claim["failed_runs"][0]["reason"] == (
        "The run failed with ConnectError: Connection refused"
    )
    assert errors(caplog) == ["agent.run.failed claim_id=CLM-1001 thread_id=t-7"]


def test_an_agent_going_round_in_circles_is_stopped():
    llm = scripted(*[("get_claim", {})] * (main.MODEL_CALL_LIMIT + 5))
    claim = main.run("CLM-1001", "t-8", llm)
    assert claim["status"] == "waiting"
    assert claim["failed_runs"][0]["reason"] == "The run ended without a decision"
    recorded = steps("CLM-1001")
    assert sum(s["kind"] == "tool_call" for s in recorded) == main.MODEL_CALL_LIMIT
    limit = next(s for s in recorded if s["kind"] == "reply")
    assert limit["detail"].startswith("Model call limits exceeded")


def test_a_claim_that_isnt_waiting_cant_be_worked():
    api("POST", "/api/claims/CLM-1001/start")
    with pytest.raises(main.ClaimUnavailableError, match="is in_progress, not waiting"):
        main.run("CLM-1001", "t-6", scripted("Unused."))
    with pytest.raises(main.ClaimUnavailableError, match="CLM-9999 not found"):
        main.run("CLM-9999", "t-6", scripted("Unused."))


def test_working_one_claim_reports_how_it_ended(caplog):
    caplog.set_level(logging.INFO, logger="undercover")
    outcome = main.work_one("CLM-1011", referring())
    assert outcome.report == "CLM-1011  decided  refer"
    assert outcome.decided
    assert outcome.thread_id.startswith("CLM-1011-")
    assert steps("CLM-1011")[-1]["detail"] == f"Run {outcome.thread_id} ended"
    ends = [m for m in caplog.messages if m.startswith("agent.run.end ")]
    assert ends[0].startswith(
        f"agent.run.end claim_id=CLM-1011 thread_id={outcome.thread_id} "
        "status=decided decision=refer duration_ms="
    )


def test_working_a_claim_that_isnt_waiting_reports_it_not_worked():
    api("POST", "/api/claims/CLM-1001/start")
    outcome = main.work_one("CLM-1001", scripted("Unused."))
    assert outcome.claim is None
    assert not outcome.decided
    assert outcome.report == (
        "CLM-1001  not worked: Claim CLM-1001 is in_progress, not waiting"
    )


def test_a_crafted_id_cannot_reach_another_operation():
    tools = {t.name: t for t in main.claim_tools(Api("t-7"), "CLM-1001")}
    crafted = "CUS-3001/../../claims/CLM-1008"
    result = tools["get_claim_history"].invoke({"customer_id": crafted})
    assert result.startswith("Refused with HTTP 404")
    assert '"story"' not in result
    assert segment(crafted) == "CUS-3001%2F..%2F..%2Fclaims%2FCLM-1008"


def test_steps_of_a_message():
    call = {"name": "get_claim", "args": {}, "id": "1"}
    message = AIMessage(content="Reading the claim.", tool_calls=[call])
    assert main.steps_of(message) == [
        ("reply", "Reading the claim."),
        ("tool_call", "get_claim {}"),
    ]
    assert main.steps_of(HumanMessage(content="Work claim CLM-1001.")) == []


def test_a_section_read_is_a_step_naming_the_section():
    read = ToolMessage(
        content='{"title": "Claims manual", "heading": "9. Repeat claims"}',
        name="read_section",
        tool_call_id="1",
    )
    assert main.steps_of(read) == [("read", "Claims manual 9. Repeat claims")]
    refused = ToolMessage(
        content="Refused with HTTP 404: Section 15 of claims_manual not found",
        name="read_section",
        tool_call_id="2",
    )
    assert main.steps_of(refused)[0][0] == "tool_result"
    invalid = ToolMessage(
        content="Error: section must be a number",
        name="read_section",
        tool_call_id="3",
        status="error",
    )
    assert main.steps_of(invalid)[0][0] == "tool_result"
