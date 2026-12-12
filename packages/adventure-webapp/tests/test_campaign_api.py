import json
from pathlib import Path

from fastapi.testclient import TestClient
from fused.tce import World, parse

from adventure_webapp.app import app
from adventure_webapp.winter_replay import replay_winter

client = TestClient(app)


def test_authored_initial_features_are_visible_in_scope_and_replay():
    from adventure_webapp.campaign_replay import replay_gangsters

    lamp = {"name": "a lamp", "status": "lit", "visibility": "known"}
    hidden = {"name": "a key", "status": "on a shelf"}
    features = [lamp, hidden]
    mission = client.post(
        "/api/campaigns/goblin-gangsters/auto",
        json={"seed": 42, "view": "full", "flavor": {"extends": "default", "initial_features": features}},
    )
    assert mission.status_code == 200
    record = mission.json()
    assert [item["name"] for item in record["turns"][0]["known_features"]] == [lamp["name"]]
    assert replay_gangsters(record).entities == record["world"]
    assert len([name for name in record["world"] if name.startswith("feature_setup_")]) == 2

    winter = client.post(
        "/api/campaigns/dead-of-winter/auto",
        json={
            "seed": 42,
            "view": "full",
            "flavor": {"extends": "default", "initial_features": {"incident_2": features}},
        },
    )
    assert winter.status_code == 200
    record = winter.json()
    incidents = [event for event in record["events"] if event["type"] == "incident"]
    assert [[item["name"] for item in event["known_features"]] for event in incidents] == [[], [lamp["name"]], []]
    assert replay_winter(record).entities == record["world"]


def test_partial_flavors_inherit_defaults_through_both_automatic_endpoints():
    from adventure_webapp.oracle import MISSION_PLACES, MISSION_RESPONSES
    from adventure_webapp.winter import THREATS

    mission_url = "/api/campaigns/goblin-gangsters/auto"
    mission = client.post(
        mission_url, json={"view": "full", "flavor": {"extends": "default", "twists": {"11": "A bell."}}}
    )
    assert mission.status_code == 200
    effective = mission.json()["setup"]["flavor"]
    assert effective["places"] == list(MISSION_PLACES)
    assert effective["responses"] == list(MISSION_RESPONSES)
    assert effective["twists"] == {"11": "A bell."}

    winter_url = "/api/campaigns/dead-of-winter/auto"
    override = {"extends": "default", "complication": ["a closed trail"] * 6}
    winter = client.post(winter_url, json={"view": "full", "flavor": override})
    assert winter.status_code == 200
    effective = winter.json()["flavor"]
    assert effective["threats"] == list(THREATS)
    assert effective["complication"] == override["complication"]
    assert effective["responses"] == []
    assert client.post(winter_url, json={"flavor": {"extends": "unknown"}}).status_code == 400


def test_winter_automatic_api_supports_flavor_profile_and_replay():
    flavor = json.loads(Path("packages/adventure-webapp/examples/winter-isolation.json").read_text())
    request = {
        "seed": 42,
        "character": {"name": "Alex", "trait": "brawny", "style": "ranged", "concept": "sheriff"},
        "options": {"spend_benefits": True},
        "flavor": flavor,
        "view": "full",
    }
    response = client.post("/api/campaigns/dead-of-winter/auto", json=request)
    assert response.status_code == 200, response.text
    record = response.json()
    assert record["world"]["hero"]["name"] == "Alex"
    assert record["config"]["spend_benefits"] is True
    assert record["flavor"]["location"] == flavor["location"]
    assert replay_winter(record).entities == record["world"]
    assert client.post("/api/campaigns/dead-of-winter/auto", json=request).json() == record
    player = client.post("/api/campaigns/dead-of-winter/auto", json={"seed": 42}).json()
    assert player["view"] == "player" and player["replayable"] is False
    assert "world" not in player and "journal" not in player and "flavor" not in player
    assert all("threat" not in e for e in player["events"])


def test_winter_api_addresses_incident_complications_by_default_and_can_opt_out():
    url = "/api/campaigns/dead-of-winter/auto"
    default = client.post(url, json={"seed": 0, "view": "full"}).json()
    opted_out = client.post(url, json={"seed": 0, "view": "full", "options": {"address_complications": False}}).json()
    assert default["config"]["address_complications"] is True
    first = next(event for event in default["events"] if event["type"] == "incident")
    assert any(
        event.get("target") == first["complication_entity"] and event["type"] == "response_offer"
        for event in default["events"]
    )
    assert opted_out["config"]["address_complications"] is False
    assert not any(event["type"] == "response_offer" for event in opted_out["events"])


