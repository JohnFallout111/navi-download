"""
Compares trip times on the finished road map with the public route server, and checks the speed on motorcycle lanes.
Stops the build when the times are far off. Usage: python times.py config.json info.json out.json
"""
import json, statistics, sys, time, urllib.request
from valhalla import Actor

TRIPS = {
    "KL Sentral to Shah Alam": ((3.1343, 101.6865), (3.0733, 101.5185)), "KL to Putrajaya": ((3.1480, 101.6940), (2.9264, 101.6964)),
    "Raub to Kuala Lipis": ((3.7930, 101.8570), (4.1840, 102.0540)), "KL to George Town": ((3.1480, 101.6940), (5.4170, 100.3390)),
    "George Town to Bayan Lepas": ((5.4170, 100.3390), (5.2950, 100.2600)), "Johor Bahru": ((1.4927, 103.7414), (1.5400, 103.6300)),
    "Kuching": ((1.5500, 110.3500), (1.4850, 110.3400)), "Kota Kinabalu to Ranau": ((5.9800, 116.0700), (5.9530, 116.6640)),
    "Kota Bharu to Gua Musang": ((6.1250, 102.2380), (4.8840, 101.9680)),
}
config, info, out = sys.argv[1:4]
a = Actor(config); lanes = {int(k) for k in json.load(open(info))["ways"]}
res = {}
for name, pts in TRIPS.items():
    b = {"locations": [{"lat": p[0], "lon": p[1]} for p in pts], "costing": "auto"}
    t = a.route(b)["trip"]["summary"]; r = {"phone_km": round(t["length"], 1), "phone_min": round(t["time"] / 60, 1)}
    try:
        q = urllib.request.Request("https://valhalla1.openstreetmap.de/route", json.dumps(b).encode(), {"User-Agent": "ARAH-app", "Content-Type": "application/json"})
        s = json.load(urllib.request.urlopen(q, timeout=30))["trip"]["summary"]
        r |= {"server_km": round(s["length"], 1), "server_min": round(s["time"] / 60, 1), "ratio": round(t["time"] / s["time"], 2)}
    except Exception as e: r["server"] = str(e)[:80]
    m = a.route(b | {"costing": "motorcycle", "costing_options": {"motorcycle": {"use_highways": .3}}})["trip"]
    e = a.trace_attributes({"encoded_polyline": m["legs"][0]["shape"], "costing": "motorcycle", "shape_match": "edge_walk",
                            "filters": {"action": "include", "attributes": ["edge.way_id", "edge.length", "edge.speed"]}})["edges"]
    on = [x for x in e if x["way_id"] in lanes]
    r |= {"bike_km": round(m["summary"]["length"], 1), "bike_min": round(m["summary"]["time"] / 60, 1), "lane_km": round(sum(x["length"] for x in on), 1),
          "lane_speeds": sorted({x["speed"] for x in on})}
    res[name] = r; print(name, r); time.sleep(1)
ratios = [r["ratio"] for r in res.values() if "ratio" in r]
res["middle ratio"] = statistics.median(ratios) if ratios else None
json.dump(res, open(out, "w"), indent=1)
if any(v != 60 for r in res.values() if isinstance(r, dict) for v in r["lane_speeds"]): sys.exit("A motorcycle lane has the wrong speed")
if ratios and not .8 <= res["middle ratio"] <= 1.25: sys.exit("Trip times are too far from the public server")
