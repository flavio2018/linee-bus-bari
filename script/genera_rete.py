"""Costruisce la rete per il calcolatore di percorsi (webapp/rete.js) da linee_bari.geojson.

Per ogni linea produce la sequenza ordinata di fermate e, per ogni tratta fra due
fermate consecutive, la distanza lungo il percorso e la polilinea da disegnare.
Le fermate di linee diverse vicine fra loro (< RAGGIO_NODO m) diventano un'unica
fermata fisica, a cui si dà il nome della strada OSM più vicina.

Esporta anche il grafo delle strade percorribili a piedi (webapp/pedoni.js), su cui
la webapp calcola i tratti a piedi.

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
USCITA_PEDONI = ROOT / "webapp" / "pedoni.js"
RAGGIO_NODO = 30        # m: fermate di linee diverse entro questo raggio = stessa fermata
RAGGIO_COPPIA_BRT = 45  # m: fermate BRT gemelle, una per lato della strada
GIRO_CHIUSO = 200       # m: un giro BRT deve finire entro questa distanza dall'inizio
TRATTINO = 40           # m: gruppo di pezzi attaccati più corto di così = trattino di un tratteggio
FUORI_PERCORSO = 50     # m: fermata più lontana di così dal percorso (es. su un tratteggio) = esclusa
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


def lunghezza(u):
    return float(np.hypot(*np.diff(u, axis=0).T).sum())


def senza_tratteggi(parti):
    """Toglie dal percorso i tratti tratteggiati, cioè i prolungamenti in progetto non ancora
    in servizio (es. la BLU verso il parcheggio di Lamasinata).

    Nel PDF ogni trattino è un pezzo a sé (o due attaccati, agli angoli): un gruppo di pezzi
    che si toccano lungo pochi metri, con altri trattini vicini. Le linee continue sono
    gruppi lunghi centinaia di metri. Restituisce i pezzi rimasti e quanti trattini ha tolto.
    """
    parti = [q for q in parti if len(q) > 1]
    U = [utm(q) for q in parti]
    E = np.vstack([u[[0, -1]] for u in U])
    di = np.repeat(np.arange(len(U)), 2)
    gruppo = cluster(E, 2)                         # estremi che coincidono
    unito = list(range(len(U)))                    # union-find dei pezzi attaccati

    def radice(i):
        while unito[i] != i:
            i = unito[i]
        return i

    for g in range(gruppo.max() + 1):
        pezzi = di[gruppo == g]
        for j in pezzi[1:]:
            unito[radice(j)] = radice(pezzi[0])
    comp = np.array([radice(i) for i in range(len(U))])
    lung = defaultdict(float)
    for i, u in enumerate(U):
        lung[comp[i]] += lunghezza(u)
    corto = np.array([lung[c] < TRATTINO for c in comp])
    albero = cKDTree(E)
    trattino = corto.copy()
    for i in np.flatnonzero(corto):
        vicini = {di[j] for e in (2 * i, 2 * i + 1) for j in albero.query_ball_point(E[e], TRATTINO)}
        trattino[i] = any(corto[j] and comp[j] != comp[i] for j in vicini)
    return [q for q, t in zip(parti, trattino) if not t], int(trattino.sum())


def catena(parti):
    """Concatena i tratti di un percorso BRT in un unico giro orientato.

    Nel PDF il giro (A > B > A) è disegnato nel senso di marcia e i tratti sono quasi
    sempre già in sequenza: si parte dal primo e si prende il tratto seguente nel file se
    attacca, altrimenti quello che comincia (o, rovesciato, finisce) più vicino. I buchi, come i
    tratteggi, si colmano in linea retta.
    """
    parti = [utm(p) for p in parti if len(p) > 1]
    giro, liberi = [parti[0]], set(range(1, len(parti)))
    while liberi:
        fine = giro[-1][-1]
        candidati = [c for j in liberi for c in ((np.hypot(*(parti[j][0] - fine)), j, False),
                                                 (np.hypot(*(parti[j][-1] - fine)) + 5, j, True))]
        seguente = [c for c in candidati if c[1] == min(liberi) and c[0] < 30]
        _, j, rovescia = min(seguente or candidati)
        liberi.remove(j)
        giro.append(parti[j][::-1] if rovescia else parti[j])
    return densifica(np.vstack(giro))


def giro_brt(parti, S):
    """Fermate di una linea BRT nell'ordine di marcia, le tratte e il punto in cui comincia il giro.

    Le BRT vanno da un capolinea all'altro e tornano, in parte sulle stesse strade (con una
    fermata per lato) e in parte su strade diverse (anelli a senso unico). Ogni fermata va
    sul passaggio del giro che la lascia sul lato destro; una fermata senza gemella
    sull'altro lato serve tutti i passaggi che le scorrono accanto.
    """
    C = catena(parti)
    if np.hypot(*(C[-1] - C[0])) > GIRO_CHIUSO:
        print(f"attenzione: il giro non si chiude ({np.hypot(*(C[-1] - C[0])):.0f} m fra inizio e fine)")
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(C, axis=0).T))])
    T = np.gradient(C, axis=0)
    albero = cKDTree(C)
    coppia = cluster(S, RAGGIO_COPPIA_BRT)
    gemelle = np.bincount(coppia)[coppia] > 1
    voci, accanto = [], defaultdict(list)       # accanto[coppia]: passaggi entro 25 m (i, distanza, fermata)
    for k, p in enumerate(S):
        vicini = sorted(albero.query_ball_point(p, 40)) or [int(albero.query(p)[1])]
        passaggi = []                                   # gruppi di punti contigui del giro
        for i in vicini:
            if passaggi and s[i] - s[passaggi[-1][-1]] < 60:
                passaggi[-1].append(i)
            else:
                passaggi.append([i])
        migliori = []
        for g in passaggi:
            i = min(g, key=lambda i: np.hypot(*(C[i] - p)))
            v = p - C[i]
            migliori.append((i, float(np.hypot(*v)), float(T[i][0] * v[1] - T[i][1] * v[0])))
        if gemelle[k]:
            scelti = [i for i, d, lato in migliori if lato < 0 or d < 3]   # a destra del senso di marcia
            accanto[coppia[k]] += [(i, d, k) for i, d, _ in migliori if d < 25]
        else:
            scelti = [i for i, d, _ in migliori if d < 25]
        if not scelti:
            scelti = [min(migliori, key=lambda m: m[1])[0]]
        voci += [(int(i), k) for i in scelti]
    # una coppia ha una fermata per lato, quindi serve ogni passaggio che le scorre accanto: se il
    # lato non basta a sceglierla (es. BLU: simboli disegnati entrambi sulla linea dell'andata),
    # il passaggio rimasto scoperto prende la fermata della coppia più vicina
    for gruppo in accanto.values():
        for i, d, k in sorted(gruppo, key=lambda x: x[1]):
            if not any(abs(s[i] - s[j]) < 60 for j, kk in voci if coppia[kk] == coppia[k]):
                voci.append((int(i), k))
    voci.sort()
    ordinate = []
    for i, k in voci:                                   # una sola fermata ogni 15 m di giro
        if not ordinate or s[i] - s[ordinate[-1][0]] > 15:
            ordinate.append((i, k))
    P = S[[k for _, k in ordinate]]
    tratte = []
    for (i, _), (j, _) in zip(ordinate, ordinate[1:] + ordinate[:1]):
        if j > i:
            lung, geo = s[j] - s[i], C[i:j + 1]
        else:                                           # dall'ultima fermata si torna alla prima
            chiusura = float(np.hypot(*(C[-1] - C[0])))
            lung, geo = s[-1] - s[i] + chiusura + s[j], np.vstack([C[i:], C[:j + 1]])
        tratte.append({"m": round(float(lung)), "g": wgs(np.vstack([geo[::3], geo[-1:]]))})
    return P, tratte, C[0]


def versi_brt(P, inizio, capi):
    """Direzione da annunciare a ogni fermata di un giro BRT ("A > B > A").

    I capolinea sono le due fermate più lontane fra loro. Nel PDF il giro è disegnato nel
    senso di marcia a partire da A (verificato su tutte le BRT), quindi A è il capolinea più
    vicino all'inizio del disegno. Da A fino a B (escluso) si va verso B, poi si torna verso A;
    il giro è circolare, quindi gli indici si contano a partire da A.
    """
    D = np.hypot(*(P[:, None] - P[None]).transpose(2, 0, 1))
    a, b = np.unravel_index(np.argmax(D), D.shape)
    if np.hypot(*(P[a] - inizio)) > np.hypot(*(P[b] - inizio)):
        a, b = b, a
    n = len(P)
    return [capi[1] if (k - a) % n < (b - a) % n else capi[0] for k in range(n)]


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


VIETATE_A_PIEDI = {"motorway", "motorway_link", "trunk", "trunk_link"}


def grafo_pedonale():
    """Strade e percorsi OSM percorribili a piedi: componente connessa principale.

    Restituisce le coordinate dei nodi (gradi * 1e5, codificate come differenze
    successive per accorciare il file) e gli archi come coppie di indici consecutive.
    """
    coord, archi, viste = {}, set(), set()
    for f in sorted(OSM_DIR.glob("*.json")):
        for el in json.loads(f.read_text())["elements"]:
            if el.get("type") != "way" or el["id"] in viste or "geometry" not in el:
                continue
            viste.add(el["id"])
            tag = el.get("tags", {})
            piedi = tag.get("foot")
            if piedi == "no" or (piedi not in ("yes", "designated") and (
                    tag.get("highway") in VIETATE_A_PIEDI or tag.get("access") in ("no", "private"))):
                continue
            for n, g in zip(el["nodes"], el["geometry"]):
                coord[n] = (round(g["lat"] * 1e5), round(g["lon"] * 1e5))
            archi.update((min(a, b), max(a, b)) for a, b in zip(el["nodes"], el["nodes"][1:]) if a != b)
    ids = list(coord)
    indice = {n: i for i, n in enumerate(ids)}
    A = np.array([(indice[a], indice[b]) for a, b in archi])
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components
    _, comp = connected_components(coo_matrix((np.ones(len(A)), (A[:, 0], A[:, 1])), shape=(len(ids),) * 2),
                                   directed=False)
    tieni = comp == np.bincount(comp).argmax()
    nuovo = np.cumsum(tieni) - 1
    A = A[tieni[A[:, 0]]]
    # nodi ordinati per posizione: differenze piccole e archi fra indici vicini
    C = np.array([coord[n] for n in ids])[tieni]
    ordine = np.lexsort((C[:, 1] // 200, C[:, 0] // 200))
    rango = np.empty_like(ordine)
    rango[ordine] = np.arange(len(ordine))
    C = C[ordine]
    A = np.sort(rango[nuovo[A]], axis=1)
    A = A[np.lexsort((A[:, 1], A[:, 0]))]
    return {
        "lat": np.diff(C[:, 0], prepend=0).tolist(),
        "lon": np.diff(C[:, 1], prepend=0).tolist(),
        # archi: per ogni nodo u in ordine, la differenza dal precedente u e da u a v
        "du": np.diff(A[:, 0], prepend=0).tolist(),
        "dv": (A[:, 1] - A[:, 0]).tolist(),
    }


def main():
    dati = json.loads(GEOJSON.read_text())
    percorsi = {f["properties"]["id"]: f for f in dati["features"] if f["properties"]["kind"] == "percorso"}
    fermate = defaultdict(list)
    for f in dati["features"]:
        if f["properties"]["kind"] == "fermata":
            fermate[f["properties"]["id"]].append(f)

    # 1. sequenza di fermate (in UTM) per ogni linea
    sequenze, brt, parti = {}, {}, {}
    for lid, f in percorsi.items():
        parti[lid], n = senza_tratteggi(f["geometry"]["coordinates"])
        P = utm([s["geometry"]["coordinates"] for s in fermate[lid]])
        d, _ = cKDTree(np.vstack([densifica(utm(q)) for q in parti[lid]])).query(P)
        if n or (d > FUORI_PERCORSO).any():
            print(f"{lid}: tolti {n} trattini e {(d > FUORI_PERCORSO).sum()} fermate fuori dal percorso")
        P = P[d <= FUORI_PERCORSO]
        if f["properties"]["tipo"] == "BRT":
            P, *brt[lid] = giro_brt(parti[lid], P)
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
        tratte, inizio = brt.get(lid, ([], None))
        versi = None
        if lid in brt:
            versi = versi_brt(P, inizio, [x.strip() for x in p["descrizione"].split(">")])
        approx = 0
        g = GrafoPercorso(parti[lid])
        _, vert = g.albero.query(P)
        for i in range(len(P) - 1 if lid not in brt else 0):
            retta = float(np.hypot(*(P[i + 1] - P[i])))
            lung, seq = g.cammino(int(vert[i]), int(vert[i + 1]))
            if lung is None or lung > 3 * retta + 300 or lung < 0.8 * retta:
                lung, geo = retta * 1.3, np.array([P[i], P[i + 1]])
                approx += 1
            else:
                geo = np.vstack([P[i], g.P[seq][::3], g.P[seq[-1]], P[i + 1]])
            tratte.append({"m": round(lung), "g": wgs(geo)})
        circolare = p["direzione"] == "circolare" or lid in brt
        tot = sum(t["m"] for t in tratte) / 1000
        diagnosi.append((lid, len(P), round(tot, 1), p["lunghezza_km"], approx))
        linee.append({
            "id": lid, "linea": p["linea"], "dir": p["direzione"], "tipo": p["tipo"],
            "colore": p["colore"], "descr": p["descrizione"],
            "circolare": circolare, "versi": versi,
            "fermate": nodi, "tratte": tratte,
            "geo": [[[round(y, 6), round(x, 6)] for x, y in parte] for parte in parti[lid]],
        })

    pedoni = grafo_pedonale()
    USCITA_PEDONI.write_text("const PEDONI=" + json.dumps(pedoni, separators=(",", ":")) + ";\n")
    print(f"grafo pedonale: {len(pedoni['lat'])} nodi, {len(pedoni['du'])} archi -> "
          f"{USCITA_PEDONI.relative_to(ROOT)} ({USCITA_PEDONI.stat().st_size / 1e6:.1f} MB)")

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
