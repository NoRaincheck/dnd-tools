from typing import Any

import pytest
from fused.tce import World, parse

from adventure_webapp.winter_play import WinterConfig, play_winter


def test_stalled_combat_ends_at_the_round_limit():
    from adventure_webapp.winter import WinterFlavor
    from adventure_webapp.winter_replay import replay_winter

    name = "storage building combat"
    flavor = WinterFlavor.from_dict(
        {
            "extends": "default",
            "challenge_rules": {name: {"difficulty": 6, "dangerous": False}},
        }
    )
    config = WinterConfig(quirk_challenges=(name,), max_combat_rounds=2)
    play = play_winter(
        42,
        config,
        flavor=flavor,
        choose=lambda prompt, options, default: "yes" if prompt == f"use quirk: {name}" else default,
    )
    combat = [event for event in play["events"] if event.get("name") == name and event["type"] == "challenge"]
    assert len(combat) == 2
    assert all(event["difficulty"] == 7 and event["successes"] == 0 for event in combat)
    assert play["result"] == "combat_round_limit"
    assert play["world"]["enemy"]["effort"] == 3
    assert play["world"]["hero"]["status"] == "active"
    assert "horde" not in play["world"]
    assert replay_winter(play).entities == play["world"]


def test_winter_flavor_overrides_challenge_difficulty_and_danger():
    from adventure_webapp.winter import WinterFlavor
    from adventure_webapp.winter_replay import replay_winter

    play = play_winter(
        0,
        flavor=WinterFlavor.from_dict(
            {
                "extends": "default",
                "challenge_rules": {"slippery ice": {"difficulty": 6, "dangerous": False}},
            }
        ),
    )
    first = next(event for event in play["events"] if event["type"] == "challenge")
    assert first["name"] == "slippery ice"
    assert first["difficulty"] == 6 and first["successes"] == 0
    assert first["resolve_lost"] == 0
    assert replay_winter(play).entities == play["world"]
    with pytest.raises(ValueError, match="unknown challenges"):
        WinterFlavor.from_dict({"extends": "default", "challenge_rules": {"unknown": {"difficulty": 4}}})


def test_seeded_playthroughs_replay_and_report_actual_outcomes():
    outcomes = set()
    for seed in range(100):
        play = play_winter(seed, WinterConfig(traps=True, gasoline=True))
        assert play == play_winter(seed, WinterConfig(traps=True, gasoline=True))
        outcomes.add(play["result"])
        world = World()
        for statement in play["journal"]:
            world.execute(parse(statement))
        assert world.entities == play["world"]
        incidents = [e for e in play["events"] if e["type"] == "incident"]
        assert len(incidents) == 3
        for column in ("situation", "location", "complication"):
            assert len({event["tables"][column]["face"] for event in incidents}) == 3
        assert all("threat" not in e for e in incidents)
        if play["result"] == "escaped":
            assert play["world"]["hero"]["resolve"] > 0
            assert play["world"]["enemy"]["effort"] == 0
            assert play["world"]["hero"]["location"] == "garage"
            assert play["world"]["truck_keys"]["status"] == "found"
            assert next(e for e in play["events"] if e["type"] == "epilogue")["truck_keys"]
        else:
            assert "truck_keys" not in play["world"]
        if play["result"] == "dead_in_escape":
            assert play["world"]["hero"]["resolve"] == 0
    assert outcomes == {"escaped", "dead_in_escape", "overcome_in_combat"}


def test_winter_garage_features_appear_in_the_player_epilogue():
    from adventure_webapp.player_view import winter_view
    from adventure_webapp.winter import WinterFlavor
    from adventure_webapp.winter_replay import replay_winter

    features = [
        {"name": "a lamp", "status": "lit", "visibility": "known"},
        {"name": "a note", "status": "folded"},
    ]
    flavor = WinterFlavor.from_dict({"extends": "default", "initial_features": {"garage": features}})
    play = play_winter(0, flavor=flavor)
    end = next(event for event in winter_view(play)["events"] if event["type"] == "epilogue")
    assert end["truck_keys"]
    assert [feature["name"] for feature in end["known_features"]] == ["a lamp"]
    assert replay_winter(play).entities == play["world"]


def test_scenario_challenges_record_attempt_before_roll_and_result():
    from adventure_webapp.winter_replay import replay_winter

    play = play_winter(0)
    for event in play["events"]:
        if event.get("type") != "challenge" or event.get("target"):
            continue
        entity = event["challenge_entity"]
        attempt = f"The hero faces the {entity} using the {event['approach']}."
        setup = next(e for e in play["events"] if e.get("type") == "facts" and attempt in e["tce"])
        roll = next(e for e in play["events"] if e.get("type") == "roll" and setup["seq"] < e["seq"] < event["seq"])
        assert setup["seq"] < roll["seq"] < event["seq"]
        status = "succeeded" if event["successes"] else "failed"
        assert f'The {entity} has status "{status}".' in event["tce"]
        assert play["world"][entity]["status"] == status
    assert replay_winter(play).entities == play["world"]


def test_configuration_validation():
    with pytest.raises(ValueError):
        WinterConfig(trait="wizard")


