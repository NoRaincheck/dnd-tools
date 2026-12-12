# Early TCE ideas

These exploratory notes predate the implementation. They describe possible features and examples, not the currently supported language or an accepted specification. See [TCE, scene context, facts and replay](tce-context-and-memory.md) for the current design and implementation boundaries.

To design a Domain-Specific Language (DSL) for TTRPGs that is English-like but **more restrictive than Attempto Controlled English (ACE)**, we must prioritize **unambiguous parsability** and **deterministic logic mapping** over linguistic flexibility.

Let’s call this language **TTRPG Controlled English (TCE)**. It is designed so that both human Game Masters (GMs) and AI Oracles can read and write it, while a simple PEG (Parsing Expression Grammar) or regex-based parser can reliably convert it into an Abstract Syntax Tree (AST) or JSON for game logic execution.

---

### 1. Core Design Principles (Stricter than ACE)
1. **Strict SVO Order**: Every sentence must follow `Subject + Verb + Object + [Modifier]`.
2. **No Pronouns**: Never use "he", "she", "it", or "they". Always repeat the explicit noun (e.g., "The hero", "The goblin").
3. **No Conjunctions**: Ban "and", "or", "but", "because". Use separate sentences.
4. **No Passive Voice**: Only active voice is permitted (e.g., "The hero opens the door", never "The door is opened by the hero").
5. **Mandatory Determiners**: Every noun must be preceded by "a", "an", "the", or "every".
6. **Quoted Literals**: Arbitrary names, dialogue, or free-text oracle outputs must be enclosed in double quotes (`" "`).
7. **Single Punctuation**: Only periods (`.`) terminate sentences. No commas, semicolons, or exclamation marks.

---

### 2. Restricted Lexicon (Whitelist Approach)
To guarantee parsability, verbs and core structural words are strictly whitelisted. Nouns and adjectives can be open-ended but must fit the syntactic slots.

| Category | Allowed Tokens (Examples) |
| :--- | :--- |
| **Determiners** | `a`, `an`, `the`, `every` |
| **Actors (Subject)** | `the hero`, `the npc`, `the gm`, `the oracle`, `the enemy` |
| **Entities (Object)** | `the room`, `the door`, `the item`, `the clue`, `the trap` |
| **State Verbs** | `is`, `has`, `becomes` |
| **Action Verbs** | `moves`, `enters`, `attacks`, `uses`, `queries`, `reveals`, `sets`, `checks` |
| **Attributes** | `health`, `status`, `location`, `name`, `difficulty` |
| **Logic Keywords** | `if`, `then`, `value`, `against` |

---

### 3. Syntax Rules (EBNF-ish)
```ebnf
Sentence       ::= Statement | Conditional | Query
Statement      ::= Subject Verb Object [Modifier] "."
Conditional    ::= "if" Subject Verb Object "then" Subject Verb Object "."
Query          ::= "the oracle" "reveals" QuotedString "."
Subject        ::= Determiner [Adjective] Noun
Verb           ::= StateVerb | ActionVerb
Object         ::= Determiner [Adjective] Noun | Attribute Value | QuotedString
Modifier       ::= Preposition Determiner [Adjective] Noun
QuotedString   ::= '"' [^"]+ '"'
```

---

### 4. Examples: TCE Input → Logical AST (JSON)

#### Example 1: State Initialization
**TCE Input**:
> The hero has name "Aldor".\
> The hero has health 15.\
> The hero location is "the dark forest".

**Parsed Logic**:
```json
[
  {"op": "set", "entity": "hero", "attribute": "name", "value": "Aldor"},
  {"op": "set", "entity": "hero", "attribute": "health", "value": 15},
  {"op": "set", "entity": "hero", "attribute": "location", "value": "dark forest"}
]
```

#### Example 2: Action and Dice Check
**TCE Input**:
> The hero checks strength against difficulty 12.\
> If the hero fails then the hero takes damage 5.

**Parsed Logic**:
```json
[
  {"op": "check", "actor": "hero", "stat": "strength", "dc": 12},
  {"op": "conditional", "condition": {"check_result": "fail"}, "action": {"op": "modify", "entity": "hero", "attribute": "health", "operator": "-", "value": 5}}
]
```

