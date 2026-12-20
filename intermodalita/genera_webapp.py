"""Prepara webapp/intermodale.js: treni dentro il comune di Bari e postazioni del bike sharing,
per il calcolatore di percorsi (si usano solo se l'utente attiva "Includi treni e bici").

Treni: ogni corsa è ridotta alle sole fermate nel comune; le corse con la stessa sequenza di fermate
(e gli stessi divieti di salita o discesa) formano una "variante", con i passaggi di un feriale, di un
sabato e di un festivo e i tempi di percorrenza mediani fra fermate consecutive. FSE dà solo partenza
e arrivo al capolinea di Bari: gli orari alle altre fermate sono stimati dalla distanza.
La geometria dei tratti segue i binari di OpenStreetMap (sorgenti/ferrovie_osm.json), o la linea
retta se mancano.

Uso: python intermodalita/genera_webapp.py   (dopo scarica.py)
"""
import collections
import csv
import datetime as dt
import heapq
import json
import statistics

from comune import QUI, SORGENTI, confine_bari, dentro_bari, distanza_m

USCITA = QUI.parent / "webapp" / "intermodale.js"
# giorni tipo (feriale, sabato, festivo): fuori dalle feste; per gli orari che scadono il 31/12
# (FAL, FSE) si ripiega sulla settimana prima di Natale
GIORNI = {"f": dt.date(2027, 1, 12), "s": dt.date(2027, 1, 16), "d": dt.date(2027, 1, 17)}
GIORNI_RISERVA = {"f": dt.date(2026, 12, 22), "s": dt.date(2026, 12, 19), "d": dt.date(2026, 12, 20)}
DATE_USATE = collections.defaultdict(dict)   # operatore -> {giorno tipo: data}


def giorno_per(op, g, inizio, fine):
    giorno = GIORNI[g] if inizio <= GIORNI[g] <= fine else GIORNI_RISERVA[g]
    DATE_USATE[op][g] = giorno.isoformat()
    return giorno
OPERATORI = {
    "TI": {"nome": "Trenitalia", "colore": "#8c1d2c"},
    "FNB": {"nome": "Ferrotramviaria", "colore": "#1d4f91"},
    "FAL": {"nome": "Ferrovie Appulo Lucane", "colore": "#2f6b2f"},
    "FSE": {"nome": "Ferrovie del Sud Est", "colore": "#9a5a00"},
}
NOMI = {  # nomi delle fonti -> nomi leggibili
    "Bari": "Bari Centrale", "BARI CENTRALE (FC)": "Bari Centrale", "MARCONI": "Bari Marconi",
    "BARI S.SPIRITO": "Bari Santo Spirito", "Villaggio Lav.": "Bari Villaggio del Lavoratore",
    "LOSETO": "Bari Loseto", "MUNGIVACCA": "Bari Mungivacca", "BARI CEGLIE-CARBONARA": "Bari Ceglie-Carbonara",
    "Europa": "Bari Europa", "Aeroporto": "Aeroporto di Bari", "Palese": "Bari Palese", "Macchie": "Bari Macchie",
}
# FSE: fermate nel comune, dal capolinea di Bari verso l'esterno
FSE_FERMATE = {
    "Linea 1": ["BARI CENTRALE (FC)", "BARI SUD EST", "MUNGIVACCA"],
    "Linea 1bis": ["BARI CENTRALE (FC)", "BARI SUD EST", "MUNGIVACCA", "BARI CEGLIE-CARBONARA", "BARI LA FITTA"],
}
FSE_FERMATE["Linea 1bis+1"] = FSE_FERMATE["Linea 1bis"]
FSE_CAPOLINEA = {"BARI CENTRO": "BARI CENTRALE (FC)", "BARI SUD EST": "BARI SUD EST"}
FSE_VEL = 750      # m/min (45 km/h) per stimare i tempi fra le fermate FSE
FSE_SOSTA = 1      # min


