# Merak — ceste koje vode do radara (© OpenStreetMap saradnici, ODbL).
#
# Za svaki radar iz radari/radari.csv nađe cestu na kojoj stoji i put DO njega (≈ 800 m unazad,
# posebno za svaki smjer vožnje, po istoj cesti — na raskrsnici ide "pravo"/ista ulica, poštuje jednosmjerne).
# Merak onda upozorava SAMO kad je auto na tom putu i vozi prema radaru (paralelna ulica, nadvožnjak, skretanje → ništa).
#
# Nove radare sam dopuni alati/obnovi.py. Sve ispočetka:  python alati/ceste.py            → Ex-YU
#                                        python alati/ceste.py evropa     → sve pločice iz radari.csv
# Upisuje 7. polje u radari.csv:  vrsta;lat;lon;ogr;lat2;lon2;put|put   put = "dlat,dlon,dlat,dlon,…" u 1e-5° od radara
# (prva tačka = radar na cesti, dalje prema autu koji dolazi). Ceste se pamte u %TEMP%/merak-ceste (nastavlja se).
import json, math, os, subprocess, sys, time
from collections import defaultdict

KORIJEN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
CSV = os.path.join(KORIJEN, "radari", "radari.csv")
KES = os.path.join(os.environ.get("TEMP", "/tmp"), "merak-ceste")
EXYU = (40.8, 13.3, 46.9, 23.1)          # jug, zapad, sjever, istok
# pločice 1° (jug, zapad) na kojima su Ex-YU države — redom: BiH, Hrvatska, Srbija, Crna Gora, Slovenija, Makedonija, Kosovo
EXYU_PLOCICE = [
    (44, 15), (44, 16), (44, 17), (44, 18), (43, 17), (43, 18), (43, 16), (45, 15), (45, 16), (45, 17), (45, 18), (44, 19), (43, 19), (42, 18),
    (45, 13), (45, 14), (44, 13), (44, 14), (43, 15), (42, 16), (42, 17), (46, 15), (46, 16),
    (44, 20), (44, 21), (44, 22), (43, 20), (43, 21), (43, 22), (45, 19), (45, 20), (45, 21), (46, 19), (46, 20), (42, 21), (42, 22),
    (42, 19), (42, 20), (41, 19),
    (46, 13), (46, 14),
    (41, 20), (41, 21), (41, 22), (40, 20), (40, 21), (40, 22),
]
DUZINA = 800.0                            # m puta do radara
NA_CESTI = 30.0                           # radar dalje od ceste → bez puta (Merak tada upozorava po starom)
SERVERI = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]
VRSTE = "motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|road"
UPIT = """[out:json][timeout:300];
(node[highway=speed_camera]({o}); relation[type=enforcement]({o});)->.r;
(node.r; node(r.r);)->.k;
way(around.k:850)[highway~"^({v})(_link)?$"];
out geom;
"""


def upit(tekst):
    for pokusaj in range(5):
        for s in SERVERI:
            r = subprocess.run(["curl", "-s", "--max-time", "320", "-A", "Merak-ceste/1.0", "--data-urlencode", "data@-", s],
                               input=tekst.encode(), capture_output=True)
            t = r.stdout.decode("utf-8", "replace")
            try:
                d = json.loads(t)
                if "remark" in d and "error" in d["remark"].lower():
                    raise ValueError(d["remark"][:80])   # prekinut upit — djelimični podaci NE valjaju
                return d["elements"]
            except Exception as e:
                print("  ", s.split("/")[2], str(e)[:60] or (t.strip().splitlines() or ["(nema odgovora)"])[0][:60],
                      file=sys.stderr, flush=True)
        time.sleep(60 * (pokusaj + 1))   # serveri znaju ograničiti poslije puno teških upita — sačekaj duže
    return None


def plocica(a, b, c, d, dubina=0):
    o = f"{a:.3f},{b:.3f},{c:.3f},{d:.3f}"
    f = os.path.join(KES, o + ".json")
    if os.path.exists(f):
        return json.load(open(f, encoding="utf-8"))
    el = upit(UPIT.format(o=o, v=VRSTE))
    if el is None:
        if dubina >= 3:
            raise RuntimeError(f"Pločica {o} ne prolazi")
        ma, mb = (a + c) / 2, (b + d) / 2
        el = []
        for x in (plocica(a, b, ma, mb, dubina + 1), plocica(a, mb, ma, d, dubina + 1),
                  plocica(ma, b, c, mb, dubina + 1), plocica(ma, mb, c, d, dubina + 1)):
            el += x
    else:
        print(o, len(el), file=sys.stderr, flush=True)
    json.dump(el, open(f, "w", encoding="utf-8"))
    return el


