# adventure-webapp — Choose-Your-Adventure (single scene, playable)

Plays a single `fused` Scene as a choose-your-adventure:

`user pick (1 of 3) → tool rolls (action_roll) → LLM narrates outcome → tick clock → next beat` until `progress` clock completes.

- 3 options per turn use **authored templates by default** (`obvious`/`option`/`odd`, `propose_choice`) — auto mode rolls `triple_o` `1d6` to pick; manual mode forces your pick but **still rolls** `action_roll` so even the safe option can fail/partial.
- `Position/Effect` gate (`risky/standard` by default) → `action_roll` pool derived from `CharacterTraits`, outcome `success 6 / partial 4-5+consequence / failure 1-3+consequence` (`CONSEQUENCE_TABLE`), ticks `limited1/standard2/great3`.
- Story is laid out automatically at scene end — choices offered vs chosen are styled differently, with toggle to hide.

## Run

```bash
uv sync
uv run adventure serve --port 8000 --seed 42
open http://127.0.0.1:8000
# or seeded demo dump (no browser):
uv run adventure demo --seed 42
```

API:

- `GET /` — playable SPA (file://-ish, no build)
- `GET /api/templates` — scene templates
- `POST /api/games` — `{template_id, actor, seed, clock_segments}` → `{game_id, scene, turn, choices, clock}`
- `POST /api/games/{id}/choose` — `{pick: "obvious"|"option"|"odd"}` → roll + narration + next turn or `completed`
- `POST /api/games/{id}/auto` — rolls Triple-O to pick for you
- `GET /api/games/{id}` — state + story timeline
```


## Controlled oracle and benchmark

Select **Controlled oracle** in the web UI, or run:

```bash
uv run adventure demo --template goblin-gangsters --oracle tce --seed 42 --turns 12 --export /tmp/gangsters.json
uv run python scripts/benchmark_controlled_oracle.py --seeds 200
```

The opt-in path parses and validates a limited controlled language, updates stage state from the existing action rolls, and exports the TCE journal with the playthrough. The Goblin Gangsters assignment uses four tables from the supplied PDF, but resolution still uses fused's rules. See the [report](docs/oracle-report.md) for measured results, replay, dictionary coverage, and important limitations. The default authored path remains available.

## Automatic campaign API

The standalone, single-hero Tricube baselines are also available without the scene loop:

```bash
curl -s http://127.0.0.1:8000/api/campaigns/dead-of-winter/auto \
  -H 'Content-Type: application/json' \
  -d '{"seed":42,"character":{"name":"Alex","trait":"brawny","style":"ranged"},"options":{"spend_benefits":true}}'

curl -s http://127.0.0.1:8000/api/campaigns/goblin-gangsters/auto \
  -H 'Content-Type: application/json' \
  -d '{"seed":42,"character":{"name":"Chip","trait":"crafty"},"options":{"difficulty":5,"matching_methods":["contacts"]}}'
```

Both endpoints accept an optional `flavor` object using the corresponding example JSON format. The default `view` is `player`, a bounded, non-replayable projection; `"view":"full"` returns the complete record and modeled TCE world. These endpoints are synchronous and do not create a resumable session. The Goblin runner stops at its configurable `max_turns` (1–500) and reports a turn limit separately from completion. The routes do not infer perk, quirk, danger, or concept applicability from a character description; provide the explicit options as needed. Both are prototypes and preserve the documented [campaign limitations](../../ref/campaigns/README.md). The player view is not an access-control boundary: authored prose is not filtered, and the full view is available to callers.

The web page also has a **Run a campaign automatically** section. It can run either standalone baseline, select a character trait (and Dead of Winter style), set explicit out-of-concept challenges, opt into complication responses and benefit use, and load an optional flavour JSON file. The page displays the bounded player projection and its recorded outcomes. For Goblin Gangsters, expand **Goblin action rulings** to set difficulty and select methods that match the trait, fall outside the concept, or are dangerous. Unselected methods use the baseline two dice and no dangerous resolve loss. Perk and quirk decisions remain available through the interactive CLI, not the automatic web form. The page does not create a persistent or interactive campaign session.
