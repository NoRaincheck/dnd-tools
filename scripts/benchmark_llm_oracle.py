"""Measure local LLM generation+judge against controlled playthroughs.

Uses an existing OpenAI-compatible server. The LLM path is a benchmark
harness, not the adventure app's existing choice-generation path.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any

from adventure_webapp.engine import AdventureEngine
from dotenv import load_dotenv

SCENES = ("veiled-archive", "goblin-ambush", "starlit-heist")
CHOICE_SCHEMA = {
    "type": "object",
    "properties": {key: {"type": "string"} for key in ("obvious", "option", "odd")},
    "required": ["obvious", "option", "odd"],
    "additionalProperties": False,
}
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"accept": {"type": "boolean"}, "reason": {"type": "string"}},
    "required": ["accept", "reason"],
    "additionalProperties": False,
}


def request(
    base: str,
    messages: list[dict[str, str]],
    schema: dict[str, Any],
    limit: int,
    model: str,
    api_key: str,
    disable_thinking: bool,
) -> dict[str, Any]:
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "max_tokens": limit,
        "response_format": {"type": "json_schema", "json_schema": {"name": "output", "schema": schema}},
    }
    if disable_thinking:
        payload["enable_thinking"] = False
    req = urllib.request.Request(
        f"{base}/chat/completions",
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
    )
    start = time.perf_counter()
    with urllib.request.urlopen(req, timeout=120) as response:
        output = json.load(response)
    elapsed = time.perf_counter() - start
    choice = output["choices"][0]
    return {
        "seconds": elapsed,
        "text": choice["message"]["content"],
        "finish_reason": choice.get("finish_reason"),
        "usage": output.get("usage", {}),
    }


def llm_choices(
    base: str, context: dict[str, Any], model: str, api_key: str, disable_thinking: bool
) -> tuple[dict[str, str] | None, list[dict[str, Any]]]:
    calls: list[dict[str, Any]] = []
    feedback = ""
    for _ in range(2):
        generation = request(
            base,
            [
                {
                    "role": "system",
                    "content": "Propose three short, distinct, plausible actions for the hero. "
                    "Obvious is the usual action, option an alternative, odd a surprising but plausible action. "
                    "Return JSON only. Keep each action short and attemptable, not an automatic success. "
                    "Do not rely on an unestablished magical item or ability.",
                },
                {"role": "user", "content": json.dumps(context) + feedback},
            ],
            CHOICE_SCHEMA,
            512,
            model,
            api_key,
            disable_thinking,
        )
        generation["kind"] = "generation"
        calls.append(generation)
        try:
            options = json.loads(generation["text"])
            valid = all(isinstance(options.get(k), str) and options[k].strip() for k in ("obvious", "option", "odd"))
            valid = valid and len({options[k].strip().lower() for k in ("obvious", "option", "odd")}) == 3
        except (ValueError, AttributeError, KeyError, TypeError):
            valid = False
            options = {}
        if not valid:
            feedback = "\nThe previous JSON was invalid or did not contain three distinct options. Try again."
            continue
        judgement = request(
            base,
            [
                {
                    "role": "system",
                    "content": "Judge whether the three options are distinct, plausible given "
                    "the situation, and do not assume success. Do not reject just because an action may fail. "
                    "Return JSON with accept and reason in at most six words.",
                },
                {"role": "user", "content": json.dumps({"context": context, "options": options})},
            ],
            JUDGE_SCHEMA,
            256,
            model,
            api_key,
            disable_thinking,
        )
        judgement["kind"] = "judge"
        calls.append(judgement)
        try:
            verdict = json.loads(judgement["text"])
            if verdict.get("accept") is True:
                return options, calls
            feedback = "\nJudge rejected the options: " + str(verdict.get("reason", ""))[:200]
        except (ValueError, AttributeError):
            feedback = "\nThe judge returned invalid JSON; propose the options again."
    return None, calls


def run_game(
    base: str,
    scene: str,
    seed: int,
    mode: str,
    turns: int,
    segments: int,
    model: str,
    api_key: str,
    disable_thinking: bool,
) -> dict[str, Any]:
    start = time.perf_counter()
    engine = AdventureEngine()
    game = engine.create_game(template_id=scene, seed=seed, segments=segments, oracle_mode=mode)
    history: list[dict[str, str]] = []
    records = []
    for _ in range(turns):
        if game.completed:
            break
        pending = engine.current_turn(game)
        assert pending
        calls: list[dict[str, Any]] = []
        fallback = False
        if mode == "template":
            context = {
                "scene": game.scene.title,
                "objective": game.scene.objective,
                "location": game.scene.location,
                "threat": game.scene.threat,
                "situation": pending["situation"],
                "recent_turns": history[-3:],
            }
            generated, calls = llm_choices(base, context, model, api_key, disable_thinking)
            fallback = generated is None
            if generated:
                game.turns[-1].choices = generated
        result = engine.resolve_pick(game.game_id, "obvious")
        turn = result["turn"]
        history.append({"action": str(turn["pick_text"]), "outcome": str(turn["roll"]["outcome"])})
        records.append(
            {
                "situation": pending["situation"],
                "options": dict(game.turns[turn["seq"]].choices),
                "choice_descriptions": dict(game.turns[turn["seq"]].choice_descriptions),
                "selected": turn["pick_text"],
                "outcome": turn["roll"]["outcome"],
                "fallback": fallback,
                "calls": calls,
            }
        )
    return {
        "scene": scene,
        "seed": seed,
        "mode": "llm_judge" if mode == "template" else "tce",
        "seconds": time.perf_counter() - start,
        "turns": len(records),
        "completed": game.completed,
        "records": records,
    }


@contextmanager
def start_local_server(model_path: str, port: int):
    """Start an optional llama-server and always stop the process we created."""
    logfile = Path("/tmp") / f"dnd-oracle-{port}.server.log"
    with logfile.open("w") as log:
        process = subprocess.Popen(
            [
                "llama-server",
                "--model",
                model_path,
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--ctx-size",
                "4096",
                "--parallel",
                "1",
                "--no-webui",
            ],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"llama-server failed to start; see {logfile}")
                try:
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.25)
            else:
                raise TimeoutError(f"llama-server did not become ready; see {logfile}")
            yield
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8888/v1", help="OpenAI-compatible API base URL")
    parser.add_argument("--model", default="LiquidAI/LFM3-1.7B-GGUF", help="Model ID, or GGUF path with --start-server")
    parser.add_argument(
        "--disable-thinking", action="store_true", help="Send enable_thinking=false to a compatible server"
    )
    parser.add_argument("--start-server", action="store_true", help="Start a local llama-server for a GGUF model")
    parser.add_argument("--port", type=int, default=18981, help="Port for --start-server")
    parser.add_argument("--seeds", type=int, default=1)
    parser.add_argument("--seed-start", type=int, default=42)
    parser.add_argument("--turns", type=int, default=12)
    parser.add_argument("--segments", type=int, default=6)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.seeds < 1 or args.turns < 1 or args.segments < 1:
        parser.error("seeds, turns and segments must be positive")
    load_dotenv(Path.cwd() / ".env")
    api_key = os.environ.get("OPENAI_API_KEY", "")
    if not api_key and not args.start_server:
        parser.error("Set OPENAI_API_KEY in the environment or workspace .env")
    base = f"http://127.0.0.1:{args.port}/v1" if args.start_server else args.base_url.rstrip("/")
    model = "local" if args.start_server else args.model
    overall_start = time.perf_counter()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    server = start_local_server(args.model, args.port) if args.start_server else nullcontext()
    with server:
        startup = time.perf_counter() - overall_start if args.start_server else None
        warmup = request(
            base,
            [{"role": "user", "content": 'Reply with JSON: {"word":"hello"}. Do not explain.'}],
            {
                "type": "object",
                "properties": {"word": {"type": "string"}},
                "required": ["word"],
                "additionalProperties": False,
            },
            160,
            model,
            api_key,
            args.disable_thinking,
        )
        batch_start = time.perf_counter()
        results = []
        for scene in SCENES:
            for seed in range(args.seed_start, args.seed_start + args.seeds):
                print(f"Running {scene}, seed {seed}: LLM + judge", flush=True)
                results.append(
                    run_game(
                        base, scene, seed, "template", args.turns, args.segments, model, api_key, args.disable_thinking
                    )
                )
                print(f"Running {scene}, seed {seed}: controlled", flush=True)
                results.append(
                    run_game(base, scene, seed, "tce", args.turns, args.segments, model, api_key, args.disable_thinking)
                )
        batch_seconds = time.perf_counter() - batch_start
        result = {
            "model": args.model,
            "server": "llama-server" if args.start_server else "existing_openai_compatible",
            "scenes": SCENES,
            "seeds": args.seeds,
            "turns_per_game": args.turns,
            "segments": args.segments,
            "seed_start": args.seed_start,
            "startup_seconds": startup,
            "disable_thinking": args.disable_thinking,
            "warmup": warmup,
            "batch_wall_seconds": batch_seconds,
            "overall_seconds_including_warmup": time.perf_counter() - overall_start,
            "games": results,
        }
        args.out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Saved {args.out}", flush=True)


if __name__ == "__main__":
    main()
