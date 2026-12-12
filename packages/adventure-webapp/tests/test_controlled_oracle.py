import pytest
from fastapi.testclient import TestClient
from fused.events import read_all
from fused.tce import World, parse

from adventure_webapp.app import app
from adventure_webapp.engine import AdventureEngine
from adventure_webapp.oracle import create_oracle, interpret_action


def test_oracle_checks_options_and_reacts_to_outcome():
    oracle = create_oracle("veiled-archive", 42, "Elaria", "recover Wyldfyre", "archive", "rivals")
    first = oracle.proposal()
    assert len({first["obvious"], first["option"], first["odd"]}) == 3
    oracle.resolve(first["obvious"], "failure", False)
    assert oracle.stage_index == 0
    assert oracle.proposal()["obvious"] != first["obvious"]
    with pytest.raises(ValueError, match="open target"):
        oracle.world.execute(parse("The hero attempts the obstacle using the stealth."))
    oracle.resolve(first["option"], "partial", False)
    assert oracle.stage_index == 1
    with pytest.raises(ValueError, match="current oracle option"):
        oracle.validate_pick(first["odd"])
    second = oracle.proposal()
    oracle.resolve(second["odd"], "success", False)
    final = oracle.proposal()
    oracle.resolve(final["obvious"], "success", False)
    assert oracle.stage_index == 2  # objective remains open until the clock completes
    oracle.resolve(final["option"], "partial", True)
    assert oracle.stage_index == 3
    with pytest.raises(ValueError, match="already resolved"):
        oracle.proposal()


def test_playthrough_log_replays_controlled_state(tmp_path):
    engine = AdventureEngine()
    game = engine.create_game(template_id="goblin-gangsters", seed=42, oracle_mode="tce", bundle_root=tmp_path)
    assert game.oracle is not None
    for _ in range(30):
        if game.completed:
            break
        engine.resolve_pick(game.game_id, "obvious")
    assert game.completed
    assert game.scene.objective == "plant secret information"
    events = read_all(tmp_path / "events.jsonl")
    scene = next(e for e in events if e["type"] == "fused.scene.created")
    assert scene["data"]["payload"]["scene"]["objective"] == game.scene.objective
    setup = next(e for e in events if e["fused"]["kind"] == "tce-setup")
    turns = [e for e in events if e["fused"]["kind"] == "tce-turn"]
    replayed = World()
    replayed.execute(parse(setup["data"]["payload"]["initial_tce"]))
    for event in turns:
        for statement in event["data"]["payload"]["tce"]:
            replayed.execute(parse(statement))
    assert replayed.entities == game.oracle.world.entities
    assert game.oracle.stage_index == 3
    assert all(t.tce for t in game.turns if t.picked)
    assert engine.to_dict(game)["tce"]["world"] == replayed.entities


def test_api_chooses_controlled_oracle_and_exports_journal():
    client = TestClient(app)
    result = client.post("/api/games", json={"template_id": "goblin-gangsters", "seed": 42})
    assert result.status_code == 200
    game = result.json()
    assert game["oracle_mode"] == "tce"
    assert game["tce"]["setup"]["faces"] == [6, 1, 1, 6]
    assert game["pending"]["choice_descriptions"]["obvious"]
    result = client.post(f"/api/games/{game['game_id']}/choose", json={"pick": "option"})
    assert result.status_code == 200
    assert result.json()["turn"]["tce"]
    story = client.get(f"/api/games/{game['game_id']}/story").json()
    assert story["tce"]["journal"]


def test_controlled_choice_checks_target_and_location():
    world = World()
    world.execute(parse('The hero has location "here". The lead has location "there". The lead has status "open".'))
    with pytest.raises(ValueError, match="same location"):
        world.execute(parse("The hero attempts the lead using the contacts."))
    with pytest.raises(ValueError, match="unknown approach"):
        world.execute(parse("The hero attempts the lead using the magic."))


@pytest.mark.parametrize("category", ["obvious", "option", "odd"])
def test_ambush_facts_and_outcomes_are_grounded_and_replayable(category):
    oracle = create_oracle("goblin-ambush", 42, "Elaria", "hold the pass", "road", "goblins")
    first = oracle.proposal()
    assert "opening" in first["situation"]
    assert "rocky slope" in first["situation"]
    assert len(set(first["descriptions"].values())) == 3
    oracle.resolve(first[category], "failure", False, {"ticks": 0, "resolve_lost": 1})
    next_turn = oracle.proposal()
    assert "close combat" in next_turn["situation"]
    assert oracle.world.entities["hero"]["resolve"] == 2
    oracle.resolve(next_turn["option"], "success", False, {"ticks": 2, "resolve_lost": 0})
    assert oracle.world.entities["combat"]["effort"] == 1
    replay = World()
    replay.execute(parse(oracle.initial_tce))
    for line in oracle.journal:
        replay.execute(parse(line))
    assert replay.entities == oracle.world.entities


