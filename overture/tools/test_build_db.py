"""Run: python3 test_build_db.py"""
from build_db import P, Grid, find_new, floor_lot, mall_key, norm

for addr, key, want in [
    ("No. LG615, Lower Ground Floor, 1 Utama Shopping Centre", "1 utama", ("LG", "LG615")),
    ("Lot S305, Second Floor, 1 Utama Shopping Centre, Lebuh Bandar Utama", "1 utama", ("2", "S305")),
    ("S303 2nd Floor 1 Utama Shopping Centre", "1 utama", ("2", "S303")),
    ("Second Floor 1, Lebuh Bandar Utama", "1 utama", ("2", "")),
    ("4th Floor, 1 Utama Shopping Centre", "1 utama", ("4", "")),
    ("Lot F352, First floor, 1 Utama Shopping Centre (New Wing)", "1 utama", ("1", "F352")),
    ("LG 351, LGF, 1 Utama", "1 utama", ("LG", "LG351")),
    ("Level 2, 1 Utama Shopping Centre", "1 utama", ("2", "")),
    ("1 Utama E, 1 Utama Shopping Mall", "1 utama", ("", "")),
    ("Lot 5.01.01, Level 5, Pavilion Kuala Lumpur", "pavilion", ("5", "5.01.01")),
    ("LG2.72, Sunway Pyramid", "sunway pyramid", ("LG", "LG2.72")),
    ("Lingkaran Syed Putra, Kuala Lumpur", "mid valley", ("", "")),
]:
    assert floor_lot(addr, key) == want, (addr, floor_lot(addr, key), want)

assert norm("One Utama") == norm("1Utama") == "1 utama"
assert mall_key("1 Utama Shopping Centre (New Wing)") == "1 utama"
assert mall_key("Gurney Plaza") == "gurney plaza"
assert mall_key("City Square Mall") is None


def shop(id, name, made, conf=0.8, lat=3.15):
    return P(id, name, "restaurant", lat, 101.61, "", "Foursquare", made, conf)


items = [shop("a", "Shake Shack", "2026-11-02"), shop("b", "Old Diner", "2015-01-01"),
         shop("c", "Dookki", "2026-11-02"), shop("d", "Dookki Malaysia", "", 0.3), shop("e", "Dookki", "2016-01-01", lat=3.4)]
# "d" is an older listing of the same shop, even with low confidence, so "c" is not new.
assert find_new(items, Grid(items), "2026-12-16.0") == {"a"}
print("ok")
