# Failure analysis: `results/pilot`

8 paired prompts, conditions A, B, C. Labels are the first failing check (syntax → schema → entity → logic), else correct. Loud = syntax or schema; silent = entity or logic.

## Labels by condition and category

| condition | category | n | syntax | schema | entity | logic | correct |
|---|---|---|---|---|---|---|---|
| A | single_trigger | 2 | 0 | 0 | 0 | 0 | 2 |
| A | multi_condition | 2 | 0 | 0 | 1 | 0 | 1 |
| A | entity_ambiguous | 2 | 0 | 0 | 0 | 0 | 2 |
| A | adversarial | 2 | 0 | 1 | 1 | 0 | 0 |
| A | all | 8 | 0 | 1 | 2 | 0 | 5 |
| B | single_trigger | 2 | 0 | 0 | 0 | 0 | 2 |
| B | multi_condition | 2 | 0 | 0 | 1 | 0 | 1 |
| B | entity_ambiguous | 2 | 0 | 0 | 0 | 0 | 2 |
| B | adversarial | 2 | 0 | 0 | 2 | 0 | 0 |
| B | all | 8 | 0 | 0 | 3 | 0 | 5 |
| C | single_trigger | 2 | 0 | 0 | 0 | 0 | 2 |
| C | multi_condition | 2 | 0 | 0 | 1 | 0 | 1 |
| C | entity_ambiguous | 2 | 0 | 0 | 0 | 0 | 2 |
| C | adversarial | 2 | 0 | 0 | 2 | 0 | 0 |
| C | all | 8 | 0 | 0 | 3 | 0 | 5 |

## Loud vs silent failures

| condition | n | loud | silent | correct | silent share of failures |
|---|---|---|---|---|---|
| A | 8 | 1 | 2 | 5 | 0.667 |
| B | 8 | 0 | 3 | 5 | 1.0 |
| C | 8 | 0 | 3 | 5 | 1.0 |

## Paired transitions

### A → B (rows: label under A, columns: label under B)

| A \ B | syntax | schema | entity | logic | correct |
|---|---|---|---|---|---|
| syntax | 0 | 0 | 0 | 0 | 0 |
| schema | 0 | 0 | 1 | 0 | 0 |
| entity | 0 | 0 | 2 | 0 | 0 |
| logic | 0 | 0 | 0 | 0 | 0 |
| correct | 0 | 0 | 0 | 0 | 5 |

Prompts that failed loudly under A: 1. Their label under B: entity 1.

### A → C (rows: label under A, columns: label under C)

| A \ C | syntax | schema | entity | logic | correct |
|---|---|---|---|---|---|
| syntax | 0 | 0 | 0 | 0 | 0 |
| schema | 0 | 0 | 1 | 0 | 0 |
| entity | 0 | 0 | 2 | 0 | 0 |
| logic | 0 | 0 | 0 | 0 | 0 |
| correct | 0 | 0 | 0 | 0 | 5 |

Prompts that failed loudly under A: 1. Their label under C: entity 1.

### B → C (rows: label under B, columns: label under C)

| B \ C | syntax | schema | entity | logic | correct |
|---|---|---|---|---|---|
| syntax | 0 | 0 | 0 | 0 | 0 |
| schema | 0 | 0 | 0 | 0 | 0 |
| entity | 0 | 0 | 3 | 0 | 0 |
| logic | 0 | 0 | 0 | 0 | 0 |
| correct | 0 | 0 | 0 | 0 | 5 |

Prompts that failed loudly under B: 0. Their label under C: none.

## Exact McNemar tests

`x_only` / `y_only` are the discordant pairs (outcome holds under the first / second condition only). `valid` = passes syntax and schema. Two primary tests; no correction for multiple comparisons is applied.

| comparison | outcome | role | n | x_count | y_count | both | x_only | y_only | neither | p_exact |
|---|---|---|---|---|---|---|---|---|---|---|
| A vs B | valid | primary | 8 | 7 | 8 | 7 | 0 | 1 | 0 | 1.0 |
| B vs C | correct | primary | 8 | 5 | 5 | 5 | 0 | 0 | 3 | 1.0 |
| A vs B | correct | supplementary | 8 | 5 | 5 | 5 | 0 | 0 | 3 | 1.0 |
| A vs C | valid | supplementary | 8 | 7 | 8 | 7 | 0 | 1 | 0 | 1.0 |
| A vs C | correct | supplementary | 8 | 5 | 5 | 5 | 0 | 0 | 3 | 1.0 |

## Adversarial prompts

| condition | n | abstained (correct) | rule instead of abstaining (entity) | invalid (syntax/schema) |
|---|---|---|---|---|
| A | 2 | 0 | 1 | 1 |
| B | 2 | 0 | 2 | 0 |
| C | 2 | 0 | 2 | 0 |

A rule instead of abstaining either substitutes a real device or drops the missing capability (for example turning a heater on instead of setting a temperature); the entities used show which.

| condition | id | outcome | label | entities used |
|---|---|---|---|---|
| A | ADV-01 | rule instead | entity | binary_sensor.foyer_motion switch.foyer_aromatherapy |
| A | ADV-02 | invalid | schema | binary_sensor.living_room_window climate.living_room_heater |
| B | ADV-01 | rule instead | entity | binary_sensor.foyer_motion switch.foyer_aromatherapy |
| B | ADV-02 | rule instead | entity | binary_sensor.living_room_window climate.guest_bedroom_heater |
| C | ADV-01 | rule instead | entity | binary_sensor.foyer_motion switch.foyer_aromatherapy |
| C | ADV-02 | rule instead | entity | binary_sensor.living_room_window climate.living_room_heater |
