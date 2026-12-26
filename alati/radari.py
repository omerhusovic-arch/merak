# Merak — baza radara iz OpenStreetMap-a (© OpenStreetMap saradnici, ODbL).
# Obično se ne pokreće sam: alati/obnovi.py (GitHub Actions, jednom sedmično) pravi radari/radari.csv.
# Format (red po radaru):  vrsta;lat;lon;ogranicenje;lat2;lon2
#   B = fiksni radar za brzinu, S = kamera na semaforu, P = prosječna brzina (početak lat/lon → kraj lat2/lon2)
import json, os, sys, time, urllib.parse, urllib.request

# cijela Evropa (s Turskom i Kavkazom), po pločicama 6° × 10° — jedan veliki upit server odbije
JUG, SJEVER, ZAPAD, ISTOK = 34, 72, -25, 45
SERVERI = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
UPIT = """[out:json][timeout:180];
(
  node[highway=speed_camera]({o});
  relation[type=enforcement]({o});
)->.sve;
.sve out body;
node(r.sve);
out body;
"""


KES = os.environ.get("MERAK_KES") or os.path.join(os.environ.get("TEMP", "/tmp"), "merak-radari")
# Dokle se smije raditi (sekunde od pokretanja; 0 = bez granice). Na GitHubu se stane prije nego što on prekine posao,
# da se gotove pločice sačuvaju i sljedeće pokretanje nastavi.
ROK = int(os.environ.get("MERAK_ROK", "0"))
POCETAK = time.time()


def preuzmi():
    """Evropa po pločicama 4° × 5°; gotove pločice se pamte u %TEMP%/merak-radari (ponovno pokretanje nastavlja)."""
    os.makedirs(KES, exist_ok=True)
    sve = {}
    for a in range(JUG, SJEVER, 4):
        for b in range(ZAPAD, ISTOK, 5):
            for e in plocica(a, b, min(a + 4, SJEVER), min(b + 5, ISTOK)):
                sve[(e["type"], e["id"])] = e
    return list(sve.values())


def plocica(a, b, c, d, dubina=0):
    o = f"{a},{b},{c},{d}"
    f = os.path.join(KES, o + ".json")
    if os.path.exists(f):
        return json.load(open(f, encoding="utf-8"))
    provjeri_rok()
    el = upit(UPIT.format(o=o))
    if el is None:
        provjeri_rok()
        if dubina >= 3:
            sys.exit(f"Pločica {o} ne prolazi — pokušajte kasnije (gotove su sačuvane).")
        # prevelika ili server zauzet → četiri manje
        ma, mb = (a + c) / 2, (b + d) / 2
        el = []
        for x in (plocica(a, b, ma, mb, dubina + 1), plocica(a, mb, ma, d, dubina + 1),
                  plocica(ma, b, c, mb, dubina + 1), plocica(ma, mb, c, d, dubina + 1)):
            el += x
    else:
        print(o, len(el), file=sys.stderr, flush=True)
    json.dump(el, open(f, "w", encoding="utf-8"))
    return el


def provjeri_rok():
    if ROK and time.time() - POCETAK > ROK:
        sys.exit("Isteklo vrijeme — gotove pločice su sačuvane, sljedeće pokretanje nastavlja.")


def upit(tekst):
    """curl (Windows certifikati) — Pythonov urllib odbija neke servere zbog certifikata."""
    import subprocess
    for pokusaj in range(2):
        for s in list(SERVERI):
            r = subprocess.run(["curl", "-s", "--connect-timeout", "15", "--max-time", "200", "-A", "Merak-radari/1.0",
                                "--data-urlencode", "data@-", s], input=tekst.encode(), capture_output=True)
            t = r.stdout.decode("utf-8", "replace")
            try:
                d = json.loads(t)
                if "remark" in d and "error" in d["remark"].lower():
                    raise ValueError(d["remark"])   # prekinut upit — djelimični podaci NE valjaju
                SERVERI.remove(s); SERVERI.insert(0, s)     # radi → prvi i sljedeći put
                return d["elements"]
            except Exception as e:
                poruka = str(e) if t.startswith("{") else (t.strip().splitlines() or ["(nema odgovora)"])[0]
                SERVERI.remove(s); SERVERI.append(s)        # ne radi → na kraj reda
                print("  ", s.split("/")[2], poruka[:80], file=sys.stderr, flush=True)
        time.sleep(15)
    return None


def broj(t):
    """maxspeed '60', '60 km/h', 'RS:urban' → 60 ili 0."""
    t = (t or "").split(";")[0].strip()
    d = "".join(c for c in t.split(" ")[0] if c.isdigit())
    return int(d) if d and 5 <= int(d) <= 150 else 0


# Radari pogrešno ucrtani u OpenStreetMap-u, provjereni vožnjom: OSM čvor → pravo mjesto kamere
ISPRAVKE = {
    # provjereno na licu mjesta (12/2026)
    3623455737: (45.164072, 15.818080),   # V. Kladuša, jug (OSM ≈ 550 m sjevernije)
    765199824: (44.989453, 15.896609),    # prema Cazinu (OSM ≈ 120 m sjevernije)
}


def redovi_baze():
    el = preuzmi()
    cvorovi = {e["id"]: e for e in el if e["type"] == "node"}
    redovi, vidjeni = [], set()

    def dodaj(vrsta, a, b, ogr, a2=None, b2=None):
        k = (vrsta, round(a, 4), round(b, 4))
        if k in vidjeni:
            return
        vidjeni.add(k)
        r = f"{vrsta};{a:.6f};{b:.6f};{ogr}"
        if a2 is not None:
            r += f";{a2:.6f};{b2:.6f}"
        redovi.append(r)

    uredjaji = set()
    for r in (e for e in el if e["type"] == "relation"):
        t = r.get("tags", {})
        vrsta = t.get("enforcement", "")
        ogr = broj(t.get("maxspeed"))
        clanovi = r.get("members", [])
        def tacke(uloga):
            return [cvorovi[m["ref"]] for m in clanovi if m["type"] == "node" and m.get("role") == uloga and m["ref"] in cvorovi]
        dev, od, do = tacke("device"), tacke("from"), tacke("to")
        for d in dev:
            uredjaji.add(d["id"])
        if vrsta == "average_speed" and od and do:
            dodaj("P", od[0]["lat"], od[0]["lon"], ogr, do[0]["lat"], do[0]["lon"])
        elif vrsta in ("maxspeed", "traffic_signals"):
            # upozorava se na KAMERI (to vozač vidi). "from" je mjesto mjerenja ZA JEDAN SMJER — kod kamera u oba smjera
            # jedno je prije, a drugo ≈100 m IZA kamere → Merak je javljao drugi "radar" i bipao tek iza kamere (25. 11. 2026.)
            for c in (dev or od):
                # ograničenje: relacija → mjesto mjerenja → sama kamera (u HR je često samo na kameri)
                o = ogr or broj(c.get("tags", {}).get("maxspeed")) or max(
                    (broj(x.get("tags", {}).get("maxspeed")) for x in dev), default=0)
                dodaj("B" if vrsta == "maxspeed" else "S", c["lat"], c["lon"], o)

    for c in cvorovi.values():
        t = c.get("tags", {})
        if t.get("highway") == "speed_camera" and c["id"] not in uredjaji:
            a, b = ISPRAVKE.get(c["id"], (c["lat"], c["lon"]))
            dodaj("B", a, b, broj(t.get("maxspeed")))

    return redovi
