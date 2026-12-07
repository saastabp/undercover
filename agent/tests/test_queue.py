import json
import logging

import pytest
from langchain.agents.middleware import AgentState, ToolRetryMiddleware
from langchain_core.messages import AIMessage
from langgraph.runtime import Runtime

from agent import main, queue
from agent.tests.stubs import (
    FAILED_ONCE,
    FAILED_TWICE,
    REFER,
    SEEDED_CLAIMS,
    StubModel,
    agents,
    api,
    failing,
    referring,
    scripted,
    status,
    waiting,
)
from backend.documents import INSTRUCTIONS


def work(claim_id):
    return ("work_claim", {"claim_id": claim_id})


def todos(*items):
    listed = [{"content": content, "status": status} for content, status in items]
    return ("write_todos", {"todos": listed})


def run(llm, cap, claim_llm=None):
    """Run the queue on stubs, and return its outcome and the reports printed."""
    reports = []
    outcome = queue.run_queue("run-1", cap, llm, claim_llm or agents(), reports.append)
    return outcome, reports


def queue_run(cap):
    """A run of the queue whose claim agents refer, for calling its parts directly."""
    return queue.QueueRun("run-1", cap, agents(), lambda line: None)


def reminders(caplog):
    logged = [record.getMessage() for record in caplog.records]
    return [message for message in logged if message.startswith("queue.reminder")]


def test_the_to_do_list_is_stored_as_the_run_goes():
    llm = scripted(
        ("list_waiting_claims", {}),
        todos(("CLM-1001", "to_do"), ("CLM-1008", "to_do")),
        todos(("CLM-1001", "in_progress"), ("CLM-1008", "to_do")),
        work("CLM-1001"),
        todos(("CLM-1001", "done"), ("CLM-1008", "in_progress")),
        work("CLM-1008"),
        todos(("CLM-1001", "done"), ("CLM-1008", "done")),
        "Referred CLM-1001 and CLM-1008.",
    )
    outcome, reports = run(llm, cap=2)
    current = api("GET", "/api/runs/current")
    assert current["run_id"] == "run-1"
    assert [(t["content"], t["status"]) for t in current["todos"]] == [
        ("CLM-1001", "done"),
        ("CLM-1008", "done"),
    ]
    assert reports == ["CLM-1001  decided  refer", "CLM-1008  decided  refer"]
    assert outcome == queue.QueueOutcome(
        "Referred CLM-1001 and CLM-1008.", ["CLM-1001", "CLM-1008"], [], []
    )


def test_the_summary_is_the_queue_agents_final_reply_and_ends_the_run():
    run(scripted(work("CLM-1001"), "Referred CLM-1001."), cap=1)
    current = api("GET", "/api/runs/current")
    assert current["summary"] == "Referred CLM-1001."
    assert current["ended_at"] is not None


def test_a_run_whose_queue_agent_fails_still_ends_with_the_error():
    def replies():
        yield AIMessage(
            content="",
            tool_calls=[{"name": "list_waiting_claims", "args": {}, "id": "1"}],
        )
        raise RuntimeError("The model is unavailable")

    with pytest.raises(RuntimeError, match="The model is unavailable"):
        run(StubModel(messages=replies()), cap=2)
    current = api("GET", "/api/runs/current")
    failed = "The run failed with RuntimeError: The model is unavailable"
    assert current["summary"] == failed
    assert current["ended_at"] is not None


def test_an_interrupted_run_still_ends_and_says_what_stopped_it():
    def replies():
        yield AIMessage(
            content="",
            tool_calls=[{"name": "list_waiting_claims", "args": {}, "id": "1"}],
        )
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run(StubModel(messages=replies()), cap=2)
    current = api("GET", "/api/runs/current")
    assert current["summary"] == "The run was stopped by KeyboardInterrupt"
    assert current["ended_at"] is not None


def test_the_run_calls_the_backend_with_its_own_id():
    run_of_queue = queue_run(cap=5)
    assert run_of_queue.api.trace_id == "run-1"


