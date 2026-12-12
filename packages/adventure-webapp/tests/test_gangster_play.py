import pytest
from fused.tce import APPROACHES, World, parse

from adventure_webapp.gangster_play import GangsterRules, play_gangsters


def test_interaction_challenge_overrides_mission_defaults():
    challenge = {"difficulty": 6, "dangerous": True}
    flavor = {
        "extends": "default",
        "interactions": {
            "lead": [
                {"method": "contacts", "description": "Ask a contact.", "challenge": challenge},
                {"method": "records", "description": "Check the records."},
                {"method": "maps", "description": "Read a map."},
            ]
        },
    }
    first, second = play_gangsters(42, mission_flavor=flavor, max_turns=2)["turns"]
    assert parse(first["command"])[0].key == "contacts"
    assert first["roll"]["difficulty"] == 6
    assert first["roll"]["resolve_lost"] == 1
    assert parse(second["command"])[0].key == "records"
    assert second["roll"]["difficulty"] == 5
    assert second["dangerous"] is False

    challenge["difficulty"] = 7
    with pytest.raises(ValueError, match="challenge difficulty"):
        play_gangsters(42, mission_flavor=flavor)


def test_automatic_mission_prefers_unlocked_approach_and_rotates_on_failure():
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    game = play_gangsters(1, mission_flavor=flavor)
    first, fallback = [turn for turn in game["turns"] if parse(turn["command"])[0].value == "mission"]
    assert parse(first["command"])[0].key == "teamwork"
    assert first["outcome"] == "failure"
    assert parse(fallback["command"])[0].key != "teamwork"
    assert game["result"] == "completed"

    del flavor["interactions"]["lead"][0]["effect"]
    no_file = play_gangsters(1, mission_flavor=flavor)
    assert all(
        "using the teamwork." not in command for turn in no_file["turns"] for command in turn["choices"].values()
    )


def test_mission_interaction_outcomes_create_replayable_features():
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    game = play_gangsters(42, mission_flavor=flavor)
    first = game["turns"][0]
    expected = "identified" if first["outcome"] == "success" else "not identified"
    assert game["world"]["feature_interaction_lead_records"]["status"] == expected
    assert f'The feature_interaction_lead_records has status "{expected}".' in first["tce"]
    replay = World()
    replay.execute(parse(game["initial_tce"]))
    for line in game["journal"]:
        replay.execute(parse(line))
    assert replay.entities == game["world"]


