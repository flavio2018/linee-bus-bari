"""Costruisce la rete per il calcolatore di percorsi (webapp/rete.js) da linee_bari.geojson.

Per ogni linea produce la sequenza ordinata di fermate e, per ogni tratta fra due
fermate consecutive, la distanza lungo il percorso e la polilinea da disegnare.
Le fermate di linee diverse vicine fra loro (< RAGGIO_NODO m) diventano un'unica
fermata fisica, a cui si dà il nome della strada OSM più vicina.

Non ci sono orari: i tempi li stima la webapp da distanze e velocità medie.
"""
import heapq
import json
from collections import defaultdict

import numpy as np
from pyproj import Transformer
from scipy.spatial import cKDTree

from config import GEOJSON, OSM_DIR, ROOT

USCITA = ROOT / "webapp" / "rete.js"
RAGGIO_NODO = 30        # m: fermate di linee diverse entro questo raggio = stessa fermata
RAGGIO_COPPIA_BRT = 45  # m: le fermate BRT sono a coppie sui due lati della strada
PONTE_MAX = 80          # m: buchi fra tratti di percorso colmati automaticamente
PASSO = 10              # m: densificazione dei percorsi

a_utm = Transformer.from_crs(4326, 32633, always_xy=True).transform
a_wgs = Transformer.from_crs(32633, 4326, always_xy=True).transform


def utm(coords):
    c = np.asarray(coords, float)
    x, y = a_utm(c[:, 0], c[:, 1])
    return np.column_stack([x, y])


def wgs(pts):
    lon, lat = a_wgs(pts[:, 0], pts[:, 1])
    return [[round(la, 6), round(lo, 6)] for lo, la in zip(lon, lat)]


def densifica(pts):
    out = [pts[:1]]
    for a, b in zip(pts[:-1], pts[1:]):
        n = max(1, int(np.hypot(*(b - a)) / PASSO))
        out.append(a + np.linspace(0, 1, n + 1)[1:, None] * (b - a))
    return np.vstack(out)


class GrafoPercorso:
    """Grafo non orientato dei vertici di un percorso (tratti MultiLineString non ordinati)."""

    def __init__(self, parti):
        parti = [densifica(utm(p)) for p in parti if len(p) > 1]
        self.P = np.vstack(parti)
        self.adj = defaultdict(list)
        off, estremi = 0, []
        for p in parti:
            for i in range(len(p) - 1):
                self._arco(off + i, off + i + 1)
            estremi.append((off, off + len(p) - 1, off, off + len(p)))
            off += len(p)
        albero = cKDTree(self.P)
        # i tratti si toccano agli estremi o li si collega al vertice più vicino di un altro tratto
        for a, b, lo, hi in estremi:
            for e in (a, b):
                for j in albero.query_ball_point(self.P[e], PONTE_MAX):
                    if not lo <= j < hi:
                        self._arco(e, j)
        self.albero = albero

    def _arco(self, i, j):
        d = float(np.hypot(*(self.P[i] - self.P[j])))
        self.adj[i].append((j, d))
        self.adj[j].append((i, d))

    def cammino(self, s, t):
        """Dijkstra fra due vertici: (lunghezza, lista vertici) o (None, None)."""
        dist, prec, coda = {s: 0.0}, {}, [(0.0, s)]
        while coda:
            d, u = heapq.heappop(coda)
            if u == t:
                break
            if d > dist[u]:
                continue
            for v, w in self.adj[u]:
                nd = d + w
                if nd < dist.get(v, 1e18):
                    dist[v], prec[v] = nd, u
                    heapq.heappush(coda, (nd, v))
        if t not in dist:
            return None, None
        seq = [t]
        while seq[-1] != s:
            seq.append(prec[seq[-1]])
        return dist[t], seq[::-1]


def ordina_percorso(pts):
    """Ordine di visita di punti sparsi: vicino più vicino da ogni partenza + 2-opt, cammino aperto."""
    n = len(pts)
    D = np.hypot(*(pts[:, None] - pts[None]).transpose(2, 0, 1))

    def costo(o):
        return sum(D[o[i], o[i + 1]] for i in range(n - 1))

    migliore = None
    for s in range(n):
        o, liberi = [s], set(range(n)) - {s}
        while liberi:
            k = min(liberi, key=lambda j: D[o[-1], j])
            o.append(k)
            liberi.remove(k)
        migliorato = True
        while migliorato:
            migliorato = False
            for i in range(0, n - 2):
                for j in range(i + 2, n):
                    a, b = o[i], o[i + 1]
                    c = o[j]
                    d_ = o[j + 1] if j + 1 < n else None
                    prima = D[a, b] + (D[c, d_] if d_ is not None else 0)
                    dopo = D[a, c] + (D[b, d_] if d_ is not None else 0)
                    if dopo < prima - 1e-6:
                        o[i + 1:j + 1] = o[i + 1:j + 1][::-1]
                        migliorato = True
        if migliore is None or costo(o) < costo(migliore):
            migliore = o
    return migliore


