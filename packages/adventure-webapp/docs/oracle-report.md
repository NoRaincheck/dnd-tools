# Controlled oracle: integration and benchmark report

> Historical report: the runs and implementation details below predate the current goblin ambush combat context. For its present effort-token rules and limitations, see [the ambush prototype](ambush-prototype.md). The separately reviewed model output is preserved in [the review sample](llm-oracle-review-sample.json).

## Conclusion

The controlled oracle is playable and its state changes can be reconstructed from its exported TCE journal. It is useful for fast, deterministic experiments with a **small, explicitly modeled vocabulary**. It is not yet a general-purpose oracle, a replacement for a creative LLM and judge, or an implementation of Goblin Gangsters rules. Keep the authored-choice mode as a fallback.

In this checkout the existing adventure choice generator is already local and deterministic: `generate_beat_choices` calls authored `BEAT_CHOICES`; its LLM choice generator is a placeholder. Its narrator optionally tries an LLM, then falls back to a template. The fused demo's `--use-llm` likewise announces that it runs heuristically. Therefore the comparison below is against **the current executable offline adventure path**, not a model-plus-judge system. The existing choice path has no LLM generator to measure. The separate live experiment below implements a benchmark-only generator and judge so inference time can be measured; it is not a measurement of an existing production LLM pipeline.

## What runs

Select **Controlled oracle** in the webapp, or run:

```sh
uv run adventure demo --template veiled-archive --oracle tce --seed 42 --turns 12 \
  --export /tmp/adventure-tce.json --bundle /tmp/adventure-tce-bundle
uv run adventure demo --template goblin-gangsters --oracle tce --seed 42 --turns 12 \
  --export /tmp/gangsters-tce.json
```

The API accepts `oracle_mode: "tce"` or `"template"` on `POST /api/games`; the Goblin Gangsters template selects TCE by default. `GET /api/games/{id}/story` includes the initial TCE, journal, interpreted assignment, and final world. The CLI `--export` writes the game, rolls, choices, and same journal; `--bundle` additionally writes fused's event log. A replay can execute `initial_tce` followed by each journal entry with `fused.tce.parse` and `World.execute`; the integration test does this using the actual event log. The existing Lonelog remains available. These are separate outputs: the TCE journal reconstructs **the modeled TCE world**, while rolls and clock remain in the surrounding playthrough/event data.

The three stages are lead, obstacle, and mission. A stage is open only after the prior stage resolves. Proposed actions parse through Lark; kanren checks the finite target/approach relation and shared location. Failures increment a recorded failure count and rotate the offered approaches; successful or partial results advance the stage, with the final stage open until the clock is complete. If the clock fills early, the game still requires the remaining stages. The existing fused action roll and progress clock remain authoritative. The three approaches currently share the same risky/standard mechanics. They are *attempts*, not claims that a described item or contact actually exists.

The assignment generator draws four independent d6 table faces from the supplied Goblin Gangsters PDF (`326023.pdf`, a local reference excluded from the repository): action, target, place, and complication. This provides 6⁴ = 1,296 possible **table-face combinations**, not 1,296 independently authored or validated stories. A small, explicit action-by-target-type relation chooses one of the two verbs in an action cell; for example face F with information gives “plant secret information”, while face F with a person gives “frame” that person. This disambiguation is a local interpretation, not a rule stated by the PDF. Both the raw face/cell and the chosen verb are exported.



## Existing server: total playthrough wall time

The later run used the already-running server at `http://127.0.0.1:8888/v1` and its `LiquidAI/LFM3-1.7B-GGUF` model. The harness loaded `OPENAI_API_KEY` from the workspace `.env` and sent `enable_thinking=false`; server/model startup and download were excluded because the server was already running. It used the same three scene templates, seed 42, six-segment clock and 12-turn cap as the experiment below. Each model turn includes generation and a same-model judge. Both paths completed all scenes.

| Complete scene | Model generation + judge | Controlled oracle | Turns (model / controlled) |
|---|---:|---:|---:|
| Veiled Archive | 19.678 s | 0.0267 s | 9 / 9 |
| Goblin Ambush | 25.902 s | 0.0331 s | 11 / 9 |
| Starlit Heist | 37.696 s | 0.0329 s | 9 / 9 |
| **All three scenes** | **83.276 s** | **0.0927 s** | **29 / 27** |

The model made 29 generation calls and 29 judge calls, with no retries or fallback. Those calls used 15,732 prompt tokens and 3,628 output tokens; request wall times sum to approximately 83.250 s. Warm-up took 0.212 s, and the overall benchmark, including warm-up and both paths, took **83.582 s**. The model path was approximately **898×** the total controlled wall time in this run, but the paths have different playthrough behavior and turn counts. This measures speed, not equivalent narrative quality or judge accuracy. A preliminary test with thinking enabled exhausted its 512-token generation budget and fell back on all three one-turn tests; the successful run disabled thinking explicitly.

The [raw existing-server run](existing-server-benchmark.json) includes turn-level calls, timings, usage and selected actions. Reproduce it with the server running, the key in `.env`, and the model loaded:

