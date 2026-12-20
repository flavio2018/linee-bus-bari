"""Incrocia stazioni ferroviarie, bike sharing e nuova rete bus.

Per ogni stazione ferroviaria: la postazione di bike sharing più vicina e le linee della nuova
rete (BRT e TPL) con almeno una fermata entro RAGGIO_M. Scrive intermodalita/nodi_interscambio.csv
e intermodalita/intermodalita.geojson (stazioni e postazioni come punti, per la mappa).

Va lanciato dopo treni.py e bike_sharing.py.
"""
import csv
import json

from comune import QUI, RISULTATI, distanza_m

RAGGIO_M = 300


def numero(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def main():
    stazioni = list(csv.DictReader(open(RISULTATI / "stazioni_treno.csv", encoding="utf-8")))
    bici = list(csv.DictReader(open(RISULTATI / "bike_sharing_vaimoo.csv", encoding="utf-8")))
    rete = json.loads((QUI.parent / "linee_bari.geojson").read_text())
    fermate = [(f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0], f["properties"]["linea"])
               for f in rete["features"] if f["properties"].get("kind") == "fermata"]
    tipo_linea = {f["properties"]["linea"]: f["properties"].get("tipo", "")
                  for f in rete["features"] if f["properties"].get("kind") == "percorso"}

    righe, punti = [], []
    for s in stazioni:
        lat, lon = float(s["lat"]), float(s["lon"])
        b = min(bici, key=lambda r: distanza_m(lat, lon, float(r["lat"]), float(r["lon"])))
        d_bici = distanza_m(lat, lon, float(b["lat"]), float(b["lon"]))
        linee = sorted({l for la, lo, l in fermate if distanza_m(lat, lon, la, lo) <= RAGGIO_M})
        brt = [l for l in linee if tipo_linea.get(l) == "BRT"]
        tpl = [l for l in linee if tipo_linea.get(l) != "BRT"]
        righe.append({
            "operatore": s["operatore"], "stazione": s["stazione"],
            "treni_feriale": s["treni_feriale"], "intervallo_feriale_min": s["intervallo_feriale_min"],
            f"linee_brt_entro_{RAGGIO_M}m": " ".join(brt), f"linee_tpl_entro_{RAGGIO_M}m": " ".join(tpl),
            "bike_sharing_piu_vicino": b["nome"], "distanza_bike_m": round(d_bici),
        })
        props = {k: v for k, v in s.items() if k not in ("lat", "lon") and v != ""}
        for k, v in props.items():
            props[k] = numero(v) if numero(v) is not None and k.startswith(("treni", "intervallo")) else v
        props.update(kind="stazione_treno", linee_bus_vicine=linee, bike_sharing_m=round(d_bici))
        punti.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [lon, lat]},
                      "properties": props})
    for b in bici:
        punti.append({"type": "Feature",
                      "geometry": {"type": "Point", "coordinates": [float(b["lon"]), float(b["lat"])]},
                      "properties": {"kind": "bike_sharing", "nome": b["nome"], "operatore": "Vaimoo"}})

    with open(RISULTATI / "nodi_interscambio.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(righe[0]))
        w.writeheader()
        w.writerows(righe)
    (RISULTATI / "intermodalita.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": punti}, ensure_ascii=False, indent=1))
    print(f"nodi_interscambio.csv: {len(righe)} stazioni; intermodalita.geojson: {len(punti)} punti")


if __name__ == "__main__":
    main()
