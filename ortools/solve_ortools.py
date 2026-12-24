"""Small, tight instances: a routing model solved with Google OR-Tools.

Every mandatory or optional street becomes one stop per driving direction.
OR-Tools' routing solver (guided local search) builds the routes under the time
limit T; a truck may only stop at streets it has the capacity to clean. Leaving
out a mandatory street costs a huge penalty, leaving out an optional street
costs the score it would have added, and cleaning with a larger truck costs the
wasted water, so the solver's objective is the competition score.

Needs `pip install ortools` and the `clipp` package of the class repository
(parser, validator, scoring, output) next to this file.

    python solve_ortools.py <instance.txt> <solution.txt> <seconds> [first strategy] [M|F] [start]

    M      mandatory streets only (to find a valid solution first)
    F      all streets (default)
    start  a solution file or .seq.json to continue from

Used on 24 December 2026 as: M for about 100 s, then F from that solution for
about 130 s. The result depends on the time given and is not proven optimal.
"""
import sys, heapq, time, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ortools.constraint_solver import pywrapcp, routing_enums_pb2
from clipp.parser import parse_instance
from clipp.solver import VEHICLE_CAPACITIES, Solution, VehicleRoute
from clipp.validator import validate_solution
from clipp.scoring import calculate_score
from clipp.output import write_solution

path, out, limit = sys.argv[1], sys.argv[2], int(sys.argv[3])
strategy = sys.argv[4] if len(sys.argv) > 4 else 'PARALLEL_CHEAPEST_INSERTION'
MONLY = len(sys.argv) > 5 and sys.argv[5] == 'M'
inst = parse_instance(path); n = inst.num_junctions; dep = inst.depot; T = inst.max_time; C = inst.num_vehicles
alpha = inst.water_waste_penalty
caps = [VEHICLE_CAPACITIES[t] for t in inst.vehicle_types]
adj = [[] for _ in range(n)]
for s in inst.streets:
    adj[s.a].append((s.b, s.time, s.id))
    if s.direction == 2: adj[s.b].append((s.a, s.time, s.id))
BIGD = 10 * T + 1
dist = []; prev = []
for src in range(n):
    D = [BIGD] * n; P = [None] * n; D[src] = 0; h = [(0, src)]
    while h:
        d, x = heapq.heappop(h)
        if d != D[x]: continue
        for y, t, sid in adj[x]:
            if d + t < D[y]: D[y] = d + t; P[y] = (x, sid); heapq.heappush(h, (d + t, y))
    dist.append(D); prev.append(P)
def steps(u, v):
    out_ = []; x = v
    while x != u:
        p, sid = prev[u][x]; out_.append((p, x, sid)); x = p
    out_.reverse(); return out_

eligible = [s for s in inst.streets if s.category in ('M' if MONLY else 'MO') and s.requirement <= max(caps)]
Lmax = sum(s.length for s in inst.streets if s.category in 'MO')
Wmax = sum((30 - s.requirement) * s.length / 1000 for s in inst.streets if s.category in 'MO')
def gain(s, q):
    g = alpha * s.length / Lmax if Lmax else 0.0
    if Wmax > 0: g -= (1 - alpha) * (q - s.requirement) * s.length / 1000 / Wmax
    return g
SCALE = 10 ** 10; BIG = 10 ** 13
tasks = []            # (street, start, end)
nodes_of = {}
for s in eligible:
    for a, b in ([(s.a, s.b), (s.b, s.a)] if s.direction == 2 and s.a != s.b else [(s.a, s.b)]):
        nodes_of.setdefault(s.id, []).append(len(tasks) + 1); tasks.append((s, a, b))
N = len(tasks) + 1
TM = [[0] * N for _ in range(N)]
for u in range(N):
    row = TM[u]
    if u == 0:
        for v in range(1, N): row[v] = dist[dep][tasks[v - 1][1]]
    else:
        su, _, eu = tasks[u - 1]; de = dist[eu]
        row[0] = su.time + de[dep]
        for v in range(1, N): row[v] = su.time + de[tasks[v - 1][1]]
manager = pywrapcp.RoutingIndexManager(N, C, 0)
routing = pywrapcp.RoutingModel(manager)
t_idx = routing.RegisterTransitMatrix(TM)
routing.AddDimension(t_idx, 0, T, True, 'Time')
for q in sorted(set(caps)):
    wc = [0] + [int(round(SCALE * (1 - alpha) * (q - s.requirement) * s.length / 1000 / Wmax)) if (Wmax > 0 and q >= s.requirement) else 0 for s, _, _ in tasks]
    if MONLY: wc = [0] * N
    CM = [[TM[u][v] + wc[v] for v in range(N)] for u in range(N)]
    c_idx = routing.RegisterTransitMatrix(CM)
    for v in range(C):
        if caps[v] == q: routing.SetArcCostEvaluatorOfVehicle(c_idx, v)