def bello(nome):
    if nome in NOMI:
        return NOMI[nome]
    if nome.isupper():
        nome = " ".join(w.lower() if w in ("DI", "A") else w.capitalize() for w in nome.split())
    return nome.replace("S.severo", "San Severo")


# ---------- corse ----------
def corse_json(op, anelli, viste):
    """Per ogni giorno: tratti di corsa dentro Bari come liste di (stop_id, arrivo, flag)."""
    t = json.loads((SORGENTI / f"treni-{op}.json").read_text())
    d0 = dt.date.fromisoformat(t["validoDal"])
    d1 = dt.date.fromisoformat(t["validoAl"])
    fermate = t["fermate"]
    in_bari = [dentro_bari(f[3], f[2], anelli) for f in fermate]
    for f, dentro in zip(fermate, in_bari):
        if dentro:
            viste[f[0]] = (bello(f[1]), f[2], f[3], op)
    for g in GIORNI:
        k = (giorno_per(op, g, d0, d1) - d0).days
        for _num, _nome, cat, _tipo, passaggi, cal in t["corse"]:
            bits = t["calendari"][cal]
            if cat == "BUS" or k < 0 or k >= len(bits) or bits[k] != "1":
                continue
            capolinea = bello(fermate[passaggi[-1][0]][1])
            pezzo = []
            for p in passaggi + [None]:
                if p is not None and in_bari[p[0]]:
                    flag = p[3] if len(p) > 3 else 0
                    pezzo.append((fermate[p[0]][0], p[1], flag))
                    continue
                if len(pezzo) >= 2:
                    yield g, pezzo, capolinea
                pezzo = []


def corse_fse(stazioni_fse, viste):
    def data_excel(v):
        return dt.date(1899, 12, 30) + dt.timedelta(days=int(v))

    def minuti(v):
        return None if "n.d" in v else round(float(v.replace(",", ".")) * 1440)

    for nome, (lat, lon) in stazioni_fse.items():
        viste["fse:" + nome] = (bello(nome), lat, lon, "FSE")
    righe = list(csv.DictReader(open(SORGENTI / "fse_2026.csv", encoding="utf-8", errors="replace")))
    inizio = min(data_excel(r["inizio_validita"]) for r in righe)
    fine = max(data_excel(r["fine_validita"]) for r in righe)
    for g in GIORNI:
        giorno = giorno_per("FSE", g, inizio, fine)
        tipo = "festivo" if giorno.weekday() == 6 else "feriale"
        visti = set()
        for r in righe:
            linea = r["linea"].strip()
            if linea not in FSE_FERMATE or r["periodicita"].strip().lower() != tipo:
                continue
            if not data_excel(r["inizio_validita"]) <= giorno <= data_excel(r["fine_validita"]):
                continue
            da, a = r["partenza"].strip(), r["arrivo"].strip()
            if (da not in FSE_CAPOLINEA and a not in FSE_CAPOLINEA) or (r["numero_treno"], da) in visti:
                continue
            visti.add((r["numero_treno"], da))
            uscita = da in FSE_CAPOLINEA
            seq = FSE_FERMATE[linea]
            seq = seq[seq.index(FSE_CAPOLINEA[da if uscita else a]):]
            m0 = minuti(r["ora_part"] if uscita else r["ora_arr"])
            if m0 is None:
                continue
            tempi = [0]
            for x, y in zip(seq, seq[1:]):
                (la1, lo1), (la2, lo2) = stazioni_fse[x], stazioni_fse[y]
                tempi.append(tempi[-1] + max(2, round(distanza_m(la1, lo1, la2, lo2) * 1.15 / FSE_VEL + FSE_SOSTA)))
            if uscita:
                pezzo = [("fse:" + s, m0 + t, 0) for s, t in zip(seq, tempi)]
                capolinea = bello(a)
            else:
                pezzo = [("fse:" + s, m0 - t, 0) for s, t in zip(seq, tempi)][::-1]
                capolinea = "Bari Centrale" if a == "BARI CENTRO" else bello(a)
            yield g, pezzo, capolinea


