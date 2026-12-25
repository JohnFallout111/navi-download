"""Builds ARAH's shop list: shops.gz (for ARAH 0.43.0 and later, which also carries a copy inside the app),
my_places.db.gz (SQLite, for older versions) and shops.json (which release it is).
Usage: python3 build_db.py places.tsv.gz RELEASE outdir

Tables:
  p           every place, searchable (same as before, so older ARAH versions can read it)
  malls       id, name, keys (words that identify it, "|" between), lat, lon
  mall_shops  mall, name, cat, floor, lot, lat, lon, is_new

"New" means: the listing itself was created in the last NEW_DAYS days, and no older listing nearby
has the same name. Being new in Overture's list is NOT enough: old shops are added to it all the time."""
import collections, datetime, gzip, json, math, os, re, shutil, sqlite3, sys

MIN_CONFIDENCE = 0.6
NEW_DAYS = 90
MIN_SHOPS = 15          # fewer mentions than this: not worth a directory
REACH_M = 450           # a shop must be this close to the mall and name it in its address

P = collections.namedtuple("P", "id name cat lat lon addr src made conf")


def dist(a, b):
    return math.hypot((a.lat - b.lat) * 111320, (a.lon - b.lon) * 111320 * math.cos(math.radians(a.lat)))


def norm(s):
    s = s.lower().replace("&", " and ")
    s = re.sub(r"\bone utama\b", "1 utama", s)
    s = re.sub(r"(?<=\d)(?=[a-z])|(?<=[a-z])(?=\d)", " ", s)
    return " ".join(re.sub(r"[^\w]+", " ", s).split())


GENERIC = set("""shopping centre center mall megamall complex kompleks plaza the at of and new old wing phase east west north south
kuala lumpur kl petaling jaya pj selangor malaysia johor bahru jb penang melaka putrajaya sdn bhd berhad beli belah pusat membeli
city square main entrance parking lot level floor official outlet""".split())


def mall_key(name):
    """The words that identify a mall: "1 Utama Shopping Centre (New Wing)" -> "1 utama". None when too vague."""
    n = norm(re.split(r"[(|,@\-–]", name)[0])
    words = n.split()
    core = [w for w in words if w not in GENERIC]
    if not core or len("".join(core)) < 5:
        # "Gurney Plaza" keeps its second word; "City Square" has nothing left to go by.
        return n if len(core) == 1 and len(words) >= 2 and len(n) >= 7 else None
    # Keep the name in one piece up to the last telling word ("mid valley", "sunway pyramid").
    i, j = words.index(core[0]), len(words) - 1 - words[::-1].index(core[-1])
    key = " ".join(words[i:j + 1])
    after = words[j + 1:j + 2]
    # One plain word is too weak on its own ("gurney"): add "plaza", "mall"... after it, except famous names.
    if len(core) == 1 and key not in ("pavilion",) and after and after[0] in ("plaza", "mall", "square", "city", "complex"):
        key += " " + after[0]
    return key


FLOORS = [
    ("LG", r"lower ground|\blg ?f\b|\blg (floor|level)\b|\blevel lg\b|\blg\b"), ("UG", r"upper ground|\bug ?f\b|\bug (floor|level)\b|\bug\b"),
    ("G", r"\bground\b|\bg ?f\b|\bg (floor|level)\b|\blevel g\b"),
]
ORD = {"1": r"first|1 ?st", "2": r"second|2 ?nd", "3": r"third|3 ?rd", "4": r"fourth|4 ?th", "5": r"fifth|5 ?th", "6": r"sixth|6 ?th", "7": r"seventh|7 ?th", "8": r"eighth|8 ?th"}
NUMBERED = [(n, rf"\b({w}) (floor|flr|fl|level)\b") for n, w in ORD.items()]
# "Level 2" is only looked for after "second floor": "Second Floor 1, Lebuh Bandar Utama" is not floor 1.
NUMBERED += [(n, rf"\b(level|floor|tingkat|aras) ?{n}\b|\bl ?{n} f\b|\b{n} ?f\b") for n in ORD]
FLOORS = [(f, re.compile(p)) for f, p in FLOORS + NUMBERED + [("B", r"\bbasement\b")]]
LOT = re.compile(r"(?<![\w.])(LG|UG|OB|CC|[GFSTPB])[ .\-]?(K?)[ .\-]?(\d{1,3}(?:\.\d{1,3}){0,2})[ \-]?([A-Z]?)(?![\w])", re.I)
DOTTED = re.compile(r"(?<![\w.])(?:lot|unit|no\.?|shop)? ?(\d)\.(\d{2,3})(\.\d{2})?([A-Z]?)(?![\w.])", re.I)
PREFIX = {"LG": "LG", "UG": "UG", "G": "G", "F": "1", "S": "2", "T": "3", "B": "B"}


