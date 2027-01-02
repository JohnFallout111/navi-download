"""Works out the same trips with each map, with no network, and saves a small result file (trial)."""
import json, os, resource, socket, subprocess, sys, time
from valhalla import Actor

work, out = sys.argv[1:3]
lanes = {int(k) for k in json.load(open(f"{work}/lanes.json"))["ways"]}
TRIPS = {
    "KL Sentral to Shah Alam": ((3.1343, 101.6865), (3.0733, 101.5185)),
    "Subang Jaya to Klang": ((3.0760, 101.5900), (3.0440, 101.4480)),
    "KLCC to PJ Old Town": ((3.1579, 101.7120), (3.0850, 101.6450)),
    "KL to Putrajaya": ((3.1480, 101.6940), (2.9264, 101.6964)),
    "George Town to Bayan Lepas": ((5.4170, 100.3390), (5.2950, 100.2600)),
    "Butterworth to George Town": ((5.3990, 100.3640), (5.4170, 100.3390)),
    "Raub to Kuala Lipis (rural Pahang)": ((3.7930, 101.8570), (4.1840, 102.0540)),
}


def loc(p, **k):
    return {"lat": p[0], "lon": p[1], **k}


def ask(actor, a, b, costing, options=None, **first):
    q = {"locations": [loc(a, **first), loc(b)], "costing": costing, "costing_options": {costing: options or {}},
         "directions_options": {"units": "kilometers"}}
    t0 = time.time()
    try:
        d = actor.route(q)
    except Exception as e:
        return {"error": str(e)[:200]}
    took = time.time() - t0
    if isinstance(d, str): d = json.loads(d)
    trip = d["trip"]; leg = trip["legs"][0]
    r = {"km": round(trip["summary"]["length"], 1), "min": round(trip["summary"]["time"] / 60), "ms": round(took * 1000),
         "shape": leg["shape"], "turns": len(leg["maneuvers"]), "first_turns": [m["instruction"] for m in leg["maneuvers"][:5]],
         "steps": [[(m.get("street_names") or ["-"])[0], m["length"]] for m in leg["maneuvers"] if m["length"] > 1]}
    try:
        e = actor.trace_attributes({"encoded_polyline": leg["shape"], "costing": costing, "shape_match": "edge_walk",
            "filters": {"action": "include", "attributes": ["edge.way_id", "edge.length", "edge.begin_shape_index", "edge.end_shape_index", "edge.speed"]}})
        if isinstance(e, str): e = json.loads(e)
        on = [x for x in e["edges"] if x["way_id"] in lanes]
        r["lane_km"] = round(sum(x["length"] for x in on), 1)
        r["lane_speeds"] = sorted({x.get("speed") for x in on})
        r["lane_parts"] = [[x["begin_shape_index"], x["end_shape_index"]] for x in on]
    except Exception as x:
        r["lane_error"] = str(x)[:200]
    return r


res = {"trips": {}, "sizes": {}, "lanes": json.load(open(f"{work}/lanes.json"))["kinds"], "lane_ways": len(lanes)}
try:
    socket.create_connection(("1.1.1.1", 443), 3); res["network"] = "ON"
except OSError as e:
    res["network"] = f"off ({e})"
plain, tuned = Actor(f"{work}/plain/c.json"), Actor(f"{work}/lanes/c.json")
for n, (a, b) in TRIPS.items():
    res["trips"][n] = {
        "car": ask(plain, a, b, "auto"), "bike_plain": ask(plain, a, b, "motorcycle"),
        "bike_lanes": ask(tuned, a, b, "motorcycle"), "car_on_lane_map": ask(tuned, a, b, "auto"),
        "bike_lanes_nohighway": ask(tuned, a, b, "motorcycle", {"use_highways": 0.1}),
    }
    for k, r in res["trips"][n].items(): print(n, k, {x: r.get(x) for x in ("km", "min", "ms", "lane_km", "lane_speeds", "error")})


def decode(s):
    o = []; i = la = lo = 0
    while i < len(s):
        v = []
        for _ in range(2):
            r = sh = 0
            while True:
                c = ord(s[i]) - 63; i += 1; r |= (c & 31) << sh; sh += 5
                if c < 32: break
            v.append(~(r >> 1) if r & 1 else r >> 1)
        la += v[0]; lo += v[1]; o.append((la / 1e6, lo / 1e6))
    return o


# A missed turn: start again from a spot beside the planned road, for each way of travelling.
a, b = TRIPS["Raub to Kuala Lipis (rural Pahang)"]
missed = (3.8100, 101.8800)
res["missed_turn"] = {c: {k: v for k, v in ask(tuned, missed, b, c, heading=90).items() if k in ("km", "min", "ms", "turns", "first_turns", "error")}
                      for c in ("auto", "motorcycle", "pedestrian")}
for m in ("plain", "lanes"):
    t = f"{work}/{m}/tiles"; west = east = 0
    for d, _, fs in os.walk(t):
        for f in fs:
            p = os.path.join(d, f); parts = os.path.relpath(p, t).split(os.sep)
            if not f.endswith(".gph") or parts[0] not in "012": continue
            size = {"0": 4, "1": 1, "2": .25}[parts[0]]; i = int("".join(parts[1:])[:-4])
            lon = (i % int(360 / size)) * size - 180
            if lon < 105: west += os.path.getsize(p)
            else: east += os.path.getsize(p)
    tar = f"{work}/{m}/tiles.tar"
    subprocess.run(["zstd", "-q", "-f", "-10", "-T0", tar, "-o", tar + ".zst"], check=True)
    res["sizes"][m] = {"tar_mb": os.path.getsize(tar) / 1e6, "zstd_mb": os.path.getsize(tar + ".zst") / 1e6, "peninsula_mb": west / 1e6, "borneo_mb": east / 1e6}
res["peak_memory_mb"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
json.dump(res, open(out, "w"))
print(res["sizes"], res["network"], res["missed_turn"], res["peak_memory_mb"])
