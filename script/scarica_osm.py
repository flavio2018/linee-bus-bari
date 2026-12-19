"""Scarica le strade OSM dell'area di Bari (se mancano) e le converte in punti UTM 33N.

Scarica anche i percorsi solo pedonali (marciapiedi, sentieri, scale), usati dal
calcolatore di percorsi per i tratti a piedi ma non per georeferenziare le linee."""
import json, time, urllib.parse, urllib.request
import numpy as np
from pyproj import Transformer
from config import OSM_DIR, OSM_UTM

HIGHWAY = ("motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|"
           "motorway_link|trunk_link|primary_link|secondary_link|tertiary_link|pedestrian|service")
AREE = {  # nome file -> bbox (sud, ovest, nord, est)
    "strade_bari.json": (41.02, 16.72, 41.17, 17.00),
    "strade_est.json": (41.00, 16.99, 41.12, 17.10),   # Torre a Mare
}
HIGHWAY_PEDONI = "footway|path|steps|cycleway|track|corridor|bridleway"
PEDONI = ("pedonale.json", (41.00, 16.72, 41.17, 17.10))
SERVER = ["https://overpass-api.de/api/interpreter",
          "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]

def scarica(nome, bbox, highway=HIGHWAY):
    q = f'[out:json][timeout:180];way["highway"~"^({highway})$"]{bbox};out geom;'
    body = urllib.parse.urlencode({"data": q}).encode()
    for tentativo in range(6):
        for url in SERVER:
            try:
                req = urllib.request.Request(url, data=body, headers={"User-Agent": "linee-bus-bari/0.1"})
                dati = urllib.request.urlopen(req, timeout=200).read()
                json.loads(dati)
                (OSM_DIR / nome).write_bytes(dati)
                print("scaricato", nome, "da", url)
                return
            except Exception as e:
                print("errore", url, e)
        time.sleep(15 * (tentativo + 1))
    raise SystemExit(f"impossibile scaricare {nome}")

def main():
    OSM_DIR.mkdir(parents=True, exist_ok=True)
    for nome, bbox in AREE.items():
        if not (OSM_DIR / nome).exists():
            scarica(nome, bbox)
    if not (OSM_DIR / PEDONI[0]).exists():
        scarica(*PEDONI, highway=HIGHWAY_PEDONI)
    tr = Transformer.from_crs(4326, 32633, always_xy=True)
    punti = []
    for nome in AREE:
        for e in json.load(open(OSM_DIR / nome))["elements"]:
            g = e.get("geometry")
            if not g:
                continue
            x, y = tr.transform([p["lon"] for p in g], [p["lat"] for p in g])
            P = np.c_[x, y]
            for a, b in zip(P[:-1], P[1:]):
                n = max(1, int(np.hypot(*(b - a)) / 5))
                punti.append(a + np.linspace(0, 1, n, endpoint=False)[:, None] * (b - a))
            punti.append(P[-1:])
    O = np.vstack(punti)
    np.save(OSM_UTM, O)
    print("punti strade OSM:", len(O))

if __name__ == "__main__":
    main()