def floor_lot(addr, mall_key=""):
    """("LG", "LG615") from "No. LG615, Lower Ground Floor, ..."; "" for whatever is not said."""
    # Without the mall's own name, or "2nd Floor 1 Utama" would look like floor 1. Commas stay, as " ; ".
    text = " ; ".join(norm(part) for part in re.split(r"[,()/]", addr))
    if mall_key:
        text = re.sub(rf"(?<!\w){re.escape(mall_key)}(?!\w)", " ; ", text)
    m = LOT.search(addr)
    lot = "".join(g.upper() for g in m.groups()) if m else ""
    prefix = m.group(1).upper() if m else ""
    d = DOTTED.search(addr) if not lot else None
    if d:
        lot = d.group(0).strip()
        lot = re.sub(r"(?i)^(lot|unit|no\.?|shop) ?", "", lot).upper()
    floor = next((f for f, p in FLOORS if p.search(text)), "")
    m2 = re.search(r"\bl ?([1-8])\b", text)
    if not floor and m2:
        floor = m2.group(1)
    # The lot's own letters beat a stray word elsewhere in the address.
    if prefix in ("LG", "UG"):
        floor = prefix
    elif not floor and prefix in PREFIX:
        floor = PREFIX[prefix]
    elif not floor and d:
        floor = d.group(1)
    return floor, lot


def name_key(name, mall_keys=()):
    n = norm(re.sub(r"\(.*?\)", " ", name))
    for k in mall_keys:
        n = re.sub(rf"(?<!\w){re.escape(k)}(?!\w).*", "", n) or n
    n = re.sub(r"\b(sdn|bhd|malaysia|outlet|store|shop|restaurant|restoran|cafe|official|the)\b", " ", n)
    return "".join(n.split())


NOT_SHOPS = re.compile(r"worship|parking|mall|office|school|station|transport|landmark|building|toilet|residen|apartment|condo|government|community|business to business|organization|travel service|hotel|lodging|accommodation|neighborhood|real estate")


def load(path):
    out = []
    with gzip.open(path, "rt") as f:
        for line in f:
            a = line.rstrip("\n").split("\t")
            if len(a) == 9:
                out.append(P(a[0], a[1], a[2], float(a[3]), float(a[4]), a[5], a[6], a[7], float(a[8])))
    return out


