# dnd-tools workspace

`uv` workspace for paper-grounded D&D simulation and long-horizon campaign layer.

Implements the framework from *Setting the DC: Tool-Grounded D&D Simulations to Test LLM Agents* (NeurIPS 2025 Workshop). Paper © original authors; code in this repo is MIT (implementation only).

## Packages

| Package | Path | Purpose |
|---|---|---|
| `dnd-tools` | `packages/dnd-tools/` | Paper implementation (frozen) — 30+ validated tools, seeded simulation, 6 metrics. See [`packages/dnd-tools/README.md`](packages/dnd-tools/README.md) for full reproduction docs. |
| `dnd-campaign` | `packages/dnd-campaign/` | Long-horizon campaign layer — `CampaignState` (snapshots/persistence/rest), `CampaignTools` (delegation), `CampaignSession` (multi-encounter), memory compaction. Depends on `dnd-tools` via workspace. |
| `triple-o` | `packages/triple-o/` | Seeded Obvious / Option / Odd choice engine. |
| `fused` | `packages/fused/` | Scene and campaign state, event log, and controlled-language parser. |
| `adventure-webapp` | `packages/adventure-webapp/` | Playable single-scene adventure with authored or controlled-oracle choices. |

```
packages/dnd-tools/src/dnd_tools/   # paper
packages/dnd-campaign/src/dnd_campaign/  # campaign
```

## Quickstart

```bash
uv sync
uv run dnd-tools demo --seed 42 --turns 10
uv run dnd-campaign demo --seed 42 --turns 10
```


## Run the adventure variants

Run these commands from the workspace root. `uv sync` installs the workspace and its Python dependencies; the project requires Python 3.14 or later.

### Controlled oracle

The controlled oracle generates choices from a small dictionary, parses them with Lark, and checks modeled constraints with kanren. Run a seeded Goblin Gangsters assignment and export the playthrough:

```bash
uv sync
uv run adventure demo --template goblin-gangsters --oracle tce --seed 42 --turns 12 \
  --export /tmp/gangsters-playthrough.json --bundle /tmp/gangsters-bundle
```

The JSON export contains turns, rolls, the initial controlled-language facts, and the TCE journal. The bundle contains the fused event log and snapshots. Use a fresh bundle directory for a separate run. `--turns` is a maximum, so a scene can still be unfinished when the command exits. Omit `--export` or `--bundle` if you do not need those files. Other templates include `veiled-archive`, `goblin-ambush`, and `starlit-heist`.

To play in the web interface:

```bash
uv run adventure serve --port 8000
```

Visit `http://127.0.0.1:8000`, choose a scene and **Controlled oracle**, then start the scene. Goblin Gangsters uses the controlled oracle automatically. For the existing authored-choice fallback, select **Authored choices**, or run:

```bash
uv run adventure demo --template veiled-archive --oracle template --seed 42 --turns 12
```

The Goblin Gangsters assignment draws from the supplied PDF's tables, but uses the existing fused action-roll and clock rules; it is not an implementation of the PDF's Tricube rules.

### LLM generator and judge benchmark

The LLM variant currently runs in a **benchmark harness**, not as a selectable webapp oracle. The existing adventure choice generator uses authored templates. The harness generates choices with a local model, asks the same model to judge them, retries once, and falls back to authored choices when needed; it also runs the controlled oracle for comparison.

The benchmark defaults to the existing OpenAI-compatible server at `http://127.0.0.1:8888/v1` and the model `LiquidAI/LFM3-1.7B-GGUF`. Put `OPENAI_API_KEY` in the workspace `.env`, or set it in your environment; the script loads `.env` automatically and does not write the key to its results.

```bash
uv sync
uv run python scripts/benchmark_llm_oracle.py --disable-thinking \
  --out /tmp/llm-oracle-benchmark.json
```

`--disable-thinking` sends `enable_thinking=false`, supported by the current server. Omit it if your server does not support that option. To use a different server or loaded model, pass `--base-url http://HOST:PORT/v1` and `--model MODEL_ID`.

The script uses the running server, runs three scenes using seed `42`, and writes per-game wall times, model calls, tokens, fallbacks, and actions to the JSON file. Use `--seeds`, `--seed-start`, and `--turns` to control the runs. Both paths are timed in-process; UI rendering and durable event-log I/O are excluded. Existing server startup and model loading are not included in the timed run.

To start a separate local llama.cpp server instead, install `llama-server`, download a compatible GGUF model, and pass `--start-server --model /path/to/model.gguf`. It listens on port `18981` by default; use `--port` to change that. The script stops only the server process it starts.

For the measured results, dictionary limitations, and instructions to replay the controlled journal, see the [oracle report](packages/adventure-webapp/docs/oracle-report.md). For an offline comparison of authored choices and the controlled oracle without model inference, run `uv run python scripts/benchmark_controlled_oracle.py`.

## Testing & quality

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run ty check .
```

All package tests live in `packages/<name>/tests/`. Paper reproduction (27 scenarios, heuristic baseline `O 0.795 | A 0.552 | func_err 2.1%`) is documented in [`packages/dnd-tools/README.md`](packages/dnd-tools/README.md#reproducing-paper-tables) — not repeated here.

## License

MIT — implementation only; paper © authors.