def test_choices_control_escape_and_observer_receives_results_before_next_decision():
    seen = []

    def choose(prompt, options, default):
        if prompt in ("rig traps", "douse building"):
            return "yes"
        return default

    play = play_winter(0, WinterConfig(), choose=choose, observe=seen.append)
    assert seen == play["events"]
    choices = [e for e in seen if e["type"] == "decision"]
    assert {e["prompt"] for e in choices} >= {"rig traps", "douse building"}
    crawl = next(e for e in seen if e.get("name") == "crawl to garage")
    assert crawl["difficulty"] == 6
    assert seen.index(crawl) > next(i for i, e in enumerate(seen) if e.get("prompt") == "douse building")


def test_invalid_decision_is_rejected():
    with pytest.raises(ValueError, match="invalid selection"):
        play_winter(42, choose=lambda prompt, options, default: "unsupported")


def test_flavor_configuration_drives_prompts_and_preserves_mechanics():
    from adventure_webapp.winter import WinterFlavor

    data = {name: [f"{name}-{i}" for i in range(6)] for name in ("threats", "situation", "location", "complication")}
    flavor = WinterFlavor.from_dict(data)
    play = play_winter(42, flavor=flavor)
    incidents = [event for event in play["events"] if event["type"] == "incident"]
    assert all(event["tables"]["situation"]["value"].startswith("situation-") for event in incidents)
    assert next(event for event in play["events"] if event["type"] == "reveal")["threat"]["value"].startswith(
        "threats-"
    )
    assert play["flavor"]["location"] == tuple(data["location"])
    baseline = play_winter(42)

    def mechanics(record):
        keys = ("name", "approach", "difficulty", "dice", "successes", "resolve_lost")
        return [tuple(event[key] for key in keys) for event in record["events"] if event["type"] == "challenge"]

    assert mechanics(play) == mechanics(baseline)
    with pytest.raises(ValueError, match="exactly six"):
        WinterFlavor.from_dict({**data, "location": ["only one"]})
    with pytest.raises(ValueError, match="exactly threats"):
        WinterFlavor.from_dict({**data, "surprise": []})
    with pytest.raises(TypeError, match="array"):
        WinterFlavor.from_dict({**data, "location": "wrong"})


def test_winter_replay_rejects_a_consistently_forged_feature_source():
    import json
    from copy import deepcopy
    from pathlib import Path

    from adventure_webapp.winter import WinterFlavor
    from adventure_webapp.winter_replay import replay_winter

    flavor = WinterFlavor.from_dict(
        json.loads(Path("packages/adventure-webapp/examples/winter-isolation.json").read_text())
    )
    for seed in range(100):
        play = play_winter(seed, WinterConfig(trait="brawny", address_complications=False), flavor=flavor)
        feature = "feature_approach_searching_the_scene_brawny"
        if feature in play["world"]:
            break
    else:
        pytest.fail("no configured feature found")
    broken = deepcopy(play)
    prefix = f"The {feature} has source "
    replacement = f'The {feature} has source "journal:1".'
    for event in broken["events"]:
        if event["type"] == "facts":
            event["tce"] = [replacement if line.startswith(prefix) else line for line in event["tce"]]
    broken["journal"] = [replacement if line.startswith(prefix) else line for line in broken["journal"]]
    broken["world"][feature]["source"] = "journal:1"
    with pytest.raises(ValueError, match="unrelated attempt"):
        replay_winter(broken)


def test_event_replay_requires_complete_ordered_record_and_matches_world():
    from copy import deepcopy

    from adventure_webapp.winter_replay import replay_winter

    play = play_winter(42)
    assert replay_winter(play).entities == play["world"]
    assert replay_winter(play).entities == replay_winter(play).entities
    missing = deepcopy(play)
    missing["events"].pop(1)
    with pytest.raises(ValueError, match="contiguous"):
        replay_winter(missing)
    incomplete = deepcopy(play)
    incomplete["events"].pop()
    with pytest.raises(ValueError, match="final end"):
        replay_winter(incomplete)
    altered = deepcopy(play)
    altered["world"]["hero"]["resolve"] = 99
    with pytest.raises(ValueError, match="projection"):
        replay_winter(altered)


def test_quirk_before_roll_and_perk_after_roll_update_replayable_resources():
    from adventure_webapp.winter_replay import replay_winter

    def choose(prompt, options, default):
        if prompt.startswith(("use quirk:", "spend karma:")):
            return "yes"
        if prompt.startswith("quirk recovery:"):
            return "resolve"
        return default

    config = WinterConfig(perk_challenges=("slippery ice",), quirk_challenges=("slippery ice",))
    # Find an incident that actually invokes the configured challenge.
    for seed in range(30):
        play = play_winter(seed, config, choose=choose)
        if any(e.get("name") == "slippery ice" for e in play["events"]):
            break
    else:
        pytest.fail("no slippery ice incident found")
    events = play["events"]
    quirk = next(e for e in events if e.get("prompt") == "use quirk: slippery ice")
    roll = next(e for e in events if e.get("type") == "roll" and e.get("name") == "slippery ice")
    perk = next(e for e in events if e.get("prompt") == "spend karma: slippery ice")
    result = next(e for e in events if e.get("type") == "challenge" and e.get("name") == "slippery ice")
    assert quirk["seq"] < roll["seq"] < perk["seq"] < result["seq"]
    assert result["difficulty"] == result["base_difficulty"]
    assert result["karma_spent"] == 1
    assert result["resolve_recovered"] == int(result["successes"] > 0)
    assert replay_winter(play).entities == play["world"]


