from pathlib import Path

from synapse_ai.agents.repair_agent import run_langchain_repair_agent


def test_langchain_repair_agent_delegates_to_safe_validation(monkeypatch, tmp_path: Path) -> None:
    captured: dict = {}

    def fake_loop(**kwargs):
        captured.update(kwargs)
        return "validated-result"

    monkeypatch.setattr("synapse_ai.agents.repair_agent.run_repair_loop", fake_loop)

    result = run_langchain_repair_agent(
        repo_root=tmp_path,
        repair_prompt="Fix the reported issue.",
        test_command="pytest -q",
        generated_tests=[{"path": "test_bug.py", "content": "def test_bug(): pass"}],
    )

    assert result == "validated-result"
    assert captured["max_attempts"] == 6
    assert captured["generated_tests"][0]["path"] == "test_bug.py"
