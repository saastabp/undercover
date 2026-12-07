import httpx
import pytest
from fastapi.testclient import TestClient
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolRetryMiddleware
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from agent import __main__ as cli
from agent import main
from backend.main import INSTRUCTIONS, app

REASON = "The flight was canceled for a crew problem, and every cost has a receipt."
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


class StubModel(GenericFakeChatModel):
    """A chat model that gives scripted replies in place of a real model."""

    def bind_tools(self, tools, **kwargs):
        return self


def scripted(*turns):
    """Script a model: each turn is a (tool, args) call, or the final reply."""
    messages = []
    for number, turn in enumerate(turns):
        if isinstance(turn, str):
            messages.append(AIMessage(content=turn))
        else:
            name, args = turn
            call = {"name": name, "args": args, "id": f"call-{number}"}
            messages.append(AIMessage(content="", tool_calls=[call]))
    return StubModel(messages=iter(messages))


def failing():
    """A model that reads the claim, then fails as an unavailable provider would."""

    def replies():
        yield AIMessage(
            content="", tool_calls=[{"name": "get_claim", "args": {}, "id": "1"}]
        )
        raise RuntimeError("The model is unavailable")

    return StubModel(messages=replies())


def decision(verdict, payout):
    return (
        "record_decision",
        {
            "decision": verdict,
            "payout": payout,
            "reason": REASON,
            "policy_section": "3. Trip Delay",
        },
    )


def api(method, path, body=None):
    with TestClient(app) as client:
        return client.request(method, path, json=body).json()


def steps(claim_id):
    return api("GET", f"/api/claims/{claim_id}/steps")


def flaky(monkeypatch, path, failures):
    """Make the agent's calls to a path fail with a network error, a number of times."""
    call = main.Api.call
    left = [failures]

    def failing_call(self, method, target, body=None):
        if path in target and left[0] > 0:
            left[0] -= 1
            raise httpx.ConnectError("Connection refused")
        return call(self, method, target, body)

    monkeypatch.setattr(main.Api, "call", failing_call)


@pytest.fixture(autouse=True)
def backend(monkeypatch):
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))
    monkeypatch.setattr(main, "TOOL_RETRY_DELAY", 0)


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
    assert claim["decision"]["payout"] == 420.0
    assert claim["payment"]["authorized_by_name"] == "UnderCover Agent"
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


