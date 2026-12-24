#!/usr/bin/env python3
"""Street cleaning solver in one file.

    python street_cleaning.py <instance.txt> [solution.txt] [--seconds N] [--search]
    python street_cleaning.py <instance.txt> --check <solution.txt>
    python street_cleaning.py <instance.txt> [solution.txt] --start <solution.txt>

Reads a CLIPP instance, writes the solution file, checks it against the rules
and prints the score. The standard library is enough for the main method.

Main method: postman
    The streets worth cleaning are known before any routing, because each
    street adds a fixed amount to the score. With a mixed fleet every street
    goes to the truck type whose capacity matches its requirement. Per truck
    type one closed walk is built over its streets (odd junctions are paired by
    shortest paths, Hierholzer's algorithm gives the Euler tour) and the walk
    is cut into routes that fit in the time limit. Deterministic.

Tight instances: routing search
    When the time is too short for that (small CLIPP generator instances such
    as j and m), the script uses Google OR-Tools' routing solver, if it is
    installed (pip install ortools): first only the mandatory streets, then
    all streets, for --seconds in total (default 240). This part is a
    time-limited search: a longer run can give a better score, and the result
    can differ a little between machines. --search uses it even when postman
    succeeds and keeps the better solution. --start continues the search from
    an existing solution and never returns a worse one. --check only checks
    and scores a solution file.

Group: Nehar Jashari, Ora Osmani, Erëza Ismajli.
"""

import argparse
import copy
import random
import sys
import time
from dataclasses import dataclass, field
from heapq import heappop, heappush

VEHICLE_CAPACITIES = {"S": 10, "M": 20, "L": 30}
INF = float("inf")


# ------------------------------------------------------------ instance and output

@dataclass
class Street:
    id: int
    a: int
    b: int
    direction: int      # 1: only a -> b, 2: both ways
    time: int
    length: int
    category: str       # M mandatory, O optional, C connector
    requirement: int


@dataclass
class Instance:
    num_junctions: int
    num_streets: int
    max_time: int
    num_vehicles: int
    depot: int
    water_waste_penalty: float      # alpha in the statement
    streets: list
    vehicle_types: list


@dataclass
class VehicleRoute:
    vehicle_id: int
    vehicle_type: str
    capacity: int
    current_junction: int
    junctions: list
    total_time: int = 0
    street_ids: list = field(default_factory=list)
    cleaned_street_ids: list = field(default_factory=list)


@dataclass
class Solution:
    routes: list


def parse_instance(path) -> Instance:
    with open(path, encoding="utf-8") as source:
        n, m, t, c, s, alpha = source.readline().split()
        n, m, t, c, s = map(int, (n, m, t, c, s))
        streets = []
        for street_id in range(m):
            a, b, d, seconds, length, category, requirement = source.readline().split()
            streets.append(Street(street_id, int(a), int(b), int(d), int(seconds),
                                  int(length), category, int(requirement)))
        vehicle_types = source.readline().split()
    if len(vehicle_types) != c:
        raise ValueError(f"expected a last line with {c} vehicle types")
    return Instance(n, m, t, c, s, float(alpha), streets, vehicle_types)


def write_solution(solution: Solution, path) -> None:
    lines = [str(len(solution.routes))]
    for route in solution.routes:
        lines.append(str(len(route.street_ids)))
        lines.append(" ".join(map(str, route.junctions)))
        lines.append(" ".join(map(str, route.cleaned_street_ids)))
    with open(path, "w", encoding="utf-8") as target:
        target.write("\n".join(lines) + "\n")


def read_solution(instance: Instance, path) -> Solution:
    """A solution file lists junctions only; the street of each move is looked up."""
    street_of = {}
    for s in instance.streets:
        street_of.setdefault((s.a, s.b), s.id)
        if s.direction == 2:
            street_of.setdefault((s.b, s.a), s.id)
    with open(path, encoding="utf-8") as source:
        lines = source.read().split("\n")
    routes = []
    for v in range(int(lines[0])):
        junctions = list(map(int, lines[2 + 3 * v].split()))
        cleaned = list(map(int, lines[3 + 3 * v].split()))
        street_ids = [street_of.get(move, -1) for move in zip(junctions, junctions[1:])]
        vehicle_type = instance.vehicle_types[v] if v < instance.num_vehicles else "L"
        routes.append(VehicleRoute(
            v, vehicle_type, VEHICLE_CAPACITIES[vehicle_type],
            junctions[-1] if junctions else instance.depot, junctions,
            sum(instance.streets[i].time for i in street_ids if i >= 0), street_ids, cleaned))
    return Solution(routes)


