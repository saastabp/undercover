from agent.llm import model


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = model()
    assert default.model_name == "deepseek/deepseek-v4.1-flash"
    assert default.reasoning_effort == "low"
    assert default.extra_body == {"provider": {"require_parameters": True}}
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    chosen = model()
    assert chosen.model_name == "openrouter/free"
    assert chosen.reasoning_effort is None
    assert chosen.extra_body is None


def test_the_model_retries_refused_calls_and_times_out(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    llm = model()
    assert llm.max_retries == 10
    assert llm.root_client.max_retries == 10
    assert llm.request_timeout == 60