# ---------- binari ----------
class Binari:
    """Grafo dei binari OSM per disegnare i tratti fra due stazioni."""

    def __init__(self):
        self.ok = (SORGENTI / "ferrovie_osm.json").exists()
        if not self.ok:
            print("attenzione: manca sorgenti/ferrovie_osm.json, i tratti in treno saranno linee rette")
            return
        self.pos, self.adj, self.scartamento = {}, collections.defaultdict(list), {}
        for w in json.loads((SORGENTI / "ferrovie_osm.json").read_text())["elements"]:
            ridotto = w.get("tags", {}).get("gauge") == "950"   # FAL: scartamento ridotto
            for nid, g in zip(w["nodes"], w["geometry"]):
                self.pos[nid] = (g["lat"], g["lon"])
                self.scartamento[nid] = self.scartamento.get(nid, False) or ridotto
            for a, b in zip(w["nodes"], w["nodes"][1:]):
                d = distanza_m(*self.pos[a], *self.pos[b])
                self.adj[a].append((b, d))
                self.adj[b].append((a, d))
        # binari spezzati (scambi e raccordi di servizio non scaricati): si uniscono le estremità
        # di ogni binario ai nodi vicini con lo stesso scartamento
        self.griglia = collections.defaultdict(list)
        for n, (la, lo) in self.pos.items():
            self.griglia[(round(la, 3), round(lo, 3))].append(n)
        for w in json.loads((SORGENTI / "ferrovie_osm.json").read_text())["elements"]:
            for estremo in (w["nodes"][0], w["nodes"][-1]):
                for n, d in self.vicini(*self.pos[estremo], self.scartamento[estremo], 30):
                    if n != estremo and all(v != n for v, _ in self.adj[estremo]):
                        self.adj[estremo].append((n, d))
                        self.adj[n].append((estremo, d))
        self.cache = {}
        self.sui_binari = self.rette = 0

    def vicini(self, lat, lon, ridotto, raggio):
        """Nodi dello stesso scartamento entro `raggio` metri, con la distanza."""
        ci, cj = round(lat, 3), round(lon, 3)
        passi = int(raggio / 80) + 1
        for di in range(-passi, passi + 1):
            for dj in range(-passi, passi + 1):
                for n in self.griglia.get((round(ci + di / 1000, 3), round(cj + dj / 1000, 3)), []):
                    if self.scartamento[n] == ridotto:
                        d = distanza_m(lat, lon, *self.pos[n])
                        if d <= raggio:
                            yield n, d

    def tratto(self, a, b, ridotto):
        """Polilinea [lat, lon] fra due stazioni lungo i binari (o retta se non c'è un cammino sensato).

        Partenza e arrivo sono tutti i nodi entro 200 m dalle stazioni: vicino alle stazioni corrono
        spesso più linee parallele, e il solo nodo più vicino può stare su quella sbagliata.
        """
        chiave = (a, b, ridotto)
        if chiave in self.cache:
            return self.cache[chiave]
        retta = [list(a), list(b)]
        geo = retta
        if self.ok:
            arrivi = dict(self.vicini(*b, ridotto, 200))
            dist, prec, coda = {}, {}, []
            for n, d in self.vicini(*a, ridotto, 200):
                dist[n] = d
                heapq.heappush(coda, (d, n))
            limite = 1.5 * distanza_m(*a, *b) + 400
            fine = None
            while coda:
                d, u = heapq.heappop(coda)
                if d > dist[u]:
                    continue
                if d > limite:
                    break
                if u in arrivi:
                    fine = u
                    break
                for v, w in self.adj[u]:
                    if d + w < dist.get(v, float("inf")):
                        dist[v], prec[v] = d + w, u
                        heapq.heappush(coda, (d + w, v))
            if fine is not None and dist[fine] + arrivi[fine] <= limite:
                cammino = [fine]
                while cammino[-1] in prec:
                    cammino.append(prec[cammino[-1]])
                geo = [list(a)] + [list(self.pos[n]) for n in reversed(cammino)] + [list(b)]
        if geo is retta:
            self.rette += 1
        else:
            self.sui_binari += 1
        geo = semplifica(geo)
        self.cache[chiave] = geo
        return geo


