"""Funzioni comuni: confine comunale, distanze, lettura delle sorgenti."""
import json
import math
from pathlib import Path

QUI = Path(__file__).resolve().parent
SORGENTI = QUI / "sorgenti"
RISULTATI = QUI

RELAZIONE_BARI = 41038  # relazione OSM del comune di Bari


def confine_bari():
    """Anelli del poligono comunale (lon, lat): il primo è l'esterno, gli altri i buchi."""
    risultati = json.loads((SORGENTI / "confine_bari.json").read_text())
    for r in risultati:
        if r["osm_type"] == "relation" and r["osm_id"] == RELAZIONE_BARI:
            g = r["geojson"]
            return g["coordinates"] if g["type"] == "Polygon" else g["coordinates"][0]
    raise ValueError("confine di Bari non trovato in confine_bari.json")


def _nel_anello(lon, lat, anello):
    dentro = False
    for i in range(len(anello)):
        x1, y1 = anello[i - 1]
        x2, y2 = anello[i]
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            dentro = not dentro
    return dentro


def dentro_bari(lon, lat, anelli):
    return _nel_anello(lon, lat, anelli[0]) and not any(_nel_anello(lon, lat, a) for a in anelli[1:])


def distanza_m(lat1, lon1, lat2, lon2):
    """Distanza approssimata in metri (equirettangolare, adeguata su scala urbana)."""
    dx = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    dy = math.radians(lat2 - lat1)
    return 6371000 * math.hypot(dx, dy)


def hhmm(minuti):
    """Minuti dalla mezzanotte -> 'HH:MM' (oltre le 24 resta oltre, come nei GTFS)."""
    return f"{minuti // 60:02d}:{minuti % 60:02d}"
