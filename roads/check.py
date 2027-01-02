"""Checks motorcycle routes on the finished maps: many random trips, and the named ones. Usage: check.py work out.json"""
import json, os, random, sys, time
from valhalla import Actor

work, out = sys.argv[1:3]
maps = [m for m in ("open", "closed", "closed_gz") if os.path.exists(f"{work}/{m}/c.json")]
act = {m: Actor(f"{work}/{m}/c.json") for m in maps}
lanes = {int(k) for k in json.load(open(f"{work}/closed.json"))["ways"]}
shut = {int(k) for k in json.load(open(f"{work}/closed.json"))["shut"]}


def ask(a, p, q, h, costing="motorcycle", edges=True):
    t0 = time.time()
    try:
        d = a.route({"locations": [{"lat": x[0], "lon": x[1]} for x in (p, q)], "costing": costing, "costing_options": {costing: {"use_highways": h}}})
    except Exception as e:
        return {"error": str(e)[:80]}
    ms = time.time() - t0
    if isinstance(d, str): d = json.loads(d)
    t = d["trip"]; r = {"km": round(t["summary"]["length"], 2), "min": round(t["summary"]["time"] / 60, 1), "ms": round(ms * 1000)}
    if edges:
        r["shape"] = t["legs"][0]["shape"]
        try:
            e = a.trace_attributes({"encoded_polyline": r["shape"], "costing": costing, "shape_match": "edge_walk", "filters": {"action": "include",
                "attributes": ["edge.way_id", "edge.length", "edge.speed_limit", "edge.speed", "edge.begin_shape_index", "edge.end_shape_index"]}})
            if isinstance(e, str): e = json.loads(e)
            on = [x for x in e["edges"] if x["way_id"] in lanes]
            r["lane"] = round(sum(x["length"] for x in on), 2); r["beside"] = round(sum(x["length"] for x in e["edges"] if x["way_id"] in shut), 2)
            r["lane_parts"] = [[x["begin_shape_index"], x["end_shape_index"]] for x in on]
            r["lane_limits"] = sorted({str(x.get("speed_limit")) + "/" + str(x.get("speed")) for x in on})
        except Exception as x: r["edge_error"] = str(x)[:80]
    return r


TRIPS = {
    "KL Sentral to Shah Alam": ((3.1343, 101.6865), (3.0733, 101.5185)), "Subang Jaya to Klang": ((3.0760, 101.5900), (3.0440, 101.4480)),
    "KLCC to PJ Old Town": ((3.1579, 101.7120), (3.0850, 101.6450)), "KL to Putrajaya": ((3.1480, 101.6940), (2.9264, 101.6964)),
    "George Town to Bayan Lepas": ((5.4170, 100.3390), (5.2950, 100.2600)), "Butterworth to George Town": ((5.3990, 100.3640), (5.4170, 100.3390)),
    "Raub to Kuala Lipis": ((3.7930, 101.8570), (4.1840, 102.0540)), "KL to George Town": ((3.1480, 101.6940), (5.4170, 100.3390)),
}
res = {"trips": {n: {f"{m}_{h}": ask(act[m], a, b, h) for m in maps for h in (1.0, 0.5, 0.3, 0.0)} | {"car": ask(act["closed"], a, b, 0.5, "auto")} for n, (a, b) in TRIPS.items()}}
random.seed(7); AREAS = {"Klang Valley": (2.92, 3.24, 101.40, 101.78), "Penang": (5.28, 5.45, 100.25, 100.50), "Seremban to Nilai": (2.68, 2.90, 101.76, 101.96), "Johor Bahru": (1.47, 1.62, 103.60, 103.85)}
res["random"] = {}
for n, (a, b, c, d) in AREAS.items():
    for h in (1.0, 0.3):
        rows = []
        for _ in range(120):
            p, q = [(random.uniform(a, b), random.uniform(c, d)) for _ in range(2)]
            o, s = ask(act["open"], p, q, h), ask(act["closed"], p, q, h)
            if "km" in o and "km" in s: rows.append((s["km"] / max(o["km"], .5), s["min"] - o["min"], o.get("lane", 0), s.get("lane", 0), o.get("beside", 0), [round(v, 4) for v in p + q]))
            elif ("km" in o) != ("km" in s): rows.append((99, 0, 0, 0, 0, [round(v, 4) for v in p + q]))
        rows.sort(key=lambda r: -r[0])
        res["random"][f"{n} {h}"] = {"trips": len(rows), "longer_10pct": sum(r[0] > 1.1 for r in rows), "mean_extra_min": round(sum(r[1] for r in rows) / max(1, len(rows)), 2),
            "max_extra_min": max((r[1] for r in rows), default=0), "lane_km_open": round(sum(r[2] for r in rows), 1), "lane_km_closed": round(sum(r[3] for r in rows), 1),
            "beside_lane_km_open": round(sum(r[4] for r in rows), 1), "worst": rows[:4]}
json.dump(res, open(out, "w"))
for k, v in res["random"].items(): print(k, v)
for n, t in res["trips"].items():
    for k, r in t.items(): print(n, k, {x: y for x, y in r.items() if x not in ("shape", "lane_parts")})
