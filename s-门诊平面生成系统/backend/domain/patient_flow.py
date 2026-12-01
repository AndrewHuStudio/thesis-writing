"""Bounded, deterministic outpatient demonstration. Distances in metres, times in seconds."""

from collections import defaultdict, deque
from heapq import heappop, heappush
from itertools import count
from math import dist

import networkx as nx

from domain.routes import as_shapes, route_graph


def simulate(program, layout):
    endpoints = program.get("patient_route")
    rooms = {room["id"]: room for room in program["rooms"]}
    if not endpoints or endpoints[1] not in rooms or endpoints[0] == endpoints[1]:
        return {"status": "not_evaluated", "reason": "需要指定患者起点和接诊房间。"}
    start, destination = endpoints
    graph, positions = route_graph(as_shapes(layout), layout)
    waiting = next((key for key, room in rooms.items() if key != destination and
                    any(word in room["name"] for word in ("候诊", "等候区", "等候室"))), None)
    try:
        direct = nx.shortest_path(graph, start, destination, weight="weight")
        holding = waiting or direct[-2]
        inbound = nx.shortest_path(graph, start, holding, weight="weight")
        called = nx.shortest_path(graph, holding, destination, weight="weight")
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        return {"status": "not_evaluated", "reason": "患者起点、等候点和接诊房间之间缺少连续路径。"}

    # A synthetic surge, shared by all layouts. Each admission ends after service.
    arrivals = [time for time in (0, 12, 24) for _ in range(4)]
    speed, service_seconds, lane_width = 1.0, 30, 0.9
    slots = max(1, int(program["corridor_width_m"] / lane_width))
    resources = {}
    agenda, fifo = [], deque()
    sequence = count()
    traces = [[] for _ in arrivals]
    bottlenecks = defaultdict(list)
    queue_times, waiting_seconds = {}, []
    busy = False
    peak = 0
    peak_time = 0

    def schedule(time, patient, event, path=(), index=0):
        heappush(agenda, (time, next(sequence), patient, event, path, index))

    def span(patient, state, begin, end, source, target):
        if end > begin:
            traces[patient].append({"state": state, "t0": begin, "t1": end,
                                    "from": positions[source], "to": positions[target]})

    def admit(time):
        nonlocal busy
        if busy or not fifo:
            return
        busy = True
        patient = fifo.popleft()
        since = queue_times.pop(patient)
        waiting_seconds.append(time - since)
        span(patient, "waiting", since, time, holding, holding)
        schedule(time, patient, "called", called)

    for patient, arrival in enumerate(arrivals):
        schedule(arrival, patient, "inbound", inbound)
    while agenda:
        time, _, patient, event, path, index = heappop(agenda)
        if event == "done":
            busy = False
            admit(time)
            continue
        if index + 1 < len(path):
            left, right = path[index:index + 2]
            duration = dist(positions[left], positions[right]) / speed
            begin = time
            if left not in rooms and right not in rooms and duration > 0:
                edge = tuple(sorted((left, right)))
                releases = resources.setdefault(edge, [0.0] * slots)
                begin = max(time, heappop(releases))
                heappush(releases, begin + duration)
                if begin > time:
                    span(patient, "blocked", time, begin, left, left)
                    bottlenecks[edge].append((time, begin))
            span(patient, "walking", begin, begin + duration, left, right)
            schedule(begin + duration, patient, event, path, index + 1)
        elif event == "inbound":
            fifo.append(patient)
            queue_times[patient] = time
            admit(time)
            if len(fifo) > peak:
                peak, peak_time = len(fifo), time
        else:
            span(patient, "service", time, time + service_seconds, destination, destination)
            schedule(time + service_seconds, patient, "done")

    # Union waiting intervals per segment so simultaneous delays count only once.
    hotspots = []
    for edge, intervals in bottlenecks.items():
        merged = []
        for begin, end in sorted(intervals):
            if merged and begin <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], end)
            else:
                merged.append([begin, end])
        hotspots.append({"line": [positions[node] for node in edge], "intervals": merged,
                         "blocked_s": sum(end - begin for begin, end in merged)})
    hotspots.sort(key=lambda spot: -spot["blocked_s"])
    return {"status": "completed", "model": "synthetic_fifo_segment_capacity_v1",
            "arrivals_s": arrivals, "walking_m_s": speed, "service_s": service_seconds,
            "service_slots": 1, "corridor_slots": slots, "assumed_lane_width_m": lane_width,
            "holding": rooms[waiting]["name"] if waiting else rooms[destination]["name"] + "门前（无独立候诊区）",
            "destination": destination, "duration_s": time, "peak_queue": peak, "peak_queue_s": peak_time,
            "mean_wait_s": sum(waiting_seconds) / len(arrivals), "hotspots": hotspots, "tracks": traces}