def write_compact(db, release, path):
    """shops.gz: the same list as my_places.db.gz in a third of the size, because the phone makes the search
    index itself (ShopListFile.kt in the app reads this). Tab-separated lines, first letter says what:
      ARAH-SHOPS 1 release | C category (numbered from 0) | M id name keys lat lon
      S mall name category floor lot lat lon is_new | P lat lon category name addr | END number of P lines
    Positions are in 1/100000 degree; a P line's are the difference from the P line before it."""
    cats = {c: i for i, (c,) in enumerate(db.execute("SELECT cat FROM p GROUP BY cat ORDER BY count(*) DESC, cat"))}
    fixed = lambda deg: round(float(deg) * 1e5)
    # Neighbours share streets and towns, so sorting by area makes the file much smaller.
    rows = sorted(db.execute("SELECT lat, lon, cat, name, addr FROM p"),
                  key=lambda r: (round(float(r[0]) * 50), round(float(r[1]) * 50), r[4], r[3]))
    with open(path, "wb") as raw, gzip.GzipFile("", "wb", compresslevel=9, fileobj=raw, mtime=0) as f:
        def line(*fields):
            f.write(("\t".join(str(x).replace("\t", " ").replace("\n", " ") for x in fields) + "\n").encode())
        line("ARAH-SHOPS", 1, release)
        for c in cats:
            line("C", c)
        for i, name, keys, lat, lon in db.execute("SELECT id, name, keys, lat, lon FROM malls"):
            line("M", i, name, keys, fixed(lat), fixed(lon))
        for m, name, cat, floor, lot, lat, lon, new in db.execute("SELECT * FROM mall_shops"):
            line("S", m, name, cat, floor, lot, fixed(lat), fixed(lon), new)
        lat0 = lon0 = 0
        for lat, lon, cat, name, addr in rows:
            y, x = fixed(lat), fixed(lon)
            line("P", y - lat0, x - lon0, cats[cat], name, addr)
            lat0, lon0 = y, x
        line("END", len(rows))


class Grid:
    def __init__(self, items):
        self.g = collections.defaultdict(list)
        for x in items:
            self.g[(int(x.lat * 200), int(x.lon * 200))].append(x)

    def near(self, x, metres):
        a, b = int(x.lat * 200), int(x.lon * 200)      # squares of about 550 m
        for i in (a - 1, a, a + 1):
            for j in (b - 1, b, b + 1):
                for y in self.g.get((i, j), ()):
                    if dist(x, y) <= metres:
                        yield y


def same_name(a, b):
    return a == b or (min(len(a), len(b)) >= 5 and (a.startswith(b) or b.startswith(a) or a in b or b in a))


def find_new(everything, grid, release):
    since = (datetime.date.fromisoformat(release[:10]) - datetime.timedelta(days=NEW_DAYS)).isoformat()
    new = set()
    for x in everything:
        if x.made < since or x.conf < MIN_CONFIDENCE or not x.cat or NOT_SHOPS.search(x.cat):
            continue
        k = name_key(x.name)
        if len(k) < 3:
            continue
        # Low-confidence listings count here too: they still show that the shop was known before.
        if not any(y.id != x.id and y.made < since and same_name(k, name_key(y.name)) for y in grid.near(x, 500)):
            new.add(x.id)
    return new


def find_malls(places, grid):
    """Malls that enough shops name in their address. Many "malls" in the data are really towns
    ("Taiping", "Bandar Utama"); a town's name is used all over the place, a mall's only around it."""
    texts, by_word = {}, collections.defaultdict(list)
    for x in places:
        texts[x.id] = f" {norm(x.addr)} "
        for w in set(texts[x.id].split()):
            by_word[w].append(x)
    candidates = collections.defaultdict(list)          # key -> places called that
    for m in places:
        if m.cat == "shopping mall":
            for k in {mall_key(m.name), norm(re.split(r"[(|,@–]", m.name)[0])} - {None, ""}:
                if len(k.replace(" ", "")) >= 5 and not set(k.split()) <= GENERIC:
                    candidates[k].append(m)
    found = []
    for k, ms in candidates.items():
        rare = min(k.split(), key=lambda w: len(by_word[w]))
        named = [x for x in by_word[rare] if f" {k} " in texts[x.id]]
        if len(named) < MIN_SHOPS:
            continue
        around = {m.id: {x.id for x in named if dist(x, m) <= REACH_M} for m in ms}
        if len(set().union(*around.values())) < 0.5 * len(named):
            continue
        found += [(len(around[m.id]), m, k) for m in ms if len(around[m.id]) >= MIN_SHOPS]
    found.sort(key=lambda t: (-t[0], len(t[1].name)))
    malls = []
    for n, m, k in found:
        if not any(dist(q["m"], m) < 600 and (k in q["key"] or q["key"] in k) for q in malls):
            same = [x.name for x in candidates[k] if dist(x, m) < 600]
            malls.append({"m": m, "key": k, "name": min(same, key=len)})
    return malls


