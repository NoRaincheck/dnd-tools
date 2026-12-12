import pytest
from lark.exceptions import UnexpectedInput

from fused.tce import World, parse


def test_playthrough_and_atomic_rejection():
    world = World(exits={("forest", "camp")})
    world.execute(parse('The hero has name "Aldor". The hero has health 15. The hero has location "forest".'))
    world.execute(parse('The goblin has location "camp". The hero enters the camp. The hero attacks the goblin.'))
    assert world.entities["hero"] == {"name": "Aldor", "health": 15, "location": "camp"}
    with pytest.raises(ValueError):
        world.execute(parse("The hero takes damage 5. The hero enters the city."))
    assert world.entities["hero"]["health"] == 15
    assert len(world.log) == 6


def test_rejects_unsupported_language_and_distant_attack():
    with pytest.raises(UnexpectedInput):
        parse("The hero mysteriously wins.")
    world = World()
    world.execute(parse('The hero has location "forest". The goblin has location "camp".'))
    with pytest.raises(ValueError):
        world.execute(parse("The hero attacks the goblin."))


def test_address_requires_active_colocated_target_and_does_not_resolve_it():
    world = World()
    world.execute(
        parse('The hero has location "street". The hazard has location "street". The hazard has status "active".')
    )
    world.execute(parse("The hero addresses the hazard using the response."))
    world.execute(parse("The hero addresses the hazard using the crafty."))
    assert world.log[-1].key == "crafty"
    assert world.entities["hazard"]["status"] == "active"
    with pytest.raises(ValueError, match="unknown response"):
        world.execute(parse("The hero addresses the hazard using the magic."))
    world.execute(parse('The hazard has location "roof".'))
    with pytest.raises(ValueError, match="same location"):
        world.execute(parse("The hero addresses the hazard using the response."))
    world.execute(parse('The hazard has location "street". The hazard has status "handled".'))
    with pytest.raises(ValueError, match="active target"):
        world.execute(parse("The hero addresses the hazard using the response."))


def test_facing_a_challenge_is_an_attempt_with_checked_approach_and_location():
    world = World()
    world.execute(parse('The hero has location "road". The ice has location "road". The ice has status "open".'))
    world.execute(parse("The hero faces the ice using the agile."))
    assert world.entities["ice"]["status"] == "open"
    assert world.log[-1].key == "agile"
    with pytest.raises(ValueError, match="unknown challenge approach"):
        world.execute(parse("The hero faces the ice using the magic."))
    world.execute(parse('The ice has location "river".'))
    with pytest.raises(ValueError, match="open target"):
        world.execute(parse("The hero faces the ice using the agile."))
