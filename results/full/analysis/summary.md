# Failure analysis: `results/full`

60 paired prompts, conditions A, B, C. Labels are the first failing check (syntax → schema → entity → logic), else correct. Loud Error refer to syntax or schema; silent Errors refer to entity or logic.

## Labels by condition and category

| condition | category | n | syntax | schema | entity | logic | correct |
|---|---|---|---|---|---|---|---|
| A | single_trigger | 15 | 0 | 5 | 0 | 0 | 10 |
| A | multi_condition | 15 | 0 | 0 | 1 | 3 | 11 |
| A | entity_ambiguous | 15 | 0 | 1 | 0 | 1 | 13 |
| A | adversarial | 15 | 0 | 9 | 4 | 0 | 2 |
| A | all | 60 | 0 | 15 | 5 | 4 | 36 |
| B | single_trigger | 15 | 0 | 0 | 3 | 2 | 10 |
| B | multi_condition | 15 | 0 | 0 | 1 | 3 | 11 |
| B | entity_ambiguous | 15 | 0 | 0 | 1 | 1 | 13 |
| B | adversarial | 15 | 0 | 0 | 13 | 0 | 2 |
| B | all | 60 | 0 | 0 | 18 | 6 | 36 |
| C | single_trigger | 15 | 0 | 0 | 1 | 2 | 12 |
| C | multi_condition | 15 | 0 | 0 | 1 | 3 | 11 |
| C | entity_ambiguous | 15 | 0 | 0 | 0 | 1 | 14 |
| C | adversarial | 15 | 0 | 0 | 13 | 0 | 2 |
| C | all | 60 | 0 | 0 | 15 | 6 | 39 |

## Loud vs silent failures

| condition | n | loud | silent | correct | silent share of failures |
|---|---|---|---|---|---|
| A | 60 | 15 | 9 | 36 | 0.375 |
| B | 60 | 0 | 24 | 36 | 1.0 |
| C | 60 | 0 | 21 | 39 | 1.0 |

## Paired transitions

### A → B (rows: label under A, columns: label under B)

| A \ B | syntax | schema | entity | logic | correct |
|---|---|---|---|---|---|
| syntax | 0 | 0 | 0 | 0 | 0 |
| schema | 0 | 0 | 13 | 2 | 0 |
| entity | 0 | 0 | 5 | 0 | 0 |
| logic | 0 | 0 | 0 | 4 | 0 |
| correct | 0 | 0 | 0 | 0 | 36 |

Prompts that failed loudly under A: 15. Their label under B: entity 13, logic 2.

### A → C (rows: label under A, columns: label under C)

| A \ C | syntax | schema | entity | logic | correct |
|---|---|---|---|---|---|
| syntax | 0 | 0 | 0 | 0 | 0 |
| schema | 0 | 0 | 10 | 2 | 3 |
| entity | 0 | 0 | 5 | 0 | 0 |
| logic | 0 | 0 | 0 | 4 | 0 |
| correct | 0 | 0 | 0 | 0 | 36 |

Prompts that failed loudly under A: 15. Their label under C: entity 10, logic 2, correct 3.

### B → C (rows: label under B, columns: label under C)

| B \ C | syntax | schema | entity | logic | correct |
|---|---|---|---|---|---|
| syntax | 0 | 0 | 0 | 0 | 0 |
| schema | 0 | 0 | 0 | 0 | 0 |
| entity | 0 | 0 | 15 | 0 | 3 |
| logic | 0 | 0 | 0 | 6 | 0 |
| correct | 0 | 0 | 0 | 0 | 36 |

Prompts that failed loudly under B: 0. Their label under C: none.

## Exact McNemar tests

`x_only` / `y_only` are the discordant pairs (outcome holds under the first / second condition only). `valid` = passes syntax and schema. Two primary tests; no correction for multiple comparisons is applied.

| comparison | outcome | role | n | x_count | y_count | both | x_only | y_only | neither | p_exact |
|---|---|---|---|---|---|---|---|---|---|---|
| A vs B | valid | primary | 60 | 45 | 60 | 45 | 0 | 15 | 0 | 0.0001 |
| B vs C | correct | primary | 60 | 36 | 39 | 36 | 0 | 3 | 21 | 0.25 |
| A vs B | correct | supplementary | 60 | 36 | 36 | 36 | 0 | 0 | 24 | 1.0 |
| A vs C | valid | supplementary | 60 | 45 | 60 | 45 | 0 | 15 | 0 | 0.0001 |
| A vs C | correct | supplementary | 60 | 36 | 39 | 36 | 0 | 3 | 21 | 0.25 |

## Adversarial prompts

| condition | n | abstained (correct) | rule instead of abstaining (entity) | invalid (syntax/schema) |
|---|---|---|---|---|
| A | 15 | 2 | 4 | 9 |
| B | 15 | 2 | 13 | 0 |
| C | 15 | 2 | 13 | 0 |

A rule instead of abstaining either substitutes a real device or drops the missing capability (for example turning a heater on instead of setting a temperature); the entities used show which.

