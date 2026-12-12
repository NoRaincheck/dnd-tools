"""Benchmark playable authored choices against the controlled oracle.

Run from the workspace: uv run python scripts/benchmark_controlled_oracle.py
No external model, HTTP server, disk-backed log, or UI is included in the timed path.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Any

from adventure_webapp.engine import AdventureEngine

TEMPLATES = ("veiled-archive", "goblin-ambush", "starlit-heist")
MODES = ("template", "tce")


def run_game(template: str, seed: int, mode: str, max_turns: int) -> dict[str, Any]:
    start = time.perf_counter_ns()
    engine = AdventureEngine()
    game = engine.create_game(template_id=template, seed=seed, oracle_mode=mode)
    resolved = 0
    outcomes: Counter[str] = Counter()
    failure_next = Counter()
    choices: set[str] = set()
    situations: set[str] = set()
    sample = None
    while not game.completed and resolved < max_turns:
        turn = engine.current_turn(game)
        assert turn is not None
        choices.update(turn["choices"].values())
        situations.add(turn["situation"])
        if sample is None:
            sample = {k: turn[k] for k in ("situation", "choices", "choice_descriptions")}
        result = engine.resolve_pick(game.game_id, "obvious")
        outcome = result["turn"]["roll"]["outcome"]
        outcomes[outcome] += 1
        resolved += 1
        next_turn = engine.current_turn(game)
        if outcome == "failure" and next_turn:
            failure_next["same" if next_turn["beat_title"] == turn["beat_title"] else "different"] += 1
    elapsed = time.perf_counter_ns() - start
    return {
        "template": template,
        "seed": seed,
        "mode": mode,
        "elapsed_ms": elapsed / 1_000_000,
        "turns": resolved,
        "completed": game.completed,
        "combat_result": (
            game.oracle.world.entities["combat"]["status"]
            if game.template_id == "goblin-ambush" and game.oracle is not None and game.completed
            else None
        ),
        "outcomes": dict(outcomes),
        "failure_next": dict(failure_next),
        "choice_count": len(choices),
        "situation_count": len(situations),
        "sample": sample,
    }


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    times = sorted(r["elapsed_ms"] for r in rows)
    turns = sum(r["turns"] for r in rows)
    outcomes: Counter[str] = Counter()
    failure_next: Counter[str] = Counter()
    for row in rows:
        outcomes.update(row["outcomes"])
        failure_next.update(row["failure_next"])
    return {
        "games": len(rows),
        "turns": turns,
        "completed": sum(r["completed"] for r in rows),
        "combat_victories": sum(r["combat_result"] == "resolved" for r in rows),
        "combat_defeats": sum(r["combat_result"] == "defeated" for r in rows),
        "median_game_ms": statistics.median(times),
        "p95_game_ms": times[max(0, (95 * len(times) + 99) // 100 - 1)],
        "total_ms_per_turn_including_setup": sum(times) / turns,
        "mean_distinct_choices_per_game": statistics.mean(r["choice_count"] for r in rows),
        "mean_distinct_situations_per_game": statistics.mean(r["situation_count"] for r in rows),
        "outcomes": dict(outcomes),
        "failure_followed_by": dict(failure_next),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=100)
    parser.add_argument("--max-turns", type=int, default=12)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.seeds < 1 or args.max_turns < 1:
        parser.error("seeds and max-turns must be positive")
    # Force the real offline fallback so environment configuration cannot silently
    # turn only one side into a network benchmark.
    os.environ.pop("ADVENTURE_LLM_BASE", None)
    for mode in MODES:
        run_game(TEMPLATES[0], -1, mode, args.max_turns)
    rows = []
    for template in TEMPLATES:
        for seed in range(args.seeds):
            for mode in MODES if seed % 2 == 0 else tuple(reversed(MODES)):
                rows.append(run_game(template, seed, mode, args.max_turns))
    result = {
        "method": {
            "templates": TEMPLATES,
            "seeds": args.seeds,
            "max_turns": args.max_turns,
            "pick": "obvious, manually forced",
            "timed": "in-process game creation and play; no HTTP, persistent log, or external model",
            "python": platform.python_version(),
            "platform": platform.platform(),
        },
        "modes": {mode: aggregate([r for r in rows if r["mode"] == mode]) for mode in MODES},
        "samples": {mode: next(r["sample"] for r in rows if r["mode"] == mode) for mode in MODES},
    }
    output = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
