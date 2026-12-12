import pytest
from fastapi.testclient import TestClient
from fused.events import read_all
from fused.tce import World, parse

from adventure_webapp.app import app
from adventure_webapp.engine import AdventureEngine
from adventure_webapp.oracle import create_oracle, interpret_action


def test_authored_interaction_effects_drive_later_choices_and_replay():
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    oracle = create_oracle("goblin-gangsters", 42, "Goblin", "", "", "", flavor)
    records = oracle.proposal()["obvious"]
    assert records.endswith("using the records.")
    oracle.resolve(records, "failure", False)
    feature = oracle.world.entities["feature_interaction_lead_records"]
    assert feature["status"] == "not identified"
    assert feature["visibility"] == "known"
    source = feature["source"]
    assert isinstance(source, str)
    assert oracle.journal[int(source.split(":")[1]) - 1] == records
    assert records in oracle.proposal().values()
    oracle.resolve(records, "success", False)
    assert oracle.world.entities["feature_interaction_lead_records"]["status"] == "identified"
    source = oracle.world.entities["feature_interaction_lead_records"]["source"]
    assert isinstance(source, str)
    assert oracle.journal[int(source.split(":")[1]) - 1] == records
    oracle.resolve(oracle.proposal()["obvious"], "success", False)
    assert oracle.stage_index == 2
    offered = set(oracle._commands().values())
    for _ in range(6):
        if any(command.endswith("using the teamwork.") for command in offered):
            break
        oracle.resolve(oracle.proposal()["obvious"], "failure", False)
        offered.update(oracle._commands().values())
    assert any(command.endswith("using the teamwork.") for command in offered)
    replayed = World()
    replayed.execute(parse(oracle.initial_tce))
    for line in oracle.journal:
        replayed.execute(parse(line))
    assert replayed.entities == oracle.world.entities


def test_interaction_effect_does_not_invent_unconfigured_partial_result():
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    oracle = create_oracle("goblin-gangsters", 42, "Goblin", "", "", "", flavor)
    oracle.resolve(oracle.proposal()["obvious"], "partial", False)
    assert "feature_interaction_lead_records" not in oracle.world.entities


@pytest.mark.parametrize(
    "effect",
    [
        {"name": "file"},
        {"name": "file", "success": "found", "failure": ""},
        {"name": "file", "success": "found", "failure": "missing", "visibility": "secret"},
        {"name": "file", "success": "found", "failure": "missing", "other": "value"},
    ],
)
def test_interaction_effect_rejects_invalid_configuration(effect):
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    flavor["interactions"]["lead"][0]["effect"] = effect
    with pytest.raises(ValueError):
        create_oracle("goblin-gangsters", 42, "Goblin", "", "", "", flavor)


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


def test_mission_flavor_configures_action_table_and_type_interpretation():
    from adventure_webapp.oracle import validate_mission_flavor

    flavor = {
        "targets": [
            {"text": f"target-{i}", "type": kind} for i, kind in enumerate(("information", "person", "goods") * 2)
        ],
        "places": [f"place-{i}" for i in range(6)],
        "complications": [f"complication-{i}" for i in range(6)],
        "actions": [
            {"text": f"action-{i}", "verbs": {kind: f"verb-{i}-{kind}" for kind in ("information", "person", "goods")}}
            for i in range(6)
        ],
    }
    seen = set()
    for seed in range(150):
        oracle = create_oracle("goblin-gangsters", seed, "Goblin", "", "", "", flavor)
        setup = oracle.setup
        action, target = setup["faces"][:2]
        kind = flavor["targets"][target - 1]["type"]
        assert setup["action"] == f"action-{action - 1}"
        assert setup["objective"] == f"verb-{action - 1}-{kind} target-{target - 1}"
        assert oracle.world.entities["mission"]["name"] == setup["objective"]
        seen.add((action, kind))
    assert len(seen) == 18
    for invalid in ([], [{"text": "a", "verbs": {}}] * 6, [{"text": "", "verbs": {}}] * 6):
        with pytest.raises(ValueError):
            validate_mission_flavor({**flavor, "actions": invalid})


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


