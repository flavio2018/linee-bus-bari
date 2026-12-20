"""Scarica in intermodalita/sorgenti/ i dati di partenza sull'intermodalità.

Fonti:
- orari dei treni Trenitalia, Ferrotramviaria (FNB) e FAL e anagrafe delle stazioni, in JSON
  normalizzato dal Punto di Accesso Nazionale: https://lordmarte-a669.github.io/dati-trasporti/
- programma di esercizio ferroviario FSE 2026 (Regione Puglia, dati.puglia.it, CC BY 4.0)
- confine comunale di Bari (OpenStreetMap, via Nominatim)
- pagina del bike sharing Vaimoo di Bari, che contiene le coordinate delle postazioni
- GTFS AMTAB della rete attuale, servito da BusOne (gratuito solo per uso non commerciale)
- binari ferroviari da OpenStreetMap (Overpass), per disegnare i tratti in treno nella webapp

Uso: python intermodalita/scarica.py [--forza]
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

QUI = Path(__file__).resolve().parent
SORGENTI = QUI / "sorgenti"

DATI_TRASPORTI = "https://lordmarte-a669.github.io/dati-trasporti/"
FILE = {
    "dati.json": DATI_TRASPORTI + "dati.json",
    "stazioni.json": DATI_TRASPORTI + "stazioni.json",
    "treni-TI.json": DATI_TRASPORTI + "treni-TI.json",
    "treni-FNB.json": DATI_TRASPORTI + "treni-FNB.json",
    "treni-FAL.json": DATI_TRASPORTI + "treni-FAL.json",
    "fse_2026.csv": "https://dati.puglia.it/ckan/dataset/f0b2f247-2d7c-4059-abbf-424a51f768f9/"
                    "resource/a08615e1-c44f-455e-b16a-eade6f4ab801/download/"
                    "fse_programma-di-esercizio-ferroviario_2026.csv",
    "confine_bari.json": "https://nominatim.openstreetmap.org/search?q=Bari&countrycodes=it"
                         "&featuretype=city&polygon_geojson=1&format=json&limit=3",
    "vaimoo_bari.html": "https://www.vaimoo.app/it/bari-bike-sharing/",
    "amtab_gtfs.zip": "https://proxy.busone.app/amtab/gtfs.zip",
}

# BusOne chiede di dichiarare chi scarica e per quale uso (vedi https://proxy.busone.app/amtab/readme)
BUSONE_CLIENT = os.environ.get("BUSONE_CLIENT", "linee-bus-bari (progetto personale)")


def scarica(nome, url, forza=False):
    dest = SORGENTI / nome
    if dest.exists() and not forza:
        print(f"  {nome}: già presente")
        return
    intestazioni = {"User-Agent": "linee-bus-bari/1.0 (Python urllib)"}
    if "busone.app" in url:
        intestazioni.update({"X-BusOne-Client": BUSONE_CLIENT, "X-BusOne-Use": "personal"})
    req = urllib.request.Request(url, headers=intestazioni)
    with urllib.request.urlopen(req, timeout=180) as r:
        dati = r.read()
    dest.write_bytes(dati)
    print(f"  {nome}: {len(dati) / 1024:.0f} kB")


OVERPASS = ["https://overpass-api.de/api/interpreter",
            "https://overpass.kumi.systems/api/interpreter",
            "https://maps.mail.ru/osm/tools/overpass/api/interpreter"]
QUERY_BINARI = ('[out:json][timeout:180];'
                'way["railway"~"^(rail|light_rail|subway|narrow_gauge)$"][!"service"]'
                '(41.02,16.70,41.19,17.03);out geom;')


def scarica_binari(forza=False):
    dest = SORGENTI / "ferrovie_osm.json"
    if dest.exists() and not forza:
        print("  ferrovie_osm.json: già presente")
        return
    corpo = urllib.parse.urlencode({"data": QUERY_BINARI}).encode()
    for tentativo in range(6):
        for url in OVERPASS:
            try:
                req = urllib.request.Request(url, data=corpo, headers={"User-Agent": "linee-bus-bari/1.0"})
                dati = urllib.request.urlopen(req, timeout=200).read()
                json.loads(dati)   # Overpass sovraccarico risponde con una pagina HTML
                dest.write_bytes(dati)
                print(f"  ferrovie_osm.json: {len(dati) / 1024:.0f} kB da {url}")
                return
            except Exception as e:
                print(f"  ferrovie_osm.json: errore da {url}: {e}")
        time.sleep(20 * (tentativo + 1))
    raise SystemExit("impossibile scaricare i binari da Overpass")


def main():
    forza = "--forza" in sys.argv
    SORGENTI.mkdir(exist_ok=True)
    for nome, url in FILE.items():
        scarica(nome, url, forza)
    scarica_binari(forza)


if __name__ == "__main__":
    main()