def test_epilogue_records_twist_faces_as_prompt_without_a_fabricated_interpretation():
    play = play_winter(0)
    ending = next(e for e in play["events"] if e["type"] == "epilogue")
    assert ending["twist_table"] == "dead-of-winter"
    assert len(ending["twist_faces"]) == 2
    assert all(1 <= face <= 6 for face in ending["twist_faces"])
    assert "twist_result" not in ending


def test_authored_twist_is_an_epilogue_prompt_not_a_world_fact():
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor

    original = play_winter(0)
    epilogue = next(e for e in original["events"] if e["type"] == "epilogue")
    key = "".join(map(str, epilogue["twist_faces"]))
    data = {name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")}
    play = play_winter(0, flavor=WinterFlavor.from_dict({**data, "twists": {key: "A distant signal?"}}))
    result = next(e for e in play["events"] if e["type"] == "epilogue")
    assert result["twist_prompt"] == "A distant signal?"
    assert result["twist_faces"] == epilogue["twist_faces"]
    assert play["journal"] == original["journal"] and play["world"] == original["world"]


def test_third_scene_describes_encounters_in_order_before_combat_without_hidden_threat():
    from adventure_webapp.winter import THIRD, encounters_for_face

    for seed in range(40):
        play = play_winter(seed)
        events = play["events"]
        incident = next(e for e in events if e.get("type") == "incident" and e["scene"] == 3)
        descriptions = [e for e in events if e.get("type") == "encounter" and e["scene"] == 3]
        assert [e["name"] for e in descriptions] == [encounter.name for encounter in THIRD]
        selected = {e.name for e in encounters_for_face(3, incident["encounter_face"])}
        assert all(not e["hero_rolls"] or e["name"] in selected for e in descriptions)
        for event in descriptions:
            checks = [e for e in events if e.get("type") == "challenge" and e.get("name") == event["name"]]
            assert bool(checks) == event["hero_rolls"]
            if checks:
                assert event["seq"] < checks[0]["seq"]
        reveal = next(e for e in events if e["type"] == "reveal")
        assert descriptions[-1]["seq"] < reveal["seq"]
        assert all("threat" not in e for e in events if e["seq"] < reveal["seq"])


def test_successful_search_establishes_unspecified_evidence_and_later_context_retrieves_it():
    from adventure_webapp.winter_replay import replay_winter

    covered = set()
    for seed in range(100):
        play = play_winter(seed)
        for event in play["events"]:
            if event["type"] != "challenge" or event["name"] not in ("clue trail", "searching the scene"):
                continue
            entity = "afternoon_evidence" if event["name"] == "clue trail" else "evening_evidence"
            covered.add((entity, bool(event["successes"])))
            if event["successes"]:
                assert f'The {entity} has status "discovered".' in event["tce"]
                assert play["world"][entity] == {"status": "discovered"}
            else:
                assert entity not in play["world"]
            if entity == "afternoon_evidence":
                third = next(e for e in play["events"] if e.get("type") == "incident" and e["scene"] == 3)
                assert (entity in third["known_evidence"]) == bool(event["successes"])
        assert replay_winter(play).entities == play["world"]
    assert len(covered) == 4


def test_outcome_descriptions_follow_rolls_without_inventing_evidence():
    for seed in range(40):
        for event in play_winter(seed)["events"]:
            if event.get("type") != "challenge" or event["name"] not in ("clue trail", "searching the scene"):
                continue
            if event["successes"]:
                assert "unspecified" in event["outcome_text"]
            else:
                assert "does not" in event["outcome_text"]


def test_flavor_overrides_encounter_and_outcome_text_without_changing_rules():
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor

    data: dict[str, Any] = {
        name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")
    }
    data["descriptions"] = {"horrifying reveal": "A creature emerges from the tunnel."}
    data["outcomes"] = {"slippery ice": ["The hero stays upright.", "The hero falls."]}
    flavor = WinterFlavor.from_dict(data)
    play = play_winter(42, flavor=flavor)
    baseline = play_winter(42)
    reveal = next(e for e in play["events"] if e.get("name") == "horrifying reveal" and e["type"] == "encounter")
    assert reveal["description"] == "A creature emerges from the tunnel."
    for seed in range(30):
        flavored = play_winter(seed, flavor=flavor)
        challenges = [e for e in flavored["events"] if e.get("name") == "slippery ice" and e["type"] == "challenge"]
        if challenges:
            challenge = challenges[0]
            assert challenge["outcome_text"] == (
                "The hero stays upright." if challenge["successes"] else "The hero falls."
            )
            break
    else:
        pytest.fail("no slippery ice incident found")
    assert play["journal"] == baseline["journal"]
    assert play["world"] == baseline["world"]
    with pytest.raises(ValueError, match="unknown challenge"):
        WinterFlavor.from_dict({**data, "outcomes": {"unsupported": ["yes", "no"]}})
    with pytest.raises(ValueError, match="success and failure"):
        WinterFlavor.from_dict({**data, "outcomes": {"slippery ice": ["yes"]}})


def test_critical_failure_establishes_configured_complication_and_later_context():
    from adventure_webapp.winter_replay import replay_winter

    checked_later_incident = False
    checked_critical = False
    for seed in range(200):
        play = play_winter(seed)
        for event in play["events"]:
            if event.get("type") != "challenge":
                continue
            effect = event["narrative_effect"]
            if not event["critical_failure"]:
                assert (effect is not None and effect["type"] == "benefit") == (event["successes"] > 1)
                continue
            checked_critical = True
            assert effect["type"] == "complication"
            assert play["flavor"]["complication"][effect["face"] - 1] == effect["name"]
            assert play["world"][effect["entity"]]["status"] == "active"
            later = next((e for e in play["events"] if e.get("type") == "incident" and e["seq"] > event["seq"]), None)
            if later:
                assert {"entity": effect["entity"], "name": effect["name"]} in later["active_complications"]
                checked_later_incident = True
        assert replay_winter(play).entities == play["world"]
        if checked_critical and checked_later_incident:
            break
    assert checked_critical and checked_later_incident


def test_exceptional_success_establishes_a_bounded_benefit():
    from adventure_webapp.winter_replay import replay_winter

    for seed in range(40):
        play = play_winter(seed)
        event = next((e for e in play["events"] if e.get("type") == "challenge" and e["successes"] > 1), None)
        if not event:
            continue
        effect = event["narrative_effect"]
        assert effect["type"] == "benefit"
        assert play["world"][effect["entity"]]["status"] == "available"
        assert "unspecified" in effect["name"]
        assert replay_winter(play).entities == play["world"]
        break
    else:
        pytest.fail("no exceptional success found")


def test_optional_benefit_is_spent_once_and_replays_with_bonus_die():
    from adventure_webapp.winter_replay import replay_winter

    for seed in range(80):
        play = play_winter(seed, WinterConfig(spend_benefits=True))
        used = [e for e in play["events"] if e.get("type") == "challenge" and e.get("benefit_used")]
        if not used:
            continue
        assert len({e["benefit_used"] for e in used}) == len(used)
        for event in used:
            assert len(event["dice"]) == 3
            assert play["world"][event["benefit_used"]]["status"] == "spent"
        assert replay_winter(play).entities == play["world"]
        break
    else:
        pytest.fail("no benefit was used")


def test_winter_cli_can_disable_default_complication_responses():
    import json
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "adventure_webapp.cli", "winter", "--seed", "0", "--no-address-complications"],
        check=True,
        capture_output=True,
        text=True,
    )
    record = json.loads(result.stdout)
    assert record["config"]["address_complications"] is False
    assert not any(event["type"] == "response_offer" for event in record["events"])