def test_configurable_mission_flavor_drives_tce_and_api():
    flavor = {
        "targets": [{"text": f"target {i}", "type": "person"} for i in range(6)],
        "places": [f"place {i}" for i in range(6)],
        "complications": [f"problem {i}" for i in range(6)],
    }
    client = TestClient(app)
    response = client.post("/api/games", json={"template_id": "goblin-gangsters", "seed": 42, "mission_flavor": flavor})
    assert response.status_code == 200
    game = response.json()
    setup = game["tce"]["setup"]
    assert setup["faces"] == [6, 1, 1, 6]
    assert setup["target_type"] == "person"
    assert setup["objective"] == "frame target 0"
    assert setup["location"] == "place 0"
    assert setup["complication"] == "problem 5"
    assert setup["flavor"] == flavor
    assert game["tce"]["world"]["mission"]["name"] == setup["objective"]
    result = client.post(f"/api/games/{game['game_id']}/choose", json={"pick": "obvious"})
    assert result.status_code == 200
    assert result.json()["turn"]["tce"]
    invalid = {**flavor, "targets": [{"text": "unknown", "type": "artifact"}] * 6}
    response = client.post("/api/games", json={"template_id": "goblin-gangsters", "mission_flavor": invalid})
    assert response.status_code == 400
    assert "target text" in response.json()["detail"]
    response = client.post("/api/games", json={"template_id": "veiled-archive", "mission_flavor": flavor})
    assert response.status_code == 400


def test_successful_preparation_does_not_tick_clock_or_complete_mission(monkeypatch):
    engine = AdventureEngine()
    game = engine.create_game(template_id="goblin-gangsters", seed=42, oracle_mode="tce", segments=1)
    oracle = game.oracle
    assert oracle is not None
    oracle.world.execute(
        parse(
            'The lead has status "resolved". The obstacle has status "resolved". '
            'The mission has status "open". The mission has failures 2.'
        )
    )
    game.turns.clear()
    turn = engine._ensure_next_turn(game)
    assert turn is not None and "preparation" in turn.choices["odd"]
    calls = []

    def roll(actor, clock=None):
        calls.append(clock)
        return {"valid": True, "outcome": "success", "ticks": 2, "consequence": [], "rolls": [6]}

    monkeypatch.setattr(game.fstate, "action_roll", roll)
    result = engine.resolve_pick(game.game_id, "odd")
    assert calls == [None]
    assert result["clock"]["ticks"] == 0
    assert result["turn"]["roll"]["ticks"] == 0
    assert not result["completed"]
    assert oracle.world.entities["mission"]["status"] == "open"
    assert oracle.world.entities["preparation"]["status"] == "ready"
    assert result["turn"]["tce"][-1] == 'The preparation has status "ready".'


def test_preparation_cannot_finish_even_when_clock_was_already_full():
    oracle = create_oracle("goblin-gangsters", 42, "hero", "objective", "city", "rivals")
    oracle.world.execute(
        parse(
            'The lead has status "resolved". The obstacle has status "resolved". '
            'The mission has status "open". The mission has failures 2.'
        )
    )
    preparation = oracle.proposal()["odd"]
    oracle.resolve(preparation, "success", True)
    assert oracle.world.entities["mission"]["status"] == "open"
    assert oracle.world.entities["preparation"]["status"] == "ready"


def test_mission_flavor_configures_supported_interactions_and_tracks_descriptions():
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    oracle = create_oracle("goblin-gangsters", 42, "hero", "objective", "city", "rivals", flavor)
    first = oracle.proposal()
    assert first["obvious"].endswith("using the records.")
    assert "newspaper files" in first["descriptions"]["obvious"]
    assert "plant a stolen ledger" in first["descriptions"]["obvious"]
    oracle.resolve(first["obvious"], "success", False)
    second = oracle.proposal()
    oracle.resolve(second["obvious"], "success", False)
    mission = oracle.proposal()
    assert "preparation" in mission["odd"]
    assert "before attempting" in mission["descriptions"]["odd"]
    oracle.resolve(mission["odd"], "success", True)
    after = oracle.proposal()
    assert "deception" in after["obvious"]
    assert "cover story" in after["descriptions"]["obvious"]
    assert oracle.world.entities["mission"]["status"] == "open"


