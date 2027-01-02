"""
Packs the finished road map into one file, one compressed piece after another, plus a list saying where each piece is.
ARAH downloads only the pieces a trip needs. Usage: python pack.py tiles_dir out_dir date info.json
"""
import gzip, hashlib, json, os, sys

tiles, out, date, info = sys.argv[1:5]
os.makedirs(out, exist_ok=True)
pieces, at = {}, 0
with open(f"{out}/roads.pack", "wb") as f:
    for d, dirs, names in os.walk(tiles):
        dirs.sort()
        for n in sorted(names):
            p = os.path.join(d, n); rel = os.path.relpath(p, tiles)
            if not n.endswith(".gph") or rel[0] not in "012": continue
            z = gzip.compress(open(p, "rb").read(), 6, mtime=0)
            f.write(z)
            pieces[rel[:-4]] = [at, len(z), hashlib.sha256(z).hexdigest()[:16]]
            at += len(z)
json.dump({"format": 1, "date": date, "bytes": at, "beside": json.load(open(info))["beside"], "pieces": pieces}, open(f"{out}/roads.json", "w"), separators=(",", ":"))
print(len(pieces), "pieces", at // 1_000_000, "MB, largest", max(v[1] for v in pieces.values()) // 1_000_000, "MB")
