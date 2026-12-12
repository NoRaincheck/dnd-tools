import io
import json
import runpy
import urllib.request
from pathlib import Path

request = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts/benchmark_llm_oracle.py"))["request"]
run_game = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts/benchmark_llm_oracle.py"))["run_game"]


def test_benchmark_passes_server_model_key_and_thinking_option(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"] = req.full_url
        seen["authorization"] = req.get_header("Authorization")
        seen["payload"] = json.loads(req.data)
        seen["timeout"] = timeout
        return io.BytesIO(
            json.dumps({"choices": [{"message": {"content": '{"ok":true}'}, "finish_reason": "stop"}]}).encode()
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    result = request("http://127.0.0.1:8888/v1", [], {}, 20, "the-model", "test-key", True)
    assert seen["url"] == "http://127.0.0.1:8888/v1/chat/completions"
    assert seen["authorization"] == "Bearer test-key"
    assert seen["payload"]["model"] == "the-model"
    assert seen["payload"]["enable_thinking"] is False
    assert "test-key" not in json.dumps(result)


def test_benchmark_records_player_facing_controlled_choices():
    result = run_game("", "goblin-ambush", 42, "tce", 1, 6, "", "", True)
    record = result["records"][0]
    assert record["choice_descriptions"]["obvious"]
    assert record["choice_descriptions"]["obvious"] != record["options"]["obvious"]
