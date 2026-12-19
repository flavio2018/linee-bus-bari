"""Genera mappa_linee.html (Leaflet + sfondo OSM) incorporando linee_bari.geojson."""
from pathlib import Path
from config import GEOJSON, MAPPA

tpl = (Path(__file__).parent / "mappa_template.html").read_text()
MAPPA.write_text(tpl.replace("__DATI__", GEOJSON.read_text()))
print("scritta", MAPPA.name)
