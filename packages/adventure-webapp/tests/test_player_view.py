import json
import subprocess
import sys

from adventure_webapp.gangster_play import play_gangsters
from adventure_webapp.player_view import gangster_event, gangster_view, winter_event, winter_view
from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor
from adventure_webapp.winter_play import play_winter

SECRET = "SECRET_FEATURE_VALUE"


def responses():
    return [
        {
            "attempt": "Try the response.",
            "success": "The attempt succeeds.",
            "failure": "The attempt fails.",
            "effect": {"name": SECRET, "initial": "unknown", "success": "working", "failure": "unknown"},
        }
        for _ in range(6)
    ]


def test_winter_player_projection_hides_internal_facts_and_threat_selection():
    data = {name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")}
    data["responses"] = responses()
    flavor = WinterFlavor.from_dict(data)
    for seed in range(100):
        record = play_winter(seed, flavor=flavor)
        if SECRET in json.dumps(record["world"]):
            break
    else:
        raise AssertionError("no hidden feature generated")
    view = winter_view(record)
    assert view["view"] == "player" and view["replayable"] is False
    assert SECRET not in json.dumps(view)
    assert "world" not in view and "journal" not in view and "flavor" not in view
    assert all(event["type"] != "facts" for event in view["events"])
    assert all("threat" not in event for event in view["events"])
    assert all(SECRET not in json.dumps(winter_event(event)) for event in record["events"])


def test_gangster_player_projection_hides_internal_facts():
    flavor = {
        "targets": [{"text": "a witness", "type": "person"}] * 6,
        "places": ["a street"] * 6,
        "complications": ["a problem"] * 6,
        "responses": responses(),
    }
    for seed in range(100):
        record = play_gangsters(seed, mission_flavor=flavor)
        if SECRET in json.dumps(record["world"]):
            break
    else:
        raise AssertionError("no hidden feature generated")
    view = gangster_view(record)
    assert SECRET not in json.dumps(view)
    assert "world" not in view and "journal" not in view and "setup" not in view
    assert all("tce" not in turn for turn in view["turns"])
    assert all(SECRET not in json.dumps(gangster_event({"type": "turn", "turn": turn})) for turn in record["turns"])


def test_cli_player_view_is_explicitly_not_a_replay_record():
    for command in ("winter", "gangsters"):
        result = subprocess.run(
            [sys.executable, "-m", "adventure_webapp.cli", command, "--seed", "42", "--player-view"],
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.loads(result.stdout)
        assert data["view"] == "player" and data["replayable"] is False
        assert "world" not in data and "journal" not in data


def test_interactive_player_view_hides_internal_feature_from_both_streams(tmp_path):
    data = {name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")}
    data["responses"] = responses()
    flavor = WinterFlavor.from_dict(data)
    seed = next(seed for seed in range(100) if SECRET in json.dumps(play_winter(seed, flavor=flavor)["world"]))
    path = tmp_path / "flavor.json"
    path.write_text(json.dumps(data))
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "adventure_webapp.cli",
            "winter",
            "--seed",
            str(seed),
            "--interactive",
            "--player-view",
            "--flavor",
            str(path),
        ],
        input="\n" * 100,
        check=True,
        capture_output=True,
        text=True,
    )
    assert SECRET not in result.stdout
    assert SECRET not in result.stderr
    assert json.loads(result.stdout)["replayable"] is False
