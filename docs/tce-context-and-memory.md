# TCE, scene context, facts and replay

Status: design direction and proposed implementation, December 2026. The current implementation is a small prototype; this document explicitly distinguishes working behavior from intended behavior.

## Purpose

Produce useful, varied actions that fit the immediate situation and remain consistent as the fiction changes. The oracle needs scene context, relevant prior knowledge and the rules for the current kind of situation. It may suggest new details, but should not silently invent a character's abilities, resolve an attempted action, or contradict established facts.

Keep the mechanisms separate:

- **Runner:** retrieves context, invokes the oracle, checks proposals, calls the appropriate rules, and records the outcome.
- **Oracle:** proposes scene details, situations and actions using the context it receives. It can be authored, deterministic, model-assisted, or a combination.
- **TCE and validation:** represent supported facts and actions, and reject invalid or inconsistent operations that the model actually knows how to check.
- **Rules:** determine the consequences of an attempt, such as rolls, costs, progress and phase transitions.
- **Memory:** makes current facts and relevant history available without placing the whole event log in every prompt.

These are responsibilities, not a requirement to build separate services or a large framework. Prefer the smallest implementation that makes the behavior observable and testable.

## What exists today

`packages/fused/src/fused/tce.py` parses a limited controlled language into statements and executes a batch atomically against an in-memory `World`. It validates, among other things, nonnegative numeric fields and whether supported attempts have an open target at the actor's location. It has a finite set of methods and creates entities when setting fields. It does **not** understand arbitrary English, validate every implied fact in a description, represent character knowledge, or enforce general real-world plausibility.

`packages/adventure-webapp/src/adventure_webapp/oracle.py` stores initial TCE and a journal of executed statements. Replaying the initial statements and journal reconstructs the modeled TCE world. The adventure event log also records turn and roll information; reconstructing the TCE world alone does not reconstruct the complete game, clock, RNG state, or every other Fused field.

The goblin ambush uses authored facts and a special-purpose combat context in `packages/adventure-webapp/src/adventure_webapp/ambush.py`. It tracks effort, resolve and round in TCE. Its scene descriptions are authored, not generated from a general knowledge graph; its feature check is coarse, and its effects are mostly shared across actions. See [the prototype notes](../packages/adventure-webapp/docs/ambush-prototype.md).

Fused has a JSONL event writer and a rebuildable SQLite event projection. The existing projection indexes event records; it is not yet a fact graph or a general TCE world projection. Logging can be ephemeral when no durable bundle is requested. Do not claim end-to-end event-sourced recovery merely because the TCE journal can be replayed.

The standalone campaign runners apply this separation to authored scenarios. Seeded tables propose prompts. Validated flavour configuration can establish features, constrain approaches, and specify the state changes that follow a roll. The TCE journal records accepted attempts and effects. The saved campaign record also carries the challenge inputs and dice so replay can verify the modeled resolution and rebuild the world. See [campaign references and configuration](../ref/campaigns/README.md).

## Facts, events and knowledge

| Concept | Example | Purpose |
| --- | --- | --- |
| Current fact | The lookout is alert. | Decide what can happen now. |
| Event | The hero failed to sneak past the lookout; the lookout became alert. | Record what occurred and why state changed. |
| Character knowledge | The hero knows a lookout is in the undergrowth. | Decide what that character can reasonably act on or be told. |
| Durable campaign knowledge | The lookout recognized the hero and escaped. | Carry important outcomes and relationships into later scenes. |
| Attempt or proposal | The hero tries to distract the lookout. | Express an intended action, not its success. |

An event has an order and records an occurrence; a fact describes a state over an interval. An action attempt does not establish its desired result. If a roll fails, record the attempt and the actual consequences, not a fabricated success. A previous fact may cease to be true because a later accepted event changes it; this is normal evolution, not necessarily a contradiction.