for s in eligible:
    idxs = [manager.NodeToIndex(k) for k in nodes_of[s.id]]
    pen = BIG if s.category == 'M' else int(round(SCALE * alpha * s.length / Lmax))
    routing.AddDisjunction(idxs, pen)
    allowed = [v for v in range(C) if caps[v] >= s.requirement]
    if len(allowed) < C:
        for i in idxs:
            for v in range(C):
                if caps[v] < s.requirement: routing.VehicleVar(i).RemoveValue(v)
p = pywrapcp.DefaultRoutingSearchParameters()
p.first_solution_strategy = getattr(routing_enums_pb2.FirstSolutionStrategy, strategy)
p.local_search_metaheuristic = getattr(routing_enums_pb2.LocalSearchMetaheuristic, os.environ.get('META', 'GUIDED_LOCAL_SEARCH'))
p.time_limit.FromSeconds(limit)
t0 = time.perf_counter()
INIT = sys.argv[6] if len(sys.argv) > 6 else None
if INIT:
    import json
    where = {(s.id, a, b): k + 1 for k, (s, a, b) in enumerate(tasks)}
    if INIT.endswith('.json'):
        seqs = json.load(open(INIT))
    else:                       # a solution file: junction line + cleaned line per vehicle
        lines = open(INIT).read().split('\n'); seqs = []
        edge = {}
        for s_ in inst.streets:
            edge[(s_.a, s_.b)] = s_.id
            if s_.direction == 2: edge[(s_.b, s_.a)] = s_.id
        for v in range(int(lines[0])):
            js = list(map(int, lines[2 + 3 * v].split())); cl = set(map(int, lines[3 + 3 * v].split())); seq = []
            for a_, b_ in zip(js, js[1:]):
                sid = edge[(a_, b_)]
                if sid in cl: cl.discard(sid); seq.append([sid, a_, b_])
            seqs.append(seq)
    start = [[where[tuple(x)] for x in route if tuple(x) in where] for route in seqs]
    routing.CloseModelWithParameters(p)
    initial = routing.ReadAssignmentFromRoutes(start, True)
    print('warm start read:', initial is not None, flush=True)
    sol = routing.SolveFromAssignmentWithParameters(initial, p)
else:
    sol = routing.SolveWithParameters(p)
name = os.path.basename(path)[:-4]
if sol is None:
    print(name, strategy, 'NO SOLUTION from the solver', flush=True); sys.exit(2)
routes = []
SEQ = []
for v in range(C):
    r = VehicleRoute(v, inst.vehicle_types[v], caps[v], dep, [dep])
    index = routing.Start(v); pos = dep; SEQ.append([])
    while True:
        index = sol.Value(routing.NextVar(index))
        if routing.IsEnd(index): break
        s, a, b = tasks[manager.IndexToNode(index) - 1]
        SEQ[-1].append([s.id, a, b])
        for x, y, sid in steps(pos, a): r.junctions.append(y); r.street_ids.append(sid)
        r.junctions.append(b); r.street_ids.append(s.id); r.cleaned_street_ids.append(s.id); pos = b
    for x, y, sid in steps(pos, dep): r.junctions.append(y); r.street_ids.append(sid)
    r.total_time = sum(inst.streets[sid].time for sid in r.street_ids); r.current_junction = dep
    routes.append(r)
# every traversed street goes to the vehicle that gains most from cleaning it
owner = {sid: r.vehicle_id for r in routes for sid in r.cleaned_street_ids}
passed = {}
for r in routes:
    for sid in set(r.street_ids): passed.setdefault(sid, []).append(r.vehicle_id)
for sid, vs in passed.items():
    s = inst.streets[sid]
    if s.category not in 'MO': continue
    ok = [v for v in vs if caps[v] >= s.requirement]
    if not ok: continue
    best = max(ok, key=lambda v: (gain(s, caps[v]), v == owner.get(sid), -v))
    if sid in owner:
        if gain(s, caps[best]) > gain(s, caps[owner[sid]]): owner[sid] = best
    elif gain(s, caps[best]) > 0: owner[sid] = best
for r in routes: r.cleaned_street_ids = sorted(sid for sid, v in owner.items() if v == r.vehicle_id)
solution = Solution(routes)
import json
json.dump(SEQ, open(out + '.seq.json', 'w'))
errors = validate_solution(inst, solution)
mand = [s.id for s in inst.streets if s.category == 'M']
if errors:
    print(name, strategy, 'INVALID', 'mandatory cleaned %d/%d' % (sum(1 for j in mand if j in owner), len(mand)), errors[0][:160], '%.0fs' % (time.perf_counter() - t0), flush=True); sys.exit(1)
sc = calculate_score(inst, solution)
write_solution(solution, out)
print(name, strategy, 'VALID score %.6f coverage %.4f efficiency %.4f' % (sc.score, sc.coverage, sc.efficiency), 'max route %d/%d' % (max(r.total_time for r in routes), T), 'cleaned', len(owner), 'of', len(eligible), '%.0fs' % (time.perf_counter() - t0), flush=True)
