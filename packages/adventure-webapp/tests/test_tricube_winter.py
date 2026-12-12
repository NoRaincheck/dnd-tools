import pytest

from adventure_webapp.tricube import Challenge, resolve_challenge
from adventure_webapp.winter import INCIDENT_TABLES, IncidentOracle


def test_quirk_and_perk_are_applied_on_the_correct_sides_of_the_roll():
    challenge = Challenge(5, trait_or_style_matches=True, outside_concept=True, dangerous=True, use_quirk=True)
    result = resolve_challenge(challenge, (4, 5), spend_karma=True, available_karma=1, recover_resolve=True)
    assert result.difficulty == 5
    assert result.successes == 1
    assert (result.karma_spent, result.karma_recovered, result.resolve_recovered, result.resolve_lost) == (1, 0, 1, 0)
    with pytest.raises(ValueError, match="karma"):
        resolve_challenge(challenge, (4, 5), spend_karma=True)


def test_critical_failure_costs_resolve_only_when_dangerous():
    assert resolve_challenge(Challenge(4, dangerous=True), (1, 1)).resolve_lost == 2
    assert resolve_challenge(Challenge(4), (1, 1)).resolve_lost == 0
    with pytest.raises(ValueError, match="successful quirk"):
        resolve_challenge(Challenge(5, use_quirk=True), (1, 2), recover_resolve=True)


def test_incidents_are_reproducible_and_do_not_repeat_each_column():
    first, second = IncidentOracle(42), IncidentOracle(42)
    incidents = [first.next_incident() for _ in range(3)]
    assert incidents == [second.next_incident() for _ in range(3)]
    assert first.threat == second.threat
    for column in INCIDENT_TABLES:
        assert len({incident[column].face for incident in incidents}) == 3
    with pytest.raises(ValueError, match="three incidents"):
        first.next_incident()


def test_incident_encounters_match_every_source_die_face():
    from adventure_webapp.winter import encounters_for_face

    assert [encounters_for_face(1, face)[0].name for face in range(1, 7)] == [
        "slippery ice",
        "slippery ice",
        "cold weather",
        "cold weather",
        "spooky vibes",
        "spooky vibes",
    ]
    assert [tuple(e.name for e in encounters_for_face(2, face)) for face in range(1, 7)] == [
        ("quick and decisive",),
        ("fit and vigorous",),
        ("clue trail",),
        ("quick and decisive", "fit and vigorous"),
        ("fit and vigorous", "clue trail"),
        ("quick and decisive", "clue trail"),
    ]
    assert [tuple(e.name for e in encounters_for_face(3, face)) for face in range(1, 7)] == [
        ("searching the scene", "horrifying reveal"),
        ("searching the scene", "hungry for blood"),
        ("searching the scene", "escape to safety"),
        ("horrifying reveal", "hungry for blood"),
        ("horrifying reveal", "escape to safety"),
        ("hungry for blood", "escape to safety"),
    ]
