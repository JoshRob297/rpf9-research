# Metadatos PSO / PSIN / RBF0 en todo el paquete retail

[English](PSO-META.md) · **Español**

Este documento amplía `docs/PSIN.es.md` (la cadena de chunks, recorrida sobre muestras) y
`docs/CONTAINERS-ETPF-EDUP-PSIN.es.md` (las tablas de índice) con un **censo del paquete
completo**: cada inicio de stream `PSIN` y `RBF0` encontrado en los 22 archivos RPF9, clasificado
por forma de chunks. Cada cifra está en `raw/pso_summary.txt`, producido con:

```sh
python3 tools/pso_inspect.py --summary <game_dir>
```

No se registran nombres de assets, cadenas del juego ni bytes de payload; solo etiquetas,
conteos y formas.

## Alcance

| medido | valor |
|---|---|
| archivos escaneados | 81 (223,525,022,656 bytes) |
| archivos RPF9 | 22 |
| archivos `.ttpf` (`RDS5`) | 57 — no se escanean aquí; sus cabeceras las cubre `tools/ttpf.py` / `docs/TEXTURES.es.md` |
| otros archivos | 2 |

Los streams se localizan en su inicio crudo dentro de cada archivo. Los mayores de 64 KiB se
reensamblan a partir de bloques contiguos de 64 KiB (`--no-reassemble` lo desactiva).

## PSIN: dos familias, no una

| medido | valor |
|---|---|
| inicios de stream `PSIN` | 18,640 |
| reensamblados (> 64 KiB) | 1,019 |
| lógicamente válidos (la cadena cierra) | 18,465 / 18,640 |
| variante `lsch_chain` | 18,578 |
| variante `pmap_chain` | 62 |

Formas de chunks, paquete completo:

```
18,405  PSIN -> LSCH -> LENM -> LSNS -> LGID -> LRSC -> CHKS
   173  PSIN -> LSCH -> LENM -> LSNS
    55  PSIN -> PMAP -> PSCH -> PSIG -> STNS -> CHKS
     5  PSIN -> PMAP -> PSCH -> PSIG -> STDN -> STNS -> CHKS
     1  PSIN -> PMAP -> PSCH -> PSIG -> STFN -> STNS -> CHKS
     1  PSIN -> PMAP -> PSCH -> PSIG -> STDN -> STNS
```

- La familia **`lsch_chain`** es la que `docs/PSIN.es.md` ya describe sobre muestras; el censo
  confirma que es el 99.7% de todos los streams `PSIN`.
- La familia **`pmap_chain`** (`PMAP`, `PSCH`, `PSIG`, tablas de cadenas `STNS` / `STDN` /
  `STFN`) aparece solo en `data.rpf` (56), `anim.rpf` (3) y `packs.rpf` (3). Sus etiquetas
  coinciden con los nombres de sección PSO clásicos de RAGE (`PMAP` mapa, `PSCH` esquema, `PSIG`
  firma), lo que la hace el pariente más cercano del formato PSO de GTA V / RDR2. Su geometría
  estructural de cabeceras/tablas la parsea `tools/pso_inspect.py` (§Herramienta); el significado y
  la semántica a nivel de campo de sus payloads quedan **no determinados** aquí.
- Las 173 cadenas cortas `PSIN -> LSCH -> LENM -> LSNS` terminan antes de `LGID` y `CHKS`; no se
  cuentan como cadenas válidas. Si son lecturas truncadas o una forma corta legítima queda
  **no determinado**.

Dónde vive `PSIN` (inicios de stream): `levels.rpf` 6,982 · `story000.rpf` 5,348 ·
`story000_script.rpf` 2,309 · `data.rpf` 2,281 · `script.rpf` 1,012 · `packs.rpf` 586 ·
`shared_minigame000.rpf` 73 · `navmeshes.rpf` 22 · `anim.rpf` 18 · `core_restofworld.rpf` 6 ·
`story000_restofworld.rpf` 3. Los otros 11 archivos no tienen ninguno (incluidos `audio.rpf`,
`movies.rpf`, `shaders.rpf`, `textures.rpf` y los `*_bvh4.rpf`).

## RBF0: el árbol de formato binario de RAGE

| medido | valor |
|---|---|
| inicios de stream `RBF0` | 1,278 |
| reensamblados (> 64 KiB) | 21 |
| lógicamente válidos | 1,268 / 1,278 |
| variante `rage9_ext` | 1,275 |
| variante `classic` | 3 |

`data.rpf` contiene 1,263 de los 1,278 inicios (los 1,263 válidos). Censo de tipos de nodo,
paquete completo:

| tipo de nodo | conteo |
|---|---|
| `0x00` (abre elemento) | 505,386 |
| `close_0xffff` | 505,320 |
| `data_0xfdff` | 275,113 |
| `0x60` | 87,322 |
| `0x40` | 38,594 |
| `0x10` | 38,156 |
| `0x30` | 3,452 |
| `0x20` | 3,410 |
| `0x50` | 10 |

- Aperturas y cierres difieren en 66 en todo el paquete; solo en `data.rpf` coinciden exacto
  (475,461 / 475,461). La diferencia viene de los 10 streams que no validan (`levels.rpf` 0/9,
  `packs.rpf` 0/1), consistente con streams cortados en un borde de bloque.
- `classic` (3 streams, todos en `data.rpf`) es el framing de nodos RBF0 conocido de títulos RAGE
  anteriores; `rage9_ext` añade el tipo de nodo `data_0xfdff`. La semántica de los tipos de
  atributo `0x10`–`0x60` queda **no determinada** aquí.

## Lo que esto no establece

- Semántica de campos dentro de `LSCH`/`LRSC` más allá de `docs/PSIN.es.md`, ni dentro de
  `PMAP`/`PSCH`/`PSIG` (más allá de la geometría estructural que parsea `tools/pso_inspect.py`).
- Ningún mapeo de estas estructuras a nombres o significado de juego.
- Los aciertos de 4 bytes `EDUP` / `ETPF` dentro de archivos se contaron (`4B hits`), pero casi
  ninguno pasa la comprobación de plausibilidad; quedan registrados solo como negativos.

## Herramienta

`tools/pso_inspect.py` (solo stdlib) recorre cadenas de chunks `PSIN`, streams de nodos `RBF0` y
las cabeceras `ETPF`/`EDUP`, valida estructura y emite texto o `--json`. Las pruebas en
`tests/test_pso_inspect.py` usan solo fixtures sintéticos.