def semplifica(punti, passo=20):
    out = [punti[0]]
    for p in punti[1:-1]:
        if distanza_m(*out[-1], *p) >= passo:
            out.append(p)
    out.append(punti[-1])
    return [[round(la, 5), round(lo, 5)] for la, lo in out]


# ---------- varianti ----------
def main():
    anelli = confine_bari()
    stazioni_json = json.loads((SORGENTI / "stazioni.json").read_text())["stazioni"]
    stazioni_fse = {s["nome"]: (s["lat"], s["lon"]) for s in stazioni_json if s["rete"] == "fse"}
    stazioni_fse = {n: stazioni_fse[n] for n in {x for v in FSE_FERMATE.values() for x in v}}

    viste = {}       # stop_id -> (nome, lat, lon, operatore)
    varianti = {}    # (op, sequenza di (stop_id, flag)) -> dati
    sorgenti = [(op, corse_json(op, anelli, viste)) for op in ("TI", "FNB", "FAL")]
    sorgenti.append(("FSE", corse_fse(stazioni_fse, viste)))
    for op, corse in sorgenti:
        for g, pezzo, capolinea in corse:
            chiave = (op, tuple((s, f) for s, _, f in pezzo))
            v = varianti.setdefault(chiave, {"passaggi": {x: [] for x in GIORNI}, "corse": [],
                                             "capolinea": collections.Counter()})
            tempi = [m for _, m, _ in pezzo]
            v["passaggi"][g].append(tempi)
            v["corse"].append(tempi)
            v["capolinea"][capolinea] += 1

    usate = sorted({s for (_, seq) in varianti for s, _ in seq})
    indice = {s: i for i, s in enumerate(usate)}
    binari = Binari()
    treni = []
    for (op, seq), v in sorted(varianti.items(), key=lambda kv: (kv[0][0], -len(kv[1]["corse"]))):
        ridotto = op == "FAL"
        tratte = []
        for i in range(len(seq) - 1):
            dur = statistics.median(c[i + 1] - c[i] for c in v["corse"])
            a, b = viste[seq[i][0]], viste[seq[i + 1][0]]
            tratte.append({"min": round(max(dur, 0.5), 1), "g": binari.tratto(a[1:3], b[1:3], ridotto)})
        passaggi = {g: [sorted(c[i] for c in v["passaggi"][g]) for i in range(len(seq))] for g in GIORNI}
        treni.append({
            "op": op, "verso": v["capolinea"].most_common(1)[0][0],
            "fermate": [indice[s] for s, _ in seq],
            "sale": [int(not f & 2) for _, f in seq], "scende": [int(not f & 1) for _, f in seq],
            "tratte": tratte, "passaggi": passaggi, **({"stimato": 1} if op == "FSE" else {}),
        })

    bici = list(csv.DictReader(open(QUI / "bike_sharing_vaimoo.csv", encoding="utf-8")))
    dati = {
        "giorni": DATE_USATE,
        "operatori": OPERATORI,
        "stazioni": [{"nome": viste[s][0], "pos": [viste[s][1], viste[s][2]], "op": viste[s][3]} for s in usate],
        "treni": treni,
        "bici": [{"nome": b["nome"], "pos": [float(b["lat"]), float(b["lon"])]} for b in bici],
    }
    USCITA.write_text("const INTERMODALE=" + json.dumps(dati, ensure_ascii=False, separators=(",", ":")) + ";\n")
    conta = collections.Counter(t["op"] for t in treni)
    print(f"{USCITA.name}: {len(usate)} stazioni, {len(treni)} varianti di treno {dict(conta)}, "
          f"{len(bici)} postazioni bici, {USCITA.stat().st_size / 1024:.0f} kB")
    print(f"tratti sui binari OSM: {binari.sui_binari}, in linea retta: {binari.rette}")
    print("date usate:", json.dumps(DATE_USATE))


if __name__ == "__main__":
    main()