def test_the_agent_is_built_from_the_served_instructions_and_its_harness(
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
    assert seen["prompt"] == INSTRUCTIONS.read_text()
    assert seen["tools"] == TOOLS
    retry, limit = seen["middleware"]
    assert isinstance(retry, ToolRetryMiddleware)
    assert retry.max_retries == 2
    assert isinstance(limit, ModelCallLimitMiddleware)
    assert limit.run_limit == 30


def test_the_claims_tools_act_only_on_their_own_claim():
    tools = {t.name: t for t in main.claim_tools(main.Api("t-2"), "CLM-1008")}
    assert list(tools) == TOOLS
    for name in ("get_claim", "record_decision", "pay_claim"):
        assert "claim_id" not in tools[name].args
    api("POST", "/api/claims/CLM-1008/start")
    tools["record_decision"].invoke(decision("refer", 0)[1])
    assert api("GET", "/api/claims/CLM-1008")["decision"]["decision"] == "refer"
    assert api("GET", "/api/claims/CLM-1001")["decision"] is None


def test_the_documents_are_read_a_section_at_a_time():
    tools = {t.name: t for t in main.claim_tools(main.Api("t-3"), "CLM-1001")}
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
    assert claim["payment"] is None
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
    assert claim["failed_runs"][0]["thread_id"] == "t-4"
    assert claim["failed_runs"][0]["reason"] == "The run ended without a decision"


def test_a_failed_run_returns_the_claim_to_the_queue():
    with pytest.raises(RuntimeError, match="The model is unavailable"):
        main.run("CLM-1001", "t-5", failing())
    claim = api("GET", "/api/claims/CLM-1001")
    assert claim["status"] == "waiting"
    reason = "The run failed with RuntimeError: The model is unavailable"
    assert claim["failed_runs"][0]["reason"] == reason
    assert [step["detail"] for step in steps("CLM-1001")[-2:]] == [
        f"{reason}. The claim is back in the queue.",
        "Run t-5 ended",
    ]


def test_a_claim_whose_second_run_fails_is_left_for_a_handler():
    main.run("CLM-1001", "t-4", scripted("I can't decide."))
    with pytest.raises(RuntimeError):
        main.run("CLM-1001", "t-5", failing())
    claim = api("GET", "/api/claims/CLM-1001")
    assert claim["status"] == "left_for_handler"
    assert [run["thread_id"] for run in claim["failed_runs"]] == ["t-4", "t-5"]
    assert steps("CLM-1001")[-2]["detail"].endswith(
        "The claim has failed twice, so it is left for a handler."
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


def test_a_backend_call_that_keeps_failing_fails_the_run(monkeypatch):
    flaky(monkeypatch, "/api/policies/", failures=3)
    with pytest.raises(httpx.ConnectError):
        main.run("CLM-1001", "t-7", scripted(*READ_CLM_1001, "Unused."))
    claim = api("GET", "/api/claims/CLM-1001")
    assert claim["status"] == "waiting"
    assert claim["failed_runs"][0]["reason"] == (
        "The run failed with ConnectError: Connection refused"
    )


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


def test_a_crafted_id_cannot_reach_another_operation():
    tools = {t.name: t for t in main.claim_tools(main.Api("t-7"), "CLM-1001")}
    crafted = "CUS-3001/../../claims/CLM-1008"
    result = tools["get_claim_history"].invoke({"customer_id": crafted})
    assert result.startswith("Refused with HTTP 404")
    assert '"story"' not in result
    assert main.segment(crafted) == "CUS-3001%2F..%2F..%2Fclaims%2FCLM-1008"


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


def test_the_command_line_works_waiting_claims_oldest_first(monkeypatch, capsys):
    api("POST", "/api/claims/CLM-1001/start")
    worked = []

    def run(claim_id, thread_id):
        assert thread_id.startswith(f"{claim_id}-")
        worked.append(claim_id)
        return {
            "claim_id": claim_id,
            "status": "decided",
            "decision": {"decision": "refer", "payout": 0.0},
            "payment_state": None,
        }

    monkeypatch.setattr(cli, "run", run)
    assert cli.main([]) == 0
    assert len(worked) == 24
    assert worked[:3] == ["CLM-1008", "CLM-1011", "CLM-1018"]
    assert capsys.readouterr().out.splitlines()[0] == "CLM-1008  decided  refer"


def test_the_command_line_goes_on_when_a_run_fails(monkeypatch, capsys, caplog):
    worked = []

    def run(claim_id, thread_id):
        worked.append(claim_id)
        if claim_id == "CLM-1008":
            return main.run(claim_id, thread_id, failing())
        return {
            "claim_id": claim_id,
            "status": "decided",
            "decision": {"decision": "refer", "payout": 0.0},
            "payment_state": None,
        }

    monkeypatch.setattr(cli, "run", run)
    assert cli.main([]) == 1
    assert len(worked) == 25
    assert capsys.readouterr().out.splitlines()[:3] == [
        "CLM-1001  decided  refer",
        "CLM-1008  waiting  The run failed with RuntimeError: The model is "
        "unavailable. It is back in the queue for one more try",
        "CLM-1011  decided  refer",
    ]
    [failure] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert failure.getMessage().startswith(
        "agent.run.failed claim_id=CLM-1008 thread_id=CLM-1008-"
    )
    assert failure.exc_info is not None


def test_the_command_line_says_when_a_claim_is_left_for_a_handler(monkeypatch, capsys):
    monkeypatch.setattr(
        cli, "run", lambda claim_id, thread_id: main.run(claim_id, thread_id, failing())
    )
    assert cli.main(["CLM-1001"]) == 1
    assert cli.main(["CLM-1001"]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        "CLM-1001  left_for_handler  The run failed with RuntimeError: The model is "
        "unavailable. It has failed twice, so it is left for a handler"
    )


def test_the_command_line_says_why_it_cant_work_a_claim(capsys):
    api("POST", "/api/claims/CLM-1001/start")
    assert cli.main(["CLM-1001"]) == 1
    assert capsys.readouterr().out == (
        "CLM-1001  not worked: Claim CLM-1001 is in_progress, not waiting\n"
    )


@pytest.mark.parametrize(
    ("payment_state", "status", "line"),
    [
        ("paid", "decided", "CLM-1001  decided  approve $420.00  paid"),
        (
            None,
            "waiting_for_signoff",
            "CLM-1001  waiting_for_signoff  approve $420.00  not paid",
        ),
    ],
)
def test_the_report_on_an_approval(payment_state, status, line):
    claim = {
        "claim_id": "CLM-1001",
        "status": status,
        "decision": {"decision": "approve", "payout": 420.0},
        "payment_state": payment_state,
    }
    assert main.report(claim) == line


def test_the_report_on_a_run_without_a_decision():
    claim = {
        "claim_id": "CLM-1001",
        "status": "waiting",
        "decision": None,
        "failed_runs": [{"reason": "The run ended without a decision"}],
    }
    assert main.report(claim) == (
        "CLM-1001  waiting  The run ended without a decision. "
        "It is back in the queue for one more try"
    )


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = main.model()
    assert default.model_name == "deepseek/deepseek-v4.1-flash"
    assert default.reasoning_effort == "low"
    assert default.extra_body == {"provider": {"require_parameters": True}}
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    chosen = main.model()
    assert chosen.model_name == "openrouter/free"
    assert chosen.reasoning_effort is None
    assert chosen.extra_body is None


def test_the_model_retries_refused_calls_and_times_out(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    llm = main.model()
    assert llm.max_retries == 10
    assert llm.root_client.max_retries == 10
    assert llm.request_timeout == 60