def test_ambush_combat_uses_each_success_and_ends_on_defeat():
    import random

    from adventure_webapp import ambush

    class Dice(random.Random):
        def __init__(self, values):
            self.values = iter(values)

        def randint(self, a, b):
            return next(self.values)

    oracle = create_oracle("goblin-ambush", 42, "Elaria", "hold the pass", "road", "goblins")
    first = oracle.proposal()
    result = ambush.roll(oracle.world, Dice([4, 6]))
    assert result["difficulty"] == 4
    assert result["ticks"] == 2
    oracle.resolve(first["obvious"], "success", False, result)
    second = oracle.proposal()
    result = ambush.roll(oracle.world, Dice([1, 1]))
    assert result["difficulty"] == 5
    assert result["critical_failure"]
    assert result["resolve_lost"] == 2
    oracle.resolve(second["obvious"], "failure", False, result)
    third = oracle.proposal()
    result = ambush.roll(oracle.world, Dice([2, 3]))
    oracle.resolve(third["option"], "failure", False, result)
    assert oracle.world.entities["hero"]["resolve"] == 0
    assert oracle.world.entities["combat"]["status"] == "defeated"
    assert oracle.world.entities["combat"]["effort"] == 1
    with pytest.raises(ValueError, match="already resolved"):
        oracle.proposal()


def test_ambush_does_not_use_missing_scene_features():
    oracle = create_oracle("goblin-ambush", 42, "Elaria", "hold the pass", "road", "goblins")
    oracle.world.entities["slope"]["status"] = "gone"
    with pytest.raises(ValueError, match="feature unavailable: slope"):
        oracle.proposal()


def test_ambush_game_reports_victory_and_loss_separately():
    results = set()
    for seed in range(50):
        engine = AdventureEngine()
        game = engine.create_game(template_id="goblin-ambush", seed=seed, oracle_mode="tce")
        assert game.oracle is not None
        while not game.completed:
            result = engine.resolve_pick(game.game_id, "obvious")
        combat = game.oracle.world.entities["combat"]
        results.add(result["result"])
        assert result["clock"]["completed"] == (combat["status"] == "resolved")
        assert result["result"] == combat["status"]
        replay = World()
        replay.execute(parse(game.oracle.initial_tce))
        for line in game.oracle.journal:
            replay.execute(parse(line))
        assert replay.entities == game.oracle.world.entities
    assert results == {"resolved", "defeated"}


def test_every_mission_action_has_one_target_appropriate_verb():
    assert [interpret_action(1, target) for target in range(6)] == [
        "purchase",
        "kidnap",
        "kidnap",
        "kidnap",
        "kidnap",
        "purchase",
    ]
    assert [interpret_action(5, target) for target in range(6)] == [
        "plant",
        "frame",
        "frame",
        "frame",
        "frame",
        "plant",
    ]
    assert all(interpret_action(action, target) for action in range(6) for target in range(6))
    with pytest.raises(ValueError):
        interpret_action(-1, 0)


def test_completed_clock_does_not_skip_controlled_stages():
    engine = AdventureEngine()
    game = engine.create_game(seed=42, segments=1, oracle_mode="tce")
    for _ in range(30):
        if game.completed:
            break
        engine.resolve_pick(game.game_id, "obvious")
    assert game.completed
    assert game.oracle is not None
    assert game.oracle.stage_index == 3
    assert {turn.beat_title for turn in game.turns} == {
        "Find a lead",
        "Approach the objective",
        "Complete the objective",
    }


def test_cli_exports_json_and_writes_bundle(tmp_path):
    import json
    import subprocess
    import sys

    output = tmp_path / "playthrough.json"
    bundle = tmp_path / "bundle"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "adventure_webapp.cli",
            "demo",
            "--oracle",
            "tce",
            "--turns",
            "1",
            "--export",
            str(output),
            "--bundle",
            str(bundle),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(output.read_text())["tce"]["journal"]
    assert (bundle / "events.jsonl").exists()
