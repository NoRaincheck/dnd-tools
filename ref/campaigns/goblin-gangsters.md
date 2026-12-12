# Goblin Gangsters

Adapted from *Goblin Gangsters* (source file `326023.pdf`), Richard Woolcock, pp. 1–2. The source uses Tricube Tales. Statements below are controlled-English-style paraphrases for human readers; they are not executable TCE. A slash in a table cell preserves alternatives for the GM or oracle to interpret. The numbered examples are inspiration, not mandatory replacements for a table result.

## Premise

The setting resembles the modern world. Creatures of myth live openly in the setting. Magic exists but is rare. Six major goblin crime families arose after the Second World War. The Redfang family is the largest and most influential family. Don Bignose, the Gobfather, leads the Redfang family. Each player character is a made goblin of the Redfang family. Each player character seeks promotion. Don Bignose assigns the gangsters a job.

## Character creation

1. Each player chooses one trait: agile, brawny, or crafty. Agile covers reflexes, dexterity, stealth, and ranged combat. Brawny covers strength, vitality, athletics, and melee combat. Crafty covers intellect, charisma, perception, and mental combat.
2. Each player chooses a concept. Examples are hitman, con artist, explosives expert, hacker, burglar, cleaner, and mechanic.
3. Each player chooses a perk. Examples are ace driver, marksman, scary, alert, silver-tongued, knife fighter, and free runner.
4. Each player chooses a quirk. Examples are greedy, ruthless, thin-skinned, hideous, pyromaniac, stoner, and psychopath.
5. Each character starts with 3 karma and 3 resolve. Each player names and introduces the character.

## Challenges

When a character attempts a risky action, the GM chooses the applicable trait and a difficulty. The difficulty is normally 5. An easy challenge has difficulty 4. A hard challenge has difficulty 6. The player rolls 2d6 by default. If the challenge matches the character's trait, the player rolls 3d6 instead. If the challenge falls completely outside the character's concept, the player loses one die. The source gives a range of 1–3 dice.

A die succeeds if its result is at least the difficulty. One or more successful dice mean success. More than one successful die means exceptional success; narrate an additional benefit. If every die shows 1, the result is critical failure; introduce a complication. Some challenges, including combat, require multiple rolls.

After rolling, a player may spend 1 karma to reduce the difficulty by 1 if the player justifies how the character's perk helps. Before rolling, a player may increase the difficulty by 1 and describe how the quirk hinders the character; the player recovers 1 karma. If the player used a quirk and the character succeeds, the player may recover 1 resolve instead of 1 karma. The source does not specify all boundary cases for difficulty or token recovery; agree those cases before automating them.

A failed dangerous action costs 1 resolve. A critical failure on a dangerous action costs 2 resolve. A character with no resolve is eliminated from the scene. Death is primarily a narrative choice; the character usually returns later with full resolve. At the GM's discretion, a player may spend 1 karma to influence the scene or story in a way that reflects the character's perk.

## Running the game

The GM describes the opening scene and reacts to player decisions. The GM assigns a trait and a difficulty to each challenge. The GM may offer karma for complications based on a character's quirk. The players make the rolls. When possible, the players narrate the outcomes of their actions and drive the story forward.

## Assignment oracle

Roll one d6 for each column. A–F correspond to die results 1–6. The combination is the assignment; the GM interprets alternatives in context. The source does not mandate a fixed sequence of stages or a progress clock.

| d6 | The gangsters must | The target | From, in, on, or near | While dealing with |
| --- | --- | --- | --- | --- |
| 1 | locate / discover | secret information | tourist hotspot | rival criminals |
| 2 | kidnap / purchase | traitor / snitch | diner / nightclub | nosy journalist |
| 3 | extort / obtain | important person | amusement park | police |
| 4 | murder / destroy | mysterious civilian | casino / bank | natural disaster |
| 5 | rob / steal | undercover cop | high-rise building | meddling kids |
| 6 | frame / plant | drugs, guns, or cash | business, possibly a front | dragon |

## Example people and things

1. **Blackmail material.** A reporter photographed a powerful politician in compromising circumstances. The photographs could provide leverage.
2. **Mafia turncoat.** A goblin capo left one family for another. The secrets the capo took are unknown.
3. **Justine Forest.** The famous elven socialite knows things she should not know and shares information with social-media followers.
4. **Street shaman.** A mysterious person wanders the streets, makes graffiti as an expression of faith, communes with the city's spirit, and offers insight to seekers.
5. **Infiltrator.** An undercover police officer infiltrated one of Don Bignose's businesses. The infiltration threatens the family.
6. **Wand of Mass Destruction.** A mysterious drifter killed a famous spellslinger. Someone took the spellslinger's wand. The wand is believed to contain illegal black-market spells.

## Example places

1. **Troll-Toll Tower Bridge.** Trolls operate this large suspension bridge, a tourist attraction. Few bridges in the world are still operated by trolls. Visitors should not feed the trolls.
2. **Second Breakfast Diner.** A halfling family operates a diner known for large portions and rude service.
3. **Peril Park.** Necromancers openly operate a horror amusement park and animate real undead for its rides.
4. **Red Dragon Casino.** Drax, a red dragon, operates the casino and becomes furious when someone wins big.
5. **Vampire Lawyers.** Wolf & Castle is a powerful law firm in a high-rise building. Its senior partners are ancient vampires. The partners have a reputation for bleeding people dry, literally and figuratively.
6. **Close Shave.** A high-class barbershop owner knows mafia gossip and performs emergency surgery for criminals.

## Example complications

1. **Fight in the Night.** The secretive Nightsworn goblin family follows Don Shadowfoot, whose agenda is as dark as his magic.
2. **Me and My Shadow.** An investigative journalist is writing an exposé of Don Bignose's criminal conduct.
3. **Police Raid.** Police are watching someone connected to the job; a raid is likely to involve the goblins.
4. **Twister with a Twist.** A tornado approaches, causing structural damage and power cuts. Whether it is natural is unknown.
5. **Amateur Sleuths.** Teenagers and their dog travel in a psychedelic van, solving mysteries and unmasking criminals.
6. **Rogue Dragon.** A young dragon has rejected the usual pursuit of wealth and gone on a destructive killing spree.

## Twist oracle and attribution

Roll two d6 and consult the 36 illustrated symbols on source page 2. The symbol is an improvisational prompt, not necessarily a literal event. For example, the source suggests a sniper for result 2,4; a church for 2,2; and spying or an informant for 5,3. The image below preserves the original dice faces and symbols. Read the dice in order from left to right.

![Goblin Gangsters twist table: 36 pictograms with their two-die results](images/goblin-gangsters-twists.png)

The source credits story symbols to Delapouite and Lorc, game-icons.net, background to Lord Zsezse Works, and illustration to Rick Hershey / Fat Goblin Games.

## Automatic play

Run `uv run adventure gangsters --seed 1 --mission-flavor packages/adventure-webapp/examples/mission-noir.json` from the repository root. The oracle draws an assignment, offers controlled approaches, and records accepted attempts and their outcomes in TCE. This single-hero runner uses lead, obstacle, and mission stages as a repository adaptation. The separate Fused scene engine uses its progress clock.

See [campaign configuration](README.md) for authoring tables and interactions, and [TCE design](../../docs/tce-context-and-memory.md) for the boundary between a proposal and an established fact.