def cleaning_order(solution: Solution, instance: Instance) -> list:
    """Per route, the cleaned streets in driving order as [street, from, to]."""
    sequences = []
    for route in solution.routes:
        left = set(route.cleaned_street_ids)
        sequence = []
        for (a, b), street_id in zip(zip(route.junctions, route.junctions[1:]), route.street_ids):
            if street_id in left:
                left.discard(street_id)
                sequence.append([street_id, a, b])
        sequences.append(sequence)
    return sequences


def validate(instance: Instance, solution: Solution) -> list:
    """The rules of the statement. An empty list means the solution is valid."""
    errors = []
    streets = instance.streets
    cleaned = set()
    if len(solution.routes) != instance.num_vehicles:
        errors.append(f"expected {instance.num_vehicles} routes, got {len(solution.routes)}")
    for vehicle_id, route in enumerate(solution.routes):
        label = f"vehicle {vehicle_id}"
        if vehicle_id >= instance.num_vehicles:
            errors.append(f"{label}: no such vehicle")
            continue
        capacity = VEHICLE_CAPACITIES[instance.vehicle_types[vehicle_id]]
        if route.vehicle_id != vehicle_id or route.capacity != capacity:
            errors.append(f"{label}: wrong vehicle id or capacity")
        if not route.junctions or route.junctions[0] != instance.depot \
                or route.junctions[-1] != instance.depot:
            errors.append(f"{label}: the route must start and end at the depot")
        if any(not 0 <= j < instance.num_junctions for j in route.junctions):
            errors.append(f"{label}: unknown junction")
        if len(route.street_ids) != max(0, len(route.junctions) - 1):
            errors.append(f"{label}: street count does not match the junctions")
            continue
        total = 0
        traversed = set()
        for step, street_id in enumerate(route.street_ids):
            if not 0 <= street_id < len(streets):
                errors.append(f"{label}: unknown street {street_id}")
                continue
            street = streets[street_id]
            total += street.time
            move = (route.junctions[step], route.junctions[step + 1])
            if move == (street.a, street.b) or (street.direction == 2
                                                and move == (street.b, street.a)):
                traversed.add(street_id)
            else:
                errors.append(f"{label}: illegal move {move[0]}->{move[1]} on street {street_id}")
        if total != route.total_time:
            errors.append(f"{label}: reported time differs from the driven time")
        if total > instance.max_time:
            errors.append(f"{label}: time {total} is over the limit {instance.max_time}")
        for street_id in route.cleaned_street_ids:
            if not 0 <= street_id < len(streets):
                errors.append(f"{label}: unknown cleaned street {street_id}")
                continue
            street = streets[street_id]
            if street_id not in traversed:
                errors.append(f"{label}: cleaned street {street_id} is not on the route")
            if capacity < street.requirement:
                errors.append(f"{label}: capacity too small for street {street_id}")
            if street.category == "C":
                errors.append(f"{label}: connector street {street_id} cannot be cleaned")
            cleaned.add(street_id)
    missing = [s.id for s in streets if s.category == "M" and s.id not in cleaned]
    if missing:
        errors.append(f"{len(missing)} mandatory streets not cleaned: "
                      + ", ".join(map(str, missing[:20])) + ("..." if len(missing) > 20 else ""))
    return errors


def score(instance: Instance, solution: Solution) -> tuple:
    """(score, coverage, efficiency) as in the statement."""
    streets = instance.streets
    cleaned = set()
    waste = 0.0
    for vehicle_id, route in enumerate(solution.routes):
        capacity = VEHICLE_CAPACITIES[instance.vehicle_types[vehicle_id]]
        for street_id in route.cleaned_street_ids:
            street = streets[street_id]
            if street.category in ("M", "O"):
                cleaned.add(street_id)
                waste += (capacity - street.requirement) * (street.length / 1000)
    eligible = [s for s in streets if s.category in ("M", "O")]
    max_length = sum(s.length for s in eligible)
    max_waste = sum((30 - s.requirement) * (s.length / 1000) for s in eligible)
    coverage = sum(streets[i].length for i in sorted(cleaned)) / max_length if max_length else 0.0
    efficiency = 1.0 - waste / max_waste if max_waste > 0 else 1.0
    alpha = instance.water_waste_penalty
    return alpha * coverage + (1.0 - alpha) * efficiency, coverage, efficiency


# ------------------------------------------------------------------------ postman

class PostmanError(ValueError):
    pass


# --------------------------------------------------------------- shortest paths

def _tree(adjacency, source, count):
    """Dijkstra from source: distances and (previous node, street) per node."""
    dist = [INF] * count
    prev = [None] * count
    dist[source] = 0
    heap = [(0, source)]
    while heap:
        d, x = heappop(heap)
        if d != dist[x]:
            continue
        for y, t, sid in adjacency[x]:
            nd = d + t
            if nd < dist[y]:
                dist[y] = nd
                prev[y] = (x, sid)
                heappush(heap, (nd, y))
    return dist, prev