```sh
uv sync
uv run python scripts/benchmark_llm_oracle.py --disable-thinking \
  --out /tmp/existing-server-benchmark.json
```

The benchmark uses an experimental model generator and self-judge; the existing webapp's LLM choice-generation path remains unimplemented. A different server/model can be selected with `--base-url` and `--model`; `--disable-thinking` is server-specific.

## Live model: total playthrough wall time

A second experiment measured actual local model inference, rather than estimating it. It ran three complete seeded scenes, one at a time, with **Qwen2.5-1.5B-Instruct Q4_K_M** on the Apple M4 / 32 GB machine using `llama-server` with Metal. The benchmark harness asks the model for three choices, checks for valid distinct choices, asks the same model to judge valid choices, retries once if needed, and falls back to the existing authored choices after two unsuccessful attempts. It then actually selects Obvious and executes the turn. The controlled side runs the same three scene templates, seed 42, and six-segment clock. It has its own, different stage/progress behavior. Each side has a 12-turn cap; all six scenes completed in this run.

| Complete scene | Model generation + judge + fallback | Controlled oracle | Turns (model / controlled) |
|---|---:|---:|---:|
| Veiled Archive | 15.217 s | 0.0354 s | 9 / 9 |
| Goblin Ambush | 23.217 s | 0.0290 s | 11 / 9 |
| Starlit Heist | 22.489 s | 0.0225 s | 9 / 9 |
| **All three scenes** | **60.923 s** | **0.0870 s** | **29 / 27** |

These are wall-clock times from game creation through scene completion, including actual model requests, retries, judging, fallbacks, and game execution for the model path. They exclude HTTP/UI rendering, durable disk logs, model download, and Python process startup. They are warm-server timings: starting the local model server took **0.524 s**, and a separate warm-up request took **0.331 s**. The model had already been loaded during the pilot, so operating-system caches may have reduced this startup time; it is not a first-download measurement. Adding both one-time costs to the three model games gives approximately **61.778 s**. The entire measured benchmark process, including startup, warm-up, both paths, and orchestration, took **61.866 s**.

The model made **48 generation calls and 22 judge calls**, with 15,026 prompt tokens and 2,870 output tokens. HTTP request wall time summed to **60.893 s**: 47.321 s for generation and 13.572 s for judging. Nineteen of 29 turns required a second generation attempt; seven turns ultimately used authored fallback. The generator produced duplicate options in 26 of 48 attempts; the self-judge accepted all 22 proposals it was asked to judge. It even accepted an option involving an unestablished artifact in the first scene, so these acceptance counts are **not evidence of good grounding**. No human judge was used.

For this specific experiment, the model-side total was about **700×** the controlled-side total; per resolved turn it was about **652×** (2.101 s versus 0.00322 s). That ratio is an observation on this model and machine, not a general constant. The paths do different work, have different numbers of turns and different narrative specificity, and the model path fell back on seven turns. In particular, a faster result here does not show that the controlled dictionary matches LLM creativity or judge quality.

An initial stricter-prompt pilot took **109.270 s** for the model-side scenes versus **0.0844 s** controlled, with startup and warm-up adding **1.217 s**. All **29 model turns fell back**: the model judge rejected the proposals or returned invalid truncated JSON; eight judge calls reached the output-token limit. This pilot is evidence of the cost of that failed configuration, not of a successful LLM-authored campaign. The revised prompt above shortens the judge response and explicitly says not to reject actions merely because they could fail. Both model generator and judge use the same small model; this is not an independent judge.

The [revised raw run](llm-oracle-benchmark.json) and [strict-prompt pilot](llm-oracle-benchmark-strict.json) include individual calls, generated text, judge responses, token counts, fallbacks, selected actions, and game times. To repeat the revised experiment (a roughly 1.1 GB model download is required):

```sh
curl -L --fail https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/qwen2.5-1.5b-instruct-q4_k_m.gguf \
  -o /tmp/dnd-qwen2.5-1.5b-instruct-q4_k_m.gguf
uv run python scripts/benchmark_llm_oracle.py \
  --start-server --model /tmp/dnd-qwen2.5-1.5b-instruct-q4_k_m.gguf \
  --out /tmp/llm-oracle-benchmark.json
```

The benchmark harness has since been updated to accept an existing OpenAI-compatible server and to allow larger output budgets; rerunning the current harness is therefore not an exact reproduction of this earlier pilot. The model file used here had SHA-256 `6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e`; `llama-server` was version 8350. Timings do not include the download. The repository's actual adventure LLM choice generator remains a placeholder, so this harness is an experimental comparison rather than the old production implementation.

## Benchmark

Reproduce:

```sh
uv run python scripts/benchmark_controlled_oracle.py --seeds 200 \
  --out packages/adventure-webapp/docs/oracle-benchmark.json
```

