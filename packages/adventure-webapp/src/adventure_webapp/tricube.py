"""Small, explicit Tricube Tales challenge mechanics shared by campaigns.

The caller decides whether a trait, style, concept, perk, or quirk applies.
The caller also decides the fictional consequences of a result.
"""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Challenge:
    difficulty: int
    trait_or_style_matches: bool = False
    outside_concept: bool = False
    dangerous: bool = False
    use_quirk: bool = False
    bonus_die: bool = False

    def __post_init__(self) -> None:
        if self.difficulty not in (4, 5, 6):
            raise ValueError("base difficulty must be 4, 5, or 6")

    @property
    def pool(self) -> int:
        return min(3, (3 if self.trait_or_style_matches else 2) - int(self.outside_concept) + int(self.bonus_die))


@dataclass(frozen=True)
class ChallengeResult:
    dice: tuple[int, ...]
    difficulty: int
    successes: int
    critical_failure: bool
    resolve_lost: int
    karma_spent: int
    karma_recovered: int
    resolve_recovered: int

    @property
    def succeeded(self) -> bool:
        return self.successes > 0


def resolve_challenge(
    challenge: Challenge,
    dice: tuple[int, ...],
    *,
    spend_karma: bool = False,
    recover_resolve: bool = False,
    available_karma: int = 0,
) -> ChallengeResult:
    """Resolve recorded dice. The perk must justify spending karma.

    ``use_quirk`` is chosen before rolling. ``spend_karma`` and the recovery
    choice are made after seeing the dice. Token limits are a caller policy;
    the source does not define an upper bound for recovered tokens.
    """
    if len(dice) != challenge.pool or any(d < 1 or d > 6 for d in dice):
        raise ValueError("dice must contain the challenge pool of d6 results")
    if spend_karma and available_karma < 1:
        raise ValueError("spending karma requires at least one karma")
    difficulty = challenge.difficulty + int(challenge.use_quirk) - int(spend_karma)
    successes = sum(d >= difficulty for d in dice)
    critical = all(d == 1 for d in dice)
    if recover_resolve and not (challenge.use_quirk and successes):
        raise ValueError("resolve recovery requires a successful quirk challenge")
    return ChallengeResult(
        dice=dice,
        difficulty=difficulty,
        successes=successes,
        critical_failure=critical,
        resolve_lost=(2 if critical else 1) if challenge.dangerous and not successes else 0,
        karma_spent=int(spend_karma),
        karma_recovered=int(challenge.use_quirk and not recover_resolve),
        resolve_recovered=int(recover_resolve),
    )


def roll_dice(challenge: Challenge, rng: random.Random) -> tuple[int, ...]:
    """Roll separately so the caller can make post-roll decisions."""
    return tuple(rng.randint(1, 6) for _ in range(challenge.pool))
