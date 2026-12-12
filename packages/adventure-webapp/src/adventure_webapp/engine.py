"""Engine — single-scene adventure loop."""

from __future__ import annotations

import hashlib
import random
import secrets
from dataclasses import asdict, dataclass, field
from typing import Any

from fused.models import CharacterTraits, Clock, Scene, SceneStatus
from fused.state import FusedState

from . import ambush
from .llm import generate_beat_choices, narrate_outcome
from .oracle import ControlledOracle, create_oracle
from .scenes import SCENE_TEMPLATES


def _game_id() -> str:
    return secrets.token_hex(4)


def _pick_clock(state: FusedState, scene: Scene) -> Clock | None:
    # primary progress clock is first scene clock; fallback global
    if scene.clocks:
        # sync name lookup
        for c in scene.clocks:
            if c.name in state.clocks:
                return state.clocks[c.name]
        return state.clocks.get(scene.clocks[0].name)
    return next(iter(state.clocks.values()), None)


@dataclass
class Turn:
    seq: int
    beat_idx: int
    beat_title: str
    situation: str
    choices: dict[str, str]  # obvious/option/odd
    position: str
    effect: str
    picked: str | None = None  # obvious/option/odd
    pick_text: str | None = None
    roll: dict[str, Any] | None = None  # action_roll payload
    narration: str | None = None
    choice_id: str | None = None
    # resolved via rolled / forced / say_yes
    resolved_via: str | None = None
    tce: list[str] = field(default_factory=list)
    choice_descriptions: dict[str, str] = field(default_factory=dict)
    known_features: list[dict[str, str]] = field(default_factory=list)

    def lonelog_lines(self, actor: str) -> list[str]:
        """Render this turn as Lonelog (https://lonelog.org/) lines."""
        lines = [f"? {self.situation} [{self.position}/{self.effect}]"]
        if self.picked and self.pick_text:
            lines.append(f"@({actor}) {self.pick_text}")
            outcome = (self.roll or {}).get("outcome", "?")
            ticks = (self.roll or {}).get("ticks", 0)
            lines.append(f"d: action_roll -> {outcome} (ticks {ticks}, {self.resolved_via})")
        if self.narration:
            lines.append(f"=> {self.narration}")
        return lines


@dataclass
class Game:
    game_id: str
    seed: int
    template_id: str
    actor: str
    scene: Scene
    fstate: FusedState = field(repr=False)
    turns: list[Turn] = field(default_factory=list)
    beat_idx: int = 0
    completed: bool = False
    # traits for pool derivation
    traits: CharacterTraits | None = None
    oracle: ControlledOracle | None = field(default=None, repr=False)
    combat_rng: random.Random | None = field(default=None, repr=False)

    def clock(self) -> dict[str, Any]:
        if self.oracle and self.template_id == "goblin-ambush":
            effort = self.oracle.world.entities["combat"]["effort"]
            assert isinstance(effort, int)
            return {
                "name": "raiders defeated",
                "ticks": 3 - effort,
                "segments": 3,
                "completed": effort == 0,
                "kind": "effort",
            }
        clk = _pick_clock(self.fstate, self.scene)
        if not clk:
            return {"name": "progress", "ticks": 0, "segments": 6, "completed": False, "kind": "obstacle"}
        return {
            "name": clk.name,
            "ticks": clk.ticks,
            "segments": clk.segments,
            "completed": clk.completed,
            "kind": clk.kind,
        }

    def turns_view(self) -> list[dict[str, Any]]:
        return [asdict(t) for t in self.turns]

    def story_text(self) -> str:
        parts: list[str] = []
        for t in self.turns:
            if t.narration:
                parts.append(t.narration)
        return "\n\n".join(parts) if parts else "(story not yet started)"

    def story_lonelog_lines(self) -> list[str]:
        """Full session as raw Lonelog lines (no markdown fences)."""
        lines = [f"S1 *{self.scene.title} — {self.scene.objective}*"]
        for t in self.turns:
            lines.extend(t.lonelog_lines(self.actor))
        if self.completed:
            result = "ended"
            if self.combat_rng is not None and self.oracle:
                result = "won" if self.oracle.world.entities["combat"]["status"] == "resolved" else "lost"
            lines += ["[/COMBAT]", f"=> Scene {self.scene.scene_id} {result}. [Thread:{self.scene.scene_id}|Closed]"]
        return lines

    def story_lonelog(self) -> str:
        """Full session as a Lonelog markdown block."""
        return "```lonelog\n" + "\n".join(self.story_lonelog_lines()) + "\n```"