def test_gangster_replay_checks_projection_turn_order_and_sources(tmp_path):
    import json
    import subprocess
    import sys
    from copy import deepcopy
    from pathlib import Path

    from adventure_webapp.campaign_replay import replay_gangsters

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    game = play_gangsters(42, mission_flavor=flavor)
    assert replay_gangsters(game).entities == game["world"]
    path = tmp_path / "mission.json"
    path.write_text(json.dumps(game))
    completed = subprocess.run(
        [sys.executable, "-m", "adventure_webapp.cli", "gangsters-replay", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(completed.stdout) == game["world"]
    broken = deepcopy(game)
    broken["turns"][0]["tce"].pop()
    with pytest.raises(ValueError, match="journal"):
        replay_gangsters(broken)
    broken = deepcopy(game)
    feature = "feature_interaction_lead_records"
    prefix = f"The {feature} has source "
    replacement = f'The {feature} has source "journal:999999".'
    for turn in broken["turns"]:
        turn["tce"] = [replacement if line.startswith(prefix) else line for line in turn["tce"]]
    broken["journal"] = [replacement if line.startswith(prefix) else line for line in broken["journal"]]
    broken["world"][feature]["source"] = "journal:999999"
    with pytest.raises(ValueError, match="earlier journal attempt"):
        replay_gangsters(broken)


def test_authored_ending_twist_does_not_change_mission_rolls_or_world():
    import json
    import random
    from pathlib import Path

    from adventure_webapp.tables import draw_twist

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    flavor.pop("twists")
    seed = 42
    baseline = play_gangsters(seed, mission_flavor=flavor)
    faces = draw_twist(random.Random(f"{seed}:gangster-twist"))
    key = "".join(map(str, faces))
    game = play_gangsters(seed, mission_flavor={**flavor, "twists": {key: "An unexpected caller?"}})
    assert game["twist"] == {"faces": faces, "prompt": "An unexpected caller?"}
    assert game["turns"] == baseline["turns"]
    assert game["journal"] == baseline["journal"] and game["world"] == baseline["world"]


def test_tricube_missions_are_seeded_replayable_and_can_end_in_elimination():
    methods = tuple(method for stage in ("lead", "obstacle", "mission") for method in APPROACHES[stage])
    rules = GangsterRules(dangerous_methods=methods)
    results = set()
    for seed in range(100):
        game = play_gangsters(seed, rules)
        assert game == play_gangsters(seed, rules)
        results.add(game["result"])
        world = World()
        world.execute(parse(game["initial_tce"]))
        for line in game["journal"]:
            world.execute(parse(line))
        assert world.entities == game["world"]
        for turn in game["turns"]:
            roll = turn["roll"]
            assert len(roll["dice"]) == 2
            assert roll["successes"] == sum(d >= 5 for d in roll["dice"])
            assert roll["resolve_lost"] == (
                0 if roll["successes"] or not turn["dangerous"] else 2 if roll["critical_failure"] else 1
            )
        if game["result"] == "completed":
            assert game["world"]["mission"]["status"] == "resolved"
        if game["result"] == "eliminated":
            assert game["world"]["hero"]["resolve"] == 0
            assert game["world"]["mission"]["status"] != "resolved"
    assert results == {"completed", "eliminated"}


def test_explicit_rulings_change_pool_and_turn_limit_is_not_success():
    rules = GangsterRules(matching_methods=("contacts",), outside_concept=("contacts",))
    game = play_gangsters(42, rules, max_turns=1)
    assert len(game["turns"][0]["roll"]["dice"]) == 2
    assert game["result"] == "turn_limit"
    assert game["world"]["mission"]["status"] != "resolved"
    with pytest.raises(ValueError, match="unsupported"):
        GangsterRules(dangerous_methods=("magic",))
    with pytest.raises(ValueError, match="choice"):
        play_gangsters(42, choose=lambda proposal: "unknown")


def test_successful_preparation_does_not_resolve_the_objective():
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())

    def prefer_preparation(proposal):
        return next(
            (key for key in ("obvious", "option", "odd") if "using the preparation" in proposal[key]), "obvious"
        )

    for seed in range(100):
        game = play_gangsters(seed, mission_flavor=flavor, choose=prefer_preparation, max_turns=12)
        prepared = [
            turn
            for turn in game["turns"]
            if "using the preparation" in turn["command"] and turn["outcome"] == "success"
        ]
        if prepared:
            assert 'The preparation has status "ready".' in prepared[0]["tce"]
            assert 'The mission has status "resolved".' not in prepared[0]["tce"]
            break
    else:
        pytest.fail("no successful preparation found")


def test_quirk_and_perk_decisions_are_timed_and_replayed():
    timeline = []

    def decide(prompt, options, default):
        timeline.append(prompt)
        return "resolve" if prompt == "quirk recovery" else "yes"

    def observe(event):
        timeline.append(event["type"])

    rules = GangsterRules(perk_methods=("contacts",), quirk_methods=("contacts",))
    game = play_gangsters(42, rules, decide=decide, observe=observe, max_turns=1)
    turn = game["turns"][0]
    assert timeline.index("use quirk") < timeline.index("roll") < timeline.index("spend karma") < timeline.index("turn")
    assert turn["roll"]["difficulty"] == 5
    assert turn["roll"]["karma_spent"] == 1
    assert turn["roll"]["resolve_recovered"] == int(turn["roll"]["successes"] > 0)
    world = World()
    world.execute(parse(game["initial_tce"]))
    for line in game["journal"]:
        world.execute(parse(line))
    assert world.entities == game["world"]


def test_resource_decisions_require_explicit_applicability():
    prompts = []
    game = play_gangsters(42, decide=lambda prompt, options, default: prompts.append(prompt) or "yes", max_turns=1)
    assert prompts == []
    assert game["world"]["hero"]["karma"] == 3


def test_exceptional_and_critical_effects_are_recorded_and_carried_forward():
    found = set()
    for seed in range(150):
        game = play_gangsters(seed)
        turns = game["turns"]
        for index, turn in enumerate(turns):
            effect = turn["narrative_effect"]
            roll = turn["roll"]
            if roll["critical_failure"]:
                assert effect is not None and effect["type"] == "complication"
                assert effect["name"] in game["setup"]["flavor"]["complications"]
                assert f'The {effect["entity"]} has status "active".' in turn["tce"]
                found.add("complication")
            elif roll["successes"] > 1:
                assert effect is not None and effect["type"] == "benefit"
                assert game["world"][effect["entity"]]["status"] == "available"
                found.add("benefit")
            else:
                assert effect is None
            if effect is not None and index + 1 < len(turns):
                assert effect["name"] in turns[index + 1]["stage"]
        world = World()
        world.execute(parse(game["initial_tce"]))
        for line in game["journal"]:
            world.execute(parse(line))
        assert world.entities == game["world"]
    assert found == {"complication", "benefit"}


def test_optional_benefits_are_consumed_once_and_add_one_die():
    found = False
    for seed in range(150):
        game = play_gangsters(seed, GangsterRules(spend_benefits=True))
        used = [turn for turn in game["turns"] if turn["benefit_used"]]
        if not used:
            continue
        found = True
        assert len({turn["benefit_used"] for turn in used}) == len(used)
        for turn in used:
            assert len(turn["roll"]["dice"]) == 3
            entity = turn["benefit_used"]
            assert game["world"][entity]["status"] == "spent"
            assert f'The {entity} has status "spent".' in turn["tce"]
        replay = World()
        replay.execute(parse(game["initial_tce"]))
        for statement in game["journal"]:
            replay.execute(parse(statement))
        assert replay.entities == game["world"]
        break
    assert found


def test_maximum_pool_does_not_consume_a_benefit():
    methods = tuple(method for stage in ("lead", "obstacle", "mission") for method in APPROACHES[stage])
    game = play_gangsters(3, GangsterRules(matching_methods=methods, spend_benefits=True))
    assert all(len(turn["roll"]["dice"]) == 3 and turn["benefit_used"] is None for turn in game["turns"])
    assert any(turn["narrative_effect"] and turn["narrative_effect"]["type"] == "benefit" for turn in game["turns"])


def test_assignment_draws_do_not_reuse_the_first_challenge_dice():
    # With the same Random(seed) stream, these two independent rolls were
    # identical for every seed; each stream must instead have its own domain.
    assert any(
        play_gangsters(seed, max_turns=1)["turns"][0]["roll"]["dice"]
        != tuple(play_gangsters(seed, max_turns=1)["setup"]["faces"][:2])
        for seed in range(5)
    )


def test_optional_complication_responses_are_replayable_and_do_not_advance_mission():
    seen = set()
    for seed in range(250):
        game = play_gangsters(seed, GangsterRules(address_complications=True), max_turns=30)
        for index, turn in enumerate(game["turns"]):
            if " addresses " not in turn["command"]:
                continue
            target = parse(turn["command"])[0].value
            seen.add(turn["outcome"])
            assert not any('The mission has status "resolved".' == line for line in turn["tce"])
            handled = f'The {target} has status "handled".'
            assert (handled in turn["tce"]) == (turn["outcome"] == "success")
            if turn["outcome"] == "success" and index + 1 < len(game["turns"]):
                assert game["world"][target]["status"] == "handled"
        replay = World()
        replay.execute(parse(game["initial_tce"]))
        for line in game["journal"]:
            replay.execute(parse(line))
        assert replay.entities == game["world"]
        if seen == {"success", "failure"}:
            break
    assert seen == {"success", "failure"}


def test_auto_policy_returns_to_the_mission_after_a_failed_response():
    game = play_gangsters(18)
    turns = game["turns"]
    index = next(
        i for i, turn in enumerate(turns) if parse(turn["command"])[0].op == "address" and turn["outcome"] == "failure"
    )
    failed, fallback, retry = turns[index : index + 3]
    target = parse(failed["command"])[0].value
    assert parse(fallback["command"])[0].op == "attempt"
    assert parse(retry["command"])[0].value == target
    assert game["world"][target]["status"] == "handled"


def test_configured_response_uses_recorded_face_even_for_duplicate_labels():
    flavor = {
        "targets": [{"text": "a witness", "type": "person"}] * 6,
        "places": ["a street"] * 6,
        "complications": ["a problem"] * 6,
        "responses": [
            {"attempt": f"attempt {i}", "success": f"success {i}", "failure": f"failure {i}"} for i in range(6)
        ],
    }
    for seed in range(200):
        game = play_gangsters(seed, GangsterRules(address_complications=True), mission_flavor=flavor)
        turns = game["turns"]
        response = next((turn for turn in turns if " addresses " in turn["command"]), None)
        if response is None:
            continue
        target = str(parse(response["command"])[0].value)
        face = game["world"][target]["face"]
        assert response["descriptions"][response["picked"]] == f"attempt {face - 1}"
        assert response["response_text"] == f"{response['outcome']} {face - 1}"
        replay = World()
        replay.execute(parse(game["initial_tce"]))
        for line in game["journal"]:
            replay.execute(parse(line))
        assert replay.entities == game["world"]
        break
    else:
        pytest.fail("no complication response found")


def test_response_mechanics_are_configured_and_offered_before_choice():
    import json
    from pathlib import Path

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    for response in flavor["responses"]:
        response["challenge"] = {"difficulty": 6, "dangerous": True}
    offers = []

    def choose(proposal):
        if "response_challenge" in proposal:
            offers.append(proposal["response_challenge"])
            return "odd"
        return "obvious"

    for seed in range(100):
        game = play_gangsters(seed, mission_flavor=flavor, choose=choose)
        for turn in game["turns"]:
            if " addresses " not in turn["command"]:
                continue
            assert offers and offers[-1] == {"base_difficulty": 6, "dangerous": True, "approaches": ("response",)}
            assert turn["base_difficulty"] == 6 and turn["dangerous"] is True
            if turn["outcome"] == "failure":
                assert turn["roll"]["resolve_lost"] >= 1
                return
    pytest.fail("no failed response found")


@pytest.mark.parametrize(
    "challenge",
    [
        {},
        {"difficulty": True},
        {"difficulty": 3},
        {"dangerous": "yes"},
        {"dice": 3},
        {"approaches": []},
        {"approaches": ["magic"]},
        {"approaches": ["mental"]},
        {"approaches": ["crafty", "crafty"]},
    ],
)
def test_response_mechanics_reject_unsupported_configuration(challenge):
    from adventure_webapp.response_effects import validate_response

    with pytest.raises(ValueError):
        validate_response({"attempt": "a", "success": "s", "failure": "f", "challenge": challenge})


def test_authored_response_approach_uses_character_trait():
    import json
    from pathlib import Path

    from adventure_webapp.character import CharacterProfile

    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    for response in flavor["responses"]:
        response["challenge"] = {"approaches": ["crafty", "brawny"]}
    rules = GangsterRules(address_complications=True)
    character = CharacterProfile(trait="crafty")
    for seed in range(100):
        default = play_gangsters(seed, rules, character=character, mission_flavor=flavor)
        if not any(" addresses " in turn["command"] for turn in default["turns"]):
            continue
        chosen = play_gangsters(
            seed,
            rules,
            character=character,
            mission_flavor=flavor,
            decide=lambda prompt, options, default: "brawny" if prompt == "response approach" else default,
        )
        auto_turn = next(turn for turn in default["turns"] if " addresses " in turn["command"])
        chosen_turn = next(turn for turn in chosen["turns"] if " addresses " in turn["command"])
        assert (auto_turn["response_approach"], len(auto_turn["roll"]["dice"])) == ("crafty", 3)
        assert (chosen_turn["response_approach"], len(chosen_turn["roll"]["dice"])) == ("brawny", 2)
        assert parse(auto_turn["command"])[0].key == "crafty"
        assert parse(chosen_turn["command"])[0].key == "brawny"
        assert chosen_turn["command"] in chosen["journal"]
        world = World()
        world.execute(parse(chosen["initial_tce"]))
        for line in chosen["journal"]:
            world.execute(parse(line))
        assert world.entities == chosen["world"]
        return
    pytest.fail("no response found")


def test_response_config_requires_six_complete_entries():
    from adventure_webapp.oracle import validate_mission_flavor

    data = {
        "targets": [{"text": "a witness", "type": "person"}] * 6,
        "places": ["a street"] * 6,
        "complications": ["a problem"] * 6,
    }
    with pytest.raises(ValueError, match="six entries"):
        validate_mission_flavor({**data, "responses": []})
    with pytest.raises(ValueError, match="requires attempt"):
        validate_mission_flavor({**data, "responses": [{"attempt": "do something"}] * 6})


def test_character_profile_is_context_without_invented_rulings_and_replays():
    from adventure_webapp.character import CharacterProfile

    profile = CharacterProfile(trait="crafty", concept='the "cleaner"', perk="alert", quirk="greedy")
    proposals = []
    game = play_gangsters(
        42, actor="Chip", character=profile, choose=lambda p: proposals.append(p) or "obvious", max_turns=1
    )
    assert game["world"]["hero"]["name"] == "Chip"
    assert game["world"]["hero"]["concept"] == 'the "cleaner"'
    assert proposals[0]["character"]["perk"] == "alert"
    assert len(game["turns"][0]["roll"]["dice"]) == 2  # trait match remains an explicit ruling
    replay = World()
    replay.execute(parse(game["initial_tce"]))
    for line in game["journal"]:
        replay.execute(parse(line))
    assert replay.entities == game["world"]
    with pytest.raises(ValueError, match="must match"):
        play_gangsters(42, actor="Chip", character=CharacterProfile(name="Another"))


def test_configured_complication_feature_transitions_follow_response_outcomes():
    flavor = {
        "targets": [{"text": "a witness", "type": "person"}] * 6,
        "places": ["a street"] * 6,
        "complications": ["a problem"] * 6,
        "responses": [
            {
                "attempt": "Try the response.",
                "success": "The feature works.",
                "failure": "The feature remains broken.",
                "effect": {"name": 'a "device"', "initial": "broken", "success": "working", "failure": "broken"},
            }
            for _ in range(6)
        ],
    }
    outcomes = set()
    for seed in range(200):
        game = play_gangsters(seed, GangsterRules(address_complications=True), mission_flavor=flavor)
        for turn in game["turns"]:
            if " addresses " not in turn["command"]:
                continue
            feature = "feature_" + str(parse(turn["command"])[0].value).removeprefix("complication_")
            source_lines = [line for line in turn["tce"] if line.startswith(f"The {feature} has source ")]
            assert len(source_lines) == 1
            source = parse(source_lines[0])[0].value
            assert isinstance(source, str)
            assert game["journal"][int(source.split(":")[1]) - 1] == turn["command"]
            status = "working" if turn["outcome"] == "success" else "broken"
            assert f'The {feature} has status "{status}".' in turn["tce"]
            assert game["world"][feature]["name"] == 'a "device"'
            outcomes.add(turn["outcome"])
        replay = World()
        replay.execute(parse(game["initial_tce"]))
        for line in game["journal"]:
            replay.execute(parse(line))
        assert replay.entities == game["world"]
        if outcomes == {"success", "failure"}:
            break
    assert outcomes == {"success", "failure"}


def test_default_policy_responds_with_the_drawn_complication_text():
    from adventure_webapp.oracle import MISSION_RESPONSES

    seen = set()
    for seed in range(300):
        game = play_gangsters(seed)
        for turn in game["turns"]:
            if " addresses " not in turn["command"]:
                continue
            target = str(parse(turn["command"])[0].value)
            face = game["world"][target]["face"]
            response = MISSION_RESPONSES[face - 1]
            assert turn["descriptions"][turn["picked"]] == response["attempt"]
            assert turn["response_text"] == response[turn["outcome"]]
            seen.add(face)
        if len(seen) == 6:
            break
    assert seen == set(range(1, 7))


def test_cli_can_disable_default_complication_responses():
    import json
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "adventure_webapp.cli", "gangsters", "--no-address-complications"],
        check=True,
        capture_output=True,
        text=True,
    )
    game = json.loads(result.stdout)
    assert game["rules"]["address_complications"] is False
    assert not any(" addresses " in turn["command"] for turn in game["turns"])