def test_list_waiting_claims_gives_each_claims_id_date_type_and_amount():
    tools = {t.name: t for t in queue.queue_tools(queue_run(cap=5))}
    assert list(tools) == ["list_waiting_claims", "write_todos", "work_claim"]
    api("POST", "/api/claims/CLM-1001/start")
    listed = json.loads(tools["list_waiting_claims"].invoke({}))
    assert len(listed) == SEEDED_CLAIMS - 1
    assert listed[0]["claim_id"] == "CLM-1008"
    assert listed[0] == {
        "claim_id": "CLM-1008",
        "submitted_on": "2026-06-29",
        "claim_type": "trip_cancellation",
        "amount_claimed": "$2,440.00",
    }


def test_a_refused_to_do_list_goes_back_to_the_agent():
    write_todos = queue.queue_tools(queue_run(cap=1))[1]
    api("POST", "/api/runs", {"run_id": "run-1", "cap": 1})
    item = {"content": "CLM-1001", "status": "to_do"}
    assert write_todos.invoke({"todos": [item]}) == "Saved the to-do list."
    api("POST", "/api/runs/run-1/end", {"summary": "Done."})
    assert write_todos.invoke({"todos": [item]}).startswith("Refused with HTTP 409")


def test_the_cap_stops_the_run_starting_more_claims():
    llm = scripted(work("CLM-1001"), work("CLM-1008"), work("CLM-1011"), "Done.")
    outcome, reports = run(llm, cap=2)
    assert reports[-1] == "CLM-1011  not worked: this run's cap of 2 claims is reached"
    assert status("CLM-1011") == "waiting"
    assert len(waiting()) == SEEDED_CLAIMS - 2
    assert outcome.started == ["CLM-1001", "CLM-1008"]


AT_ONCE = [work("CLM-1001"), work("CLM-1008"), work("CLM-1011")]


def test_claims_asked_for_in_one_turn_are_held_to_the_cap():
    outcome, reports = run(scripted(AT_ONCE, "Done."), cap=1)
    assert len(outcome.started) == 1
    refused = [r for r in reports if r.endswith("this run's cap of 1 claim is reached")]
    assert len(refused) == 2
    assert len(waiting()) == SEEDED_CLAIMS - 1


def test_claims_asked_for_in_one_turn_are_worked_one_at_a_time(caplog):
    caplog.set_level(logging.INFO, logger="undercover")
    outcome, _ = run(scripted(AT_ONCE, "Done."), cap=3)
    logged = [record.getMessage().split()[0] for record in caplog.records]
    claim_events = [m for m in logged if m in ("queue.claim.start", "queue.claim.end")]
    assert claim_events == ["queue.claim.start", "queue.claim.end"] * 3
    assert sorted(outcome.started) == ["CLM-1001", "CLM-1008", "CLM-1011"]


def test_a_claim_that_isnt_waiting_is_not_worked_and_not_counted():
    api("POST", "/api/claims/CLM-1001/start")
    api("POST", "/api/claims/CLM-1001/decision", REFER)
    llm = scripted(work("CLM-1001"), work("CLM-1008"), "Done.")
    outcome, reports = run(llm, cap=1)
    assert reports == [
        "CLM-1001  not worked: Claim CLM-1001 is decided, not waiting",
        "CLM-1008  decided  refer",
    ]
    assert outcome.started == ["CLM-1008"]


def failed_then_tried_again():
    """A run of three claims where the second claim's agent fails on its first try."""
    llm = scripted(
        work("CLM-1001"),
        work("CLM-1008"),
        work("CLM-1011"),
        work("CLM-1008"),
        "Done.",
    )
    return run(llm, cap=3, claim_llm=agents({"CLM-1008": [failing(), referring()]}))


def test_a_failed_claim_does_not_stop_the_run():
    _, reports = failed_then_tried_again()
    assert reports[:3] == [
        "CLM-1001  decided  refer",
        f"CLM-1008  waiting  {FAILED_ONCE}",
        "CLM-1011  decided  refer",
    ]
    assert status("CLM-1001") == "decided"
    assert status("CLM-1011") == "decided"


