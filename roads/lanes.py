"""
Prepares Malaysia's map data for motorcycle routes.

1. Motorcycle-only lanes become ordinary through roads with a realistic riding speed. The route engine otherwise
   treats them as driveways at 12 km/h and never uses them. Cars stay shut out.
2. With "close", the main road right beside such a lane is closed to motorcycles, so the route takes the lane.
   Only stretches with a lane going the same way along their whole length are closed; cars are not affected.

Usage: python lanes.py in.osm.pbf out.osm.pbf info.json [close]
"""
import collections, json, math, sys
import osmium

SPEED = "60"  # assumed riding speed in a motorcycle lane, km/h. Not a speed limit.
SHUT = {"no", "private"}
NEAR_M = 40
BIG = {"motorway", "trunk", "primary"}


def is_lane(t):
    if t.get("highway") not in ("service", "path", "track", "cycleway", "unclassified", "residential", "motorway", "trunk"):
        return False
    bike = t.get("motorcycle")
    if "lorong motosikal" in (t.get("name") or "").lower():
        return bike not in SHUT
    if bike == "designated":
        return t["highway"] == "path" or any(t.get(k) in SHUT for k in ("motorcar", "motor_vehicle", "vehicle", "access"))
    return bike == "yes" and t.get("motorcar") in SHUT


def line(way):
    return [(n.lat, n.lon) for n in way.nodes if n.location.valid()]


def spots(pts, step=15.0):
    """Points about every [step] metres along a line, each with the direction of travel there."""
    for (a, b), (c, d) in zip(pts, pts[1:]):
        k = math.cos(math.radians(a))
        dy, dx = (c - a) * 110540, (d - b) * 111320 * k
        size = math.hypot(dx, dy)
        if size == 0: continue
        n = max(1, int(size / step))
        for i in range(n):
            f = (i + .5) / n
            yield a + (c - a) * f, b + (d - b) * f, math.atan2(dx, dy)


def cell(lat, lon): return int(lat / .0005), int(lon / .0005)


def beside(pts, grid):
    """Share of a road's length that has a lane going the same way within NEAR_M metres."""
    hit = total = 0
    for la, lo, way in spots(pts):
        total += 1
        y, x = cell(la, lo); k = math.cos(math.radians(la))
        for c in ((y + i, x + j) for i in (-1, 0, 1) for j in (-1, 0, 1)):
            if any(math.hypot((a - la) * 110540, (b - lo) * 111320 * k) <= NEAR_M
                   and (math.cos(w - way) > .87 or (both and math.cos(w - way) < -.87)) for a, b, w, both in grid.get(c, ())):
                hit += 1
                break
    return hit / total if total else 0


def main(src, dst, out, close):
    found, kinds, grid, shut, km = {}, collections.Counter(), collections.defaultdict(list), {}, 0
    for w in osmium.FileProcessor(src).with_locations():
        if w.is_way() and is_lane(w.tags):
            pts = line(w)
            for la, lo, d in spots(pts):
                grid[cell(la, lo)].append((la, lo, d, w.tags.get("oneway") != "yes")); km += .015
    if close:
        for w in osmium.FileProcessor(src).with_locations():
            t = w.tags
            if w.is_way() and t.get("highway") in BIG and not is_lane(t) and t.get("motorcycle") not in ("designated", "no"):
                pts = line(w)
                if t.get("oneway") == "yes" and beside(pts, grid) >= .95: shut[w.id] = t.get("name") or t.get("ref")
    writer = osmium.SimpleWriter(dst, overwrite=True)
    for o in osmium.FileProcessor(src):
        if o.is_way() and "highway" in o.tags and is_lane(o.tags):
            t = dict(o.tags)
            kinds[t["highway"]] += 1
            found[o.id] = t.get("name")
            for k in ("access", "vehicle", "service", "surface", "smoothness", "motorcar"): t.pop(k, None)
            t.update({"highway": "secondary", "maxspeed:practical": SPEED, "motor_vehicle": "no", "motorcycle": "designated",
                      "moped": "designated", "motorcar": "no", "hgv": "no", "bus": "no", "taxi": "no", "foot": "no"})
            t.setdefault("name", "Motorcycle lane")
            writer.add_way(o.replace(tags=t))
        elif o.is_way() and o.id in shut:
            writer.add_way(o.replace(tags={**dict(o.tags), "motorcycle": "no", "moped": "no"}))
        else:
            writer.add(o)
    writer.close()
    json.dump({"ways": found, "shut": shut, "kinds": kinds}, open(out, "w"))
    print(f"{len(found)} lane pieces, about {km:.0f} km; {len(shut)} main road pieces closed to motorcycles")


if __name__ == "__main__":
    main(*sys.argv[1:4], close=len(sys.argv) > 4)