def test_winter_cli_passes_benefit_configuration():
    import json
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "adventure_webapp.cli", "winter", "--spend-benefits"],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout)["config"]["spend_benefits"] is True


def test_declining_benefit_leaves_it_available():
    prompts = []

    def choose(prompt, options, default):
        if prompt.startswith("use benefit:"):
            prompts.append(prompt)
            return "no"
        return default

    for seed in range(80):
        prompts.clear()
        play = play_winter(seed, WinterConfig(spend_benefits=True), choose=choose)
        if prompts:
            assert not any(e.get("benefit_used") for e in play["events"])
            assert any(
                entity.startswith("benefit_") and data["status"] == "available"
                for entity, data in play["world"].items()
            )
            break
    else:
        pytest.fail("no benefit decision offered")


def test_incident_complication_responses_are_scoped_and_replayable():
    from adventure_webapp.winter_replay import replay_winter

    outcomes = set()
    for seed in range(300):
        play = play_winter(seed, WinterConfig(address_complications=True))
        for event in play["events"]:
            if event.get("type") != "challenge" or event.get("name") != "address complication":
                continue
            target = event["target"]
            outcomes.add(bool(event["successes"]))
            prior = next(
                e
                for e in play["events"]
                if (e.get("type") == "challenge" and (e.get("narrative_effect") or {}).get("entity") == target)
                or (e.get("type") == "incident" and e.get("complication_entity") == target)
            )
            assert prior["seq"] < event["seq"]
            assert (f'The {target} has status "handled".' in event["tce"]) == bool(event["successes"])
            assert f"The hero addresses the {target} using the response." in play["journal"]
        assert replay_winter(play).entities == play["world"]
        if outcomes == {True, False}:
            break
    assert outcomes == {True, False}


