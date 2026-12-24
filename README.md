# AA_Gara

Race of 24 December 2026 for the Street Cleaning project (Advanced Algorithms).
Group: Nehar Jashari, Ora Osmani, Erëza Ismajli.

## Results

All three instances are solved with the highest possible score: every mandatory
and optional street is cleaned and no water is wasted.

| Instance | Junctions | Streets | Vehicles | Score | Routes used | Longest route / T (s) | Run time |
|---|---:|---:|---:|---:|---:|---:|---:|
| BR-Brasilia | 20,816 | 27,615 | 47 | 1.000000 | 12 | 86,244 / 86,259 | 1.3 s |
| CN-Chongqing | 76,836 | 105,081 | 221 | 1.000000 | 65 | 211,010 / 211,014 | 7.7 s |
| VN-Hanoi | 114,001 | 140,174 | 106 | 1.000000 | 18 | 276,490 / 276,492 | 8.5 s |

Each solution file was read back from disk and accepted by the two validators of
the class repository (`clipp/validator.py` and `clipp/dp/objective.py`).

## Second round: shorter time limit

`AA-Gara-new-instances/`: the same three cities with a much shorter time limit.
Still the highest possible score on all three.

| Instance | Time limit (s) | Vehicles | Score | Routes used | Fleet time used | Run time |
|---|---:|---:|---:|---:|---:|---:|
| BR-Brasilia | 40,000 | 47 | 1.000000 | 27 | 56.1% | 1.5 s |
| CN-Chongqing | 100,000 | 221 | 1.000000 | 143 | 64.1% | 8.2 s |
| VN-Hanoi | 80,000 | 106 | 1.000000 | 60 | 54.9% | 9.2 s |

## Test instances: Dortmund, Gimhae, Pretoria

From the set of 100 test instances (large trucks only). With only large trucks
every street that needs less than 30 wastes water, so the score cannot exceed
the value in the "highest possible" column for any solver.

| Instance | Junctions | Vehicles | Score | Highest possible | Routes used | Run time |
|---|---:|---:|---:|---:|---:|---:|
| DE-Dortmund | 54,353 | 44 | 0.483828 | 0.483828 | 6 | 2.0 s |
| KR-Gimhae | 14,628 | 40 | 0.481331 | 0.481331 | 10 | 0.4 s |
| ZA-Pretoria | 139,090 | 117 | 0.483499 | 0.483499 | 18 | 4.7 s |

## Files

- `AA-Gara-instances/`: the three race instances.
- `AA-Gara-new-instances/`: the second-round instances.
- `solutions/`: postman, first round: one `<instance>_solution.txt` per instance and `results.csv`.
- `postman/solutions-new/`: postman, second round.
- `postman/solutions-test-instances/`: postman on Dortmund, Gimhae and Pretoria.
- `postman/postman.py`: the solver. `postman/postman.md` describes it.

## Algorithm: postman solver

1. The fleet has small, medium and large trucks in equal numbers, so every street
   is given to the truck type whose capacity equals its water requirement.
2. For each truck type, one closed walk from the depot is built over its streets:
   junctions with an odd number of streets are paired by shortest paths, the
   result is walked with Hierholzer's algorithm (an Euler tour).
3. The walk is cut into routes: each route takes as many consecutive streets as
   fit in the time limit, including the drive from and to the depot.

The solver is deterministic and uses the Python standard library only. The
problem is NP-hard; this is a polynomial-time heuristic.

## How to run

`postman.py` is a module of the class repository
(`IKS-Master-2026-27/street-cleaning-optimization`, branch `feat/postman-solver`)
and uses its parser, validator and scoring:

```bash
python main.py data/input/AA-Gara/BR-Brasilia.txt --algorithm postman
```
