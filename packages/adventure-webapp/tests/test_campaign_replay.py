import pytest

from adventure_webapp.campaign_replay import replay_gangsters, validate_feature_sources
from adventure_webapp.gangster_play import play_gangsters
from adventure_webapp.winter import WinterFlavor
from adventure_webapp.winter_play import play_winter
from adventure_webapp.winter_replay import replay_winter


@pytest.mark.parametrize("visibility", ["known", "hidden"])
def test_complication_response_requires_a_known_local_feature(visibility: str):
    lamp = {"name": "a lamp", "status": "lit", "visibility": visibility}
    response = {
        "attempt": "Use the light.",
        "success": "The response succeeds.",
        "failure": "The response fails.",
        "requires": {"feature": "a lamp", "status": "lit"},
    }
    base = {"extends": "default", "responses": [response] * 6}
    mission = play_gangsters(18, mission_flavor={**base, "initial_features": [lamp]})
    winter = play_winter(0, flavor=WinterFlavor.from_dict({**base, "initial_features": {"incident_1": [lamp]}}))
    assert any(" addresses " in turn["command"] for turn in mission["turns"]) == (visibility == "known")
    offers = [event for event in winter["events"] if event["type"] == "response_offer"]
    assert bool(offers) == (visibility == "known")
    assert all(winter["world"][offer["target"]]["location"] == "incident_1" for offer in offers)
    if visibility == "hidden":
        for record in (mission, winter):
            assert any(
                key.startswith("complication_") and entity["status"] == "active"
                for key, entity in record["world"].items()
            )


def test_complication_responses_can_update_an_existing_scene_feature():
    lamp = {"name": "a lamp", "status": "unlit"}
    effect = {"target": "a lamp", "success": "lit", "failure": "broken", "visibility": "known"}
    responses = [{"attempt": "Try the lamp.", "success": "It lights.", "failure": "It breaks.", "effect": effect}] * 6
    mission = play_gangsters(
        18,
        mission_flavor={"extends": "default", "initial_features": [lamp], "responses": responses},
    )
    winter = play_winter(
        0,
        flavor=WinterFlavor.from_dict(
            {"extends": "default", "initial_features": {"incident_1": [lamp]}, "responses": responses}
        ),
    )
    for replay, record, entity in (
        (replay_gangsters, mission, "feature_setup_mission_1"),
        (replay_winter, winter, "feature_setup_incident_1_1"),
    ):
        world = replay(record).entities
        feature = world[entity]
        assert feature["status"] in ("lit", "broken")
        assert feature["visibility"] == "known"
        source = int(str(feature["source"]).removeprefix("journal:"))
        assert " addresses " in record["journal"][source - 1]
        assert [key for key in world if key.startswith("feature_")] == [entity]


def test_outcomes_change_existing_scene_features_and_replay():
    lamp = {"name": "a lamp", "status": "unlit"}
    effect = {"target": "a lamp", "success": "lit", "failure": "broken", "visibility": "known"}
    mission = play_gangsters(
        42,
        max_turns=1,
        mission_flavor={
            "extends": "default",
            "initial_features": [lamp],
            "interactions": {
                "lead": [
                    {"method": "contacts", "description": "Try the lamp.", "effect": effect},
                    {"method": "records", "description": "Check the records."},
                    {"method": "maps", "description": "Read a map."},
                ]
            },
        },
    )
    winter = play_winter(
        0,
        flavor=WinterFlavor.from_dict(
            {
                "extends": "default",
                "initial_features": {"incident_1": [lamp], "incident_2": [lamp]},
                "challenge_effects": {"slippery ice": effect},
            }
        ),
    )
    for replay, record, entity in (
        (replay_gangsters, mission, "feature_setup_mission_1"),
        (replay_winter, winter, "feature_setup_incident_1_1"),
    ):
        feature = replay(record).entities[entity]
        assert feature["name"] == lamp["name"]
        assert feature["status"] in (effect["success"], effect["failure"])
        assert feature["visibility"] == "known"
        assert str(feature["source"]).startswith("journal:")
    assert winter["world"]["feature_setup_incident_2_1"]["status"] == "unlit"


def test_replay_rejects_a_result_that_disagrees_with_its_dice():
    mission = play_gangsters(42)
    winter = play_winter(0)
    challenge = next(event for event in winter["events"] if event["type"] == "challenge")
    for replay, record, roll in (
        (replay_gangsters, mission, mission["turns"][0]["roll"]),
        (replay_winter, winter, challenge),
    ):
        assert replay(record).entities == record["world"]
        roll["successes"] += 1
        with pytest.raises(ValueError, match="challenge resolution: successes"):
            replay(record)


def test_replay_checks_each_feature_update_against_the_matching_attempt():
    attempt = "The hero attempts the lead using the records."
    first_source = 'The feature_interaction_lead_records has source "journal:1".'
    second_source = 'The feature_interaction_lead_records has source "journal:3".'
    journal = [attempt, first_source, attempt, second_source, attempt]

    # A later pending attempt need not change the feature's current source.
    validate_feature_sources(journal)

    # A later correction cannot hide an invalid earlier source.
    journal[3] = first_source
    journal.append('The feature_interaction_lead_records has source "journal:5".')
    with pytest.raises(ValueError, match="stale or unrelated attempt"):
        validate_feature_sources(journal)
