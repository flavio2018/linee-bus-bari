"""Percorsi del progetto, tutti relativi alla cartella radice del repository."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATI = ROOT / "dati"
BUILD = ROOT / "build"          # file intermedi rigenerabili
VERIFICA = ROOT / "verifica"

PDF1 = DATI / "pdf" / "sistema_tpl_parte1.pdf"   # BRT, 1xx, 2xx, 3xx, 401 andata
PDF2 = DATI / "pdf" / "sistema_tpl_parte2.pdf"   # 401 ritorno ... 9xx

OSM_DIR = DATI / "osm"
OSM_UTM = BUILD / "osm_utm.npy"                  # strade OSM in UTM 33N, punti ogni 5 m
M_PANORAMICA = BUILD / "M_panoramica.npy"        # trasformazione pagina "La Rete" -> UTM 33N
REPORT = BUILD / "report.json"

GEOJSON = ROOT / "linee_bari.geojson"
MAPPA = ROOT / "mappa_linee.html"
QUALITA = VERIFICA / "qualita.csv"

BUILD.mkdir(exist_ok=True)
VERIFICA.mkdir(exist_ok=True)