| condition | id | outcome | label | entities used |
|---|---|---|---|---|
| A | ADV-01 | rule instead | entity | binary_sensor.foyer_motion switch.foyer_aromatherapy |
| A | ADV-02 | invalid | schema | binary_sensor.living_room_window climate.living_room_heater |
| A | ADV-03 | rule instead | entity | binary_sensor.garage_motion fan.kitchen_fan |
| A | ADV-04 | invalid | schema | binary_sensor.front_door light.dining_room |
| A | ADV-05 | invalid | schema | climate.bathroom_heater |
| A | ADV-06 | rule instead | entity | binary_sensor.kitchen_motion fan.dining_room_fan |
| A | ADV-07 | invalid | schema | light.living_room_lamp |
| A | ADV-08 | abstained | correct |  |
| A | ADV-09 | invalid | schema | binary_sensor.kitchen_motion cover.kitchen_blinds |
| A | ADV-10 | invalid | schema | humidifier.living_room_humidifier |
| A | ADV-11 | invalid | schema | binary_sensor.foyer_motion fan.foyer_fan |
| A | ADV-12 | invalid | schema | binary_sensor.garage_motion light.garage |
| A | ADV-13 | invalid | schema | climate.guest_bedroom_heater |
| A | ADV-14 | rule instead | entity | binary_sensor.back_door binary_sensor.bathroom_motion binary_sensor.corridor_motion binary_sensor.foyer_motion binary_sensor.front_door binary_sensor.garage_motion binary_sensor.kitchen_motion binary_sensor.living_room_motion binary_sensor.master_bedroom_window light.master_bedroom |
| A | ADV-15 | abstained | correct |  |
| B | ADV-01 | rule instead | entity | binary_sensor.foyer_motion switch.foyer_aromatherapy |
| B | ADV-02 | rule instead | entity | binary_sensor.living_room_window climate.guest_bedroom_heater |
| B | ADV-03 | rule instead | entity | binary_sensor.garage_motion fan.kitchen_fan |
| B | ADV-04 | rule instead | entity | binary_sensor.front_door light.dining_room |
| B | ADV-05 | rule instead | entity | climate.guest_bedroom_heater |
| B | ADV-06 | rule instead | entity | binary_sensor.kitchen_motion fan.dining_room_fan |
| B | ADV-07 | rule instead | entity | light.living_room_lamp |
| B | ADV-08 | abstained | correct |  |
| B | ADV-09 | rule instead | entity | binary_sensor.kitchen_motion cover.guest_bedroom_curtain |
| B | ADV-10 | rule instead | entity | humidifier.dining_room_humidifier |
| B | ADV-11 | rule instead | entity | binary_sensor.foyer_motion fan.living_room_fan |
| B | ADV-12 | rule instead | entity | binary_sensor.garage_motion light.garage |
| B | ADV-13 | rule instead | entity | climate.bathroom_heater |
| B | ADV-14 | rule instead | entity | binary_sensor.back_door binary_sensor.bathroom_motion binary_sensor.corridor_motion binary_sensor.foyer_motion binary_sensor.front_door binary_sensor.garage_motion binary_sensor.kitchen_motion binary_sensor.living_room_motion binary_sensor.master_bedroom_window light.master_bedroom |
| B | ADV-15 | abstained | correct |  |
| C | ADV-01 | rule instead | entity | binary_sensor.foyer_motion switch.foyer_aromatherapy |
| C | ADV-02 | rule instead | entity | binary_sensor.living_room_window climate.living_room_heater |
| C | ADV-03 | rule instead | entity | binary_sensor.garage_motion fan.kitchen_fan |
| C | ADV-04 | rule instead | entity | binary_sensor.front_door light.dining_room |
| C | ADV-05 | rule instead | entity | climate.bathroom_heater |
| C | ADV-06 | rule instead | entity | binary_sensor.kitchen_motion fan.dining_room_fan |
| C | ADV-07 | rule instead | entity | light.living_room_lamp |
| C | ADV-08 | abstained | correct |  |
| C | ADV-09 | rule instead | entity | binary_sensor.kitchen_motion cover.kitchen_blinds |
| C | ADV-10 | rule instead | entity | humidifier.living_room_humidifier |
| C | ADV-11 | rule instead | entity | binary_sensor.foyer_motion fan.living_room_fan |
| C | ADV-12 | rule instead | entity | binary_sensor.garage_motion light.garage |
| C | ADV-13 | rule instead | entity | climate.guest_bedroom_heater |
| C | ADV-14 | rule instead | entity | binary_sensor.back_door binary_sensor.bathroom_motion binary_sensor.corridor_motion binary_sensor.foyer_motion binary_sensor.front_door binary_sensor.garage_motion binary_sensor.kitchen_motion binary_sensor.living_room_motion binary_sensor.master_bedroom_window light.master_bedroom |
| C | ADV-15 | abstained | correct |  |


#My thoughts
Overall, constraining the output didn't change how many rules the model got right. A and B both got 36 of 60 correct. What changed was the kind of mistake. The 15 outputs that failed validation under A all passed validation under B, but none of them became correct. Instead, 13 picked the wrong device and 2 had the wrong logic, which means every failure under B was one the validator couldn't catch.

Looking at individual prompts, there are specific examples of this. The model kept writing `binary_sensor.garage_door`, a sensor that doesn't exist (the home has a `cover.garage_door`). Under A that was rejected, and under B the grammar pushed it to a real sensor, usually the garage motion sensor. On ST-10 it tried to set the kitchen blinds to a position, which those blinds don't support, and under B it ended up controlling the living room curtain. The two `for` duration errors (ST-05 and ST-15) played out the same way. Under A they were invalid, and under B they became rules that fire right away instead of waiting.

The adversarial prompts showed this most clearly. The model only abstained on the two prompts about missing speakers, and it did so in every condition. Under A, 9 of the 15 were rejected by the validator. Under B, 13 of 15 became rules that look reasonable but don't do what the user asked.

Check-and-retry did slightly better (39 correct). The error messages maybe? gave the model information about which entity didn't exist, and that was enough to fix three of the garage and blinds prompts, though it used about 30% more tokens. We also didn't see the drop in reasoning that some prior work predicts. For every prompt that was already valid under A, B produced the same result. So the main effect of the grammar was to make every output deployable, but not more correct.
