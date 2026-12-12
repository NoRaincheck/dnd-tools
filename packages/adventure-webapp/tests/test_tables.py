import random

import pytest

from adventure_webapp.tables import draw_tables, twist_prompt, validate_twists


def test_draws_are_seeded_and_exclude_prior_faces_by_table():
    tables = {"situation": ("warning", "corpse", "witness"), "place": ("forest", "ship", "cave")}
    excluded = {"situation": (1, 2), "place": (2,)}
    first = draw_tables(random.Random(12), tables, excluded)
    assert first == draw_tables(random.Random(12), tables, excluded)
    assert (first["situation"].face, first["situation"].value) == (3, "witness")
    assert first["place"].face in (1, 3)
    assert first["place"].value == tables["place"][first["place"].face - 1]


def test_invalid_tables_fail_before_consuming_randomness():
    rng = random.Random(3)
    original = rng.getstate()
    with pytest.raises(ValueError, match="no faces available"):
        draw_tables(rng, {"a": ("one",), "b": ("two",)}, {"b": (1,)})
    assert rng.getstate() == original
    with pytest.raises(ValueError, match="unknown table"):
        draw_tables(rng, {"a": ("one",)}, {"b": (1,)})


def test_twist_prompts_use_ordered_faces_and_reject_invalid_entries():
    table = {"12": "first", "21": "second"}
    validate_twists(table)
    assert twist_prompt(table, (1, 2)) == "first"
    assert twist_prompt(table, (2, 1)) == "second"
    assert twist_prompt(table, (6, 6)) is None
    for invalid in ({"17": "x"}, {"1,2": "x"}, {"12": " "}, {12: "x"}, []):
        with pytest.raises(ValueError):
            validate_twists(invalid)
