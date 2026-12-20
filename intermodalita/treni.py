"""Stazioni ferroviarie nel comune di Bari, con il servizio di un giorno feriale, di un sabato e di un festivo.

Trenitalia, Ferrotramviaria (FNB) e FAL vengono dagli orari JSON di dati-trasporti (ogni treno con
tutte le sue fermate). Per FSE c'è solo il programma di esercizio della Regione, che dà partenza e
arrivo di ogni treno ma non le fermate intermedie: le fermate baresi si ricavano dalla linea e gli
orari sono quelli del capolinea di Bari (per le fermate intermedie sono approssimati di pochi minuti).

Scrive intermodalita/stazioni_treno.csv.
Uso: python intermodalita/treni.py [--feriale AAAA-MM-GG] [--sabato ...] [--festivo ...]
"""
import argparse
import collections
import csv
import datetime as dt
import json
import statistics

from comune import RISULTATI, SORGENTI, confine_bari, dentro_bari, hhmm

GIORNI_PREDEFINITI = {"feriale": "2026-12-22", "sabato": "2026-12-19", "festivo": "2026-12-20"}
OPERATORI_JSON = {"TI": "Trenitalia", "FNB": "Ferrotramviaria", "FAL": "Ferrovie Appulo Lucane"}

# Fermate FSE nel comune di Bari, nell'ordine, per linea (da descrizione_linea del CSV regionale)
FSE_FERMATE = {
    "Linea 1": ["BARI CENTRALE (FC)", "BARI SUD EST", "MUNGIVACCA"],
    "Linea 1bis": ["BARI CENTRALE (FC)", "BARI SUD EST", "MUNGIVACCA", "BARI CEGLIE-CARBONARA", "BARI LA FITTA"],
}
FSE_FERMATE["Linea 1bis+1"] = FSE_FERMATE["Linea 1bis"]
FSE_ORIGINE = {"BARI CENTRO": "BARI CENTRALE (FC)", "BARI SUD EST": "BARI SUD EST"}


def intervallo_mediano(orari_per_direzione):
    """Intervallo mediano fra due treni dalle 7 alle 20 nella direzione con più treni.

    Restituisce (minuti, direzione). Nelle stazioni dove le linee si separano conta la direzione
    più servita (di solito quella verso il centro): una mediana fra tutte le direzioni darebbe il
    peso di una linea principale a ogni diramazione.
    """
    direzione = max(orari_per_direzione, key=lambda d: len(orari_per_direzione[d]), default=None)
    if direzione is None:
        return None, ""
    giorno = sorted(t for t in orari_per_direzione[direzione] if 7 * 60 <= t < 20 * 60)
    salti = [b - a for a, b in zip(giorno, giorno[1:]) if b > a]
    return (round(statistics.median(salti)) if len(salti) >= 2 else None), direzione


def servizio_json(op, giorno, anelli):
    """{stop_id: {'treni', 'primo', 'ultimo', 'dir': {direzione: [minuti]}}} per un giorno."""
    t = json.loads((SORGENTI / f"treni-{op}.json").read_text())
    d0 = dt.date.fromisoformat(t["validoDal"])
    d1 = dt.date.fromisoformat(t["validoAl"])
    if not d0 <= giorno <= d1:
        return None, (d0, d1)
    k = (giorno - d0).days
    fermate = t["fermate"]
    in_bari = [dentro_bari(f[3], f[2], anelli) for f in fermate]
    ris = collections.defaultdict(lambda: {"treni": 0, "primo": None, "ultimo": None,
                                           "dir": collections.defaultdict(list)})
    for numero, _nome, categoria, _tipo, passaggi, cal in t["corse"]:
        bits = t["calendari"][cal]
        if categoria == "BUS" or k >= len(bits) or bits[k] != "1":
            continue
        for j, p in enumerate(passaggi):
            i, minuto = p[0], p[1]
            if not in_bari[i]:
                continue
            r = ris[fermate[i][0]]
            r["treni"] += 1
            r["primo"] = minuto if r["primo"] is None else min(r["primo"], minuto)
            r["ultimo"] = minuto if r["ultimo"] is None else max(r["ultimo"], minuto)
            # la direzione è la fermata successiva (o, al capolinea, quella precedente)
            if j + 1 < len(passaggi):
                direzione = "verso " + fermate[passaggi[j + 1][0]][1]
            else:
                direzione = "da " + fermate[passaggi[j - 1][0]][1] if j else "-"
            r["dir"][direzione].append(minuto)
    info = {f[0]: (f[1], f[2], f[3]) for f in fermate}
    return (ris, info), (d0, d1)


def minuti_excel(valore):
    if "n.d" in valore:
        return None
    return round(float(valore.replace(",", ".")) * 1440)


def data_excel(valore):
    return dt.date(1899, 12, 30) + dt.timedelta(days=int(valore))