def _nearest(adjacency, source, is_target, wanted):
    """The `wanted` nearest target nodes from source, as (distance, node)."""
    dist = {source: 0}
    heap = [(0, source)]
    found = []
    while heap:
        d, x = heappop(heap)
        if d != dist[x]:
            continue
        if x != source and is_target(x):
            found.append((d, x))
            if len(found) >= wanted:
                break
        for y, t, _ in adjacency[x]:
            nd = d + t
            if nd < dist.get(y, INF):
                dist[y] = nd
                heappush(heap, (nd, y))
    return found


def _path(adjacency, source, target):
    """Shortest path source -> target as a list of (from, to, street)."""
    if source == target:
        return []
    dist = {source: 0}
    prev = {}
    heap = [(0, source)]
    while heap:
        d, x = heappop(heap)
        if d != dist[x]:
            continue
        if x == target:
            steps = []
            while x != source:
                p, sid = prev[x]
                steps.append((p, x, sid))
                x = p
            steps.reverse()
            return steps
        for y, t, sid in adjacency[x]:
            nd = d + t
            if nd < dist.get(y, INF):
                dist[y] = nd
                prev[y] = (x, sid)
                heappush(heap, (nd, y))
    return None


# ------------------------------------------------------------------- matching

def _match(adjacency, supply, demand, neighbours):
    """Greedy pairing of supply units with demand units by shortest distance.

    supply/demand map node -> units. With supply is demand (same dict) the
    pairing is a matching inside one set. Returns a list of (from, to).
    """
    same = supply is demand
    pairs = []
    candidates = []
    for u in supply:
        for d, v in _nearest(adjacency, u, lambda x: x in demand, neighbours):
            candidates.append((d, u, v))
    candidates.sort()
    for d, u, v in candidates:
        while supply.get(u, 0) > 0 and demand.get(v, 0) > 0 and (not same or u != v):
            supply[u] -= 1
            demand[v] -= 1
            pairs.append((u, v))
        if supply.get(u) == 0:
            del supply[u]
        if demand.get(v) == 0:
            del demand[v]
    for u in sorted(supply):
        while supply.get(u, 0) > 0:
            found = _nearest(adjacency, u, lambda x: x in demand and demand[x] > 0, 1)
            if not found:
                break
            v = found[0][1]
            supply[u] -= 1
            demand[v] -= 1
            if demand[v] == 0:
                del demand[v]
            pairs.append((u, v))
        if supply.get(u) == 0:
            del supply[u]
    return pairs


# ---------------------------------------------------------------------- solver

