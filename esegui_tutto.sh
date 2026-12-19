#!/usr/bin/env bash
# Rigenera tutti i risultati a partire dai PDF in dati/pdf.
set -euo pipefail
cd "$(dirname "$0")/script"
python3 scarica_osm.py
python3 georef_panoramica.py
python3 estrai_linee.py
python3 verifica.py
python3 genera_mappa.py
