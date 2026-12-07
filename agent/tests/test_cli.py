import importlib.util
import logging
from pathlib import Path

import dotenv
import pytest

from agent import __main__ as cli
from agent import main, queue
from agent.tests.stubs import (
    FAILED_ONCE,
    FAILED_TWICE,
    SEEDED_CLAIMS,
    agents,
    api,
    failing,
    referring,
    scripted,
    waiting,
)

AGENT = Path(cli.__file__).parent
MODULES = sorted(path.stem for path in AGENT.glob("*.py") if path.stem != "__init__")


def claim_models(monkeypatch, *models):
    """Give the command line's claim agents these models, one per claim worked."""
    given = iter(models)
    monkeypatch.setattr(main, "model", lambda: next(given))


def no_queue(run_id, cap, on_report):
    raise AssertionError("This command line doesn't run the queue agent")


def fake_queue(caps, outcome):
    """A queue run that records its cap, reports one claim and returns an outcome."""

    def run_queue(run_id, cap, on_report):
        assert run_id.startswith("run-")
        caps.append(cap)
        on_report("CLM-1001  decided  refer")
        return outcome

    return run_queue


def test_the_command_line_works_named_claims_in_order(monkeypatch, capsys, caplog):
    claim_models(monkeypatch, referring(), failing(), referring())
    monkeypatch.setattr(cli, "run_queue", no_queue)
    assert cli.main(["CLM-1001", "CLM-1008", "CLM-1011"]) == 1
    assert capsys.readouterr().out.splitlines() == [
        "CLM-1001  decided  refer",
        f"CLM-1008  waiting  {FAILED_ONCE}",
        "CLM-1011  decided  refer",
    ]
    [failure] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert failure.getMessage().startswith(
        "agent.run.failed claim_id=CLM-1008 thread_id=CLM-1008-"
    )
    assert failure.exc_info is not None


def test_the_command_line_works_a_named_claim_without_the_queue_agent(
    monkeypatch, capsys
):
    claim_models(monkeypatch, referring())
    monkeypatch.setattr(cli, "run_queue", no_queue)
    assert cli.main(["CLM-1011"]) == 0
    assert capsys.readouterr().out == "CLM-1011  decided  refer\n"
    assert len(waiting()) == SEEDED_CLAIMS - 1


def test_the_command_line_says_when_a_claim_is_left_for_a_handler(monkeypatch, capsys):
    claim_models(monkeypatch, failing(), failing())
    assert cli.main(["CLM-1001"]) == 1
    assert cli.main(["CLM-1001"]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        f"CLM-1001  left_for_handler  {FAILED_TWICE}"
    )


def test_the_command_line_says_why_it_cant_work_a_claim(capsys):
    api("POST", "/api/claims/CLM-1001/start")
    assert cli.main(["CLM-1001"]) == 1
    assert capsys.readouterr().out == (
        "CLM-1001  not worked: Claim CLM-1001 is in_progress, not waiting\n"
    )


def test_the_command_line_runs_the_queue_with_the_cap_given_or_every_claim(
    monkeypatch, capsys
):
    caps = []
    outcome = queue.QueueOutcome("Referred CLM-1001.", ["CLM-1001"], [], [])
    monkeypatch.setattr(cli, "run_queue", fake_queue(caps, outcome))
    assert cli.main(["--cap", "5"]) == 0
    assert cli.main([]) == 0
    assert caps == [5, SEEDED_CLAIMS]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("Run run-")
    assert lines[0].endswith(": up to 5 claims")
    assert lines[1:4] == ["CLM-1001  decided  refer", "", "Referred CLM-1001."]


def test_the_command_line_says_1_claim_for_a_cap_of_one(monkeypatch, capsys):
    outcome = queue.QueueOutcome("Referred CLM-1001.", ["CLM-1001"], [], [])
    monkeypatch.setattr(cli, "run_queue", fake_queue([], outcome))
    assert cli.main(["--cap", "1"]) == 0
    assert capsys.readouterr().out.splitlines()[0].endswith(": up to 1 claim")


def test_the_command_line_fails_a_run_that_left_a_claim_undecided(monkeypatch):
    outcome = queue.QueueOutcome(
        "CLM-1001 failed twice.", ["CLM-1001"], ["CLM-1001"], []
    )
    monkeypatch.setattr(cli, "run_queue", fake_queue([], outcome))
    assert cli.main(["--cap", "1"]) == 1


def test_an_agent_that_keeps_refusing_is_let_go_and_the_misses_reported(
    monkeypatch, capsys, caplog
):
    caplog.set_level(logging.INFO, logger="undercover")
    llm = scripted(
        ("work_claim", {"claim_id": "CLM-1001"}), "Done.", "Done.", "Done.", "Done."
    )

    def stubbed(run_id, cap, on_report):
        return queue.run_queue(run_id, cap, llm, agents(), on_report)

    monkeypatch.setattr(cli, "run_queue", stubbed)
    assert cli.main(["--cap", "3"]) == 1
    reminders = [m for m in caplog.messages if m.startswith("queue.reminder")]
    assert len(reminders) == queue.MAX_REMINDERS
    assert capsys.readouterr().out.splitlines()[-1] == (
        "Missed, still waiting within the cap: CLM-1008, CLM-1011"
    )


@pytest.mark.parametrize("argv", [[], ["--cap", "5"]])
def test_the_command_line_says_when_no_claims_are_waiting(argv, monkeypatch, capsys):
    monkeypatch.setattr(cli, "waiting_claims", lambda api: [])
    monkeypatch.setattr(cli, "run_queue", no_queue)
    assert cli.main(argv) == 0
    assert capsys.readouterr().out == "No claims are waiting.\n"


def test_the_command_line_says_when_the_run_fails(monkeypatch, capsys, caplog):
    def broken(run_id, cap, on_report):
        raise RuntimeError("The model is unavailable")

    monkeypatch.setattr(cli, "run_queue", broken)
    assert cli.main(["--cap", "2"]) == 1
    assert capsys.readouterr().out.splitlines()[-1] == (
        "The run failed with RuntimeError: The model is unavailable"
    )
    [failure] = [record for record in caplog.records if record.levelname == "ERROR"]
    assert failure.exc_info is not None


@pytest.mark.parametrize("argv", [["--cap", "0"], ["--cap", "5", "CLM-1001"]])
def test_the_command_line_refuses_a_bad_cap(argv):
    with pytest.raises(SystemExit):
        cli.main(argv)


def test_the_command_line_loads_the_env_file(monkeypatch):
    loaded = []
    monkeypatch.setattr(cli, "load_dotenv", lambda **kwargs: loaded.append(kwargs))
    monkeypatch.setattr(cli, "waiting_claims", lambda api: [])
    cli.main([])
    assert loaded == [{"override": True}]


@pytest.mark.parametrize("module", MODULES)
def test_importing_a_module_reads_no_env_file(module, monkeypatch):
    loaded = []
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: loaded.append(1))
    spec = importlib.util.spec_from_file_location(
        f"fresh_{module}", AGENT / f"{module}.py"
    )
    assert spec is not None
    assert spec.loader is not None
    spec.loader.exec_module(importlib.util.module_from_spec(spec))
    assert loaded == []