def test_default_incident_responses_fit_the_drawn_complication_and_roll():
    from adventure_webapp.winter import DEFAULT_RESPONSES

    seen = set()
    for seed in range(100):
        play = play_winter(seed)
        for event in play["events"]:
            if event.get("type") != "challenge" or event["name"] != "address complication":
                continue
            face = play["world"][event["target"]]["face"]
            response = DEFAULT_RESPONSES[face - 1]
            offer = next(
                e for e in play["events"] if e.get("type") == "response_offer" and e["target"] == event["target"]
            )
            assert offer["description"] == response["attempt"]
            assert event["outcome_text"] == response["success" if event["successes"] else "failure"]
            seen.add(face)
        if len(seen) == 6:
            break
    assert seen == set(range(1, 7))


def test_generated_incident_complications_are_established_and_can_be_addressed():
    from adventure_webapp.winter_replay import replay_winter

    play = play_winter(42, WinterConfig(address_complications=True))
    incidents = [event for event in play["events"] if event["type"] == "incident"]
    assert len(incidents) == 3
    for incident in incidents:
        target = incident["complication_entity"]
        selected = incident["tables"]["complication"]
        feature = play["world"][target]
        assert feature["name"] == selected["value"]
        assert feature["face"] == selected["face"]
        assert feature["location"] == f"incident_{incident['scene']}"
        assert {"entity": target, "name": selected["value"]} in incident["active_complications"]
    first = incidents[0]["complication_entity"]
    assert any(event.get("type") == "response_offer" and event["target"] == first for event in play["events"])
    assert any(event.get("name") == "address complication" and event.get("target") == first for event in play["events"])
    assert replay_winter(play).entities == play["world"]


def test_flavor_controls_response_difficulty_and_danger():
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor

    data: dict[str, Any] = {
        name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")
    }
    data["responses"] = [
        {
            "attempt": "Try.",
            "success": "Done.",
            "failure": "Not done.",
            "challenge": {"difficulty": 6, "dangerous": False},
        }
        for _ in range(6)
    ]
    flavor = WinterFlavor.from_dict(data)
    for seed in range(20):
        play = play_winter(seed, WinterConfig(address_complications=True), flavor=flavor)
        for event in play["events"]:
            if event.get("type") == "challenge" and event.get("name") == "address complication":
                assert event["base_difficulty"] == 6 and event["dangerous"] is False
                assert event["resolve_lost"] == 0
                offer = next(
                    e for e in play["events"] if e.get("type") == "response_offer" and e["target"] == event["target"]
                )
                assert (offer["base_difficulty"], offer["dangerous"]) == (6, False)
                if not event["successes"]:
                    return
    pytest.fail("no failed response found")


def test_configured_response_approach_uses_character_trait_and_player_choice():
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor

    data: dict[str, Any] = {
        name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")
    }
    data["responses"] = [
        {
            "attempt": "Try.",
            "success": "Done.",
            "failure": "Not done.",
            "challenge": {"approaches": ["crafty", "brawny"]},
        }
        for _ in range(6)
    ]
    flavor = WinterFlavor.from_dict(data)
    automatic = play_winter(0, WinterConfig(trait="crafty"), flavor=flavor)
    chosen = play_winter(
        0,
        WinterConfig(trait="crafty"),
        flavor=flavor,
        choose=lambda prompt, options, default: "brawny" if prompt == "approach: address complication" else default,
    )
    auto_roll = next(
        e for e in automatic["events"] if e.get("type") == "challenge" and e["name"] == "address complication"
    )
    chosen_roll = next(
        e for e in chosen["events"] if e.get("type") == "challenge" and e["name"] == "address complication"
    )
    assert (auto_roll["approach"], len(auto_roll["dice"])) == ("crafty", 3)
    assert (chosen_roll["approach"], len(chosen_roll["dice"])) == ("brawny", 2)
    assert f"The hero addresses the {auto_roll['target']} using the crafty." in automatic["journal"]
    assert f"The hero addresses the {chosen_roll['target']} using the brawny." in chosen["journal"]
    from adventure_webapp.winter_replay import replay_winter

    assert replay_winter(chosen).entities == chosen["world"]


@pytest.mark.parametrize(
    ("scope", "visibility", "expected"),
    [
        ("remembered", "known", "mental"),
        ("local", "known", "ranged"),
        ("remembered", "hidden", "ranged"),
    ],
)
def test_previous_incident_evidence_can_unlock_a_later_approach(scope: str, visibility: str, expected: str):
    from adventure_webapp.winter import WinterFlavor

    flavor = WinterFlavor.from_dict(
        {
            "extends": "default",
            "challenge_effects": {
                "clue trail": {
                    "name": "a warning",
                    "success": "decoded",
                    "failure": "unread",
                    "visibility": visibility,
                },
            },
            "approach_preferences": {"hungry for blood": "mental"},
            "approach_requirements": {
                "hungry for blood": {"mental": {"feature": "a warning", "status": "decoded", "scope": scope}},
            },
        }
    )
    record = play_winter(2, WinterConfig(address_complications=False), flavor=flavor)
    assert record["world"]["feature_challenge_clue_trail"]["location"] == "incident_2"
    assert record["world"]["feature_challenge_clue_trail"]["status"] == "decoded"
    encounter = next(e for e in record["events"] if e["type"] == "challenge" and e["name"] == "hungry for blood")
    assert encounter["approach"] == expected