The event log should retain the records needed for audit and replay. The campaign wiki or compact memory should instead preserve **selected durable worldbuilding, outcomes, relationships, discoveries and demonstrated character growth**, with provenance. It should not become a copy of every raw turn, die roll or event. Historical ordering can be relative when no in-world date is known; do not invent dates or consequences to fill gaps.

## Proposed turn and scene flow

1. **Retrieve.** Load the current scene and rules context, current relevant facts, actor knowledge, unresolved threads and a bounded recent history. Retrieve older events or durable knowledge by entity, location or relationship when relevant.
2. **Propose.** The oracle can propose a situation, candidate actions and possible new details. Mark new details as proposals; do not apply them while generating.
3. **Check and establish.** Validate candidates against the supported rules and established facts. Accept permitted new details as explicit establishment events before presenting actions that depend on them. Reject, revise or safely omit unsupported proposals.
4. **Choose and resolve.** A player or selection mechanism chooses an available attempt. The applicable rules determine its result, including dice and costs. The attempt itself is not an outcome.
5. **Record and project.** Record the chosen action, the actual roll and the accepted effects in a stable order. Apply the effects to current state and update any derived lookup. The following situation uses the resulting state.
6. **Conclude and remember.** At a suitable boundary, promote consequential, supported outcomes to compact campaign knowledge. Keep the underlying history available for traceability.

For a deterministic replay, record actual random results and rule inputs as well as accepted effects; a seed alone is fragile if code, call order or rules change. Historical replay should apply the recorded facts and effects in order without making fresh model calls. For regeneration or re-simulation, identify the rule and schema versions and treat it as a separate operation that might produce different results.

A practical target is one accepted turn record containing the action, rules context, roll and resulting effects, committed as one unit. If the existing log requires several records, define and test ordering, completion markers and recovery from interrupted writes. Do not assume that individually appended events or an in-memory atomic TCE batch make a multi-record game turn durable or atomic.

## Establishing and checking facts

A useful minimum representation for an established fact is: stable entity identity, attribute or relation, value, scope, and provenance linking it to an initial scene setup or accepted event. Add validity or supersession information when a fact changes. Relations such as `lookout located_in undergrowth` form a graph conceptually, but a graph database is not required; simple records and indexed lookup are sufficient to start.

For a proposal, distinguish:

- **Established:** use it subject to its current scope and validity.
- **Unknown:** neither true nor false merely because it is absent. Investigate or establish it only when the scene permits.
- **Contradicted or unavailable:** reject or revise the proposal, unless a valid intervening event explains the change.
- **New detail:** establish it explicitly if permitted by the scene and its history.

The acceptance policy should depend on the kind of detail. A rocky slope beside an otherwise unspecified road may be a permissible new environmental feature. A summoned creature, a new spell, a major relationship, an acquired item or a defeated enemy needs an appropriate source or event. Absence of a contradictory fact is not sufficient evidence that a character can do something. Important facts should retain provenance so later conflicts can be traced to their source.

Separate **world truth** from each character's knowledge. A hidden lookout may exist in the world without being known to the hero. Player-facing options must not reveal or require hidden knowledge unless the action itself is an appropriate investigation. Support uncertain beliefs separately from established truth when that becomes necessary; a character's mistaken belief is not a world-state update.

The validator must be honest about its coverage: parsing successfully or satisfying co-location does not prove an action is plausible. A future action representation should identify the actor, verb, target, means, intent and relevant preconditions, then check only facts it actually models. Unsupported actions need an explicit reject, clarification or safe fallback; do not silently accept them as validated.

## Context and rules

The scene context should contain the current situation, entities and locations, available features and equipment, active pressures, character knowledge, and the active rules or scenario-specific phase. The oracle should receive a bounded view appropriate to the actor. It should avoid presenting the same stale action after the situation or its preconditions have changed.