def test_a_failed_claim_is_tried_again_and_decided():
    outcome, reports = failed_then_tried_again()
    assert reports[3] == "CLM-1008  decided  refer"
    claim = api("GET", "/api/claims/CLM-1008")
    assert claim["status"] == "decided"
    assert len(claim["failed_runs"]) == 1
    assert outcome.started == ["CLM-1001", "CLM-1008", "CLM-1011"]
    assert outcome.undecided == []


def test_a_claim_that_fails_twice_is_left_for_a_handler():
    llm = scripted(work("CLM-1008"), work("CLM-1008"), "Done.")
    outcome, reports = run(
        llm, cap=1, claim_llm=agents({"CLM-1008": [failing(), failing()]})
    )
    assert reports == [
        f"CLM-1008  waiting  {FAILED_ONCE}",
        f"CLM-1008  left_for_handler  {FAILED_TWICE}",
    ]
    assert status("CLM-1008") == "left_for_handler"
    assert outcome.undecided == ["CLM-1008"]
    assert outcome.missed == []


def test_the_check_sends_back_an_agent_finishing_under_its_cap(caplog):
    caplog.set_level(logging.INFO, logger="undercover")
    llm = scripted(
        work("CLM-1001"), work("CLM-1008"), "Done.", work("CLM-1011"), "Done."
    )
    outcome, reports = run(llm, cap=3)
    assert reminders(caplog) == [
        "queue.reminder run_id=run-1 reminder=1 missed=CLM-1011"
    ]
    assert len(reports) == 3
    assert status("CLM-1011") == "decided"
    assert outcome.missed == []


def test_the_check_sends_back_an_agent_finishing_with_a_failed_claim_waiting(caplog):
    caplog.set_level(logging.INFO, logger="undercover")
    llm = scripted(
        work("CLM-1001"), work("CLM-1008"), "Done.", work("CLM-1008"), "Done."
    )
    run(llm, cap=2, claim_llm=agents({"CLM-1008": [failing(), referring()]}))
    assert reminders(caplog) == [
        "queue.reminder run_id=run-1 reminder=1 missed=CLM-1008"
    ]
    assert status("CLM-1008") == "decided"


def test_the_reminder_names_the_missed_claims():
    check = queue.MissedClaimsCheck(queue_run(cap=2))
    finishing = AgentState(messages=[AIMessage(content="Done.")])
    sent_back = check.after_model(finishing, Runtime())
    assert sent_back is not None
    assert sent_back["jump_to"] == "model"
    assert "CLM-1001, CLM-1008." in sent_back["messages"][0].content
    call = {"name": "work_claim", "args": {"claim_id": "CLM-1001"}, "id": "1"}
    calling = AgentState(messages=[AIMessage(content="", tool_calls=[call])])
    assert check.after_model(calling, Runtime()) is None


def test_the_queue_agent_is_built_with_its_middleware(monkeypatch):
    seen = {}
    create_agent = queue.create_agent

    def spy(model, tools, system_prompt, middleware):
        seen["middleware"] = middleware
        return create_agent(
            model, tools=tools, system_prompt=system_prompt, middleware=middleware
        )

    monkeypatch.setattr(queue, "create_agent", spy)
    run(scripted(work("CLM-1001"), "Done."), cap=1)
    check, retry = seen["middleware"]
    assert isinstance(check, queue.MissedClaimsCheck)
    assert isinstance(retry, ToolRetryMiddleware)
    assert retry.max_retries == 2


def test_the_agents_are_given_their_own_instructions(monkeypatch):
    seen = {}

    def spy(name, create_agent):
        def wrapped(model, tools, system_prompt, middleware):
            seen[name] = system_prompt
            return create_agent(
                model, tools=tools, system_prompt=system_prompt, middleware=middleware
            )

        return wrapped

    monkeypatch.setattr(queue, "create_agent", spy("queue", queue.create_agent))
    monkeypatch.setattr(main, "create_agent", spy("claim", main.create_agent))
    run(scripted(work("CLM-1001"), "Done."), cap=1)
    assert seen == {
        "queue": (INSTRUCTIONS / "queue.md").read_text(),
        "claim": (INSTRUCTIONS / "claim.md").read_text(),
    }
