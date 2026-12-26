# Merak — obnavljanje baze radara iz OpenStreetMap-a (© OpenStreetMap saradnici, ODbL).
# Pokreće ga GitHub jednom sedmično; ako ne stigne, nastavi sljedeće noći (.github/workflows/radari.yml); ručno: python alati/obnovi.py
#
# 1) preuzme radare cijele Evrope (radari.py)
# 2) putevi do kamera (Ex-YU) ostaju iz stare baze; samo novi i pomjereni radari dobiju nove (ceste.py)
# 3) ako je baza nepotpuna — NIŠTA se ne mijenja i posao završi greškom (stara baza ostaje)
# 4) upiše radari/radari.csv i datum u radari/baza.json (Merak preuzme bazu kad je datum noviji)
import glob, json, math, os, sys, time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ceste, radari

CSV = ceste.CSV
BAZA = os.path.join(os.path.dirname(CSV), "baza.json")
NAJVISE_PUTEVA = 300        # novih puteva po obnavljanju (ostali dođu na red sljedeći put)


def exyu(r):
    return (math.floor(float(r[1])), math.floor(float(r[2]))) in ceste.EXYU_PLOCICE


def kljuc(r):
    return r[0], r[1], r[2]


def provjeri(stari, novi):
    """Razlog zbog kojeg se nova baza NE smije objaviti, ili None."""
    a, b = Counter(r[0] for r in stari), Counter(r[0] for r in novi)
    for v, najmanje in (("B", 0.95), ("S", 0.9), ("P", 0.9)):
        if b[v] < a[v] * najmanje:
            return f"premalo radara vrste {v}: {b[v]}, a bilo je {a[v]}"
    if len(novi) > len(stari) * 1.5:
        return f"previše radara: {len(novi)}, a bilo je {len(stari)}"
    x, y = sum(map(exyu, stari)), sum(map(exyu, novi))
    if y < x * 0.95:
        return f"premalo radara u Ex-YU: {y}, a bilo je {x}"
    mjesta = {(r[1], r[2]) for r in novi}
    for lat, lon in radari.ISPRAVKE.values():
        if (f"{lat:.6f}", f"{lon:.6f}") in {(s[1], s[2]) for s in stari} and (f"{lat:.6f}", f"{lon:.6f}") not in mjesta:
            return f"nema ispravljene kamere {lat}, {lon}"
    return None


def spoji(stari, novi):
    """Prenesi puteve do kamera iz stare baze (isti radar na istom mjestu)."""
    putevi = {kljuc(r): r[6] for r in stari if len(r) > 6 and r[6]}
    for r in novi:
        if kljuc(r) in putevi:
            while len(r) < 7: r.append("")
            r[6] = putevi[kljuc(r)]


def dopuni(novi):
    bez = [r for r in novi if exyu(r) and len(r) < 7]
    print(f"bez puta u Ex-YU: {len(bez)}", flush=True)
    dobili = greske = 0
    for r in bez[:NAJVISE_PUTEVA]:
        lat, lon = float(r[1]), float(r[2])
        el = radari.upit(f'[out:json][timeout:60];way(around:850,{lat},{lon})[highway~"^({ceste.VRSTE})(_link)?$"];out geom;')
        if el is None:
            greske += 1
            if greske >= 5: break           # server ne radi — radar bez puta upozorava po smjeru vožnje
            continue
        p = ceste.putevi_za(ceste.Mreza(el), lat, lon)
        if p:
            while len(r) < 7: r.append("")
            r[6] = "|".join(ceste.kodiraj(lat, lon, t) for t in p)
            dobili += 1
        time.sleep(1)
    print(f"novih puteva: {dobili}", flush=True)


def novi_datum(stari, danas):
    """Uvijek veći od starog (poredi se kao tekst); drugo obnavljanje istog dana → 2026-12-26.2"""
    if danas > stari: return danas
    dan, _, n = stari.partition(".")
    return f"{dan}.{int(n or 1) + 1}"


def citaj(tekst):
    return [r.split(";") for r in tekst.splitlines() if r and not r.startswith("#")]


def zavrsi():
    """Baza je gotova: obriši sačuvane pločice, da sljedeće obnavljanje preuzme svježe podatke."""
    for f in glob.glob(os.path.join(radari.KES, "*.json")): os.remove(f)


def main():
    sada = json.load(open(BAZA, encoding="utf-8"))
    if os.environ.get("MERAK_REDOVNO") and "radara" in sada and \
            sada["datum"][:10] > time.strftime("%Y-%m-%d", time.gmtime(time.time() - 5 * 86400)):
        print("Baza je već obnovljena ove sedmice."); return
    stari_tekst = open(CSV, encoding="utf-8").read()
    stari = citaj(stari_tekst)
    novi = [r.split(";") for r in radari.redovi_baze()]
    razlog = provjeri(stari, novi)
    if razlog:
        sys.exit(f"Baza NIJE objavljena — {razlog}")
    spoji(stari, novi)
    dopuni(novi)
    novi.sort()
    if sorted(";".join(r) for r in novi) == sorted(";".join(r) for r in stari):
        print("Nema promjena."); zavrsi(); return
    a, b = {kljuc(r) for r in stari}, {kljuc(r) for r in novi}
    baza = json.load(open(BAZA, encoding="utf-8"))
    baza["datum"] = novi_datum(baza["datum"], time.strftime("%Y-%m-%d"))
    baza["radara"] = len(novi); baza["novih"] = len(b - a); baza["uklonjenih"] = len(a - b)
    with open(CSV, "w", encoding="utf-8", newline="\n") as f:
        f.write(f"# Merak radari · OpenStreetMap (ODbL) · {baza['datum']}\n")
        f.writelines(";".join(r) + "\n" for r in novi)
    with open(BAZA, "w", encoding="utf-8", newline="\n") as f:
        json.dump(baza, f, ensure_ascii=False, indent=1)
    zavrsi()
    print(f"{baza['datum']}: {len(novi)} radara, novih {len(b - a)}, uklonjenih {len(a - b)}", Counter(r[0] for r in novi))


if __name__ == "__main__":
    main()
