# Linee bus e BRT di Bari – dati georeferenziati

Percorsi e fermate della nuova rete di trasporto pubblico di Bari (BRT e linee TPL),
estratti dal PDF [*"Il nuovo sistema integrato di TPL"*](https://www.comune.bari.it/documents/40500/5827073/15-12-2026+IL+NUOVO+SISTEMA+INTEGRATO+DI+TPL+.pdf/d657a051-a839-72f8-1c69-a3252363f211?t=1797342433381) (15/12/2026) e georeferenziati
sulle strade di OpenStreetMap.

## Risultati

| File | Contenuto |
|---|---|
| `linee_bari.geojson` | 39 percorsi (uno per linea e direzione) e 1.246 fermate, in WGS84 |
| `mappa_linee.html` | Mappa interattiva (Leaflet + OSM) con un livello per linea; va aperta in un browser con accesso a internet |
| `verifica/qualita.csv` | Per ogni linea: scala, scarto dalle strade OSM, fermate non agganciate o approssimate |
| `verifica/*.png` | Ogni linea disegnata sopra le strade OSM, per il controllo a occhio |

### Proprietà nel GeoJSON

- **Percorsi** (`kind: "percorso"`, MultiLineString): `id`, `linea`, `direzione`
  (`andata`/`ritorno`/`circolare`, assente per le BRT), `descrizione`, `lunghezza_km`
  (dalla didascalia), `colore`, `tipo` (`BRT`/`TPL`).
- **Fermate** (`kind: "fermata"`, Point): `id`, `linea`, `direzione`, `n` (numero d'ordine
  nel PDF; assente per le BRT), `agganciata` (portata sul percorso),
  `distanza_dal_percorso_m`, `posizione_approssimata`.

## Come funziona

1. `scarica_osm.py` scarica da Overpass le strade OSM dell'area (se mancano in `dati/osm/`)
   e le converte in punti UTM 33N.
2. `georef_panoramica.py` georeferenzia la pagina "La Rete": il suo stradario vettoriale
   viene sovrapposto alle strade OSM (correlazione, poi affinamento ICP). Scarto mediano ~2,4 m.
3. `estrai_linee.py` legge per ogni pagina-linea il percorso vettoriale, i simboli di fermata
   e i numeri, li colloca confrontandoli con la panoramica, affina la posizione sulle strade OSM,
   corregge l'errore costante del simbolo di fermata e aggancia le fermate al percorso.
   Le linee circolari divise in più riquadri sono trattate riquadro per riquadro.
4. `verifica.py` produce le immagini di controllo; `genera_mappa.py` la mappa HTML.

Per rigenerare tutto:

```bash
pip install -r requirements.txt
./esegui_tutto.sh
```

I PDF vanno messi in `dati/pdf/` come `sistema_tpl_parte1.pdf` e `sistema_tpl_parte2.pdf`.
PDF e dati OSM non sono nel repository (sono pesanti): restano solo in locale.

## Limiti noti

- Il PDF non riporta i nomi delle fermate: c'è solo il numero d'ordine (e per le BRT neanche quello).
- La linea **703** è nell'elenco ma non ha una pagina nel PDF.
- **802**: il riquadro con le fermate 1–20 è un'immagine; il tratto è ricostruito dalla linea
  grigia dell'altro riquadro e le fermate 1–20 sono collocate dai numeri (`posizione_approssimata`).
- 5 fermate distano più di 15 m dal percorso disegnato e non sono agganciate
  (102 andata n.14, 102 ritorno n.4 e n.15, 401 ritorno n.21, 701 n.1).

Dati stradali © OpenStreetMap contributors (ODbL).