The checked-in [raw aggregate and example output](oracle-benchmark.json) was measured on macOS arm64 with Python 3.14.3. For each of three existing scenes and seeds 0–199, each mode ran an in-process game, manually selecting Obvious, for at most 12 turns. Mode order alternated by seed and both modes were warmed up. The timed section includes game creation, generation, state changes, and metric collection, but excludes HTTP, UI rendering, persistent-log disk I/O, model inference, and a judge. Any `ADVENTURE_LLM_BASE` is cleared for the benchmark. Times are wall-clock observations on this machine and are not portable latency guarantees.

| Measure | Authored templates | Controlled oracle |
|---|---:|---:|
| Games / resolved turns | 600 / 5,228 | 600 / 5,403 |
| Median game | 1.014 ms | 12.254 ms |
| 95th-percentile game | 1.495 ms | 18.639 ms |
| Total time / resolved turn, including setup | 0.117 ms | 1.398 ms |
| Finished within 12 turns | 482 / 600 | 480 / 600 |
| Failures followed by the same stage | 0 / 2,645 | 2,730 / 2,730 |
| Mean distinct choice strings per game | 11.965 | 12.575 |

The controlled path is about **12 times slower per resolved turn** than the already-cached authored path here, while still below 2 ms per turn in this in-process measurement. The paths do different work and do not have equal game semantics: the baseline moves to the next scripted beat after failure, while TCE retries the current stage and rotates methods. Authored beats also have different position/effect values. The completion counts and timings should not be interpreted as a controlled quality or game-balance comparison. Choice-string counts are only a repetition signal: rotations and failure counters can increase distinct strings without improving meaning. There was no blind human quality evaluation.

For a concrete comparison, the archive baseline begins with an antechamber and offers chalk marks, a porter, and a dumbwaiter. TCE begins with the objective and location and offers contacts, records, or surveillance. The first is richer and scene-specific but prescripted; the second is compositional and constrained, but generic. Neither result proves that a particular option is actually feasible in the fictional world.

## Dictionary: what changed and what is still needed

Implemented dictionary coverage:

- Four six-face assignment tables transcribed as short labels from the supplied PDF, plus six target-type classifications and 18 action/type/verb relations. A test covers all 36 action-cell/target-cell pairs; it does not judge their narrative suitability.
- Three stage kinds and 18 method labels, six per stage. Each method has a plain-language intent template. On each failure the next three methods rotate into the available slots; after enough failures methods repeat.
- The controlled world records names, locations, stage status, and failure counts. Its other small subset supports health, damage, adjacency-constrained movement, and co-location-constrained attacks. It does not infer those combat effects from the adventure prose.

For an oracle that is good enough for varied multi-turn play, the next dictionary changes should be assessed against a held-out set of assignments and reviewed playthroughs:

1. **Typed setting facts and entities.** Add people, factions, locations, inventories, knowledge, access, relationships, and explicit properties such as person, information, goods, hazard, and witness. Give each an identity and provenance; distinguish unknown from false. This prevents treating a dragon, a disaster, and a police investigation as interchangeable obstacles.
2. **Typed actions and preconditions.** Define actual verbs and arguments (find, approach, negotiate, steal, plant, frame, escape), available means, resources, and location/knowledge requirements. Make the action–target relation precise enough that a method is rejected when it cannot work, and provide an explicit fallback when no grounded action is available. The current 18 methods are generic intent labels, not executable plans.
3. **Outcome and consequence vocabulary.** Give success, partial success, failure, harm, lost opportunities, changed position, escalating clocks, and new information explicit effects and provenance. Today fused emits possible consequence text and adjusts progress, but the controlled world does not apply harm or enforce “lose this opportunity”; rotation alone is not that enforcement. Repeating failure can therefore produce implausible retries.
4. **Scene-specific grounding.** Expand the PDF's people, places, and complication examples into linked records, include concrete clues and obstacles appropriate to each assignment, and add context-aware descriptions. The present three generic phases can repeat and do not generate named evidence, actual discoveries, meaningful NPC responses, or causal consequences.
5. **Real choice distinctions.** Associate approaches with different conditions, costs, risk, effect, and character traits. Currently Obvious/Option/Odd are ordered dictionary slots, not judged probabilities or guaranteed character-consistent behavior; they all use risky/standard. Rotating slots on failure does not establish that the newly first option is genuinely obvious.
6. **Evidence and evaluation.** Author a separate held-out set covering each action, target type, location, and complication, including contradictions, impossible actions, failure, and multi-turn continuity. Measure syntactic acceptance, correct rejection, replay consistency, useful distinct options, grounding, outcome consistency, and human-rated relevance/diversity. Specify thresholds before tuning. A broader model comparison should use the intended model, prompt, independent judge, hardware, tokens, and matched cases, with failures and retries reported; do not extrapolate it from either small benchmark above.

The PDF uses Tricube Tales' 1–3 dice, difficulty 4–6, trait/concept adjustments, karma, and resolve. The integrated adventure uses fused's Blades-style position/effect and clock instead. The PDF has not been rewritten as a complete controlled-language rules reference, nor are its mechanics implemented here. Full fidelity requires an independently tested rules engine and an authoritative transcription before claiming equivalent play.