def test_challenge_effect_gates_later_preferred_approach_and_replays():
    import json
    from pathlib import Path

    from adventure_webapp.winter import WinterFlavor
    from adventure_webapp.winter_replay import replay_winter

    flavor = WinterFlavor.from_dict(
        json.loads(Path("packages/adventure-webapp/examples/winter-isolation.json").read_text())
    )
    outcomes = set()
    for seed in range(300):
        play = play_winter(seed, WinterConfig(trait="agile", address_complications=False), flavor=flavor)
        search = next(
            (e for e in play["events"] if e.get("type") == "challenge" and e["name"] == "searching the scene"), None
        )
        escape = next(
            (e for e in play["events"] if e.get("type") == "challenge" and e["name"] == "escape to safety"), None
        )
        if not search or not escape:
            continue
        assert search["approach"] == "brawny"
        assert len(search["dice"]) == 2
        success = bool(search["successes"])
        status = "located" if success else "not located"
        assert f'The feature_approach_searching_the_scene_brawny has status "{status}".' in search["tce"]
        source = play["world"]["feature_approach_searching_the_scene_brawny"]["source"]
        command = play["journal"][int(source.split(":")[1]) - 1]
        assert command == f"The hero faces the {search['challenge_entity']} using the brawny."
        assert escape["approach"] == ("brawny" if success else "agile")
        assert replay_winter(play).entities == play["world"]
        outcomes.add(success)
        if outcomes == {True, False}:
            break
    assert outcomes == {True, False}


def test_different_search_approaches_establish_different_features():
    import json
    from pathlib import Path

    from adventure_webapp.winter import WinterFlavor
    from adventure_webapp.winter_replay import replay_winter

    flavor = WinterFlavor.from_dict(
        json.loads(Path("packages/adventure-webapp/examples/winter-isolation.json").read_text())
    )
    for seed in range(100):

        def run(approach, current_seed=seed):
            return play_winter(
                current_seed,
                WinterConfig(address_complications=False),
                flavor=flavor,
                choose=lambda prompt, options, default: (
                    approach if prompt == "approach: searching the scene" else default
                ),
            )

        brawny = run("brawny")
        if not any(e.get("name") == "searching the scene" and e["type"] == "challenge" for e in brawny["events"]):
            continue
        crafty = run("crafty")
        assert "feature_approach_searching_the_scene_brawny" in brawny["world"]
        assert "feature_approach_searching_the_scene_crafty" not in brawny["world"]
        assert "feature_approach_searching_the_scene_crafty" in crafty["world"]
        assert "feature_approach_searching_the_scene_brawny" not in crafty["world"]
        assert replay_winter(brawny).entities == brawny["world"]
        assert replay_winter(crafty).entities == crafty["world"]
        return
    pytest.fail("no search encounter found")


def test_challenge_wide_and_approach_effects_both_apply():
    import json
    from pathlib import Path

    from adventure_webapp.winter import WinterFlavor

    data = json.loads(Path("packages/adventure-webapp/examples/winter-isolation.json").read_text())
    data["challenge_effects"] = {
        "searching the scene": {
            "name": "the search",
            "success": "complete",
            "failure": "incomplete",
            "visibility": "known",
        }
    }
    flavor = WinterFlavor.from_dict(data)
    for seed in range(100):
        play = play_winter(seed, WinterConfig(trait="brawny", address_complications=False), flavor=flavor)
        if "feature_challenge_searching_the_scene" in play["world"]:
            assert "feature_approach_searching_the_scene_brawny" in play["world"]
            return
    pytest.fail("no search encounter found")