def test_gangster_automatic_api_uses_tricube_and_configured_assignment():
    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    request = {
        "seed": 42,
        "character": {"name": "Chip", "trait": "crafty"},
        "options": {"difficulty": 4, "matching_methods": ["records"], "max_turns": 8},
        "flavor": flavor,
        "view": "full",
    }
    response = client.post("/api/campaigns/goblin-gangsters/auto", json=request)
    assert response.status_code == 200, response.text
    record = response.json()
    assert record["setup"]["objective"] == "plant a stolen ledger"
    assert record["world"]["hero"]["name"] == "Chip"
    assert record["turns"][0]["command"].endswith("using the records.")
    assert len(record["turns"][0]["roll"]["dice"]) == 3
    world = World()
    world.execute(parse(record["initial_tce"]))
    for line in record["journal"]:
        world.execute(parse(line))
    assert world.entities == record["world"]
    player = client.post("/api/campaigns/goblin-gangsters/auto", json={"seed": 42}).json()
    assert player["view"] == "player" and player["replayable"] is False
    assert "world" not in player and "journal" not in player and "setup" not in player


def test_gangster_api_uses_configured_action_table():
    flavor = json.loads(Path("packages/adventure-webapp/examples/mission-noir.json").read_text())
    for seed in range(50):
        response = client.post(
            "/api/campaigns/goblin-gangsters/auto", json={"seed": seed, "flavor": flavor, "view": "full"}
        )
        assert response.status_code == 200
        record = response.json()
        if record["setup"]["faces"][0] == 1:
            kind = record["setup"]["target_type"]
            verb = flavor["actions"][0]["verbs"][kind]
            assert record["setup"]["action"] == "recover or rescue"
            assert record["setup"]["objective"] == f"{verb} {record['setup']['target']}"
            assert record["world"]["mission"]["name"] == record["setup"]["objective"]
            return
    raise AssertionError("no first action face found")


def test_gangster_api_responds_by_default_and_can_opt_out():
    url = "/api/campaigns/goblin-gangsters/auto"
    for seed in range(100):
        record = client.post(url, json={"seed": seed, "view": "full"}).json()
        if any(" addresses " in turn["command"] for turn in record["turns"]):
            assert record["rules"]["address_complications"] is True
            opted_out = client.post(
                url, json={"seed": seed, "view": "full", "options": {"address_complications": False}}
            ).json()
            assert not any(" addresses " in turn["command"] for turn in opted_out["turns"])
            return
    raise AssertionError("no default response found")


def test_automatic_api_rejects_invalid_and_misleading_configuration():
    url = "/api/campaigns/goblin-gangsters/auto"
    assert client.post(url, json={"options": {"dangerous_methods": ["magic"]}}).status_code == 400
    assert client.post(url, json={"options": {"max_turns": 0}}).status_code == 422
    assert client.post(url, json={"options": {"spend_benefits": "false"}}).status_code == 422
    assert client.post(url, json={"character": {"style": "ranged"}}).status_code == 400
    assert client.post(url, json={"extra": True}).status_code == 422
    assert client.post("/api/campaigns/dead-of-winter/auto", json={"character": {"trait": "wizard"}}).status_code == 400
    assert client.post("/api/campaigns/dead-of-winter/auto", json={"seed": True}).status_code == 422


def test_methods_endpoint_matches_the_engine_supported_methods():
    from fused.tce import APPROACHES

    response = client.get("/api/campaigns/goblin-gangsters/methods")
    assert response.status_code == 200
    methods = response.json()
    assert methods == {
        **{stage: list(APPROACHES[stage]) for stage in ("lead", "obstacle", "mission")},
        "complication": ["response"],
    }


def test_winter_api_applies_explicit_concept_ruling():
    challenges = client.get("/api/campaigns/dead-of-winter/challenges").json()
    assert "slippery ice" in challenges and "address complication" in challenges
    for seed in range(40):
        response = client.post(
            "/api/campaigns/dead-of-winter/auto",
            json={
                "seed": seed,
                "character": {"trait": "agile"},
                "options": {"outside_challenges": ["slippery ice"]},
                "view": "full",
            },
        )
        assert response.status_code == 200
        first = next(e for e in response.json()["events"] if e["type"] == "challenge")
        if first["name"] == "slippery ice":
            assert first["outside_concept"] is True
            assert len(first["dice"]) == 2
            break
    else:
        raise AssertionError("no slippery ice challenge found")
    invalid = client.post("/api/campaigns/dead-of-winter/auto", json={"options": {"outside_challenges": ["unknown"]}})
    assert invalid.status_code == 400
