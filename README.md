# AA_Gara

Street Cleaning project (Advanced Algorithms), race of 24 December 2026.
Group: Nehar Jashari, Ora Osmani, Erëza Ismajli.

## Results on j, k and m

Instances from `CLIPP-Optimization-Competition/instance-generator`; copies are in
`instances/`.

| Instance | Junctions | Streets | Vehicles | Status | Score |
|---|---:|---:|---:|---|---|
| j | 100 | 400 | 8 | valid | 0.7933334189417381 |
| m | 200 | 1,200 | 12 | valid | 0.7441246441590127 |
| k | 140 | 700 | 10 | no valid solution found | – |

- The solution files are `solutions/j_solution.txt` and `solutions/m_solution.txt`.
- **k**: our best attempt cleans 213 of the 217 mandatory streets, so there is no
  valid solution to report. We do not know whether one exists.
- The j and m scores are the best we found, not proven to be the maximum.

## How to run

Everything is in one file, `street_cleaning.py` (Python 3.10 or newer).

```bash
# check and score a solution file
python street_cleaning.py instances/j.txt --check solutions/j_solution.txt

# solve an instance from scratch (writes instances/j_solution.txt)
pip install ortools
python street_cleaning.py instances/j.txt --seconds 240

# continue the search from our solution; never returns a worse one
python street_cleaning.py instances/j.txt out.txt --start solutions/j_solution.txt --seconds 120
```

The script prints whether the solution is valid, the score, coverage and
efficiency, and writes the solution file only when it is valid.

A fresh run does not give exactly the scores above: on j, k and m the script
uses a time-limited search. For example, 140 s on j gave 0.7713 and 100 s on m
gave 0.7404 on our machine. `--check` reproduces the scores above exactly.

## Method

1. **Postman (main method, standard library only, deterministic).** Each street
   adds a fixed amount to the score, so the streets worth cleaning are known
   before any routing. With a mixed fleet every street goes to the truck type
   whose capacity equals its requirement. Per truck type one closed walk is built
   over its streets (odd junctions paired by shortest paths, Euler tour with
   Hierholzer's algorithm) and cut into routes that fit in the time limit.
   `postman/postman.md` describes it in detail.
2. **Routing search (tight instances).** On j, k and m the time is too short for
   one tour per truck type, and postman reports that. The script then uses
   Google OR-Tools' routing solver: first only the mandatory streets, then all
   streets, with the competition score as the objective.

The problem is NP-hard; both methods are heuristics.

## Other results (postman)

| Instances | Result |
|---|---|
| Race round 1: BR-Brasilia, CN-Chongqing, VN-Hanoi | valid, score 1.0 on all three, 1.3 to 8.5 s each |
| Race round 2 (shorter time limit), same cities | valid, score 1.0 on all three, 1.5 to 9.2 s each |
| DE-Dortmund, KR-Gimhae, ZA-Pretoria | valid, 0.483828 / 0.481331 / 0.483499, the highest possible for these instances |

Solution files for the last row are in `postman/solutions-test-instances/`.
