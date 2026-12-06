# CW Contest Replay — MVP 0.4.1

Genera vídeos 2BSIQ sincronitzats amb DXLog. L'àudio RX original és estèreo;
en recepció separada, R1 és el canal esquerre i R2 el dret. No se simula el CW
propi. Els indicatius entren al log en l'instant del registre del QSO.

## 1. Arrencar al Mac amb Docker

Requisit: Docker Desktop engegat (Intel o Apple Silicon).

1. Descomprimeix el ZIP.
2. Copia el **DXN del PC principal** i els MP3 de DXLog a `contests/`.
   Pots fer una subcarpeta per concurs. No necessites el Cabrillo, CSV ni
   el DXN de la support station.
3. Obre Terminal dins la carpeta descomprimida:

   ```sh
   docker compose up --build
   ```

4. Obre [http://localhost:8501](http://localhost:8501).
5. Selecciona el DXN i els MP3 correctes i prem **Carrega concurs**.
   Per a EF6T CQ WW CW 2026, desmarca el 0001 de prova (si l'has copiat).
6. Tria el fragment:
   - Cerca un indicatiu o ID de QSO i prem **Inici** / **Final**.
   - Escriu els IDs directament, o prem sobre la gràfica de rate.
   - Si prefereixes, demana la millor finestra d'1, 5, 10, 15, 30 o 60 minuts.
   - Ajusta els marges abans/després dels QSOs. La durada exacta pot
     diferir de la finestra suggerida. La selecció automàtica reserva espai
     per als marges dins del límit de 60 minuts.
   - El resum mostra el rate mitjà en QSO/h del fragment seleccionat,
     inclosos els marges i amb el filtre «Només vàlids» aplicat.
7. Selecciona **Technical Stereo** o **Classic**. Comprova la cobertura,
   crea una mostra de 30 segons, o previsualitza
   tot el fragment. Si et convenç, exporta a 1080p.
8. El MP4 apareix a `output/` i també es pot reproduir/descarregar des
   de la interfície. No cal pujar la gravació a Internet.

Per aturar el servidor, Ctrl+C. Per reiniciar-lo: `docker compose up`.
El primer build necessita Internet per obtenir la imatge i dependències.

## 2. Sincronització

La font d'autoritat és **UTC**, no el número de QSO:

- El DXN original (SQLite) aporta els timestamps amb fraccions de segon,
  les freqüències, el radio ID i les dades del QSO.
- L'ID3 comment del MP3 aporta l'instant d'inici de cada gravació,
  desat per DXLog com un valor binari .NET DateTime.
- S'ordenen els MP3 per timestamp real, no pel nom; cada tram d'àudio
  es busca independentment. Si hi ha buits, no s'avança el log.
- Les gravacions s'han de fer amb rellotges correctament sincronitzats.
  En el cas EF6T, offset i deriva zero coincideixen amb la prova manual.
  No cal recalibrar cada concurs si totes dues màquines tenen UTC correcte.
- Si detectes un desfasament constant, pots ajustar manualment l'offset:
  positiu vol dir que es llegeix una posició més avançada del MP3.
  La deriva, expressada en segons/hora, és opcional i es calcula respecte
  de l'inici de cada fitxer. Valors positius consumeixen més àudio per segon.
- Es conserva la separació de canals. Si una altra gravació és a l'inrevés,
  activa l'opció d'intercanviar-los.
- Els buits de més de 0,25 s bloquegen l'exportació per defecte. Pots
  autoritzar silenci explícitament. Els petits buits també conserven el
  temps original.
- No hi ha reconeixement automàtic de CW ni ajustos basats en indicatius.

## 3. Llegir el vídeo

- **NEXT QSO**: següent indicatiu del DXN per a cada ràdio; es mostra
  des del QSO anterior fins al seu registre. Si no n’hi ha més, apareix —.
  És una anticipació del log, no una detecció de CW en temps real.
  No altera el rate ni l’historial.

- R1 blau, R2 taronja. Al Technical Stereo, els espectrogrames són els
  canals dels auriculars, amb la ruta estimada a l'instant actual.
- **RX1/RX2** (verd): ràdio o ràdios amb recepció activa estimada.
  **TX1/TX2** (vermell): probable ràdio transmissora; quan una transmet,
  se suposa que les dues orelles escolten l'altra.
- La detecció compara els canals en blocs de 20 ms i busca una breu
  supressió de canal quan acaba un interval d'àudio duplicat. No és
  telemetria PTT ni detecció dels punts i ratlles del CW propi.
  `TX ? · MONO RX` significa àudio duplicat amb transmissor no identificable;
  `ROUTE UNKNOWN` significa que no hi ha prou evidència. El principi o
  final d'un clip, el silenci o altres configuracions SO2R poden ser ambigus.
  Els llums no modifiquen ni l'àudio, ni el log, ni el rate.
- A la UI, **RX/TX en cas de dubte** permet triar entre l'estat
  desconegut (per defecte) i «Assumeix RX1 + RX2». En aquest últim
  cas s'encenen els dos RX, es manté TX apagat i s'indica
  `RX1 + RX2 ASSUMED`. Només canvia la presentació dels estats dubtosos,
  incloent els blocs d'àudio mono sense transmissor identificable.
- Rate QSO/h: finestres mòbils d'1, 10 i 60 minuts, amb el log complet
  anterior al fragment. El recompte és el dels contactes registrats,
  no una predicció.
- `+` indica un nou multiplicador CQ WW a la banda (zona o país).
  `×` marca QSO exclòs, duplicat o invàlid.
- L'opció «Només vàlids» exclou aquestes entrades de les estadístiques,
  però no les amaga del log.

## 4. API Python

Els mòduls són independents del servidor web. Totes les funcions operatives
tenen docstrings NumPy-style en anglès. Exemple des de l'arrel del projecte:

```python
from pathlib import Path

from cw_replay.audio import probe_recording
from cw_replay.dxlog import load_contest
from cw_replay.render import render_video
from cw_replay.statistics import select_clip

directory = Path("contests/CQWW")
contest = load_contest(directory / "EF6T_CQWWCW_2026.dxn")
recordings = [
    probe_recording(path)
    for path in sorted(directory.glob("*.mp3"))
    if not path.name.endswith("_0001.mp3")  # Només si és una prova.
]

clip = select_clip(contest.qsos, first=10, last=50, before=8, after=3)
render_video(contest, recordings, clip, Path("output/fragment.mp4"),
             preview=True, style="technical", assume_rx=False)
```

| Mòdul | Responsabilitat |
|---|---|
| `models.py` | Dataclasses immutables: QSO, Contest, Recording, Clip… |
| `dxlog.py` | Lectura de SQLite i temps UTC, sense modificar l'original |
| `audio.py` | Metadades, cobertura, extracció estèreo, espectrogrames |
| `statistics.py` | Selecció de QSOs, finestres de rate i historial |
| `dashboard.py` | Disseny clàssic i primitives de dibuix |
| `technical.py` | Disseny Technical Stereo i indicadors RX/TX |
| `routing.py` | Estimació de la ruta d’auriculars a partir de l’àudio |
| `render.py` | Orquestració i codificació de l'MP4 amb FFmpeg |
| `server.py` | Endpoints locals, seguiment d'exportacions |
| `web/` | HTML, CSS i JS sense framework |

Per veure una docstring: `help(select_clip)`. Es pot instal·lar el nucli
Python amb `pip install -e .`; la interfície requereix l'arrel del
projecte i FFmpeg/FFprobe i les fonts DejaVu Sans (inclosos al Docker).

## 5. Desenvolupament i proves

```sh
python -m pip install -e '.[dev]'
ruff check .
ruff format --check .
python -m unittest discover -s tests -v
node --check web/app.js
```

Per aplicar format i correccions automàtiques: `ruff check --fix .` i
`ruff format .`. Les proves d'àudio necessiten FFmpeg al PATH.

El Docker no inclou dependències de desenvolupament. No cal Node per
executar l'aplicació, només per verificar sintaxi JavaScript.

## 6. Abast i limitacions del MVP

- Validat amb DXN de CQ WW CW 2026 amb radio IDs R1/R2 i un MP3 original.
  Altres esquemes DXN o identificadors de ràdio poden requerir adaptació.
- Els multiplicadors automàtics estan implementats només per CQ WW.
- Un únic usuari i una exportació alhora; servidor local, no publicar a Internet.
- Exportacions de fins a 60 minuts. La mostra és de fins a 30 segons.
- La font d'àudio es processa a 8 kHz estèreo (la mostra real de DXLog
  també era 8 kHz); l'MP4 final usa H.264 + AAC estèreo.
- No incorpora els MP3 ni els logs privats de la prova.
- Previsualització 960×540 a 15 FPS; exportació 1920×1080 a 30 FPS.
  Cada exportació conserva el timeline, no accelera ni retalla silencis.