class AdventureEngine:
    """In-memory session store — one Game per game_id."""

    def __init__(self) -> None:
        self.games: dict[str, Game] = {}

    def list_templates(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for tid, t in SCENE_TEMPLATES.items():
            beats_val = t.get("beats", [])
            segs_val = t.get("segments", 6)
            out.append(
                {
                    "template_id": tid,
                    "title": str(t["title"]),
                    "objective": str(t["objective"]),
                    "location": str(t["location"]),
                    "threat": str(t["threat"]),
                    "beats": list(beats_val) if isinstance(beats_val, list) else [],  # type: ignore[arg-type]
                    "segments": int(segs_val) if isinstance(segs_val, int) else 6,  # type: ignore[call-overload]
                }
            )
        return out

    def create_game(
        self,
        template_id: str = "veiled-archive",
        actor: str = "Elaria",
        seed: int | None = None,
        segments: int | None = None,
        bundle_root: Any | None = None,
        oracle_mode: str = "template",
        mission_flavor: dict[str, Any] | None = None,
    ) -> Game:
        if mission_flavor is not None and (template_id != "goblin-gangsters" or oracle_mode != "tce"):
            raise ValueError("mission flavor requires goblin-gangsters and the tce oracle")
        if oracle_mode not in {"template", "tce"}:
            raise ValueError("oracle_mode must be template or tce")
        if template_id == "goblin-gangsters" and oracle_mode != "tce":
            raise ValueError("goblin-gangsters requires the tce oracle")
        tpl = SCENE_TEMPLATES.get(template_id) or SCENE_TEMPLATES["veiled-archive"]
        seed_v = (
            int(seed) if seed is not None else int.from_bytes(hashlib.sha256(actor.encode()).digest()[:2], "big") % 9999
        )
        fstate = FusedState(seed_val=seed_v, bundle_root=bundle_root)  # ephemeral if None

        # traits — enough to give pool 1-2, not trivial 0
        traits = CharacterTraits(
            name=actor,
            ancestry="elf",
            background="tracker",
            archetype="ranger",
            traits=["Suspicious of authority", "Always ready to fight"],
            favored_skills=["stealth", "arcana"],
        )
        fstate.register_traits(traits)

        # scene — beats→clock auto-seeds in state, but we make explicit clock for UI predictability
        tpl_segs = tpl.get("segments", 6)
        segs = int(segments) if segments is not None else (int(tpl_segs) if isinstance(tpl_segs, int) else 6)
        scene_id = str(tpl["scene_id"]) + "-" + secrets.token_hex(2)
        tpl_beats = tpl.get("beats", [])
        beats = list(tpl_beats) if isinstance(tpl_beats, list) else []  # type: ignore[arg-type]
        scene = Scene(
            scene_id=scene_id,
            title=str(tpl["title"]),
            objective=str(tpl["objective"]),
            location=str(tpl["location"]),
            patron=str(tpl["patron"]),
            threat=str(tpl["threat"]),
            beats=beats,
            cast=[actor],
            seed=seed_v,
        )
        oracle = None
        if oracle_mode == "tce":
            oracle = create_oracle(
                template_id, seed_v, actor, scene.objective, scene.location, scene.threat, mission_flavor
            )
            if template_id == "goblin-gangsters":
                scene.objective = str(oracle.setup["objective"])
                scene.location = str(oracle.setup["location"])
                scene.threat = str(oracle.setup["complication"])
        # Record the generated scene only after its assignment is known.
        fstate.add_scene(scene)
        # Ensure progress clock uses requested segments
        prog_name = scene.clocks[0].name if scene.clocks else f"{scene_id}-progress"
        if prog_name in fstate.clocks:
            clk = fstate.clocks[prog_name]
            clk.segments = int(segs)
            # also patch scene copy
            for c in scene.clocks:
                if c.name == prog_name:
                    c.segments = int(segs)
        else:
            fstate.set_clock(prog_name, segments=int(segs), kind="obstacle")
        scene.status = SceneStatus.active

        game = Game(
            game_id=_game_id(),
            seed=seed_v,
            template_id=template_id,
            actor=actor,
            scene=scene,
            fstate=fstate,
            traits=traits,
            oracle=oracle,
            combat_rng=random.Random(seed_v) if oracle and template_id == "goblin-ambush" else None,
        )
        if game.oracle:
            game.fstate.record_effect(
                "tce-setup",
                actor,
                "Controlled oracle initialized",
                payload=game.oracle.export(),
                scene_id=scene.scene_id,
            )
        # seed first turn
        self._ensure_next_turn(game)
        self.games[game.game_id] = game
        return game

    def get_game(self, game_id: str) -> Game:
        g = self.games.get(game_id)
        if not g:
            raise KeyError(game_id)
        return g

    def _ensure_next_turn(self, game: Game) -> Turn | None:
        if game.completed:
            return None
        clk = _pick_clock(game.fstate, game.scene)
        if clk and clk.completed and (game.oracle is None or game.oracle.stage_index >= len(game.oracle.stages)):
            game.completed = True
            game.scene.status = SceneStatus.resolved
            return None
        # beats cycle if we run out (rare — segment > beats)
        beat_idx = game.beat_idx % max(1, len(game.scene.beats))
        beat_title = game.scene.beats[beat_idx] if game.scene.beats else f"Beat {beat_idx + 1}"
        if game.oracle:
            beat_idx = game.oracle.stage_index
            beat_title = game.oracle.stages[beat_idx].title
            ch = game.oracle.proposal()
        else:
            ch = generate_beat_choices(False, game.template_id, beat_idx, game.actor)
        turn = Turn(
            seq=len(game.turns),
            beat_idx=beat_idx,
            beat_title=str(beat_title),
            situation=str(ch["situation"]),
            choices={"obvious": str(ch["obvious"]), "option": str(ch["option"]), "odd": str(ch["odd"])},
            position=str(ch.get("position", "risky")),
            effect=str(ch.get("effect", "standard")),
            choice_descriptions=ch.get("descriptions", {}),
            known_features=ch.get("known_features", []),
        )
        # persist as pending
        game.turns.append(turn)
        # also log proposal via FusedState so site timeline knows
        try:
            choice = game.fstate.propose_choice(
                game.actor,
                turn.situation,
                turn.choices["obvious"],
                turn.choices["option"],
                turn.choices["odd"],
                traits=list(game.traits.traits) if game.traits else [],
                position=turn.position,
                effect=turn.effect,
            )
            turn.choice_id = choice.choice_id
        except Exception:
            turn.choice_id = None
        return turn

    def current_turn(self, game: Game) -> dict[str, Any] | None:
        if not game.turns:
            return None
        # pending is last turn with picked==None and not completed
        for t in reversed(game.turns):
            if t.picked is None and not game.completed:
                return asdict(t)
        return None

    def resolve_pick(self, game_id: str, pick: str, auto: bool = False) -> dict[str, Any]:
        game = self.get_game(game_id)
        if game.completed:
            return {
                "completed": True,
                "clock": game.clock(),
                "story": game.story_text(),
                "lonelog": game.story_lonelog(),
                "lonelog_lines": game.story_lonelog_lines(),
                "turns": game.turns_view(),
            }
        # normalize pick
        raw = pick.strip().lower()
        alias = {"0": "obvious", "1": "option", "2": "odd", "o": "obvious"}
        cat = alias.get(raw, raw)
        if cat not in ("obvious", "option", "odd"):
            raise ValueError("pick must be obvious|option|odd (or 0/1/2)")

        # locate pending turn (last unpicked)
        pending: Turn | None = None
        for t in reversed(game.turns):
            if t.picked is None:
                pending = t
                break
        if pending is None:
            # no pending — create next
            pending = self._ensure_next_turn(game)
            if pending is None:
                return {
                    "completed": True,
                    "clock": game.clock(),
                    "story": game.story_text(),
                    "lonelog": game.story_lonelog(),
                    "lonelog_lines": game.story_lonelog_lines(),
                    "turns": game.turns_view(),
                }
            # if we just created, loop again to resolve it
            return self.resolve_pick(game_id, pick, auto=auto)

        # Auto mode: override pick via TripleO roll distribution
        resolved_via = "forced"
        if auto:
            from triple_o.core import TripleO

            triple = TripleO(seed=game.seed + pending.seq + 97)
            # we reuse dice sequence continuity via game.seed drift; use fresh triple to avoid global reseed clobber
            roll_res = triple.roll()
            cat = roll_res.category
            resolved_via = "rolled"

        pick_text = pending.choices[cat]
        if game.oracle:
            game.oracle.validate_pick(pick_text)
        pending.picked = cat
        pending.pick_text = pick_text

        # --- gated roll: set_position_and_effect → action_roll ---
        # The gate is hard — action_roll fails without it (state.py:232)
        if game.combat_rng is not None and game.oracle is not None:
            roll = ambush.roll(game.oracle.world, game.combat_rng)
        else:
            try:
                game.fstate.set_position_and_effect(game.actor, pick_text[:120], pending.position, pending.effect)
            except Exception as e:
                raise ValueError(str(e)) from e
            clk = _pick_clock(game.fstate, game.scene)
            preparation = bool(game.oracle and game.oracle.is_preparation(pick_text))
            clock_name = clk.name if clk and not preparation else None
            roll = game.fstate.action_roll(game.actor, clock=clock_name)
            if preparation and roll.get("valid", True):
                roll["ticks"] = 0
                roll["progress_reason"] = "Preparation does not complete the objective."
        if not roll.get("valid", True):
            # surface gate error
            roll = {"valid": False, "reason": roll.get("reason", "gate failed")}
            pending.roll = roll
            return {"error": roll, "clock": game.clock()}

        pending.roll = roll
        pending.resolved_via = resolved_via if roll.get("outcome") else "rolled"
        if game.oracle:
            pending.tce = game.oracle.resolve(
                pick_text,
                str(roll["outcome"]),
                bool(game.clock()["completed"]),
                roll if game.combat_rng is not None else None,
            )
            game.fstate.record_effect(
                "tce-turn",
                game.actor,
                " ".join(pending.tce),
                payload={"tce": pending.tce, "outcome": roll["outcome"], "world": game.oracle.export()["world"]},
                scene_id=game.scene.scene_id,
            )

        # side-effect: record the chosen branch visibility via effect (not just choice)
        try:
            game.fstate.record_effect(
                "adventure-turn",
                game.actor,
                f"@({game.actor}) {cat}: {pick_text} -> {roll.get('outcome')} "
                f"(ticks {roll.get('ticks')}) [E:{game.scene.scene_id}-progress]",
                payload={
                    "turn": asdict(pending),
                    "action_roll": roll,
                    "pick": cat,
                    "pick_text": pick_text,
                },
                scene_id=game.scene.scene_id,
            )
        except Exception:
            pass

        # narration — template-aware flavor (see llm.py _TEMPLATE_FLAVOR)
        clk_now = _pick_clock(game.fstate, game.scene)
        completed = bool(clk_now.completed) if clk_now else False
        if game.oracle:
            narration = (
                f"{pending.choice_descriptions.get(cat, pick_text)} Outcome: {roll['outcome']}; "
                f"progress: {roll['ticks']} ticks."
                + (" Consequences: " + "; ".join(roll["consequence"]) + "." if roll["consequence"] else "")
                + (" " + " ".join(pending.tce[1:]) if len(pending.tce) > 1 else "")
            )
            if game.combat_rng is not None:
                status = game.oracle.world.entities["combat"]["status"]
                if status == "resolved":
                    narration += " The raiders are defeated; the pass is secure."
                elif status == "defeated":
                    narration += " You are overcome; the raiders still threaten the pass."
        else:
            narration = narrate_outcome(game.actor, pending.beat_title, pick_text, roll, completed, game.template_id)
        pending.narration = narration

        # advance beat index regardless of success — success ticks clock, failure still moves fiction forward
        game.beat_idx += 1

        # check completion
        clk_after = _pick_clock(game.fstate, game.scene)
        combat_done = game.combat_rng is not None and game.oracle is not None and game.oracle.stage_index > 0
        if combat_done or (
            clk_after
            and clk_after.completed
            and (game.oracle is None or game.oracle.stage_index >= len(game.oracle.stages))
        ):
            game.completed = True
            game.scene.status = SceneStatus.resolved
            try:
                game.fstate.record_effect(
                    "scene-end",
                    "GM",
                    f"=> Scene {game.scene.scene_id} ended — [Thread:{game.scene.scene_id}|Closed]",
                    payload={"result": "completed", "clock": game.clock()},
                    scene_id=game.scene.scene_id,
                )
            except Exception:
                pass
            return {
                "completed": True,
                "result": (game.oracle.world.entities["combat"]["status"] if combat_done and game.oracle else None),
                "turn": asdict(pending),
                "clock": game.clock(),
                "story": game.story_text(),
                "lonelog": game.story_lonelog(),
                "lonelog_lines": game.story_lonelog_lines(),
                "turns": game.turns_view(),
            }

        # seed next turn proposal so UI has no gap
        nxt = self._ensure_next_turn(game)
        return {
            "completed": False,
            "turn": asdict(pending),
            "next_turn": asdict(nxt) if nxt else None,
            "clock": game.clock(),
            "story": game.story_text(),
            "lonelog": game.story_lonelog(),
            "lonelog_lines": game.story_lonelog_lines(),
            "turns": game.turns_view(),
        }

    def to_dict(self, game: Game) -> dict[str, Any]:
        pending = self.current_turn(game)
        return {
            "game_id": game.game_id,
            "seed": game.seed,
            "template_id": game.template_id,
            "oracle_mode": "tce" if game.oracle else "template",
            "tce": game.oracle.export() if game.oracle else None,
            "actor": game.actor,
            "scene": {
                "scene_id": game.scene.scene_id,
                "title": game.scene.title,
                "objective": game.scene.objective,
                "location": game.scene.location,
                "threat": game.scene.threat,
                "beats": list(game.scene.beats),
                "status": game.scene.status.value,
            },
            "clock": game.clock(),
            "completed": game.completed,
            "result": (
                game.oracle.world.entities["combat"]["status"]
                if game.combat_rng is not None and game.oracle and game.completed
                else None
            ),
            "turns": game.turns_view(),
            "pending": pending,
            "story": game.story_text(),
            "lonelog": game.story_lonelog(),
            "lonelog_lines": game.story_lonelog_lines(),
        }
