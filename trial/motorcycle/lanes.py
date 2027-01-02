"""Copies the map data, giving motorcycle-only lanes a normal road class and speed (trial)."""
import collections, json, sys
import osmium

SPEED = "60"  # assumed riding speed in a motorcycle lane, km/h
SHUT = {"no", "private"}
src, dst, out = sys.argv[1:4]
found, kinds = {}, collections.Counter()


def is_lane(t):
    if t.get("highway") not in ("service", "path", "track", "cycleway", "unclassified", "residential", "motorway", "trunk"):
        return False
    bike = t.get("motorcycle")
    if "lorong motosikal" in (t.get("name") or "").lower():
        return bike not in SHUT
    if bike == "designated":
        return t["highway"] == "path" or any(t.get(k) in SHUT for k in ("motorcar", "motor_vehicle", "vehicle", "access"))
    return bike == "yes" and t.get("motorcar") in SHUT


writer = osmium.SimpleWriter(dst, overwrite=True)
for o in osmium.FileProcessor(src):
    if o.is_way() and "highway" in o.tags and is_lane(o.tags):
        t = dict(o.tags)
        kinds[(t["highway"], t.get("motorcycle"), t.get("maxspeed"), t.get("surface"))] += 1
        found[o.id] = t.get("name")
        for k in ("access", "vehicle", "service", "surface", "smoothness", "maxspeed", "motorcar"):
            t.pop(k, None)
        t.update(highway="secondary", maxspeed=SPEED, motor_vehicle="no", motorcycle="designated", moped="designated",
                 motorcar="no", hgv="no", bus="no", taxi="no", foot="no")
        writer.add_way(o.replace(tags=t))
    else:
        writer.add(o)
writer.close()
json.dump({"ways": found, "kinds": [[list(k), n] for k, n in kinds.most_common(25)]}, open(out, "w"))
print(len(found), "lane ways", kinds.most_common(25))
