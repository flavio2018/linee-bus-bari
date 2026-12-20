# Intermodalità: treni, bike sharing e rete AMTAB attuale

Dati e script per capire come la nuova rete bus si aggancia a treni e bike sharing.
Il PDF del Comune (15/12/2026) parla di interscambio con *"le stazioni del trasporto ferroviario"*
e con bike sharing, car sharing e monopattini, ma non nomina stazioni né compagnie: qui le si ricava
dalle fonti aperte.

## Come rigenerare

```bash
cd intermodalita
python scarica.py      # scarica le sorgenti in sorgenti/ (non versionata); --forza per riscaricare
python treni.py        # stazioni_treno.csv
python bike_sharing.py # bike_sharing_vaimoo.csv
python amtab.py        # fermate_nuova_rete_nomi.csv, linee_amtab_attuali.csv
python nodi.py         # nodi_interscambio.csv, intermodalita.geojson
python genera_webapp.py  # ../webapp/intermodale.js
```

Solo libreria standard di Python. I giorni analizzati si cambiano con `--feriale`, `--sabato`, `--festivo`.

## Risultati

| File | Contenuto |
|---|---|
| `stazioni_treno.csv` | 32 stazioni ferroviarie nel comune di Bari (una riga per operatore: Bari Centrale compare 4 volte). Per feriale, sabato e festivo: treni che fermano (somma delle due direzioni), intervallo mediano dalle 7 alle 20 nella direzione più servita, primo e ultimo treno |
| `bike_sharing_vaimoo.csv` | 50 postazioni Vaimoo con le coordinate pubblicate da Vaimoo |
| `nodi_interscambio.csv` | Per ogni stazione: linee BRT e TPL della nuova rete con una fermata entro 300 m, postazione di bike sharing più vicina e distanza |
| `intermodalita.geojson` | Stazioni (con i dati di servizio) e postazioni bike sharing come punti WGS84, pronti per la mappa |
| `fermate_nuova_rete_nomi.csv` | Per ogni fermata di `../linee_bari.geojson`: la fermata AMTAB attuale più vicina, col nome e la distanza; `affidabile=si` entro 30 m (984 fermate su 1.246) |
| `linee_amtab_attuali.csv` | Rete AMTAB di oggi: corse e intervallo mediano per linea e direzione, feriale e festivo |

## Per la webapp

`genera_webapp.py` scrive `../webapp/intermodale.js`, usato dal calcolatore di percorsi quando si
attiva "Includi treni e bike sharing":

- treni ridotti alle fermate nel comune e raggruppati in varianti (stessa sequenza di fermate), con gli
  orari di passaggio di un feriale, un sabato e un festivo tipo (TI e FNB a gennaio 2027; FAL e FSE,
  che scadono il 31/12/2026, la settimana prima di Natale) e i tempi di percorrenza mediani;
- per FSE i passaggi alle fermate intermedie sono stimati dalla distanza (45 km/h più 1 minuto di sosta);
- geometria dei tratti lungo i binari OSM (`sorgenti/ferrovie_osm.json`, scaricato da `scarica.py`
  con Overpass), in linea retta dove i binari scaricati non collegano le due stazioni;
- le 50 postazioni Vaimoo di `bike_sharing_vaimoo.csv`.

## Fonti

- **Trenitalia, Ferrotramviaria, FAL**: [dati-trasporti](https://github.com/LordMarte-A669/dati-trasporti),
  orari normalizzati dal NeTEx del Punto di Accesso Nazionale, aggiornati ogni settimana. Licenza
  CC BY 4.0 per FNB e FAL; per Trenitalia "in attesa di conferma". Coordinate delle stazioni da OSM.
- **FSE**: [Programma di esercizio ferroviario 2026](https://dati.puglia.it/ckan/dataset/fse-programma-di-esercizio-ferroviario-2026),
  Regione Puglia, CC BY 4.0. Ha solo partenza e arrivo di ogni treno: le fermate baresi vengono dalla
  linea (1: Centrale, Sud Est, Mungivacca; 1bis: anche Ceglie-Carbonara e La Fitta) e gli orari sono
  quelli del capolinea di Bari. Il programma "feriale" vale dal lunedì al sabato.
- **Bike sharing**: i marker della mappa nella [pagina Vaimoo di Bari](https://www.vaimoo.app/it/bari-bike-sharing/).
- **AMTAB**: GTFS servito da [BusOne](https://proxy.busone.app/amtab/readme) (elencato nel Mobility
  Database come mdb-3579). Gratuito **solo per uso non commerciale**; BusOne chiede gli header
  `X-BusOne-Client` e `X-BusOne-Use` (`scarica.py` li manda; il cliente si imposta con la variabile
  `BUSONE_CLIENT`). Ha anche un feed in tempo reale (posizioni e passaggi).
- **Confine comunale**: OpenStreetMap (relazione 41038), via Nominatim.

## Limiti

- **Validità**: FAL, FSE e GTFS AMTAB valgono fino al **31/12/2026**; dal 2027 vanno riscaricati
  quando i nuovi programmi saranno pubblicati. Trenitalia vale fino al 12/06/2027, FNB fino a fine 2027.
- I giorni predefiniti (19, 20 e 22 dicembre 2026) cadono sotto Natale: in gennaio i numeri possono
  cambiare di poco (Trenitalia a Bari Centrale: 283 treni il 22/12, 267 il 13/01).
- Ferrotramviaria, ramo San Paolo: i dati danno un treno ogni 54' per direzione, mentre Wikipedia dice
  ancora "ogni 10 minuti". Da verificare con l'orario ufficiale.
- Orari dopo mezzanotte scritti come nei GTFS (es. `32:10`).
- Il dataset del Comune "Postazioni Bike Sharing" (opendata.comune.bari.it) è il **vecchio sistema
  BariBike del 2013**: non va usato.

## Disponibilità del bike sharing in tempo reale

Vaimoo pubblica feed GBFS su `https://gbfs.vaimoo.com/{cliente}/gbfs.json` (l'host risponde
`"Vaimoo GBFS API"`), ma il codice cliente di Bari non è pubblico: nomi plausibili (`bari`,
`barisharing`, `comunedibari`, …) danno `ClientNotFoundException`. Lo swagger è dietro un login per
partner. Non risulta nei cataloghi GBFS di MobilityData, Mobility Database e CityBikes. Per averlo
bisogna chiederlo a Vaimoo (support.bari@vaimoo.app) o al Comune, che come committente dovrebbe
riceverlo.
