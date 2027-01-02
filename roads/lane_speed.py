"""
Gives motorcycle lanes their own riding speed on the finished road map. The list of typical speeds only knows kinds of road,
so it makes a motorcycle lane as slow as a town street. Runs on the map files before they are packed.

Usage: python lane_speed.py tiles_dir info.json km/h
"""
import json, os, struct, sys

HEADER, NODE, TRANSITION, EDGE = 272, 32, 8, 48  # sizes in Valhalla 3.9's map files


def patch(path, lanes, kmh):
    d = bytearray(open(path, "rb").read())
    counts, = struct.unpack_from("<Q", d, 40)
    nodes, edges = counts & 0x1FFFFF, counts >> 21 & 0x1FFFFF
    transitions = struct.unpack_from("<I", d, 48)[0] & 0x3FFFFF
    info, = struct.unpack_from("<I", d, 104)
    first = HEADER + nodes * NODE + transitions * TRANSITION
    n = 0
    for i in range(edges):
        at = first + i * EDGE
        where = info + (struct.unpack_from("<Q", d, at + 8)[0] & 0x1FFFFFF)
        if struct.unpack_from("<I", d, where)[0] in lanes:
            d[at + 16] = kmh; n += 1
    if n: open(path, "wb").write(d)
    return n


def main(tiles, info, kmh):
    lanes = {int(k) for k in json.load(open(info))["ways"]}
    n = sum(patch(os.path.join(d, f), lanes, int(kmh)) for d, _, names in os.walk(tiles) for f in names if f.endswith(".gph"))
    print(n, "lane pieces set to", kmh, "km/h")
    if n < len(lanes): sys.exit("Too few lane pieces found: has the map file format changed?")


if __name__ == "__main__":
    main(*sys.argv[1:4])
