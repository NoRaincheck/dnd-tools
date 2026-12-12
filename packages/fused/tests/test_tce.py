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