# ---------------------------------------------------------------- geometrija (lokalni metri)
def m(a, b):
    """(lat, lon) → (x, y) u metrima oko tačke a."""
    k = math.cos(math.radians(a[0]))
    return ((b[1] - a[1]) * 111195 * k, (b[0] - a[0]) * 111195)


def udalj(a, b):
    x, y = m(a, b); return math.hypot(x, y)


def smjer(a, b):
    x, y = m(a, b); return math.degrees(math.atan2(x, y)) % 360


def razlika(a, b):
    d = abs(a - b) % 360; return 360 - d if d > 180 else d


def projekcija(p, a, b):
    """Tačka p na duži ab: (udaljenost, t 0..1, tačka)."""
    bx, by = m(a, b); px, py = m(a, p)
    L = bx * bx + by * by
    t = 0.0 if L == 0 else max(0.0, min(1.0, (px * bx + py * by) / L))
    q = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
    return udalj(p, q), t, q


def pojednostavi(tacke, tol=3.0):
    """Douglas–Peucker u metrima."""
    if len(tacke) < 3:
        return tacke
    a, b = tacke[0], tacke[-1]
    najv, idx = 0, 0
    for i in range(1, len(tacke) - 1):
        d, _, _ = projekcija(tacke[i], a, b)
        if d > najv: najv, idx = d, i
    if najv <= tol:
        return [a, b]
    return pojednostavi(tacke[:idx + 1], tol)[:-1] + pojednostavi(tacke[idx:], tol)


# ---------------------------------------------------------------- mreža cesta
class Mreza:
    def __init__(self, el):
        self.putevi = {}
        self.na_cvoru = defaultdict(list)          # id čvora → [(way id, indeks)]
        self.mreza = defaultdict(list)             # ćelija 0,005° → [(way id, indeks segmenta)]
        for e in el:
            if e["type"] != "way" or "geometry" not in e or len(e.get("nodes", [])) < 2:
                continue
            if e["id"] in self.putevi:
                continue
            g = [(p["lat"], p["lon"]) for p in e["geometry"]]
            if len(g) != len(e["nodes"]):
                continue
            t = e.get("tags", {})
            ow = t.get("oneway", "")
            if ow in ("yes", "true", "1"): saobracaj = 1
            elif ow == "-1": saobracaj = -1
            elif ow != "no" and (t.get("highway") in ("motorway", "motorway_link") or t.get("junction") in ("roundabout", "circular")):
                saobracaj = 1
            else: saobracaj = 0                       # oba smjera
            self.putevi[e["id"]] = dict(n=e["nodes"], g=g, s=saobracaj,
                                        ime=t.get("ref") or t.get("name") or "")
            for i, c in enumerate(e["nodes"]):
                self.na_cvoru[c].append((e["id"], i))
            for i in range(len(g) - 1):
                for cel in {self.cel(g[i]), self.cel(g[i + 1])}:
                    self.mreza[cel].append((e["id"], i))

    @staticmethod
    def cel(p):
        return (int(math.floor(p[0] / 0.005)), int(math.floor(p[1] / 0.005)))

    def najbliza(self, p):
        """Najbliži segment ceste: (udaljenost, way, indeks, t, tačka)."""
        i, j = self.cel(p)
        naj = None
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for w, s in self.mreza.get((i + di, j + dj), ()):
                    g = self.putevi[w]["g"]
                    d, t, q = projekcija(p, g[s], g[s + 1])
                    if naj is None or d < naj[0]:
                        naj = (d, w, s, t, q)
        return naj

    def uzvodno(self, w, i, korak, start, ostalo):
        """
        Hodaj od tačke `start` (na wayu w, prema čvoru i) u smjeru `korak` (-1/+1 po indeksima) — to je SUPROTNO od
        saobraćaja, tj. prema autu koji dolazi. Vraća listu tačaka (bez starta) dok se ne pređe `ostalo` metara.
        """
        tacke, posjeceno = [], set()
        prethodna = start
        while ostalo > 0:
            if (w, i, korak) in posjeceno:
                break
            posjeceno.add((w, i, korak))
            put = self.putevi[w]
            g = put["g"]
            # po istom putu do kraja
            while 0 <= i < len(g) and ostalo > 0:
                d = udalj(prethodna, g[i])
                if d >= ostalo:
                    k = ostalo / d if d else 0
                    tacke.append((prethodna[0] + (g[i][0] - prethodna[0]) * k, prethodna[1] + (g[i][1] - prethodna[1]) * k))
                    return tacke
                ostalo -= d
                tacke.append(g[i]); prethodna = g[i]
                i += korak
            # kraj puta → nastavak na raskrsnici: ista cesta (ref/ime) ili najmanje skretanje
            cvor = put["n"][i - korak]
            if len(tacke) >= 2: dolazni = smjer(tacke[-2], tacke[-1])
            else: dolazni = smjer(start, tacke[-1]) if tacke else None
            najbolji = None
            for w2, j in self.na_cvoru[cvor]:
                if w2 == w:
                    continue
                p2 = self.putevi[w2]
                for k2 in (-1, 1):
                    nj = j + k2
                    if not (0 <= nj < len(p2["g"])):
                        continue
                    # hodamo k2 → saobraćaj teče -k2; jednosmjerna mora to dozvoliti
                    if p2["s"] != 0 and p2["s"] != -k2:
                        continue
                    ugao = 0 if dolazni is None else razlika(dolazni, smjer(p2["g"][j], p2["g"][nj]))
                    isto = bool(put["ime"]) and p2["ime"] == put["ime"]
                    if ugao > (70 if isto else 45):
                        continue
                    ocjena = ugao - (30 if isto else 0)
                    if najbolji is None or ocjena < najbolji[0]:
                        najbolji = (ocjena, w2, nj, k2)
            if najbolji is None:
                break
            _, w, i, korak = najbolji
            prethodna = tacke[-1] if tacke else start
        return tacke


