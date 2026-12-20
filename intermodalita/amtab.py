"""Analisi del GTFS AMTAB della rete attuale (servito da BusOne).

1. Dà un nome alle fermate della nuova rete: per ogni fermata di linee_bari.geojson cerca la
   fermata AMTAB attuale più vicina (il PDF del Comune non riporta i nomi).
2. Riassume il servizio attuale per linea e direzione (corse e intervallo mediano 7-20) in un
   giorno feriale e in un festivo, per confrontarlo con la nuova rete.

Scrive intermodalita/fermate_nuova_rete_nomi.csv e intermodalita/linee_amtab_attuali.csv.
Uso: python intermodalita/amtab.py [--feriale AAAAMMGG] [--festivo AAAAMMGG]
"""
import argparse
import collections
import csv
import io
import json
import statistics
import zipfile

from comune import QUI, RISULTATI, SORGENTI, distanza_m

SOGLIA_NOME_M = 30  # oltre questa distanza il nome AMTAB è solo indicativo


def leggi(zf, nome):
    return list(csv.DictReader(io.TextIOWrapper(zf.open(nome), encoding="utf-8-sig")))


def nomi_fermate(fermate_amtab):
    gj = json.loads((QUI.parent / "linee_bari.geojson").read_text())
    griglia = collections.defaultdict(list)
    for s in fermate_amtab:
        lat, lon = float(s["stop_lat"]), float(s["stop_lon"])
        griglia[(round(lat, 3), round(lon, 3))].append((lat, lon, s))
    righe = []
    for f in gj["features"]:
        p = f["properties"]
        if p.get("kind") != "fermata":
            continue
        lon, lat = f["geometry"]["coordinates"]
        migliore, d_min = None, float("inf")
        for dy in (-0.002, -0.001, 0, 0.001, 0.002):
            for dx in (-0.002, -0.001, 0, 0.001, 0.002):
                for a_lat, a_lon, s in griglia.get((round(lat + dy, 3), round(lon + dx, 3)), []):
                    d = distanza_m(lat, lon, a_lat, a_lon)
                    if d < d_min:
                        migliore, d_min = s, d
        righe.append({
            "id": p["id"], "linea": p["linea"], "direzione": p.get("direzione", ""), "n": p.get("n", ""),
            "lat": f"{lat:.6f}", "lon": f"{lon:.6f}",
            "fermata_amtab": migliore["stop_id"] if migliore else "",
            "nome_amtab": migliore["stop_name"].strip() if migliore else "",
            "distanza_m": round(d_min) if migliore else "",
            "affidabile": "si" if migliore and d_min <= SOGLIA_NOME_M else "no",
        })
    with open(RISULTATI / "fermate_nuova_rete_nomi.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(righe[0]))
        w.writeheader()
        w.writerows(righe)
    ok = sum(r["affidabile"] == "si" for r in righe)
    print(f"fermate_nuova_rete_nomi.csv: {len(righe)} fermate, {ok} con fermata AMTAB entro {SOGLIA_NOME_M} m")


def servizio(zf, giorni):
    attivi = collections.defaultdict(set)
    for r in leggi(zf, "calendar_dates.txt"):
        if r["exception_type"] == "1":
            attivi[r["date"]].add(r["service_id"])
    for r in leggi(zf, "calendar.txt"):
        print("attenzione: calendar.txt non vuoto, non gestito:", r)
        break
    rotte = {r["route_id"]: r for r in leggi(zf, "routes.txt")}
    corse = leggi(zf, "trips.txt")
    partenza = {}
    with zf.open("stop_times.txt") as fh:
        for r in csv.DictReader(io.TextIOWrapper(fh, encoding="utf-8-sig")):
            h, m, _ = map(int, r["departure_time"].split(":"))
            t = h * 60 + m
            if r["trip_id"] not in partenza or t < partenza[r["trip_id"]]:
                partenza[r["trip_id"]] = t
    righe = {}
    for tipo, giorno in giorni.items():
        if giorno not in attivi:
            print(f"{tipo} {giorno}: nessun servizio nel GTFS (fuori validità?)")
            continue
        per_dir = collections.defaultdict(list)
        for c in corse:
            if c["service_id"] in attivi[giorno]:
                per_dir[(c["route_id"], c["direction_id"])].append(partenza[c["trip_id"]])
        for (rid, d), orari in per_dir.items():
            giorno_ = sorted(t for t in orari if 7 * 60 <= t < 20 * 60)
            salti = [b - a for a, b in zip(giorno_, giorno_[1:])]
            x = righe.setdefault((rid, d), {"linea": rotte[rid]["route_short_name"],
                                            "nome": rotte[rid]["route_long_name"].strip(),
                                            "direzione": d})
            x[f"corse_{tipo}"] = len(orari)
            x[f"intervallo_{tipo}_min"] = round(statistics.median(salti)) if len(salti) >= 2 else ""
            x[f"prima_{tipo}"] = f"{min(orari) // 60:02d}:{min(orari) % 60:02d}"
            x[f"ultima_{tipo}"] = f"{max(orari) // 60:02d}:{max(orari) % 60:02d}"
    campi = ["linea", "nome", "direzione"]
    for tipo in giorni:
        campi += [f"corse_{tipo}", f"intervallo_{tipo}_min", f"prima_{tipo}", f"ultima_{tipo}"]
    with open(RISULTATI / "linee_amtab_attuali.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=campi)
        w.writeheader()
        w.writerows(sorted(righe.values(), key=lambda r: (r["linea"], r["direzione"])))
    print(f"linee_amtab_attuali.csv: {len(righe)} linee/direzioni")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--feriale", default="20261222")
    ap.add_argument("--festivo", default="20261227")
    args = ap.parse_args()
    with zipfile.ZipFile(SORGENTI / "amtab_gtfs.zip") as zf:
        info = leggi(zf, "feed_info.txt")[0]
        print(f"GTFS AMTAB valido {info['feed_start_date']}..{info['feed_end_date']}")
        nomi_fermate(leggi(zf, "stops.txt"))
        servizio(zf, {"feriale": args.feriale, "festivo": args.festivo})


if __name__ == "__main__":
    main()