class Postman:
    def __init__(self, instance: Instance) -> None:
        self.instance = instance
        n = instance.num_junctions
        self.n = n
        self.depot = instance.depot
        self.time = [s.time for s in instance.streets]
        self.forward = [[] for _ in range(n)]     # legal moves
        self.backward = [[] for _ in range(n)]    # reversed, for distances to depot
        self.two_way = [[] for _ in range(n)]     # two-way streets only
        for s in instance.streets:
            self.forward[s.a].append((s.b, s.time, s.id))
            self.backward[s.b].append((s.a, s.time, s.id))
            if s.direction == 2:
                self.forward[s.b].append((s.a, s.time, s.id))
                self.backward[s.a].append((s.b, s.time, s.id))
                self.two_way[s.a].append((s.b, s.time, s.id))
                self.two_way[s.b].append((s.a, s.time, s.id))
        self.from_depot, self.prev_out = _tree(self.forward, self.depot, n)
        self.to_depot, self.prev_home = _tree(self.backward, self.depot, n)
        self.capacity = max(VEHICLE_CAPACITIES[t] for t in instance.vehicle_types)
        self.vehicles = [i for i, t in enumerate(instance.vehicle_types)
                         if VEHICLE_CAPACITIES[t] == self.capacity]
        self.only = None    # mixed fleet: the street ids given to this vehicle type
        eligible = [s for s in instance.streets if s.category in "MO"]
        self._norm = (sum(s.length for s in eligible),
                      sum((30 - s.requirement) * s.length / 1000 for s in eligible))

    # -- which streets to clean ------------------------------------------------

    def gain(self, street) -> float:
        l_max, w_max = self._norm
        alpha = self.instance.water_waste_penalty
        value = alpha * street.length / l_max if l_max else 0.0
        if w_max > 0:
            waste = (self.capacity - street.requirement) * street.length / 1000
            value -= (1 - alpha) * waste / w_max
        return value

    def servable(self, street) -> bool:
        limit = self.instance.max_time
        if self.from_depot[street.a] + street.time + self.to_depot[street.b] <= limit:
            return True
        return (street.direction == 2 and
                self.from_depot[street.b] + street.time + self.to_depot[street.a] <= limit)

    def required(self, with_optional: bool = True) -> list:
        chosen = []
        for s in self.instance.streets:
            if self.only is not None and s.id not in self.only:
                continue
            if s.category == "M":
                if not self.servable(s):
                    raise PostmanError(f"mandatory street {s.id} cannot be served within T")
                chosen.append(s)
            elif (with_optional and s.category == "O" and s.requirement <= self.capacity
                  and self.gain(s) > 0 and self.servable(s)):
                chosen.append(s)
        return chosen

    # -- Euler tour -------------------------------------------------------------

    def tour(self, streets, neighbours: int = 4, rng=None) -> list:
        """Closed walk from the depot serving every given street once.

        Returns arcs (from, to, street, serves).
        """
        n = self.n
        # 1. Two-way streets: make every junction even by pairing odd junctions.
        edges = []                                   # (a, b, street, serves)
        degree = {}
        for s in streets:
            if s.direction == 2 and s.a != s.b:
                edges.append((s.a, s.b, s.id, True))
                degree[s.a] = degree.get(s.a, 0) + 1
                degree[s.b] = degree.get(s.b, 0) + 1
        odd = {v: 1 for v, d in degree.items() if d % 2}
        for u, v in _match(self.two_way, odd, odd, neighbours):
            for a, b, sid in _path(self.two_way, u, v):
                edges.append((a, b, sid, False))
        # 2. Orient the even graph along closed walks: in-degree = out-degree.
        if rng is not None:
            rng.shuffle(edges)
        arcs = self._orient(edges)
        # 3. One-way streets (and loops), then repair the balance with shortest paths.
        for s in streets:
            if s.direction != 2 or s.a == s.b:
                arcs.append((s.a, s.b, s.id, True))
        balance = {}
        for a, b, _, _ in arcs:
            balance[a] = balance.get(a, 0) + 1
            balance[b] = balance.get(b, 0) - 1
        need_out = {v: -x for v, x in balance.items() if x < 0}
        need_in = {v: x for v, x in balance.items() if x > 0}
        for u, v in _match(self.forward, need_out, need_in, neighbours):
            steps = _path(self.forward, u, v)
            arcs.extend((a, b, sid, False) for a, b, sid in steps)
        if need_out:
            raise PostmanError("the tour cannot be balanced")
        # 4. Join every component to the depot's component.
        self._connect(arcs)
        if rng is not None:
            rng.shuffle(arcs)
        # 5. Hierholzer from the depot.
        out = {}
        for index, arc in enumerate(arcs):
            out.setdefault(arc[0], []).append(index)
        pointer = {v: 0 for v in out}
        stack = [(self.depot, -1)]
        order = []
        while stack:
            v, arrived = stack[-1]
            options = out.get(v)
            if options is not None and pointer[v] < len(options):
                index = options[pointer[v]]
                pointer[v] += 1
                stack.append((arcs[index][1], index))
            else:
                stack.pop()
                if arrived >= 0:
                    order.append(arrived)
        if len(order) != len(arcs):
            raise PostmanError("the tour is not connected")
        order.reverse()
        return [arcs[i] for i in order]

    def _orient(self, edges) -> list:
        incident = {}
        for index, (a, b, _, _) in enumerate(edges):
            incident.setdefault(a, []).append(index)
            incident.setdefault(b, []).append(index)
        # Junctions left odd (no partner found) are tied to one dummy junction.
        dummy = -1
        leftovers = [v for v, items in incident.items() if len(items) % 2]
        all_edges = list(edges)
        for v in leftovers:
            incident.setdefault(dummy, []).append(len(all_edges))
            incident[v].append(len(all_edges))
            all_edges.append((v, dummy, -1, False))
        used = bytearray(len(all_edges))
        pointer = {v: 0 for v in incident}
        arcs = []
        for start in incident:
            current = start
            while True:
                items = incident[current]
                p = pointer[current]
                while p < len(items) and used[items[p]]:
                    p += 1
                pointer[current] = p
                if p == len(items):
                    break
                index = items[p]
                used[index] = 1
                a, b, sid, serves = all_edges[index]
                other = b if a == current else a
                if sid >= 0:
                    arcs.append((current, other, sid, serves))
                current = other
        return arcs

    def _connect(self, arcs) -> None:
        root = {}

        def find(x):
            while root[x] != x:
                root[x] = root[root[x]]
                x = root[x]
            return x

        for a, b, _, _ in arcs:
            root.setdefault(a, a)
            root.setdefault(b, b)
            ra, rb = find(a), find(b)
            if ra != rb:
                root[ra] = rb
        root.setdefault(self.depot, self.depot)
        members = {}
        for v in root:
            members.setdefault(find(v), []).append(v)
        remaining = len(members) - 1
        if remaining == 0:
            return
        joined = {find(self.depot)}
        dist, prev, heap = {}, {}, []

        def seed(nodes):
            for x in nodes:
                dist[x] = 0
                prev[x] = None
                heappush(heap, (0, x))

        seed(members[find(self.depot)])
        two_way_ids = {s.id for s in self.instance.streets if s.direction == 2}
        while heap and remaining:
            d, x = heappop(heap)
            if d != dist[x]:
                continue
            if x in root and find(x) not in joined:
                steps = []
                y = x
                while prev[y] is not None:
                    p, sid = prev[y]
                    steps.append((p, y, sid))
                    y = p
                steps.reverse()
                if all(sid in two_way_ids for _, _, sid in steps):
                    back = [(b, a, sid) for a, b, sid in reversed(steps)]
                else:
                    back = _path(self.forward, x, y)
                    if back is None:
                        raise PostmanError("a required street has no way back")
                arcs.extend((a, b, sid, False) for a, b, sid in steps)
                arcs.extend((a, b, sid, False) for a, b, sid in back)
                joined.add(find(x))
                remaining -= 1
                seed(members[find(x)])
                continue
            for y, t, sid in self.forward[x]:
                nd = d + t
                if nd < dist.get(y, INF):
                    dist[y] = nd
                    prev[y] = (x, sid)
                    heappush(heap, (nd, y))
        if remaining:
            raise PostmanError("a required street cannot be reached from the depot")

    # -- cutting the tour into routes -------------------------------------------

    def cut(self, walk) -> list:
        """Fewest routes: each takes as many consecutive services as fit in T."""
        limit = self.instance.max_time
        cumulative = [0]
        for _, _, sid, _ in walk:
            cumulative.append(cumulative[-1] + self.time[sid])
        services = [i for i, arc in enumerate(walk) if arc[3]]
        pieces = []
        i = 0
        while i < len(services):
            first = services[i]
            base = self.from_depot[walk[first][0]] - cumulative[first]
            last = -1
            j = i
            while j < len(services):
                position = services[j]
                if base + cumulative[position + 1] + self.to_depot[walk[position][1]] > limit:
                    break
                last = j
                j += 1
            if last < 0:
                raise PostmanError(f"street {walk[first][2]} does not fit in a route")
            pieces.append((first, services[last]))
            i = last + 1
        return pieces

    def route(self, vehicle_id: int, walk, piece) -> VehicleRoute:
        vehicle_type = self.instance.vehicle_types[vehicle_id]
        route = VehicleRoute(vehicle_id, vehicle_type, VEHICLE_CAPACITIES[vehicle_type],
                             self.depot, [self.depot])
        if piece is None:
            return route
        first, last = piece
        # depot -> first service
        steps = []
        x = walk[first][0]
        while x != self.depot:
            p, sid = self.prev_out[x]
            steps.append((x, sid))
            x = p
        for node, sid in reversed(steps):
            route.junctions.append(node)
            route.street_ids.append(sid)
        for a, b, sid, serves in walk[first:last + 1]:
            route.junctions.append(b)
            route.street_ids.append(sid)
            if serves:
                route.cleaned_street_ids.append(sid)
        # last service -> depot (prev_home points one step closer to the depot)
        x = walk[last][1]
        while x != self.depot:
            p, sid = self.prev_home[x]
            route.junctions.append(p)
            route.street_ids.append(sid)
            x = p
        route.total_time = sum(self.time[sid] for sid in route.street_ids)
        return route

    def plan(self, streets, tries: int = 20):
        """A tour and at most len(self.vehicles) pieces, or None.

        The tour is a cycle, so every service is a possible first stop; where
        the first route starts decides how well the rest pack into T.
        """
        if not streets:
            return [], []
        for attempt in range(tries + 1):
            walk = self.tour(streets, rng=random.Random(attempt) if attempt else None)
            starts = [i for i, arc in enumerate(walk) if arc[3]]
            step = max(1, len(starts) * len(walk) // 4_000_000)
            for start in [0] + starts[::step]:
                rotated = walk[start:] + walk[:start] if start else walk
                pieces = self.cut(rotated)
                if len(pieces) <= len(self.vehicles):
                    return rotated, pieces
            if len(walk) > 20_000:
                break
        return None

    def solve(self) -> Solution:
        routes = {route.vehicle_id: route for route in self.class_routes()}
        return Solution([routes.get(v) or self.route(v, [], None)
                         for v in range(self.instance.num_vehicles)])

    def class_routes(self) -> list:
        """Routes of self.vehicles over the streets this vehicle type is given."""
        mandatory = self.required(with_optional=False)
        optional = [s for s in self.required() if s.category == "O"]
        # Nearest optional streets are kept first when not everything fits.
        optional.sort(key=lambda s: (self.from_depot[s.a] + self.to_depot[s.b], s.id))
        found = None
        for tenths in range(10, -1, -1):
            keep = optional[:len(optional) * tenths // 10]
            found = self.plan(mandatory + keep)
            if found is not None or not optional:
                break
        if found is None:
            raise PostmanError("the mandatory streets do not fit in the fleet's time")
        walk, pieces = found
        plan = dict(zip(self.vehicles, pieces))
        routes = [self.route(v, walk, plan.get(v)) for v in self.vehicles]
        if tenths < 10:
            self._clean_passed(routes, optional)
        return routes

    def _clean_passed(self, routes, optional) -> None:
        """Dropped optional streets are still cleaned where a route drives over them."""
        cleaned = {sid for r in routes for sid in r.cleaned_street_ids}
        wanted = {s.id for s in optional} - cleaned
        for route in routes:
            if route.capacity != self.capacity:
                continue
            for sid in route.street_ids:
                if sid in wanted:
                    wanted.discard(sid)
                    route.cleaned_street_ids.append(sid)


def solve_mixed(instance: Instance) -> Solution:
    """Mixed fleet: one tour per vehicle type.

    Every street goes to the smallest vehicle type that can clean it, so no
    water is wasted when the fleet has a vehicle of each street's requirement.
    """
    base = Postman(instance)
    capacities = sorted({VEHICLE_CAPACITIES[t] for t in instance.vehicle_types})
    share = {capacity: set() for capacity in capacities}
    for street in instance.streets:
        if street.category in "MO":
            for capacity in capacities:
                if capacity >= street.requirement:
                    share[capacity].add(street.id)
                    break
    routes = {}
    for capacity in capacities:
        part = copy.copy(base)
        part.capacity = capacity
        part.vehicles = [i for i, t in enumerate(instance.vehicle_types)
                         if VEHICLE_CAPACITIES[t] == capacity]
        part.only = share[capacity]
        for route in part.class_routes():
            routes[route.vehicle_id] = route
    return Solution([routes[v] for v in range(instance.num_vehicles)])


def solve_postman(instance: Instance) -> Solution:
    if len(set(instance.vehicle_types)) > 1:
        return solve_mixed(instance)
    return Postman(instance).solve()


# ----------------------------------------------------- routing search (OR-Tools)

def routing_search(instance: Instance, seconds: float, mandatory_only: bool, start=None):
    """Routes from OR-Tools' routing solver. Returns (solution, task sequences).

    Every street is one stop per driving direction. A truck may only stop at
    streets it can clean. Skipping a mandatory street costs a huge penalty,
    skipping an optional one costs the score it would add, cleaning with a
    larger truck costs the wasted water; a small cost per second keeps routes
    short. With mandatory_only the search stops at the first valid solution.
    """
    from ortools.constraint_solver import pywrapcp, routing_enums_pb2

    n, depot, limit = instance.num_junctions, instance.depot, instance.max_time
    alpha = instance.water_waste_penalty
    fleet = instance.num_vehicles
    capacities = [VEHICLE_CAPACITIES[t] for t in instance.vehicle_types]
    forward = [[] for _ in range(n)]
    for s in instance.streets:
        forward[s.a].append((s.b, s.time, s.id))
        if s.direction == 2:
            forward[s.b].append((s.a, s.time, s.id))
    far = 10 * limit + 1
    dist, prev = [], []
    for source in range(n):
        d_row = [far] * n
        p_row = [None] * n
        d_row[source] = 0
        heap = [(0, source)]
        while heap:
            d, x = heappop(heap)
            if d != d_row[x]:
                continue
            for y, t, sid in forward[x]:
                if d + t < d_row[y]:
                    d_row[y] = d + t
                    p_row[y] = (x, sid)
                    heappush(heap, (d + t, y))
        dist.append(d_row)
        prev.append(p_row)

    def steps(u, v):
        found = []
        x = v
        while x != u:
            p, sid = prev[u][x]
            found.append((x, sid))
            x = p
        found.reverse()
        return found

    wanted = "M" if mandatory_only else "MO"
    eligible = [s for s in instance.streets
                if s.category in wanted and s.requirement <= max(capacities)]
    all_eligible = [s for s in instance.streets if s.category in "MO"]
    l_max = sum(s.length for s in all_eligible)
    w_max = sum((30 - s.requirement) * s.length / 1000 for s in all_eligible)

    def gain(s, q):
        value = alpha * s.length / l_max if l_max else 0.0
        if w_max > 0:
            value -= (1 - alpha) * (q - s.requirement) * s.length / 1000 / w_max
        return value

    scale, huge = 10 ** 10, 10 ** 13
    tasks = []                      # (street, from, to); stop k is tasks[k - 1]
    stops_of = {}
    for s in eligible:
        ways = [(s.a, s.b), (s.b, s.a)] if s.direction == 2 and s.a != s.b else [(s.a, s.b)]
        for a, b in ways:
            stops_of.setdefault(s.id, []).append(len(tasks) + 1)
            tasks.append((s, a, b))
    size = len(tasks) + 1
    seconds_between = [[0] * size for _ in range(size)]
    for u in range(size):
        row = seconds_between[u]
        if u == 0:
            for v in range(1, size):
                row[v] = dist[depot][tasks[v - 1][1]]
        else:
            street, _, end = tasks[u - 1]
            from_end = dist[end]
            row[0] = street.time + from_end[depot]
            for v in range(1, size):
                row[v] = street.time + from_end[tasks[v - 1][1]]

    manager = pywrapcp.RoutingIndexManager(size, fleet, 0)
    routing = pywrapcp.RoutingModel(manager)
    time_index = routing.RegisterTransitMatrix(seconds_between)
    routing.AddDimension(time_index, 0, limit, True, "Time")
    for q in sorted(set(capacities)):
        waste = [0] * size
        if not mandatory_only and w_max > 0:
            for k, (s, _, _) in enumerate(tasks, start=1):
                if q >= s.requirement:
                    waste[k] = int(round(scale * (1 - alpha) * (q - s.requirement)
                                         * s.length / 1000 / w_max))
        cost = [[seconds_between[u][v] + waste[v] for v in range(size)] for u in range(size)]
        cost_index = routing.RegisterTransitMatrix(cost)
        for v in range(fleet):
            if capacities[v] == q:
                routing.SetArcCostEvaluatorOfVehicle(cost_index, v)
    for s in eligible:
        indices = [manager.NodeToIndex(k) for k in stops_of[s.id]]
        penalty = huge if s.category == "M" else int(round(scale * alpha * s.length / l_max))
        routing.AddDisjunction(indices, penalty)
        for index in indices:
            for v in range(fleet):
                if capacities[v] < s.requirement:
                    routing.VehicleVar(index).RemoveValue(v)

    parameters = pywrapcp.DefaultRoutingSearchParameters()
    parameters.first_solution_strategy = \
        routing_enums_pb2.FirstSolutionStrategy.PARALLEL_CHEAPEST_INSERTION
    parameters.local_search_metaheuristic = \
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    parameters.time_limit.FromSeconds(max(1, int(seconds)))
    if mandatory_only:
        def stop_when_all_mandatory_fit():
            if routing.CostVar().Max() < huge:
                routing.solver().FinishCurrentSearch()
        routing.AddAtSolutionCallback(stop_when_all_mandatory_fit)
    if start is not None:
        stop_at = {(s.id, a, b): k for k, (s, a, b) in enumerate(tasks, start=1)}
        first = [[stop_at[tuple(x)] for x in route if tuple(x) in stop_at] for route in start]
        routing.CloseModelWithParameters(parameters)
        assignment = routing.SolveFromAssignmentWithParameters(
            routing.ReadAssignmentFromRoutes(first, True), parameters)
    else:
        assignment = routing.SolveWithParameters(parameters)
    if assignment is None:
        return None, None

    routes, sequences = [], []
    for v in range(fleet):
        route = VehicleRoute(v, instance.vehicle_types[v], capacities[v], depot, [depot])
        sequence = []
        index = routing.Start(v)
        position = depot
        while True:
            index = assignment.Value(routing.NextVar(index))
            if routing.IsEnd(index):
                break
            street, a, b = tasks[manager.IndexToNode(index) - 1]
            sequence.append([street.id, a, b])
            for node, sid in steps(position, a):
                route.junctions.append(node)
                route.street_ids.append(sid)
            route.junctions.append(b)
            route.street_ids.append(street.id)
            route.cleaned_street_ids.append(street.id)
            position = b
        for node, sid in steps(position, depot):
            route.junctions.append(node)
            route.street_ids.append(sid)
        route.total_time = sum(instance.streets[sid].time for sid in route.street_ids)
        routes.append(route)
        sequences.append(sequence)

    # Every street a truck drives over goes to the truck that gains most from cleaning it.
    owner = {sid: r.vehicle_id for r in routes for sid in r.cleaned_street_ids}
    passing = {}
    for r in routes:
        for sid in set(r.street_ids):
            passing.setdefault(sid, []).append(r.vehicle_id)
    for sid, vehicles in passing.items():
        s = instance.streets[sid]
        able = [v for v in vehicles if capacities[v] >= s.requirement]
        if s.category not in "MO" or not able:
            continue
        best = max(able, key=lambda v: (gain(s, capacities[v]), v == owner.get(sid), -v))
        if sid in owner:
            if gain(s, capacities[best]) > gain(s, capacities[owner[sid]]):
                owner[sid] = best
        elif gain(s, capacities[best]) > 0:
            owner[sid] = best
    for r in routes:
        r.cleaned_street_ids = sorted(sid for sid, v in owner.items() if v == r.vehicle_id)
    return Solution(routes), sequences


def solve_search(instance: Instance, seconds: float, log=print):
    """Mandatory streets first; when they all fit, all streets from that solution."""
    started = time.perf_counter()
    solution, sequences = routing_search(instance, seconds * 0.5, mandatory_only=True)
    if solution is None or validate(instance, solution):
        return solution
    log(f"  mandatory streets fit after {time.perf_counter() - started:.0f} s, "
        f"score {score(instance, solution)[0]:.6f}; now adding optional streets")
    left = seconds - (time.perf_counter() - started)
    better, _ = routing_search(instance, max(5, left), mandatory_only=False, start=sequences)
    if better is not None and not validate(instance, better) \
            and score(instance, better)[0] >= score(instance, solution)[0]:
        return better
    return solution


# --------------------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description="Street cleaning solver (postman).")
    parser.add_argument("instance")
    parser.add_argument("solution", nargs="?", help="output file (default: <instance>_solution.txt)")
    parser.add_argument("--seconds", type=float, default=240,
                        help="time for the routing search on tight instances (default 240)")
    parser.add_argument("--search", action="store_true",
                        help="also run the routing search and keep the better solution")
    parser.add_argument("--check", metavar="FILE",
                        help="only check and score an existing solution file")
    parser.add_argument("--start", metavar="FILE",
                        help="continue the routing search from an existing solution file")
    args = parser.parse_args()
    output = args.solution or args.instance.rsplit(".", 1)[0] + "_solution.txt"

    instance = parse_instance(args.instance)
    print(f"{args.instance}: {instance.num_junctions} junctions, {instance.num_streets} streets, "
          f"{instance.num_vehicles} vehicles, T = {instance.max_time} s, "
          f"alpha = {instance.water_waste_penalty}")
    if args.check:
        solution = read_solution(instance, args.check)
        errors = validate(instance, solution)
        if errors:
            print(f"{args.check}: NOT VALID")
            for error in errors[:10]:
                print("  " + error)
            return 1
        value, coverage, efficiency = score(instance, solution)
        print(f"{args.check}: VALID")
        print(f"score {value:.16f}  coverage {coverage:.16f}  efficiency {efficiency:.16f}")
        return 0
    started = time.perf_counter()
    solution, method = None, "postman"
    if args.start:
        solution, method = read_solution(instance, args.start), f"start file {args.start}"
        if validate(instance, solution):
            print(f"{args.start} is not a valid solution")
            return 1
        print(f"routing search (OR-Tools) from {args.start}, {args.seconds:.0f} s ...")
        found, _ = routing_search(instance, args.seconds, mandatory_only=False,
                                  start=cleaning_order(solution, instance))
        if found is not None and not validate(instance, found) \
                and score(instance, found)[0] > score(instance, solution)[0]:
            solution, method = found, "routing search (OR-Tools)"
    else:
        try:
            solution = solve_postman(instance)
            if validate(instance, solution):
                solution = None
        except PostmanError as reason:
            print(f"postman: {reason}")
    if not args.start and (solution is None or args.search):
        try:
            import ortools  # noqa: F401
        except ImportError:
            if solution is None:
                print("This instance is too tight for the postman method. The routing search "
                      "needs OR-Tools: pip install ortools")
                return 1
        else:
            print(f"routing search (OR-Tools), {args.seconds:.0f} s ...")
            found = solve_search(instance, args.seconds)
            if found is not None and (solution is None or (
                    not validate(instance, found)
                    and score(instance, found)[0] > score(instance, solution)[0])):
                solution, method = found, "routing search (OR-Tools)"
    elapsed = time.perf_counter() - started
    if solution is None:
        print("NO SOLUTION")
        return 1

    errors = validate(instance, solution)
    if errors:
        print(f"NOT VALID ({method}, {elapsed:.1f} s). No solution file written.")
        for error in errors[:10]:
            print("  " + error)
        return 1
    value, coverage, efficiency = score(instance, solution)
    write_solution(solution, output)
    used = sum(1 for route in solution.routes if route.street_ids)
    print(f"VALID  method: {method}  time: {elapsed:.1f} s")
    print(f"score {value:.16f}  coverage {coverage:.16f}  efficiency {efficiency:.16f}")
    print(f"routes used {used} of {instance.num_vehicles}, longest "
          f"{max(route.total_time for route in solution.routes)} of {instance.max_time} s")
    print(f"solution written to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