def servizio_fse(giorno):
    righe = list(csv.DictReader(open(SORGENTI / "fse_2026.csv", encoding="utf-8", errors="replace")))
    inizio = min(data_excel(r["inizio_validita"]) for r in righe)
    fine = max(data_excel(r["fine_validita"]) for r in righe)
    if not inizio <= giorno <= fine:
        return None, (inizio, fine)
    tipo = "festivo" if giorno.weekday() == 6 else "feriale"  # feriale = lunedì-sabato
    visti = set()
    ris = collections.defaultdict(lambda: {"treni": 0, "primo": None, "ultimo": None,
                                           "dir": collections.defaultdict(list), "linee": set()})
    for r in righe:
        linea = r["linea"].strip()
        if linea not in FSE_FERMATE or r["periodicita"].strip().lower() != tipo:
            continue
        if not data_excel(r["inizio_validita"]) <= giorno <= data_excel(r["fine_validita"]):
            continue
        da_bari = r["partenza"].strip() in FSE_ORIGINE
        verso_bari = r["arrivo"].strip() in FSE_ORIGINE
        if not (da_bari or verso_bari) or (r["numero_treno"], r["partenza"]) in visti:
            continue
        visti.add((r["numero_treno"], r["partenza"]))
        fermate = FSE_FERMATE[linea]
        capolinea = FSE_ORIGINE[r["partenza"].strip() if da_bari else r["arrivo"].strip()]
        fermate = fermate[fermate.index(capolinea):]
        minuto = minuti_excel(r["ora_part"] if da_bari else r["ora_arr"])
        for nome in fermate:
            s = ris[nome]
            s["treni"] += 1
            s["linee"].add(linea.replace("+1", ""))
            if minuto is not None:
                s["primo"] = minuto if s["primo"] is None else min(s["primo"], minuto)
                s["ultimo"] = minuto if s["ultimo"] is None else max(s["ultimo"], minuto)
                s["dir"]["da Bari" if da_bari else "verso Bari"].append(minuto)
    return ris, (inizio, fine)


def main():
    ap = argparse.ArgumentParser()
    for nome, predefinito in GIORNI_PREDEFINITI.items():
        ap.add_argument("--" + nome, default=predefinito)
    args = ap.parse_args()
    giorni = {n: dt.date.fromisoformat(getattr(args, n)) for n in GIORNI_PREDEFINITI}

    anelli = confine_bari()
    stazioni = json.loads((SORGENTI / "stazioni.json").read_text())["stazioni"]
    righe = {}

    def riga(chiave, operatore, nome, lat, lon):
        if chiave not in righe:
            righe[chiave] = {"operatore": operatore, "stazione": nome, "lat": lat, "lon": lon,
                             "linee": "", "direzione_principale": "", "validita": ""}
        return righe[chiave]

    for op, operatore in OPERATORI_JSON.items():
        for tipo, giorno in giorni.items():
            dati, (d0, d1) = servizio_json(op, giorno, anelli)
            if dati is None:
                print(f"{op}: {giorno} fuori dalla validità {d0}..{d1}, {tipo} lasciato vuoto")
                continue
            ris, info = dati
            for stop_id, r in ris.items():
                nome, lat, lon = info[stop_id]
                x = riga(stop_id, operatore, nome, lat, lon)
                x["validita"] = f"{d0}..{d1}"
                x[f"treni_{tipo}"] = r["treni"]
                x[f"intervallo_{tipo}_min"], direzione = intervallo_mediano(r["dir"])
                if tipo == "feriale":
                    x["direzione_principale"] = direzione
                x[f"primo_{tipo}"] = hhmm(r["primo"])
                x[f"ultimo_{tipo}"] = hhmm(r["ultimo"])

    coord_fse = {s["nome"]: (s["lat"], s["lon"]) for s in stazioni if s["rete"] == "fse"}
    for tipo, giorno in giorni.items():
        ris, (d0, d1) = servizio_fse(giorno)
        if ris is None:
            print(f"FSE: {giorno} fuori dalla validità {d0}..{d1}, {tipo} lasciato vuoto")
            continue
        for nome, r in ris.items():
            lat, lon = coord_fse[nome]
            x = riga("fse:" + nome, "Ferrovie del Sud Est", nome, lat, lon)
            x["validita"] = f"{d0}..{d1}"
            x["linee"] = ";".join(sorted(set(filter(None, x["linee"].split(";"))) | r["linee"]))
            x[f"treni_{tipo}"] = r["treni"]
            x[f"intervallo_{tipo}_min"], direzione = intervallo_mediano(r["dir"])
            if tipo == "feriale":
                x["direzione_principale"] = direzione
            if r["primo"] is not None:
                x[f"primo_{tipo}"] = hhmm(r["primo"])
                x[f"ultimo_{tipo}"] = hhmm(r["ultimo"])

    campi = ["operatore", "stazione", "lat", "lon", "linee", "direzione_principale"]
    for tipo in GIORNI_PREDEFINITI:
        campi += [f"treni_{tipo}", f"intervallo_{tipo}_min", f"primo_{tipo}", f"ultimo_{tipo}"]
    campi.append("validita")
    ordine = sorted(righe.values(), key=lambda r: (r["operatore"], -(r.get("treni_feriale") or 0)))
    with open(RISULTATI / "stazioni_treno.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campi)
        w.writeheader()
        w.writerows(ordine)
    print(f"stazioni_treno.csv: {len(ordine)} stazioni; giorni {', '.join(f'{k} {v}' for k, v in giorni.items())}")


if __name__ == "__main__":
    main()
