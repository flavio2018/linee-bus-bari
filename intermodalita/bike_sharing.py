"""Postazioni del bike sharing Vaimoo di Bari.

La pagina https://www.vaimoo.app/it/bari-bike-sharing/ disegna una mappa Leaflet i cui marker
riportano nome e coordinate di ogni postazione (attributi data-lat, data-lng, data-mapinfo).
Sono posizioni fisse: la disponibilità di bici in tempo reale passa dal feed GBFS di Vaimoo,
che per Bari non è pubblico (vedi README).

Scrive intermodalita/bike_sharing_vaimoo.csv.
"""
import csv
import html
import re

from comune import RISULTATI, SORGENTI

MARKER = re.compile(r'data-lat="([^"]+)"\s+data-lng="([^"]+)"\s+data-mapinfo="([^"]*)"')


def pulisci(nome):
    nome = html.unescape(nome).replace("<br>", " ").strip()
    if nome.startswith("ia "):  # refuso nella pagina: "ia Capruzzi - Viale Unità d'Italia"
        nome = "V" + nome
    return re.sub(r"\s+", " ", nome)


def main():
    pagina = (SORGENTI / "vaimoo_bari.html").read_text(encoding="utf-8")
    postazioni = [(pulisci(n), float(a), float(b)) for a, b, n in MARKER.findall(pagina)]
    if not postazioni:
        raise SystemExit("nessun marker trovato: la pagina Vaimoo è cambiata?")
    with open(RISULTATI / "bike_sharing_vaimoo.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["nome", "lat", "lon"])
        for nome, lat, lon in sorted(postazioni):
            w.writerow([nome, f"{lat:.6f}", f"{lon:.6f}"])
    print(f"bike_sharing_vaimoo.csv: {len(postazioni)} postazioni")


if __name__ == "__main__":
    main()
