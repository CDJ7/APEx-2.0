"""Routing on the APEx route graph (Room 101 main path, ``maps/apex_lab/route_graph.yaml``).

Same interface as :class:`apex_orchestrator.router.LoopRouter`, so the job machine does not care
which one it gets:

* :meth:`candidates(start, goal, now)` - routes to try, best first. The robot joins the graph at the
  nearest point of the nearest edge, the goal hangs on its zone's approach node, and the shortest
  path over the edges that are not blocked wins (= the shorter way round the loop). The second
  candidate, when there is one, is the best path that avoids the first one's loop edges (= the
  other way round the island).
* :meth:`mark_blocked_ahead(x, y, yaw, now)` - the edge the robot was driving on / into when it got
  stuck is blocked for ``blocked_ttl_s`` (the obstacle may go away), for every later route. Fallback
  only: when the navigation port can say where the obstacle is (:meth:`block_at`, costmap), that wins.
* :meth:`block_edge`, :meth:`clear_edge`, :meth:`clear` - operator / vision / tests.

A spur (station dead end) that is blocked leaves no graph route to its station: ``candidates``
returns ``[]`` and the job machine faults cleanly (``NAV_BLOCKED``) - the off-path detour comes with
the rerouting stage (docs/ROUTE_LAYOUT.md).

Pure Python (no ROS, no numpy).
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field

Point = tuple[float, float]


@dataclass
class Route:
    direction: str                     # label, e.g. "via top" / "via bottom" - shown to people, used in events
    waypoints: list[Point]             # intermediate points; the goal pose is sent separately
    length: float
    edges: list[str] = field(default_factory=list)


def _dist(a: Point, b: Point) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _project(p: Point, a: Point, b: Point) -> tuple[Point, float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy or 1e-12
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2))
    q = (a[0] + t * dx, a[1] + t * dy)
    return q, _dist(p, q), t


@dataclass
class GraphRouter:
    nodes: dict[str, Point]
    edges: dict[str, tuple[str, str]]
    edge_kind: dict[str, str] = field(default_factory=dict)
    goal_nodes: dict[Point, str] = field(default_factory=dict)     # goal pose (x, y) -> node it hangs on
    blocked_ttl_s: float = 120.0
    block_clearance: float = 0.35                                    # unused (kept for LoopRouter parity)
    _blocked: dict[str, tuple[float, str, Point | None]] = field(default_factory=dict)  # edge -> (expires, reason, where)
    _side: dict[str, str] = field(default_factory=dict)            # blocked edge -> end node the robot came in from

    @classmethod
    def from_site(cls, site, **kw) -> "GraphRouter":
        goals: dict[Point, str] = {}
        for z in site.zones.values():
            goals[(round(z.stop[0], 3), round(z.stop[1], 3))] = z.approach_node
            goals[(round(z.approach[0], 3), round(z.approach[1], 3))] = z.approach_node
        return cls(dict(site.nodes), dict(site.edges), dict(site.edge_kind), goals, **kw)

    # ------------------------------------------------------------------ blocking
    def block_edge(self, eid: str, now: float, reason: str = "", ttl: float | None = None,
                   at: Point | None = None) -> None:
        if eid not in self.edges:
            raise KeyError(eid)
        self._blocked[eid] = (now + (self.blocked_ttl_s if ttl is None else ttl), reason, at)
        self._side.pop(eid, None)

    def clear_edge(self, eid: str) -> None:
        self._blocked.pop(eid, None)
        self._side.pop(eid, None)

    def clear(self) -> None:
        self._blocked.clear()
        self._side.clear()

    def blocked_edges(self, now: float) -> dict[str, str]:
        self._blocked = {e: v for e, v in self._blocked.items() if v[0] > now}
        self._side = {e: n for e, n in self._side.items() if e in self._blocked}
        return {e: v[1] for e, v in self._blocked.items()}

    def blocked_points(self, now: float) -> list[Point]:
        """Midpoints of the blocked edges (for the GUI map)."""
        out = []
        for e in self.blocked_edges(now):
            a, b = (self.nodes[n] for n in self.edges[e])
            out.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
        return out

    def nearest_edge(self, p: Point) -> tuple[str, Point, float]:
        best = None
        for e, (a, b) in self.edges.items():
            q, d, t = _project(p, self.nodes[a], self.nodes[b])
            if best is None or d < best[2]:
                best = (e, q, d, t)
        return best[0], best[1], best[3]

    def block_at(self, p: Point, now: float, edges: list[str] | None = None, reason: str = "obstacle on route") -> str:
        """Block the edge that holds the obstacle at ``p`` - the nearest of ``edges`` (the failed route's
        edges) when given. Nav2 sees a barrier in its costmap metres before the robot reaches it and stops
        planning there, so the edge in front of the robot is often NOT the blocked one (Gazebo run
        2026-11-30: stuck at the top-right corner, barrier 2 m along the top edge)."""
        pool = [e for e in (edges or []) if e in self.edges] or list(self.edges)
        eid = min(pool, key=lambda e: _project(p, *(self.nodes[n] for n in self.edges[e]))[1])
        self.block_edge(eid, now, reason, at=p)
        side = self._entry_node(eid, [e for e in (edges or []) if e in self.edges])
        if side:
            self._side[eid] = side
        return eid

    def _entry_node(self, eid: str, route_edges: list[str]) -> str | None:
        """The end of ``eid`` the robot drove in from on a route over ``route_edges`` (in order): the node it
        shares with the edge before it, else the end it does NOT share with the edge after it. The robot is
        on that side of the obstacle - safer than comparing positions, because Nav2 moves the robot
        sideways next to a barrier while it tries to get round (Gazebo 2026-11-30: the reroute then went
        back through the barrier)."""
        if eid not in route_edges:
            return None
        i = route_edges.index(eid)
        ends = set(self.edges[eid])
        if i > 0:
            common = ends & set(self.edges[route_edges[i - 1]])
            if len(common) == 1:
                return common.pop()
        if i + 1 < len(route_edges):
            common = ends & set(self.edges[route_edges[i + 1]])
            if len(common) == 1:
                return (ends - common).pop()
        return None

    def mark_blocked_ahead(self, x: float, y: float, yaw: float, now: float, ahead: float = 0.4) -> Point:
        """Block the edge just ahead of where the robot got stuck."""
        p = (x + ahead * math.cos(yaw), y + ahead * math.sin(yaw))
        eid, _, _ = self.nearest_edge(p)
        self.block_edge(eid, now, "no progress", at=p)
        return p

    # ------------------------------------------------------------------ search
    def _adj(self, exclude: set[str]) -> dict[str, list[tuple[str, str, float]]]:
        adj: dict[str, list[tuple[str, str, float]]] = {n: [] for n in self.nodes}
        for e, (a, b) in self.edges.items():
            if e in exclude:
                continue
            w = _dist(self.nodes[a], self.nodes[b])
            adj[a].append((b, e, w))
            adj[b].append((a, e, w))
        return adj

    def _dijkstra(self, starts: dict[str, float], goal: str, exclude: set[str]) -> tuple[list[str], list[str], float] | None:
        adj = self._adj(exclude)
        dist = dict(starts)
        prev: dict[str, tuple[str, str]] = {}
        pq = [(d, n) for n, d in starts.items()]
        heapq.heapify(pq)
        while pq:
            d, n = heapq.heappop(pq)
            if d > dist.get(n, math.inf):
                continue
            if n == goal:
                path, used = [n], []
                while n in prev:
                    n, e = prev[n]
                    path.append(n)
                    used.append(e)
                return path[::-1], used[::-1], d
            for m, e, w in adj[n]:
                nd = d + w
                if nd < dist.get(m, math.inf):
                    dist[m], prev[m] = nd, (n, e)
                    heapq.heappush(pq, (nd, m))
        return None

    def _goal_node(self, goal: Point) -> str:
        key = (round(goal[0], 3), round(goal[1], 3))
        if key in self.goal_nodes:
            return self.goal_nodes[key]
        return min(self.nodes, key=lambda n: _dist(self.nodes[n], goal))

    def _route(self, start: Point, goal: Point, exclude: set[str]) -> Route | None:
        gnode = self._goal_node(goal)
        eid, q, _ = self.nearest_edge(start)
        a, b = self.edges[eid]
        starts = {a: _dist(start, q) + _dist(q, self.nodes[a]), b: _dist(start, q) + _dist(q, self.nodes[b])}
        if eid in exclude and eid in self._side:
            # standing on the blocked edge: leave it the way the robot came in (away from the obstacle)
            starts = {self._side[eid]: starts[self._side[eid]]}
        elif eid in exclude and eid in self._blocked and self._blocked[eid][2] is not None:
            # same, from positions when the entry side is unknown (operator / mark_blocked_ahead)
            _, _, t_q = _project(start, self.nodes[a], self.nodes[b])
            _, _, t_bp = _project(self._blocked[eid][2], self.nodes[a], self.nodes[b])
            starts.pop(b if t_bp >= t_q else a)
        res = self._dijkstra(starts, gnode, exclude)
        if res is None:
            return None
        path, used, d = res
        # the entry edge itself: if the goal node is on it, go straight; leaving via the first node is implicit
        pts: list[Point] = [q] + [self.nodes[n] for n in path]
        clean: list[Point] = []
        for p in pts:
            if not clean or _dist(clean[-1], p) > 0.05:
                clean.append(p)
        full_edges = ([eid] if eid not in used else []) + used
        length = d + _dist(self.nodes[gnode], goal)
        return Route(self._label(full_edges), clean, length, full_edges)

    def _label(self, edges: list[str]) -> str:
        loop = [e for e in edges if self.edge_kind.get(e, "loop") == "loop"]
        sides = []
        for e in loop:
            side = e.split("_")[0]
            if side not in sides:
                sides.append(side)
        return "via " + ("-".join(sides) if sides else "spur")

    def candidates(self, start: Point, goal: Point, now: float) -> list[Route]:
        blocked = set(self.blocked_edges(now))
        best = self._route(start, goal, blocked)
        if best is None:
            return []
        out = [best]
        loop_used = {e for e in best.edges if self.edge_kind.get(e, "loop") == "loop"}
        entry, _, _ = self.nearest_edge(start)
        alt = self._route(start, goal, blocked | (loop_used - {entry})) if loop_used else None
        if alt is not None and alt.edges != best.edges:
            out.append(alt)
        return out
