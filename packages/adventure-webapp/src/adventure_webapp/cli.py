"""CLI for adventure-webapp."""

from __future__ import annotations

import argparse
import json


def cmd_serve(args: argparse.Namespace) -> None:
    import uvicorn

    uvicorn.run("adventure_webapp.app:app", host=args.host, port=args.port, reload=args.reload)


def cmd_demo(args: argparse.Namespace) -> None:
    from pathlib import Path

    from .engine import AdventureEngine

    eng = AdventureEngine()
    g = eng.create_game(
        template_id=args.template,
        actor=args.actor,
        seed=args.seed,
        segments=args.segments,
        oracle_mode=args.oracle,
        bundle_root=args.bundle or None,
        mission_flavor=json.loads(Path(args.mission_flavor).read_text()) if args.mission_flavor else None,
    )
    print(f"Scene: {g.scene.title} — {g.scene.objective}  seed={g.seed}  game={g.game_id}")
    print(f"Clock: {g.clock()}")
    # auto-play a few turns deterministically picking obvious unless --random
    import random

    random.seed(args.seed)
    picks = ["obvious", "option", "odd"]
    for i in range(args.turns):
        cur = eng.current_turn(g)
        if not cur or g.completed:
            break
        pick = random.choice(picks) if args.random else "obvious"
        mode = "auto(Triple-O)" if args.auto else "manual"
        print(f"\n--- Turn {cur['seq']} beat:{cur['beat_title']} situation:{cur['situation'][:70]}")
        print(
            f" choices: O={cur['choices']['obvious'][:60]} | Opt={cur['choices']['option'][:50]} | Odd={cur['choices']['odd'][:45]}"
        )
        print(f" > request pick: {pick} [{mode}]")
        res = eng.resolve_pick(g.game_id, pick, auto=args.auto)
        t = res.get("turn") or {}
        roll = t.get("roll") or {}
        print(
            f"  resolved pick={t.get('picked')} via {t.get('resolved_via')} outcome={roll.get('outcome')} rolls={roll.get('rolls')} ticks={roll.get('ticks')} cons={roll.get('consequence')}"
        )
        print(f"  narration: {t.get('narration', '')[:220]}")
        print(f"  clock: {res.get('clock')}")
        if res.get("completed"):
            print("\n=== SCENE COMPLETED ===")
            break
    print("\n=== STORY ===")
    print(g.story_text())
    print("\n=== TURNS (json) ===")
    print(json.dumps(g.turns_view(), indent=2))
    if args.export:
        from pathlib import Path

        output = Path(args.export)
        output.write_text(json.dumps(eng.to_dict(g), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"\nExported playthrough to {output}")


def main() -> None:
    from .winter_play import WinterConfig

    p = argparse.ArgumentParser(prog="adventure")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="Serve playable webapp")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--reload", action="store_true")
    s.add_argument("--seed", type=int, default=42)

    d = sub.add_parser("demo", help="Headless demo of loop (no browser)")
    d.add_argument(
        "--template",
        default="veiled-archive",
        choices=["veiled-archive", "goblin-ambush", "starlit-heist", "goblin-gangsters"],
    )
    d.add_argument("--oracle", choices=["template", "tce"], default="template")
    d.add_argument("--export", default="", help="Write the playthrough and TCE journal to JSON")
    d.add_argument("--mission-flavor", help="JSON assignment tables for goblin-gangsters")
    d.add_argument("--bundle", default="", help="Write a canonical campaign event log in this directory")
    d.add_argument("--actor", default="Elaria")
    d.add_argument("--seed", type=int, default=42)
    d.add_argument("--segments", type=int, default=6)
    d.add_argument("--turns", type=int, default=8)
    d.add_argument("--auto", action="store_true", help="Auto pick via Triple-O roll distribution")
    d.add_argument("--random", action="store_true", help="Random manual pick (stress roll paths)")

    w = sub.add_parser("winter", help="Run a seeded single-hero Dead of Winter playthrough")
    w.add_argument("--seed", type=int, default=42)
    w.add_argument("--name")
    w.add_argument("--concept")
    w.add_argument("--perk")
    w.add_argument("--quirk")
    w.add_argument("--trait", choices=["agile", "brawny", "crafty"], default="agile")
    w.add_argument("--style", choices=["melee", "ranged", "mental"], default="ranged")
    w.add_argument("--traps", action="store_true")
    w.add_argument("--gasoline", action="store_true")
    w.add_argument("--max-combat-rounds", type=int, default=WinterConfig.max_combat_rounds)
    w.add_argument(
        "--address-complications",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Respond to active incident complications (default: enabled)",
    )
    w.add_argument("--spend-benefits", action="store_true", help="Use an available benefit for a bonus die")
    w.add_argument(
        "--perk-challenge", action="append", default=[], help="Challenge where the perk is justified (repeatable)"
    )
    w.add_argument(
        "--quirk-challenge", action="append", default=[], help="Challenge where the quirk can hinder (repeatable)"
    )
    w.add_argument(
        "--outside-challenge", action="append", default=[], help="Challenge outside the concept (repeatable)"
    )
    w.add_argument("--flavor", help="JSON file with six-entry theme tables")
    w.add_argument("--interactive", action="store_true", help="Choose available approaches and preparations")
    w.add_argument("--player-view", action="store_true", help="Suppress internal world and TCE data in output")

    gangsters = sub.add_parser("gangsters", help="Run a seeded Tricube Goblin Gangsters mission")
    gangsters.add_argument("--seed", type=int, default=42)
    gangsters.add_argument("--actor", default="Goblin")
    gangsters.add_argument("--trait", choices=["agile", "brawny", "crafty"])
    gangsters.add_argument("--concept")
    gangsters.add_argument("--perk")
    gangsters.add_argument("--quirk")
    gangsters.add_argument("--difficulty", type=int, choices=[4, 5, 6], default=5)
    gangsters.add_argument("--matching-method", action="append", default=[])
    gangsters.add_argument("--outside-method", action="append", default=[])
    gangsters.add_argument("--dangerous-method", action="append", default=[])
    gangsters.add_argument("--perk-method", action="append", default=[])
    gangsters.add_argument("--quirk-method", action="append", default=[])
    gangsters.add_argument("--interactive", action="store_true")
    gangsters.add_argument("--player-view", action="store_true", help="Suppress internal world and TCE data in output")
    gangsters.add_argument(
        "--spend-benefits", action="store_true", help="Allow using an available benefit for one bonus die"
    )
    gangsters.add_argument(
        "--address-complications",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Automatically respond to active complications (default: enabled)",
    )
    gangsters.add_argument("--mission-flavor")
    gangsters.add_argument("--turns", type=int, default=100)

    replay = sub.add_parser("winter-replay", help="Rebuild TCE state from a completed winter JSON record")
    replay.add_argument("record", help="Path to a completed winter JSON record")
    replay_gangsters_parser = sub.add_parser(
        "gangsters-replay", help="Rebuild TCE state from a completed mission record"
    )
    replay_gangsters_parser.add_argument("record", help="Path to a completed mission JSON record")

    args = p.parse_args()
    if args.cmd == "gangsters":
        import sys
        from pathlib import Path

        from .character import CharacterProfile
        from .gangster_play import GangsterRules, play_gangsters
        from .player_view import gangster_event, gangster_view

        rules = GangsterRules(
            args.difficulty,
            tuple(args.matching_method),
            tuple(args.outside_method),
            tuple(args.dangerous_method),
            tuple(args.perk_method),
            tuple(args.quirk_method),
            args.spend_benefits,
            args.address_complications,
        )

        def decide(prompt: str, options: tuple[str, ...], default: str) -> str:
            while True:
                print(f"{prompt}: {', '.join(options)} [default: {default}]", file=sys.stderr)
                print("> ", end="", file=sys.stderr, flush=True)
                answer = input().strip().lower() or default
                if answer in options:
                    return answer
                print("Choose one of the displayed options.", file=sys.stderr)

        def choose(proposal: dict) -> str:
            print(proposal["situation"], file=sys.stderr)
            for feature in proposal.get("known_features", []):
                print(f"Known feature: {feature['name']} ({feature['status']})", file=sys.stderr)
            for key in ("obvious", "option", "odd"):
                print(f"{key}: {proposal['descriptions'][key]}", file=sys.stderr)
            return decide("choose", ("obvious", "option", "odd"), "obvious")

        def observe(event: dict) -> None:
            visible = gangster_event(event) if args.player_view else event
            if visible is not None:
                print(json.dumps(visible), file=sys.stderr)

        flavor = json.loads(Path(args.mission_flavor).read_text()) if args.mission_flavor else None
        result = play_gangsters(
            args.seed,
            rules,
            actor=args.actor,
            character=CharacterProfile(trait=args.trait, concept=args.concept, perk=args.perk, quirk=args.quirk),
            mission_flavor=flavor,
            max_turns=args.turns,
            choose=choose if args.interactive else None,
            decide=decide if args.interactive else None,
            observe=observe if args.interactive else None,
        )
        print(json.dumps(gangster_view(result) if args.player_view else result, indent=2))
    elif args.cmd == "winter-replay":
        from pathlib import Path

        from .winter_replay import replay_winter

        record = json.loads(Path(args.record).read_text(encoding="utf-8"))
        print(json.dumps(replay_winter(record).entities, indent=2))
    elif args.cmd == "gangsters-replay":
        from pathlib import Path

        from .campaign_replay import replay_gangsters

        record = json.loads(Path(args.record).read_text(encoding="utf-8"))
        print(json.dumps(replay_gangsters(record).entities, indent=2))
    elif args.cmd == "winter":
        import sys
        from pathlib import Path

        from .player_view import winter_event, winter_view
        from .winter import DEFAULT_FLAVOR, WinterFlavor
        from .winter_play import play_winter

        def choose(prompt: str, options: tuple[str, ...], default: str) -> str:
            while True:
                print(f"{prompt}: {', '.join(options)} [default: {default}]", file=sys.stderr)
                print("> ", end="", file=sys.stderr, flush=True)
                answer = input().strip().lower() or default
                if answer in options:
                    return answer
                print("Choose one of the displayed options.", file=sys.stderr)

        def observe(event: dict) -> None:
            visible = winter_event(event) if args.player_view else event
            if visible is not None and visible["type"] != "decision":
                print(json.dumps(visible), file=sys.stderr)

        result = play_winter(
            args.seed,
            WinterConfig(
                args.trait,
                args.style,
                args.traps,
                args.gasoline,
                tuple(args.perk_challenge),
                tuple(args.quirk_challenge),
                args.spend_benefits,
                args.address_complications,
                args.name,
                args.concept,
                args.perk,
                args.quirk,
                tuple(args.outside_challenge),
                max_combat_rounds=args.max_combat_rounds,
            ),
            choose=choose if args.interactive else None,
            observe=observe if args.interactive else None,
            flavor=WinterFlavor.from_dict(json.loads(Path(args.flavor).read_text())) if args.flavor else DEFAULT_FLAVOR,
        )
        print(json.dumps(winter_view(result) if args.player_view else result, indent=2))
    elif args.cmd == "serve":
        cmd_serve(args)
    elif args.cmd == "demo":
        cmd_demo(args)


if __name__ == "__main__":
    main()