def shops_of(mall, grid, new):
    k = mall["key"]
    pat = re.compile(rf"(?<!\w){re.escape(k)}(?!\w)")
    hits = [s for s in grid.near(mall["m"], REACH_M) if s.cat != "shopping mall" and pat.search(norm(s.addr + " , " + s.name))]
    best = {}
    for s in hits:
        if s.cat and re.search(r"parking|residen|apartment|condo", s.cat):
            continue
        fl, lot = floor_lot(s.addr, k)
        nk = name_key(s.name, (k,)) or norm(s.name)
        row = (s, fl, lot)
        old = best.get(nk)
        score = lambda r: (bool(r[2]), bool(r[1]), r[0].conf)
        if old is None or score(row) > score(old):
            best[nk] = row
    # The same shop listed twice under a longer and a shorter name, in the same lot.
    out = []
    for nk, (s, fl, lot) in sorted(best.items(), key=lambda t: len(t[0])):
        if lot and any(l2 == lot and same_name(nk, n2) for n2, (_, _, l2) in out):
            continue
        out.append((nk, (s, fl, lot)))
    return sorted(((s, fl, lot, s.id in new) for _, (s, fl, lot) in out), key=lambda r: r[0].name.lower())


def build(tsv, release, outdir):
    everything = load(tsv)
    places = [x for x in everything if x.conf >= MIN_CONFIDENCE]
    new = find_new(everything, Grid(everything), release)
    grid = Grid(places)
    malls = find_malls(places, grid)
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "my_places.db")
    if os.path.exists(path):
        os.remove(path)
    db = sqlite3.connect(path)
    db.execute("CREATE VIRTUAL TABLE p USING fts4(name, addr, cat, lat, lon, notindexed=cat, notindexed=lat, notindexed=lon, tokenize=unicode61)")
    db.executemany("INSERT INTO p(name, addr, cat, lat, lon) VALUES (?,?,?,?,?)", ((x.name, x.addr, x.cat, f"{x.lat:.5f}", f"{x.lon:.5f}") for x in places))
    db.execute("CREATE TABLE malls(id INTEGER PRIMARY KEY, name TEXT, keys TEXT, lat REAL, lon REAL)")
    db.execute("CREATE TABLE mall_shops(mall INTEGER, name TEXT, cat TEXT, floor TEXT, lot TEXT, lat REAL, lon REAL, is_new INTEGER)")
    kept = 0
    for m in malls:
        shops = shops_of(m, grid, new)
        if len(shops) < MIN_SHOPS:
            continue
        kept += 1
        c = db.execute("INSERT INTO malls(name, keys, lat, lon) VALUES (?,?,?,?)", (m["name"], m["key"], m["m"].lat, m["m"].lon))
        db.executemany("INSERT INTO mall_shops VALUES (?,?,?,?,?,?,?,?)",
                       [(c.lastrowid, s.name, s.cat, fl, lot, s.lat, s.lon, int(n)) for s, fl, lot, n in shops])
    db.execute("CREATE INDEX mall_shops_mall ON mall_shops(mall)")
    db.execute("INSERT INTO p(p) VALUES('optimize')")
    db.commit(); db.execute("VACUUM")
    write_compact(db, release, os.path.join(outdir, "shops.gz"))
    db.close()
    with open(path, "rb") as i, gzip.GzipFile(path + ".gz", "wb", compresslevel=9, mtime=0) as o:
        shutil.copyfileobj(i, o)
    if len(places) < 400_000 or kept < 120:
        sys.exit(f"Only {len(places)} places and {kept} malls: something is wrong with this release, not publishing it")
    info = {"release": release, "bytes": os.path.getsize(path + ".gz"), "places": len(places), "malls": kept}
    with open(os.path.join(outdir, "shops.json"), "w") as f:
        json.dump(info, f)
    print(info, "new shops in Malaysia:", len(new))


if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2], sys.argv[3])
