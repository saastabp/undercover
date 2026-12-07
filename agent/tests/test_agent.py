import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage

from agent import __main__ as cli
from agent import main
from backend.main import INSTRUCTIONS, app

REASON = "The flight was canceled for a crew problem, and every cost has a receipt."
TOOLS = [
    "get_claim",
    "get_policy",
    "get_claim_history",
    "get_policy_wording",
    "record_decision",
    "pay_claim",
]
READ_CLM_1001 = [
    ("get_claim", {"claim_id": "CLM-1001"}),
    ("get_policy", {"policy_id": "POL-2001"}),
    ("get_claim_history", {"customer_id": "CUS-3001"}),
    ("get_policy_wording", {}),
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


def decision(claim_id, verdict, payout):
    return (
        "record_decision",
        {
            "claim_id": claim_id,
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


@pytest.fixture(autouse=True)
def backend(monkeypatch):
    monkeypatch.setattr(main, "backend", lambda: TestClient(app))


def test_the_agent_decides_and_pays_a_claim_within_the_limit():
    llm = scripted(
        *READ_CLM_1001,
        decision("CLM-1001", "approve", 420),
        ("pay_claim", {"claim_id": "CLM-1001", "amount": 420}),
        "Approved $420.00 under section 3.",
    )
    claim = main.run("CLM-1001", "t-1", llm)
    assert claim["status"] == "decided"
    assert claim["decision"]["payout"] == 420.0
    assert claim["payment"]["authorized_by_name"] == "UnderCover Agent"
    recorded = steps("CLM-1001")
    kinds = [step["kind"] for step in recorded]
    assert kinds == ["note", *["tool_call", "tool_result"] * 6, "reply", "note"]
    assert recorded[0]["detail"] == "Run t-1 started"
    assert recorded[-1]["detail"] == "Run t-1 ended"
    calls = [
        step["detail"].split()[0] for step in recorded if step["kind"] == "tool_call"
    ]
    assert calls == TOOLS
    assert {step["thread_id"] for step in recorded} == {"t-1"}
    wording = next(s for s in recorded if s["detail"].startswith("get_policy_wording:"))
    assert wording["detail"].endswith(" ...")
    assert len(wording["detail"]) == main.RESULT_LIMIT + 4


def test_the_system_prompt_is_the_served_instructions(monkeypatch):
    seen = {}
    create_agent = main.create_agent

    def spy(model, tools, system_prompt):
        seen["prompt"] = system_prompt
        seen["tools"] = [tool.name for tool in tools]
        return create_agent(model, tools=tools, system_prompt=system_prompt)

    monkeypatch.setattr(main, "create_agent", spy)
    main.run("CLM-1001", "t-1", scripted("Nothing to decide yet."))
    assert seen["prompt"] == INSTRUCTIONS.read_text()
    assert seen["tools"] == TOOLS


def test_the_backend_blocks_the_agent_paying_over_the_limit():
    llm = scripted(
        decision("CLM-1008", "approve", 1250),
        ("pay_claim", {"claim_id": "CLM-1008", "amount": 1250}),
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
        decision("CLM-1001", "approve", 0),
        decision("CLM-1001", "refer", 0),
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


def failing():
    """A model that reads the claim, then fails as an unavailable provider would."""

    def replies():
        yield AIMessage(
            content="",
            tool_calls=[
                {"name": "get_claim", "args": {"claim_id": "CLM-1001"}, "id": "1"}
            ],
        )
        raise RuntimeError("The model is unavailable")

    return StubModel(messages=replies())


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


def test_a_claim_that_isnt_waiting_cant_be_worked():
    api("POST", "/api/claims/CLM-1001/start")
    with pytest.raises(main.ClaimUnavailableError, match="is in_progress, not waiting"):
        main.run("CLM-1001", "t-6", scripted("Unused."))
    with pytest.raises(main.ClaimUnavailableError, match="CLM-9999 not found"):
        main.run("CLM-9999", "t-6", scripted("Unused."))


def test_a_crafted_id_cannot_reach_another_operation():
    api("POST", "/api/claims/CLM-1008/start")
    api(
        "POST",
        "/api/claims/CLM-1008/decision",
        {
            "decision": "approve",
            "payout": 1250,
            "reason": REASON,
            "policy_section": "2",
        },
    )
    api("POST", "/api/claims/CLM-1008/sign-off", {"handler_id": "HND-01"})
    tools = {tool.name: tool for tool in main.claim_tools(main.Api("t-7"))}
    crafted = "CLM-1008/confirm-payment?handler_id=HND-01&x="
    result = tools["pay_claim"].invoke({"claim_id": crafted, "amount": 1250})
    assert result.startswith("Refused with HTTP 404")
    assert api("GET", "/api/claims/CLM-1008")["payment"] is None
    assert main.segment(crafted) == (
        "CLM-1008%2Fconfirm-payment%3Fhandler_id%3DHND-01%26x%3D"
    )


def test_steps_of_a_message():
    call = {"name": "get_claim", "args": {"claim_id": "CLM-1001"}, "id": "1"}
    message = AIMessage(content="Reading the claim.", tool_calls=[call])
    assert main.steps_of(message) == [
        ("reply", "Reading the claim."),
        ("tool_call", 'get_claim {"claim_id": "CLM-1001"}'),
    ]
    assert main.steps_of(HumanMessage(content="Work claim CLM-1001.")) == []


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
            raise RuntimeError("Rate limit exceeded")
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
        "CLM-1008  not worked: the run failed with RuntimeError (see the log)",
        "CLM-1011  decided  refer",
    ]
    [failure] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert failure.getMessage().startswith(
        "agent.run.failed claim_id=CLM-1008 thread_id=CLM-1008-"
    )
    assert failure.exc_info is not None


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
def test_the_outcome_of_an_approval(payment_state, status, line):
    claim = {
        "claim_id": "CLM-1001",
        "status": status,
        "decision": {"decision": "approve", "payout": 420.0},
        "payment_state": payment_state,
    }
    assert cli.outcome(claim) == line


def test_the_outcome_of_a_run_without_a_decision():
    claim = {"claim_id": "CLM-1001", "status": "waiting", "decision": None}
    assert cli.outcome(claim) == "CLM-1001  waiting  no decision"


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    assert main.model().model_name == "openai/gpt-6-luna"
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    assert main.model().model_name == "openrouter/free"


def test_the_model_retries_refused_calls(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    llm = main.model()
    assert llm.max_retries == 10
    assert llm.root_client.max_retries == 10
