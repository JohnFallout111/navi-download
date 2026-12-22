"""Downloads every Malaysian place in one Overture Maps release (free, no key) as a gzipped TSV:
id, name, category, lat, lon, address, source, date the listing was made (YYYY-MM-DD, or empty), confidence.
The date is only known for Foursquare listings: their record ids start with the time they were created.
Usage: python3 fetch_places.py RELEASE out.tsv.gz      (RELEASE like 2026-12-16.0)
       python3 fetch_places.py --list                  (releases online now, oldest first)
Needs: pip install pyarrow"""
import datetime, gzip, sys
import pyarrow.compute as pc, pyarrow.dataset as ds, pyarrow.fs as fs

BUCKET = "overturemaps-us-west-2/release"
s3 = fs.S3FileSystem(anonymous=True, region="us-west-2")


def releases():
    return sorted(f.base_name for f in s3.get_file_info(fs.FileSelector(BUCKET)))


def clean(s):
    return " ".join((s or "").replace("\\n", " ").split()).strip(" ,")


def made_on(source, release):
    """The day a Foursquare listing was created, or "" when unknown or impossible."""
    if source.get("dataset") != "Foursquare":
        return ""
    try:
        day = datetime.datetime.fromtimestamp(int(source["record_id"][:8], 16), datetime.timezone.utc).date().isoformat()
    except (KeyError, TypeError, ValueError):
        return ""
    return day if "2009-01-01" <= day <= release[:10] else ""


def fetch(release, out):
    data = ds.dataset(f"{BUCKET}/{release}/theme=places/type=place", filesystem=s3)
    x0, y0, x1, y1 = 99.5, 0.8, 119.4, 7.5
    where = ((pc.field("bbox", "xmin") >= x0) & (pc.field("bbox", "xmax") <= x1) & (pc.field("bbox", "ymin") >= y0)
             & (pc.field("bbox", "ymax") <= y1) )
    cols = {"id": pc.field("id"), "name": pc.field("names", "primary"), "cat": pc.field("basic_category"),
            "lon": pc.field("bbox", "xmin"), "lat": pc.field("bbox", "ymin"), "addresses": pc.field("addresses"),
            "status": pc.field("operating_status"), "sources": pc.field("sources"), "conf": pc.field("confidence")}
    n = 0
    with gzip.open(out, "wt", compresslevel=6) as f:
        for b in data.to_batches(columns=cols, filter=where):
            for r in b.to_pylist():
                a = (r["addresses"] or [{}])[0] or {}
                if a.get("country") != "MY" or not r["name"] or "closed" in (r["status"] or ""):
                    continue
                src = (r["sources"] or [{}])[0] or {}
                addr = ", ".join(p for p in (clean(a.get("freeform")), clean(a.get("locality"))) if p)
                f.write("\t".join([r["id"], clean(r["name"]), (r["cat"] or "").replace("_", " "),
                                   f"{r['lat']:.5f}", f"{r['lon']:.5f}", addr,
                                   src.get("dataset") or "", made_on(src, release), f"{r['conf'] or 0:.2f}"]) + "\n")
                n += 1
    print(release, n, "places")


if __name__ == "__main__":
    if sys.argv[1] == "--list":
        print("\n".join(releases()))
    else:
        fetch(sys.argv[1], sys.argv[2])