Different activities may need different mechanics and context. In the current ambush, combat uses an opening round followed by close combat, and tracks enemy effort and hero resolve. This adapts the particular final encounter in `589608.pdf`; it is not a universal rule that all combat has those phases. The current prototype uses a baseline two-die pool and makes other explicit simplifications. Other scenes still use the existing Fused clock and action roll. Do not mix effort tokens and clock ticks as if they were identical, or apply a combat-only phase to investigation or negotiation.

Successful and failed actions should produce specific, supported changes. For example, a successful conversation might establish an answer; a failed stealth attempt might alert a lookout; a successful attack can reduce enemy effort. Preparation or calling for help should not by itself imply that enemies were defeated unless the rules and established effects justify that outcome. The current prototype does not yet implement these action-specific effects.

## Worked example: alert lookout

Suppose setup establishes a road, undergrowth and an unseen lookout, while the hero only knows the road and undergrowth exist.

1. The hero chooses to inspect the undergrowth. This is an **attempt**; the lookout's presence was not yet player-facing knowledge.
2. A successful result records a discovery event and establishes that the hero knows about the lookout. The world fact that the lookout exists was already true; the knowledge fact has changed.
3. The hero attempts to sneak past. A failed roll records the failure, and an accepted consequence establishes `lookout.status = alert`. The record links the action, roll and change.
4. A later turn retrieves the current lookout status and the hero's knowledge. It can offer a grounded new approach; it cannot describe the lookout as unsuspecting without an intervening event that made them so.
5. On scene conclusion, a compact memory may retain that the lookout recognized the hero and escaped, **if those outcomes were actually established**. The full attempt and roll remain in the event history, not in the compact wiki.

This example describes the target behavior, not features the current prototype already supports.

## Replay, correction and consistency

Choose and document the authoritative durable record before implementing general campaign replay. The current TCE journal is authoritative only for reconstruction of its modeled world; the Fused event log contains a broader but separate set of records. A unified turn record or an explicit link between them must make the order and authoritative effects unambiguous. If a bundle or log is absent, do not promise durable recovery.

Replay should be idempotent from a known starting point: replaying the same ordered records into a fresh projection produces the same facts. Snapshots and indexes are derived accelerators with a position and version; they can be discarded and rebuilt from their authoritative inputs. Event IDs and checkpoints should prevent duplicate application when resuming. A stored event should include enough accepted information that later changes in text generation do not rewrite history.

When an accepted fact conflicts with a later proposal, first check scope, time, identity and whether an intervening event legitimately changed it. Otherwise reject or request a correction; do not overwrite it simply because a generator proposed different prose. If the actual history was recorded incorrectly, preserve the original record and append an explicit correction or supersession with provenance. Define how corrections affect projections and rebuilds before relying on them. This is proposed behavior, not a guarantee of the current TCE `set` operation.

## Evaluation and incremental path

1. Capture both the controlled action and the player-facing description in evaluations. Inspect complete playthroughs using all offered choice categories, not only the first option.
2. Introduce action-specific outcomes in one scene. Assert that success, failure and the next situation agree; test both victory and defeat and prevent unsupported automatic completion.
3. Add explicit fact provenance and actor knowledge for a small set of entities. Exercise hidden, unknown, changed and conflicting facts.
4. Define a durable turn record and replay boundary using the existing event infrastructure. Test replay, duplicate handling, interrupted writes and rule-version changes before claiming full recovery.
5. Add bounded retrieval and compact durable memory with links back to source events. Test that retrieval uses relevant prior outcomes without copying raw history into the wiki or leaking hidden knowledge.
6. Expand scene and rules coverage only after the first vertical slice works. A model can propose or phrase options later, but must not become the sole authority for rules, accepted facts or state changes.

Evaluate action relevance, distinctness, grounding, continuity and consequences as well as latency and completion. The existing benchmark runs different scene paths and primarily forces the obvious choice; counts of distinct command strings or completed games do not by themselves measure narrative quality. Review actual outputs, including failures, and record whether a run used deterministic templates, an LLM, a judge, or a fallback.