def test_mission_interaction_configuration_rejects_unsupported_or_duplicate_methods():
    from adventure_webapp.oracle import validate_mission_flavor

    flavor = {
        "targets": [{"text": "person", "type": "person"}] * 6,
        "places": ["place"] * 6,
        "complications": ["complication"] * 6,
    }
    with pytest.raises(ValueError, match="unsupported or duplicate"):
        validate_mission_flavor(
            {
                **flavor,
                "interactions": {
                    "lead": [
                        {"method": "magic", "description": "use magic"},
                        {"method": "records", "description": "use records"},
                        {"method": "contacts", "description": "ask contacts"},
                    ]
                },
            }
        )
    with pytest.raises(ValueError, match="unsupported or duplicate"):
        validate_mission_flavor(
            {
                **flavor,
                "interactions": {
                    "lead": [
                        {"method": "records", "description": "use records"},
                        {"method": "records", "description": "read again"},
                        {"method": "contacts", "description": "ask contacts"},
                    ]
                },
            }
        )


def test_default_description_matches_command_after_preparation():
    oracle = create_oracle("goblin-gangsters", 42, "hero", "objective", "city", "rivals")
    oracle.world.execute(
        parse(
            'The lead has status "resolved". The obstacle has status "resolved". '
            'The mission has status "open". The mission has failures 2.'
        )
    )
    oracle.resolve(oracle.proposal()["odd"], "success", True)
    proposal = oracle.proposal()
    assert "diversion" in proposal["obvious"]
    assert "diversion" in proposal["descriptions"]["obvious"]
    assert "preparation" in proposal["option"]
    assert "Prepare" in proposal["descriptions"]["option"]


@pytest.mark.parametrize("require_clear_route", [False, True])
def test_feature_precondition_controls_options_and_rejects_stale_choice(require_clear_route: bool):
    import json
    from pathlib import Path

    from adventure_webapp.response_effects import initial_effect, outcome_effect

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    if require_clear_route:
        diversion = next(entry for entry in flavor["interactions"]["mission"] if entry["method"] == "diversion")
        diversion["requires"] = [diversion["requires"], {"feature": "a spare passage", "status": "clear"}]
    oracle = create_oracle("goblin-gangsters", 42, "hero", "objective", "city", "rivals", flavor)
    oracle.world.execute(
        parse(
            'The lead has status "resolved". The obstacle has status "resolved". '
            'The mission has status "open". The mission has failures 1.'
        )
    )

    def choices():
        proposal = oracle.proposal()
        return [proposal[key] for key in ("obvious", "option", "odd")]

    assert not any("diversion" in command for command in choices())
    response = flavor["responses"][3]
    oracle.world.execute(parse(" ".join(initial_effect("complication_1", response, "a railway station"))))
    assert not any("diversion" in command for command in choices())
    oracle.world.execute(parse(" ".join(outcome_effect("complication_1", response, True, oracle.world.entities))))
    if require_clear_route:
        assert not any("diversion" in command for command in choices())
        oracle.world.execute(
            parse(
                'The feature_passage has name "a spare passage". The feature_passage has status "clear". '
                'The feature_passage has location "a railway station". The feature_passage has visibility "known".'
            )
        )
    command = next(command for command in choices() if "diversion" in command)
    oracle.validate_pick(command)
    oracle.world.execute(parse('The feature_1 has location "a distant roof".'))
    assert not any("diversion" in option for option in choices())
    with pytest.raises(ValueError, match="current oracle option"):
        oracle.validate_pick(command)
    oracle.world.execute(parse('The feature_1 has location "a railway station".'))
    assert command in choices()
    oracle.world.execute(parse('The hero has location "".'))
    assert not any("diversion" in option for option in oracle._commands().values())
    with pytest.raises(ValueError, match="same location"):
        oracle.proposal()
    oracle.world.execute(parse('The hero has location "a railway station".'))
    oracle.world.execute(parse('The feature_1 has status "blocked".'))
    with pytest.raises(ValueError, match="current oracle option"):
        oracle.validate_pick(command)