def putevi_za(mr, lat, lon):
    """Putevi DO radara (za svaki dozvoljeni smjer vožnje): lista lista tačaka, prva = radar na cesti."""
    naj = mr.najbliza((lat, lon))
    if naj is None or naj[0] > NA_CESTI:
        return []
    _, w, s, _, q = naj
    put = mr.putevi[w]
    rezultat = []
    # saobraćaj +1 (rastući indeksi) dolazi od manjih indeksa → hodamo -1 od čvora s; saobraćaj -1 → hodamo +1 od s+1
    for saobracaj, korak, i in ((1, -1, s), (-1, 1, s + 1)):
        if put["s"] != 0 and put["s"] != saobracaj:
            continue
        t = mr.uzvodno(w, i, korak, q, DUZINA)
        if t:
            rezultat.append(pojednostavi([q] + t))
    return rezultat


def kodiraj(lat, lon, tacke):
    out, pl, po = [], round(lat * 1e5), round(lon * 1e5)
    for a, b in tacke:
        x, y = round(a * 1e5), round(b * 1e5)
        out += [str(x - pl), str(y - po)]
        pl, po = x, y
    return ",".join(out)


def main():
    os.makedirs(KES, exist_ok=True)
    evropa = len(sys.argv) > 1 and sys.argv[1] == "evropa"
    redovi = open(CSV, encoding="utf-8").read().splitlines()
    zaglavlje = [r for r in redovi if r.startswith("#")]
    radari = [r.split(";") for r in redovi if r and not r.startswith("#")]
    J, Z, S, I = EXYU if not evropa else (34, -25, 72, 45)
    # pločice 1° × 1° samo gdje ima radara
    ima = {(math.floor(float(r[1])), math.floor(float(r[2]))) for r in radari if J <= float(r[1]) < S and Z <= float(r[2]) < I}
    plocice = sorted(ima) if evropa else [p for p in EXYU_PLOCICE if p in ima]
    print(f"{len(plocice)} pločica", file=sys.stderr)
    imaju, ukupno = 0, 0
    po_plocici = defaultdict(list)
    for r in radari:
        po_plocici[(math.floor(float(r[1])), math.floor(float(r[2])))].append(r)
    preskocene = []
    for n, (a, b) in enumerate(plocice, 1):
        try:
            el = plocica(a - 0.01, b - 0.01, a + 1.01, b + 1.01)
        except RuntimeError:
            preskocene.append((a, b)); continue
        print(f"[{n}/{len(plocice)}] {a},{b} gotova", file=sys.stderr, flush=True)
        mr = Mreza(el)
        for r in po_plocici[(a, b)]:
            while len(r) < 7: r.append("")
            ukupno += 1
            p = putevi_za(mr, float(r[1]), float(r[2]))
            r[6] = "|".join(kodiraj(float(r[1]), float(r[2]), t) for t in p)
            if r[6]: imaju += 1
    with open(CSV, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(zaglavlje) + "\n")
        for r in radari:
            while r and r[-1] == "" and len(r) > 4: r.pop()      # bez praznih polja na kraju
            f.write(";".join(r) + "\n")
    print(f"put do radara: {imaju} od {ukupno} radara u području ({os.path.getsize(CSV) // 1024} KB)")
    if preskocene:
        print(f"PRESKOČENE pločice (server): {preskocene} — pokrenite ponovo kasnije")


if __name__ == "__main__":
    main()