#### Example 3: Oracle Guidance (The Core TTRPG Use Case)
**TCE Input**:
> The hero queries the oracle.\
> The oracle reveals "a hidden trap is in the room".\
> The oracle reveals "the trap difficulty is 15".

**Parsed Logic**:
```json
[
  {"op": "trigger", "target": "oracle", "context": "hero query"},
  {"op": "narrative_inject", "text": "a hidden trap is in the room"},
  {"op": "set", "entity": "trap", "attribute": "difficulty", "value": 15}
]
```
*Note: Because the oracle outputs in the same restricted DSL, the system can recursively parse the oracle's response and immediately update the game state without needing a separate NLP extraction step.*

---

### 5. Implementation Strategy (For an ML/Software Engineer)

Given your background in Rust, Python, and TypeScript, here is the optimal architectural approach to build this:

#### A. Parser Generation
Do not use LLMs for parsing this DSL; use a deterministic parser generator. This guarantees 100% reliability and zero hallucination in state updates.
- **Rust**: Use [`pest`](https://crates.io/crates/pest) or [`nom`](https://crates.io/crates/nom) for a blazing-fast, zero-copy parser.
- **Python**: Use [`Lark`](https://github.com/lark-parser/lark) with the Earley or LALR(1) algorithm for rapid prototyping.
- **TypeScript**: Use [`Chevrotain`](https://chevrotain.io/docs/) for building the parser in a web-based TTRPG client.

#### B. Sample PEG Grammar (Lark syntax)
```lark
?start: sentence+

sentence: statement | conditional | query

statement: subject verb object modifier? "."
conditional: "if" subject verb object "then" subject verb object "."
query: "the oracle" "reveals" QUOTED_STRING "."

subject: determiner adjective? noun
verb: "is" | "has" | "moves" | "enters" | "checks" | "takes"
object: determiner adjective? noun | attribute value | QUOTED_STRING
modifier: preposition determiner adjective? noun

attribute: "name" | "health" | "location" | "difficulty"
value: NUMBER | QUOTED_STRING
determiner: "a" | "an" | "the" | "every"
preposition: "to" | "in" | "with" | "against"

noun: /[a-zA-Z_]+/
adjective: /[a-zA-Z_]+/

QUOTED_STRING: /"[^"]*"/
NUMBER: /\d+/

%import common.WS
%ignore WS
```

#### C. Oracle Integration Loop
When the game state requires an oracle decision:
1. The engine constructs a **TCE Prompt** for the LLM:\
   *"You are a TTRPG oracle. Respond ONLY in TTRPG Controlled English. Rules: Use only SVO sentences. No pronouns. No conjunctions. End with a period. Use 'The oracle reveals \"[text]\".' to provide narrative."*
2. The LLM generates a TCE-compliant string.
3. Your `pest`/`lark` parser validates the string. If it fails validation, the system automatically prompts the LLM to retry with the specific syntax error (acting as a strict schema enforcer).
4. Once parsed, the AST is executed against your game state machine (e.g., in Rust or Go).

---

### 6. Why This Works Better Than ACE for TTRPGs
- **ACE** is designed for general knowledge representation and allows complex relative clauses (*"A player who has a card inserts it."*). This requires heavy NLP to resolve anaphora and relative pronouns.
- **TCE** eliminates relative clauses, pronouns, and conjunctions entirely. This reduces the parsing problem from a general NLP task to a simple, deterministic context-free grammar (CFG) problem, making it trivial to build, test, and scale in a real-time game engine.

Would you like me to draft a complete Rust (`pest`) or Python (`Lark`) parser implementation for this grammar, or expand on how the Oracle LLM prompt should be structured to guarantee TCE compliance?

To resolve the inherent ambiguity of traditional solo TTRPG oracles (like the One-Page Solo Engine) while maintaining strict logical consistency, you should use a **Constrained Generation + Deterministic Validation** architecture.

In this hybrid model, the LLM does not act as a "creative writer." Instead, it acts as a **logic compiler** that collapses ambiguous oracle concepts into concrete, parseable TCE (TTRPG Controlled English) statements, which are then validated and executed by your symbolic state machine.

Here is the optimal architectural pipeline to achieve this.

---

### 1. The 4-Step Hybrid Pipeline

#### Step 1: Symbolic State Snapshot
Before the oracle roll, serialize the current game state into a compact, structured format. This acts as the "ground truth" to prevent the LLM from hallucinating contradictions.
```json
{
  "actors": {"hero": {"name": "Aldor", "location": "dark forest", "health": 15}},
  "environment": {"current_room": "dark forest", "light_level": "low", "known_threats": []},
  "recent_events": ["The hero enters the dark forest.", "The hero hears a rustling sound."]
}
```

#### Step 2: The Oracle Roll (Symbolic Trigger)
The engine rolls the oracle tables and captures the result as raw symbolic tags, *not* as prose.
*   `oracle.theme`: "Danger"
*   `oracle.action`: "Attack"

#### Step 3: LLM as a "TCE Constraint Solver"
Pass the State Snapshot and Oracle Tags to the LLM with a strict, few-shot prompt. The LLM’s *only* allowed output is 1 to 3 valid TCE sentences that logically resolve the ambiguity.

#### Step 4: Deterministic Parsing & State Update
The LLM's TCE output is fed into your `pest` (Rust) or `Lark` (Python) parser.
*   **If it parses:** The resulting AST is executed, updating the symbolic state (e.g., spawning an enemy, reducing health).
*   **If it fails:** The system automatically feeds the syntax error back to the LLM for a self-correction loop (e.g., *"Error: Sentence 2 contains a pronoun 'it'. Rewrite using strict TCE rules."*).

---

### 2. The LLM Prompt Template (The "Compiler")

This prompt is designed to force the LLM to behave like a deterministic function, not a creative storyteller.

```text
You are a TTRPG Logic Engine. Your task is to resolve an ambiguous oracle roll into concrete, mechanically actionable TTRPG Controlled English (TCE) statements.

CURRENT GAME STATE:
{state_snapshot}

ORACLE ROLL:
- Theme: {oracle_theme}
- Action: {oracle_action}

TCE RULES (STRICT):
1. Use ONLY Subject-Verb-Object order.
2. NO pronouns (no he, she, it, they). Use explicit nouns like "the hero", "the goblin".
3. NO conjunctions (no and, or, but, because). Use separate sentences.
4. NO passive voice.
5. Every noun must have a determiner ("a", "an", "the").
6. End every sentence with a single period. No commas.

TASK:
Resolve the oracle roll logically based on the CURRENT GAME STATE. Output exactly 2 to 3 TCE sentences that describe a concrete physical event or state change.

EXAMPLE OUTPUT:
The goblin attacks the hero. The hero takes damage 4. The goblin moves to the shadows.

YOUR TCE OUTPUT:
```

---

### 3. Example Walkthrough: Resolving Ambiguity

**Scenario:** The hero is in a "dark forest". The One-Page Solo Engine rolls: **Action: Move, Meaning: Military**.
*Traditional GM interpretation:* "Uh, maybe a patrol of soldiers walks by? Or maybe I find an old army camp?" (Highly ambiguous).

**Hybrid Engine Execution:**
1. **State Snapshot** includes: `hero.location = "dark forest"`.
2. **Oracle Tags:** `theme: "Military"`, `action: "Move"`.
3. **LLM Resolution (guided by prompt):**
   > "A soldier patrol enters the dark forest. The patrol sees the hero. The patrol draws weapons."
4. **Parser Validation:**
   - Sentence 1: `Subject("A soldier patrol") Verb("enters") Object("the dark forest")` ✅
   - Sentence 2: `Subject("The patrol") Verb("sees") Object("the hero")` ✅
   - Sentence 3: `Subject("The patrol") Verb("draws") Object("weapons")` ✅
5. **Symbolic State Update:** The AST triggers the game engine to:
   - Add `"soldier patrol"` to `environment.known_threats`.
   - Set `patrol.attitude = "hostile"`.
   - Trigger a combat initiative sequence.

The ambiguity is collapsed into a **concrete, parseable, and mechanically actionable reality**.

---

### 4. Ensuring Logical Consistency (The Guardrails)

To guarantee the LLM doesn't introduce logical contradictions (e.g., saying "The hero is in the city" when the state says "dark forest"), implement a **Symbolic Consistency Checker** between the LLM output and the State Update.

You can do this lightweight in Python or Rust:

```python
def validate_consistency(new_tce_ast, current_state):
    # Example rule: If the TCE changes a location, it must be a valid adjacent location
    for node in new_tce_ast:
        if node.op == "set" and node.attribute == "location":
            if node.value not in current_state["valid_exits"][current_state["hero"]["location"]]:
                raise ConsistencyError(f"Invalid location transition to {node.value}")

        # Example rule: Health cannot go below 0 or above max
        if node.op == "modify" and node.attribute == "health":
            new_health = current_state["hero"]["health"] + node.value
            if new_health < 0 or new_health > current_state["hero"]["max_health"]:
                raise ConsistencyError(f"Invalid health value: {new_health}")
```
If a `ConsistencyError` is raised, the system rejects the LLM's output and prompts it to try again, appending the error to the prompt: *"Error: The hero cannot move to 'the city' from 'dark forest'. Choose an adjacent location."*

---

### 5. Why This Architecture is Ideal for an ML/Software Engineer

1. **Separation of Concerns:** The LLM handles *semantic grounding* (mapping "Military" + "Forest" to "soldier patrol"). The Parser handles *syntax*. The State Machine handles *logic and rules*.
2. **Zero Hallucination in Execution:** Because the LLM cannot directly mutate the game state, it can hallucinate all it wants *in its scratchpad*, but only valid, parsed TCE is allowed to touch the state machine.
3. **Auditability:** Every state change is preceded by a human-readable TCE sentence. The GM can literally read the TCE log to see *exactly* why the engine made a decision, making debugging trivial.
4. **Agentic Self-Correction:** If the parser fails or the consistency checker blocks the output, the LLM receives structured feedback and retries, mimicking a ReAct (Reasoning + Acting) agent loop but constrained to a tiny, verifiable action space.

### Next Steps for Implementation
If you want to build this, I recommend starting with:
1. A **Python/Lark** prototype to rapidly iterate on the TCE grammar and the LLM prompt.
2. A mock "One-Page Solo Engine" roller that outputs JSON tags.
3. A simple loop that feeds `State + Tags -> LLM -> Lark Parser -> State Update`.

Would you like me to draft the Python/Lark code for this exact validation and self-correction loop, or refine the TCE grammar to include specific "oracle resolution" verbs (like `spawns`, `blocks`, `reveals`)?

If you want the expressive power of logic programming (rules, inference, consistency checking) but find Prolog’s syntax arcane and its execution model (backtracking, potential infinite loops) cumbersome, there are several excellent, "Pythonic" alternatives.

Given your background in Python, Rust, and ML, here are the best options ranked by how well they fit a **TTRPG state-validation and oracle-resolution pipeline**.

---

### 1. `pyDatalog` (The Best Middle Ground)
**What it is:** A Python implementation of Datalog. Datalog is a subset of Prolog that removes function symbols and complex terms.
**Why it’s better than Prolog:** It is **guaranteed to terminate** (no infinite recursion), it integrates seamlessly with native Python objects (lists, dicts, classes), and the syntax feels like writing Python decorators and expressions.
**Best for:** Querying game state and deriving new facts from TCE assertions.

**TTRPG Example:**
```python
from pyDatalog import pyDatalog

# Define logic variables
pyDatalog.create_terms("X, Y, Z, Entity, Location, is_in, can_attack, adjacent")

# Assert facts (e.g., parsed from TCE: "The hero is in the dark forest.")
+is_in("hero", "dark_forest")
+is_in("goblin", "dark_forest")
+is_in("archer", "city")

# Define rules
# "X can attack Y if X and Y are in the same location"
can_attack(X, Y) <= (is_in(X, Z) & is_in(Y, Z) & (X != Y))

# Query the logic engine
print(can_attack("hero", Y))
# Output: Y = 'goblin'

print(can_attack("hero", "archer"))
# Output: [] (Empty, because they are not in the same location)
```

---

### 2. `z3-solver` (The Ultimate Consistency Checker)
**What it is:** Microsoft’s SMT (Satisfiability Modulo Theories) solver, with first-class, highly Pythonic bindings.
**Why it’s better than Prolog:** It doesn’t just "run rules"; it mathematically *proves* whether a state is possible or if a set of rules is contradictory.
**Best for:** The "Symbolic Consistency Checker" step. Before applying an LLM-generated TCE state change, you ask Z3: *"Is there any valid mathematical state where these new rules and the old rules coexist without contradiction?"*

**TTRPG Example:**
```python
from z3 import *

# Define symbolic variables for game state
hero_health = Int("hero_health")
max_health = 15

# Create a solver
s = Solver()

# Add baseline constraints (from current game state)
s.add(hero_health >= 0)
s.add(hero_health <= max_health)

# LLM proposes a TCE action: "The hero takes damage 20."
proposed_damage = 20
new_health = hero_health - proposed_damage

# Ask Z3: Is this new state logically consistent with our rules?
s.add(new_health >= 0)

if s.check() == sat:
    print("State is consistent. Apply change.")
else:
    print("ILLOGICAL: Proposed action violates game rules (Health would be < 0).")
    # Trigger LLM self-correction loop here
```

---

### 3. `logpy` / miniKanren (Relational Programming)
**What it is:** A Python implementation of miniKanren, a relational programming language.
**Why it’s better than Prolog:** It treats logic as relations rather than functions. You can "run a function backward" (e.g., if you know the output, it will find the inputs). It uses Python tuples and native data structures.
**Best for:** Complex pattern matching on your TCE Abstract Syntax Tree (AST).

**TTRPG Example:**
```python
from logpy import run, var, conde, eq, membero

# Represent TCE AST nodes as Python tuples
# ('set', entity, attribute, value)
facts = (
    ("set", "hero", "location", "dark_forest"),
    ("set", "hero", "health", 15),
    ("set", "goblin", "location", "dark_forest"),
)


def is_in_location(entity, loc):
    """Relational goal: find if an entity is in a location"""
    e = var()
    a = var()
    l = var()
    return membero(("set", e, a, l), facts), eq(e, entity), eq(a, "location"), eq(l, loc)


# Query: Who is in the dark forest?
x = var()
print(run(0, x, is_in_location(x, "dark_forest")))
# Output: ('hero', 'goblin')
```

---

### 4. The "Modern Pythonic" Approach: Pydantic + Custom Validators
**Reality Check:** For a strictly defined DSL like TCE, you might not need a dedicated logic programming language at all. If your parser outputs a clean JSON/Dict AST, **Pydantic** can handle 90% of "logical consistency" needs with elegant, readable Python.

**Best for:** Fast, maintainable, type-safe state validation without learning a new paradigm.

**TTRPG Example:**
```python
from pydantic import BaseModel, model_validator, ValidationError


class GameState(BaseModel):
    hero_location: str
    hero_health: int
    known_threats: list[str]

    @model_validator(mode="after")
    def check_logical_consistency(self) -> "GameState":
        # Rule 1: Health bounds
        if not (0 <= self.hero_health <= 100):
            raise ValueError(f"Hero health {self.hero_health} is out of bounds [0, 100]")

        # Rule 2: Location consistency (e.g., cannot be in two places)
        if self.hero_location == "city" and "dark_forest" in self.known_threats:
            # Maybe add a warning, or raise error if rules forbid it
            pass

        return self


# Simulate LLM proposing a state update
try:
    new_state = GameState(hero_location="dark_forest", hero_health=-5, known_threats=["goblin"])
except ValidationError as e:
    print(f"LLM Output Rejected: {e}")
    # Feed this error string back to the LLM to force a rewrite
```

---

### Summary Recommendation for Your Architecture

| Your Goal | Best Tool | Why |
| :--- | :--- | :--- |
| **Querying state** (e.g., "Who is in the room?") | **`pyDatalog`** | Simple, declarative, guaranteed to terminate, feels like Python. |
| **Proving consistency** (e.g., "Can this action happen?") | **`z3-solver`** | Mathematically rigorous. Perfect for catching LLM hallucinations that break game rules. |
| **Pattern matching ASTs** | **`logpy`** | Great for traversing and querying the parsed TCE tree relationally. |
| **Basic state validation** | **`Pydantic`** | Lowest friction. If your TCE grammar is strict enough, Pydantic validators are all you need. |

**My Advice:** Start with **Pydantic** for your state model. If you find yourself writing complex, nested `if/else` queries to figure out game state relationships, layer **`pyDatalog`** on top of it. Reserve **`z3-solver`** only if you need to prove complex, multi-variable constraints (e.g., inventory weight + encumbrance + movement speed logic).

Would you like to see how to wire `pyDatalog` or `z3` directly into the LLM self-correction loop we discussed earlier?
