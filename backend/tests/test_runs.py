import logging

TODOS = [
    {"content": "CLM-1001 trip delay", "status": "done"},
    {"content": "CLM-1008 baggage", "status": "in_progress"},
    {"content": "CLM-1011 passport", "status": "to_do"},
    {"content": "CLM-1018 trip delay", "status": "left_for_handler"},
]


def start(client, run_id, cap=5):
    return client.post("/api/runs", json={"run_id": run_id, "cap": cap})


def write(client, run_id, todos):
    return client.put(f"/api/runs/{run_id}/todos", json={"todos": todos})


def end(client, run_id, summary="Worked 2 claims."):
    return client.post(f"/api/runs/{run_id}/end", json={"summary": summary})


def test_there_is_no_current_run_before_the_first(client):
    response = client.get("/api/runs/current")
    assert response.status_code == 200
    assert response.json() is None


def test_a_run_keeps_its_latest_to_do_list(client):
    run = start(client, "run-1").json()
    assert run["cap"] == 5
    assert run["ended_at"] is None
    assert run["summary"] is None
    assert run["todos"] == []
    write(client, "run-1", [{"content": "CLM-1001 trip delay", "status": "to_do"}])
    assert write(client, "run-1", TODOS).status_code == 200
    current = client.get("/api/runs/current").json()
    assert current["run_id"] == "run-1"
    assert [(t["content"], t["status"]) for t in current["todos"]] == [
        (todo["content"], todo["status"]) for todo in TODOS
    ]
    assert [t["position"] for t in current["todos"]] == [1, 2, 3, 4]


def test_an_ended_run_has_its_summary_and_takes_no_more_changes(client):
    start(client, "run-1")
    run = end(client, "run-1", "Approved one claim and referred one.").json()
    assert run["summary"] == "Approved one claim and referred one."
    assert run["ended_at"] is not None
    late = write(client, "run-1", TODOS)
    assert late.status_code == 409
    assert late.json() == {"detail": "Run run-1 has ended"}
    assert end(client, "run-1").status_code == 409


def test_the_latest_run_started_is_the_current_run(client):
    start(client, "run-1")
    end(client, "run-1")
    start(client, "run-2", cap=2)
    current = client.get("/api/runs/current").json()
    assert current["run_id"] == "run-2"
    assert current["cap"] == 2


def test_runs_are_refused_when_they_make_no_sense(client):
    start(client, "run-1")
    again = start(client, "run-1")
    assert again.status_code == 409
    assert again.json() == {"detail": "Run run-1 already exists"}
    assert start(client, "run-2", cap=0).status_code == 422
    unknown = write(client, "run-9", TODOS)
    assert unknown.status_code == 404
    assert unknown.json() == {"detail": "Run run-9 not found"}
    assert end(client, "run-9").status_code == 404
    wrong = write(client, "run-1", [{"content": "CLM-1001", "status": "maybe"}])
    assert wrong.status_code == 422


def test_runs_log_each_key_operation(client, caplog):
    caplog.set_level(logging.INFO)
    headers = {"X-Request-ID": "req-9"}
    client.post("/api/runs", headers=headers, json={"run_id": "run-1", "cap": 5})
    client.put("/api/runs/run-1/todos", headers=headers, json={"todos": TODOS})
    client.post("/api/runs/run-1/end", headers=headers, json={"summary": "Done."})
    logged = [r for r in caplog.records if r.name == "undercover.runs"]
    assert {r.request_id for r in logged} == {"req-9"}
    assert [r.getMessage() for r in logged] == [
        "run.started run_id=run-1 cap=5",
        "todos.written run_id=run-1 items=4",
        "run.ended run_id=run-1",
    ]