def cluster(pts, raggio):
    """Union-find dei punti entro `raggio`: restituisce l'etichetta di gruppo di ogni punto."""
    padre = list(range(len(pts)))

    def radice(i):
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    for i, j in cKDTree(pts).query_pairs(raggio):
        padre[radice(i)] = radice(j)
    etichette, out = {}, []
    for i in range(len(pts)):
        out.append(etichette.setdefault(radice(i), len(etichette)))
    return np.array(out)


def nomi_strade():
    """Albero dei punti delle strade OSM con nome."""
    pts, nomi = [], []
    for f in sorted(OSM_DIR.glob("*.json")):
        for el in json.loads(f.read_text())["elements"]:
            tag = el.get("tags", {})
            nome = tag.get("name") or tag.get("ref")
            if el.get("type") != "way" or not nome or "geometry" not in el:
                continue
            g = densifica(utm([[p["lon"], p["lat"]] for p in el["geometry"]]))
            pts.append(g)
            nomi += [nome] * len(g)
    return cKDTree(np.vstack(pts)), nomi


def main():
    dati = json.loads(GEOJSON.read_text())
    percorsi = {f["properties"]["id"]: f for f in dati["features"] if f["properties"]["kind"] == "percorso"}
    fermate = defaultdict(list)
    for f in dati["features"]:
        if f["properties"]["kind"] == "fermata":
            fermate[f["properties"]["id"]].append(f)

    # 1. sequenza di fermate (in UTM) per ogni linea
    sequenze = {}
    for lid, f in percorsi.items():
        P = utm([s["geometry"]["coordinates"] for s in fermate[lid]])
        if f["properties"]["tipo"] == "BRT":
            # coppie di fermate sui due lati della strada -> una per coppia, poi ordine geometrico
            et = cluster(P, RAGGIO_COPPIA_BRT)
            P = np.array([P[et == k].mean(0) for k in range(et.max() + 1)])
            P = P[ordina_percorso(P)]
        sequenze[lid] = P

    # 2. fermate fisiche condivise fra linee
    tutte = np.vstack(list(sequenze.values()))
    et = cluster(tutte, RAGGIO_NODO)
    centri = np.array([tutte[et == k].mean(0) for k in range(et.max() + 1)])
    albero_s, nomi = nomi_strade()
    d, idx = albero_s.query(centri)
    nome_fermata = [nomi[i] if dd < 60 else f"nei pressi di {nomi[i]}" if dd < 400 else "fermata senza nome"
                    for dd, i in zip(d, idx)]

    # 3. tratte lungo il percorso
    linee, pos, diagnosi = [], 0, []
    for lid, f in percorsi.items():
        p = f["properties"]
        P = sequenze[lid]
        nodi = [int(x) for x in et[pos:pos + len(P)]]
        pos += len(P)
        g = GrafoPercorso(f["geometry"]["coordinates"])
        _, vert = g.albero.query(P)
        tratte, approx = [], 0
        for i in range(len(P) - 1):
            retta = float(np.hypot(*(P[i + 1] - P[i])))
            lung, seq = g.cammino(int(vert[i]), int(vert[i + 1]))
            if lung is None or lung > 3 * retta + 300 or lung < 0.8 * retta:
                lung, geo = retta * 1.3, np.array([P[i], P[i + 1]])
                approx += 1
            else:
                geo = np.vstack([P[i], g.P[seq][::3], g.P[seq[-1]], P[i + 1]])
            tratte.append({"m": round(lung), "g": wgs(geo)})
        circolare = p["direzione"] == "circolare"
        bidirezionale = p["tipo"] == "BRT"
        tot = sum(t["m"] for t in tratte) / 1000
        diagnosi.append((lid, len(P), round(tot, 1), p["lunghezza_km"], approx))
        linee.append({
            "id": lid, "linea": p["linea"], "dir": p["direzione"], "tipo": p["tipo"],
            "colore": p["colore"], "descr": p["descrizione"],
            "circolare": circolare, "bidir": bidirezionale,
            "fermate": nodi, "tratte": tratte,
            "geo": [[[round(y, 6), round(x, 6)] for x, y in parte] for parte in f["geometry"]["coordinates"]],
        })

    rete = {
        "fermate": [{"nome": n, "pos": c} for n, c in zip(nome_fermata, wgs(centri))],
        "linee": linee,
    }
    USCITA.parent.mkdir(exist_ok=True)
    USCITA.write_text("const RETE=" + json.dumps(rete, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print(f"{len(centri)} fermate fisiche, {len(linee)} linee -> {USCITA.relative_to(ROOT)} "
          f"({USCITA.stat().st_size / 1e6:.1f} MB)")
    print("linea, fermate, km tratte, km percorso, tratte approssimate")
    for r in diagnosi:
        print(*r, sep="\t")


if __name__ == "__main__":
    main()