@pytest.mark.parametrize(
    "effects",
    [{"unknown": {}}, {"searching the scene": {"magic": {}}}, {"searching the scene": {"crafty": {"name": "x"}}}],
)
def test_approach_effects_reject_unsupported_entries(effects):
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor

    data = {name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")}
    with pytest.raises(ValueError):
        WinterFlavor.from_dict({**data, "approach_effects": effects})


@pytest.mark.parametrize(
    "effects",
    [
        {"unknown": {}},
        {"clue trail": {"name": "x"}},
        {"clue trail": {"name": "x", "success": "found", "failure": "missing", "partial": "maybe"}},
    ],
)
def test_challenge_effects_reject_unknown_or_incomplete_rules(effects):
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor

    data = {name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")}
    with pytest.raises(ValueError):
        WinterFlavor.from_dict({**data, "challenge_effects": effects})


def test_incident_complication_response_can_be_declined():
    prompts = []

    def choose(prompt, options, default):
        if prompt.startswith("respond to "):
            prompts.append(prompt)
            return "no"
        return default

    for seed in range(100):
        prompts.clear()
        play = play_winter(seed, WinterConfig(address_complications=True), choose=choose)
        if prompts:
            assert not any(e.get("name") == "address complication" for e in play["events"])
            break
    else:
        pytest.fail("no response was offered")


def test_configured_response_uses_original_complication_face_and_actual_outcome():
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor
    from adventure_webapp.winter_replay import replay_winter

    data: dict[str, Any] = {
        name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")
    }
    data["complication"] = ["the same complication"] * 6
    data["responses"] = [
        {"attempt": f"attempt {i}", "success": f"success {i}", "failure": f"failure {i}"} for i in range(6)
    ]
    flavor = WinterFlavor.from_dict(data)
    for seed in range(120):
        play = play_winter(seed, WinterConfig(address_complications=True), flavor=flavor)
        response = next(
            (e for e in play["events"] if e.get("name") == "address complication" and e["type"] == "challenge"), None
        )
        if response is None:
            continue
        face = play["world"][response["target"]]["face"]
        offer = next(
            e for e in play["events"] if e.get("type") == "response_offer" and e["target"] == response["target"]
        )
        assert offer["seq"] < response["seq"]
        assert offer["description"] == f"attempt {face - 1}"
        assert response["outcome_text"] == f"{'success' if response['successes'] else 'failure'} {face - 1}"
        assert replay_winter(play).entities == play["world"]
        break
    else:
        pytest.fail("no configured response found")
    with pytest.raises(ValueError, match="six entries"):
        WinterFlavor.from_dict({**data, "responses": [{"attempt": "a", "success": "s", "failure": "f"}]})
    with pytest.raises(ValueError, match="requires attempt"):
        WinterFlavor.from_dict({**data, "responses": [{"attempt": "a"}] * 6})


def test_winter_character_context_is_replayable_and_does_not_infer_perks():
    from adventure_webapp.winter_replay import replay_winter

    config = WinterConfig(
        name="Alex", trait="brawny", style="ranged", concept='a "sheriff"', perk="alert", quirk="heroic"
    )
    play = play_winter(42, config)
    hero = play["world"]["hero"]
    assert (hero["name"], hero["trait"], hero["style"], hero["concept"], hero["perk"], hero["quirk"]) == (
        "Alex",
        "brawny",
        "ranged",
        'a "sheriff"',
        "alert",
        "heroic",
    )
    assert not any(e.get("prompt", "").startswith(("spend karma", "use quirk")) for e in play["events"])
    assert replay_winter(play).entities == play["world"]
    with pytest.raises(ValueError, match="nonempty"):
        WinterConfig(perk=" ")


def test_configured_response_feature_changes_only_after_the_roll():
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor
    from adventure_webapp.winter_replay import replay_winter

    data: dict[str, Any] = {
        name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")
    }
    data["responses"] = [
        {
            "attempt": "Try the response.",
            "success": "The device works.",
            "failure": "The device remains broken.",
            "effect": {"name": "device", "initial": "broken", "success": "working", "failure": "broken"},
        }
        for _ in range(6)
    ]
    flavor = WinterFlavor.from_dict(data)
    outcomes = set()
    for seed in range(160):
        play = play_winter(seed, WinterConfig(address_complications=True), flavor=flavor)
        for event in play["events"]:
            if event.get("type") != "challenge" or event["name"] != "address complication":
                continue
            feature = "feature_" + event["target"].removeprefix("complication_")
            status = "working" if event["successes"] else "broken"
            assert f'The {feature} has status "{status}".' in event["tce"]
            source_line = next(line for line in event["tce"] if line.startswith(f"The {feature} has source "))
            source = parse(source_line)[0].value
            assert isinstance(source, str)
            assert play["journal"][int(source.split(":")[1]) - 1] == (
                f"The hero addresses the {event['target']} using the {event['approach']}."
            )
            outcomes.add(bool(event["successes"]))
        assert replay_winter(play).entities == play["world"]
        if outcomes == {True, False}:
            break
    assert outcomes == {True, False}
    data["responses"] = [
        {
            "attempt": "a",
            "success": "s",
            "failure": "f",
            "effect": {"name": "device", "initial": "broken", "success": "", "failure": "broken"},
        }
    ] * 6
    with pytest.raises(ValueError, match="effect values"):
        WinterFlavor.from_dict(data)


def test_response_result_context_only_includes_revealed_local_feature():
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor

    data: dict[str, Any] = {
        name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")
    }
    data["responses"] = [
        {
            "attempt": "Inspect the device.",
            "success": "It works.",
            "failure": "The attempt fails.",
            "effect": {
                "name": "device",
                "initial": "unknown",
                "success": "working",
                "failure": "unknown",
                "reveal_on_success": True,
            },
        }
        for _ in range(6)
    ]
    flavor = WinterFlavor.from_dict(data)
    outcomes = set()
    for seed in range(160):
        play = play_winter(seed, WinterConfig(address_complications=True), flavor=flavor)
        for event in play["events"]:
            if event.get("type") != "challenge" or event["name"] != "address complication":
                continue
            feature = "feature_" + event["target"].removeprefix("complication_")
            visible = next((item for item in event["known_features"] if item["entity"] == feature), None)
            if event["successes"]:
                assert visible == {"entity": feature, "name": "device", "status": "working"}
            else:
                assert visible is None
            outcomes.add(bool(event["successes"]))
        if outcomes == {True, False}:
            break
    assert outcomes == {True, False}


def test_outside_concept_reduces_pool_for_matching_and_nonmatching_traits():
    for seed in range(40):
        matching = play_winter(seed, WinterConfig(trait="agile", outside_challenges=("slippery ice",)))
        first = next(event for event in matching["events"] if event["type"] == "challenge")
        if first["name"] != "slippery ice":
            continue
        assert first["outside_concept"] is True
        assert len(first["dice"]) == 2  # matching trait gives three, concept removes one
        nonmatching = play_winter(seed, WinterConfig(trait="crafty", outside_challenges=("slippery ice",)))
        first_nonmatching = next(event for event in nonmatching["events"] if event["type"] == "challenge")
        assert first_nonmatching["name"] == "slippery ice"
        assert len(first_nonmatching["dice"]) == 1
        break
    else:
        pytest.fail("no slippery ice challenge found")
    with pytest.raises(ValueError, match="unknown challenge"):
        WinterConfig(outside_challenges=("unknown challenge",))


def test_bonus_die_can_apply_when_match_is_reduced_by_concept():
    for seed in range(200):
        play = play_winter(seed, WinterConfig(outside_challenges=("storage building combat",), spend_benefits=True))
        events = [
            event
            for event in play["events"]
            if event.get("type") == "challenge"
            and event["name"] == "storage building combat"
            and event["outside_concept"]
            and event["benefit_used"]
        ]
        if events:
            assert len(events[0]["dice"]) in (2, 3)
            expected = 3 if events[0]["approach"] == "ranged" else 2
            assert len(events[0]["dice"]) == expected
            break
    else:
        pytest.fail("no eligible bonus-die challenge found")


@pytest.mark.parametrize("require_light", [False, True])
def test_configured_approach_requires_a_known_colocated_feature(require_light: bool):
    import json
    from pathlib import Path

    from adventure_webapp.response_effects import initial_effect, outcome_effect
    from adventure_webapp.winter import WinterFlavor, available_approaches

    data = json.loads(Path("packages/adventure-webapp/examples/winter-isolation.json").read_text())
    if require_light:
        requirements = data["approach_requirements"]["hungry for blood"]
        requirements["mental"] = [requirements["mental"], {"feature": "a lamp", "status": "lit"}]
    flavor = WinterFlavor.from_dict(data)
    choices = ("melee", "ranged", "mental")
    world = World()
    world.execute(parse('The hero has location "station".'))

    def offered():
        return available_approaches("hungry for blood", choices, flavor, world.entities)

    assert offered() == ("melee", "ranged")
    response = data["responses"][0]
    world.execute(parse(" ".join(initial_effect("complication_1", response, "station"))))
    assert offered() == ("melee", "ranged")
    world.execute(parse(" ".join(outcome_effect("complication_1", response, True, world.entities))))
    if require_light:
        assert offered() == ("melee", "ranged")
        world.execute(
            parse(
                'The feature_lamp has name "a lamp". The feature_lamp has status "lit". '
                'The feature_lamp has location "station". The feature_lamp has visibility "hidden".'
            )
        )
        assert offered() == ("melee", "ranged")
        world.execute(parse('The feature_lamp has visibility "known".'))
    assert offered() == choices
    world.execute(parse('The feature_1 has visibility "hidden".'))
    assert offered() == ("melee", "ranged")
    world.execute(parse('The feature_1 has visibility "known". The hero has location "road".'))
    assert offered() == ("melee", "ranged")


def test_winter_flavor_rejects_invalid_or_fully_gated_approaches():
    from adventure_webapp.winter import DEFAULT_FLAVOR, WinterFlavor

    data: dict[str, Any] = {
        name: list(getattr(DEFAULT_FLAVOR, name)) for name in ("threats", "situation", "location", "complication")
    }
    condition = {"feature": "generator", "status": "working"}
    with pytest.raises(ValueError, match="approach preferences"):
        WinterFlavor.from_dict({**data, "approach_preferences": {"hungry for blood": "magic"}})
    with pytest.raises(ValueError, match="unknown approaches"):
        WinterFlavor.from_dict({**data, "approach_requirements": {"hungry for blood": {"magic": condition}}})
    with pytest.raises(ValueError, match="unconditional"):
        WinterFlavor.from_dict(
            {
                **data,
                "approach_requirements": {
                    "hungry for blood": {key: condition for key in ("melee", "ranged", "mental")}
                },
            }
        )
    with pytest.raises(ValueError, match="feature name and status"):
        WinterFlavor.from_dict(
            {**data, "approach_requirements": {"hungry for blood": {"mental": {"feature": "generator"}}}}
        )


def test_winter_runner_filters_a_configured_approach_before_selecting():
    import json
    from pathlib import Path

    from adventure_webapp.winter import WinterFlavor

    data = json.loads(Path("packages/adventure-webapp/examples/winter-isolation.json").read_text())
    flavor = WinterFlavor.from_dict(data)
    for seed in range(100):
        play = play_winter(seed, WinterConfig(style="mental"), flavor=flavor)
        event = next(
            (e for e in play["events"] if e.get("type") == "challenge" and e["name"] == "hungry for blood"), None
        )
        if event:
            assert event["approach"] in ("melee", "ranged")
            break
    else:
        pytest.fail("no hungry-for-blood challenge found")