def test_conditional_interactions_need_valid_conditions_and_unconditional_choices():
    from adventure_webapp.oracle import validate_mission_flavor

    data = {
        "targets": [{"text": "witness", "type": "person"}] * 6,
        "places": ["street"] * 6,
        "complications": ["problem"] * 6,
    }
    entries = [{"method": method, "description": method} for method in ("contacts", "records", "surveillance")]
    conditional = {"method": "witnesses", "description": "ask", "requires": {"feature": "device", "status": "working"}}
    validate_mission_flavor({**data, "interactions": {"lead": [*entries, conditional]}})
    with pytest.raises(ValueError, match="three unconditional"):
        validate_mission_flavor({**data, "interactions": {"lead": [*entries[:2], conditional]}})
    with pytest.raises(ValueError, match="feature name and status"):
        validate_mission_flavor(
            {**data, "interactions": {"lead": [*entries, {**conditional, "requires": {"status": "working"}}]}}
        )


def test_hidden_feature_never_unlocks_a_player_facing_conditional_choice():
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    oracle = create_oracle("goblin-gangsters", 42, "hero", "objective", "city", "rivals", flavor)
    oracle.world.execute(
        parse(
            'The lead has status "resolved". The obstacle has status "resolved". '
            'The mission has status "open". The mission has failures 1. '
            'The feature_1 has name "a route through the blackout". '
            'The feature_1 has status "found". The feature_1 has location "a railway station". '
            'The feature_1 has visibility "hidden".'
        )
    )

    def commands():
        proposal = oracle.proposal()
        return [proposal[key] for key in ("obvious", "option", "odd")]

    assert not any("diversion" in command for command in commands())
    oracle.world.execute(parse('The feature_1 has visibility "known".'))
    command = next(command for command in commands() if "diversion" in command)
    oracle.validate_pick(command)
    oracle.world.execute(parse('The feature_1 has visibility "hidden".'))
    with pytest.raises(ValueError, match="current oracle option"):
        oracle.validate_pick(command)


def test_feature_visibility_requires_explicit_reveal_and_replays():
    from typing import Any

    from adventure_webapp.response_effects import initial_effect, outcome_effect, validate_response

    response: dict[str, Any] = {
        "attempt": "Try.",
        "success": "It works.",
        "failure": "It fails.",
        "effect": {"name": "device", "initial": "broken", "success": "working", "failure": "broken"},
    }
    validate_response(response)
    world = World()
    world.execute(parse(" ".join(initial_effect("complication_1", response, "a tourist hotspot"))))
    assert world.entities["feature_1"]["visibility"] == "hidden"
    world.execute(parse(" ".join(outcome_effect("complication_1", response, True, world.entities))))
    assert world.entities["feature_1"]["visibility"] == "hidden"
    response = {**response, "effect": {**response["effect"], "reveal_on_success": True}}
    world.execute(parse(" ".join(outcome_effect("complication_1", response, False, world.entities))))
    assert world.entities["feature_1"]["visibility"] == "hidden"
    world.execute(parse(" ".join(outcome_effect("complication_1", response, True, world.entities))))
    assert world.entities["feature_1"]["visibility"] == "known"
    with pytest.raises(ValueError, match="visibility"):
        validate_response({**response, "effect": {**response["effect"], "visibility": "sometimes"}})
    with pytest.raises(TypeError, match="boolean"):
        validate_response({**response, "effect": {**response["effect"], "reveal_on_success": "yes"}})


def test_known_feature_context_excludes_hidden_missing_and_distant_facts():
    from adventure_webapp.response_effects import known_features

    world = World()
    world.execute(
        parse(
            'The hero has location "street". '
            'The feature_1 has name "route". The feature_1 has status "found". '
            'The feature_1 has location "street". The feature_1 has visibility "known". '
            'The feature_2 has name "secret". The feature_2 has status "open". '
            'The feature_2 has location "street". The feature_2 has visibility "hidden". '
            'The feature_3 has name "roof". The feature_3 has status "open". '
            'The feature_3 has location "roof". The feature_3 has visibility "known". '
            'The feature_4 has name "incomplete". The feature_4 has location "street". '
            'The feature_4 has visibility "known".'
        )
    )
    assert known_features(world.entities) == [{"entity": "feature_1", "name": "route", "status": "found"}]
    world.execute(parse('The hero has location "".'))
    assert known_features(world.entities) == []
