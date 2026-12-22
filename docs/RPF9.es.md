# Análisis del Contenedor RPF9 (GTA VI Xbox Series X|S)

[English](RPF9.md) · **Español**

## 1. Inventario de Muestras y Límites de Alcance

- `samples/` contiene ahora los **22** archivos RPF9 divididos en **78** ficheros binarios (`.head.bin`, `.q1.bin`, `.q3.bin`, `.tail.bin` y 3 `.full.bin` completos; `appdata0.head.bin` también está completo) (`raw/cabeceras2.txt`, líneas 5–6). Nota: la carpeta `samples/` del worktree solo contiene `MANIFEST.md`; los binarios viven directamente en `samples/` (sin subcarpeta `pack/`).
- En esos 78 ficheros se detectaron **77** cabeceras RPF9 validadas (**76** `archive_id` únicos: 22 externos/pack + 55 ocurrencias anidadas; `script.head.bin @0xc4000` y `script.tail.bin @0x9bcd0` se solapan) (`raw/cabeceras2.txt`, líneas 59–140).
- **Tamaños reales exactos** (`raw/cabeceras2.txt`, líneas 153–175):
  - **4 archivos completos**: `story000_bvh4.full.bin` (**5,632** B, `0x1600`), `appdata0.head.bin` (**8,880** B, `0x22b0`), `core_licenses_data.full.bin` (**13,536** B, `0x34e0`), `core_restofworld001.full.bin` (**791,984** B, `0xc15b0`).
  - **2 archivos reconstruidos por solapamiento**: `common.rpf` (**6,642,192** B, `0x655a10`) y `script.rpf` (**4,358,960** B, `0x428330`).
  - **16 archivos restantes** (`anim`, `audio`, `core_bvh4`, `core_restofworld`, `data`, `levels`, `movies`, `navmeshes`, `packs`, `shaders`, `shared_minigame000`, `shared_minigame000_bvh4`, `story000`, `story000_restofworld`, `story000_script`, `textures`): cota inferior estimada **> 16 MiB** por ausencia de solapamiento entre `head`, `q1`, `q3` y `tail` (`raw/cabeceras2.txt`, líneas 153–175).

## 2. Disposición Física del Contenedor

Todo contenedor RPF9 (externo y anidado) sigue una disposición física de 5 regiones (`raw/cabeceras.txt`, líneas 73–84; `raw/cabeceras2.txt`, líneas 153–194; `raw/toc.txt`, §§1, 5):

1. **`[0x00 .. 0x40)` (64 bytes)**: Cabecera en claro (16 enteros `uint32` little-endian).
2. **`[0x40 .. w04)` (`w04 - 64` bytes)**: Región cifrada de TOC inicial (alineada a 16 bytes; entropía Shannon `7.6043`–`7.9983` bits/byte). Dividida internamente en `w08`: `[0x40 .. w08)` (`>= 512` bytes, `34,272` B en `shaders.head.bin`) y `[w08 .. w04)` (`9` o `10` bytes/entrada cuando `w20_hi == 1`).
3. **`[w04 .. primer_payload)`**: Relleno de ceros hasta alineación de `0x1000` (4,096 bytes) en la mayoría de contenedores; en `appdata0` (`w04=0x360`), `common` (`w04=0x9580`), `story000_bvh4` (`w04=0x340`) y `core_restofworld` (`w04=0xaa0` -> RPF9 anidado inmediato en `0xaa0`), el payload #0 inicia directamente en `w04` (`raw/cabeceras2.txt`, líneas 154, 159, 171; `raw/payload.txt`, línea 171).
4. **Payloads**: Mezcla de contenidos sin cifrar (flujos zlib `78 da`, base de shaders `SGD5`, video Bink 2 `KB2n`, `EDUP`, recursos `LRSC`/`0DRP`/`CHKS`/`LGID`, contenedores `RPF9` anidados) y payloads cifrados/de alta entropía (`raw/payload.txt`, §§1–5).
5. **`[EOF - w0c .. EOF)` (`w0c` bytes)**: Tráiler cifrado al final exacto de archivos externos (precedido por `0` a `3,886` bytes en cero) y al final exacto de cada RPF9 anidado acotado (`raw/cabeceras2.txt`, líneas 153–194; `raw/payload.txt`, líneas 158–212).

## 3. Estructura de la Cabecera (`0x00 .. 0x3F`, 64 bytes LE)

> **Actualización 2026-12-21:** la escena pública ya descifra la TOC (`docs/TOC-RPF9.es.md`,
> `docs/TOC-UNLOCK.es.md`). Los roles de abajo son los nombres posteriores al descifrado; las
> etiquetas y mediciones viejas `w04`/`w08`/`w24` en `raw/cabeceras*` siguen siendo válidas como
> valores, pero `0x08` es `toc_end` (inicio de la sección trailer), el byte bajo de `0x2C` es
> `index_width`, `0x2D` son flags y `0x2E` es el descriptor del cifrado de la TOC. La TOC es un
> column store, no una tabla empaquetada de entradas.

| Offset | Tipo | Valores Observados (77 Cabeceras) | Rol y Certeza | Fuente |
|---|---|---|---|---|
| `0x00` | `u32` | `0x52504639` (`39 46 50 52`) | **Confirmada**: Magia `"RPF9"` little-endian (77/77 cabeceras) | `raw/cabeceras2.txt` líneas 7–140 |
| `0x04` | `u32` | `608` .. `219,840` (múlt. de 16) | **Confirmada**: `toc_size`, bytes leídos de entrada (cabecera + TOC cifrado + sección trailer); etiqueta vieja `w04` | `raw/cabeceras2.txt` líneas 31–140, 153–175; `docs/TOC-RPF9.es.md` §1 |
| `0x08` | `u32` | `576` .. `187,600` (múlt. de 16) | **Confirmada**: `toc_end`, fin del TOC principal / inicio de la sección trailer; etiqueta vieja `w08`. La distancia a `0x04` es la sección trailer (índices trailer + valores trailer de 8 bytes), lo que explica el ajuste histórico de 9/10/12 bytes | `raw/cabeceras2.txt` líneas 142–150; `docs/TOC-RPF9.es.md` §1, §5 |
| `0x0c` | `u32` | `48` .. `135,600` (múlt. de 16) | **Confirmada**: `trailer_block_len`, largo del bloque tras la última entrada; el juego no lo lee (la clave `0x10000003` no está en el ejecutable 1.0.2.1) | `raw/cabeceras2.txt` §5–6; `docs/TOC-RPF9.es.md` §1–2 |
| `0x10..0x17` | `u64` | Valor único de 64 bits por archivo | **Indeterminada**: Identificador / salt único (76/76 únicos); no altera `0x40..0x5f` ni el bloque 0 del tráiler | `raw/cabeceras2.txt` líneas 60–140 |
| `0x18` | `u32` | `0x00047a00` (`293,376`) | **Confirmada**: `u16` bajo = `00 <letra de plataforma>` (`z` en Xbox Series); `u16` alto = `chunk_dir_len` (registros de chunk de la sección A, `4` en este paquete) | `raw/cabeceras2.txt` líneas 31–140; `docs/TOC-RPF9.es.md` §1, §3 |
| `0x1c` | `u32` | `0x00000150` (`336`) | **Confirmada**: `chunk_data_len`, largo en bytes de la sección B; `0x150` en las 77 cabeceras de este paquete | `raw/cabeceras2.txt` líneas 31–140; `docs/TOC-RPF9.es.md` §1, §3 |
| `0x20` | `u32` | `0x00010003`..`0x00020007` | **Confirmada**: `u16` bajo = `columns`, `u16` alto = `trailer_columns`; las columnas trailer viven en la sección trailer | `raw/cabeceras2.txt` líneas 146–150; `docs/TOC-RPF9.es.md` §1, §3 |
| `0x24` | `u32` | `1` .. `3,224` | **Confirmada**: conteo declarado exacto de entradas (comprobado en archivos completos chicos y por el parser de columnas) | `raw/cabeceras2.txt` líneas 177–194; `docs/TOC-RPF9.es.md` §1, §3 |
| `0x28` | `u32` | 5 valores discretos (`0xd98004d5`, `0xda72573e`, `0xc0a92754`, `0xd5c19f6b`, `0x5a5b4c6f`) | **Plausible**: clase de archivo asignada por el build según el conjunto de tipos; **no** es índice de clave | `docs/TOC-RPF9.es.md` §1–2; `docs/TOC-UNLOCK.es.md` |
| `0x2c` | `u32` | `0x00090f01` (`w24<=194`) o `0x00090f02` (`w24>=265`) | **Confirmada**: byte `0x2c` = `index_width` (`1`, `2` o `4`); byte `0x2d` = flags (bit 0: secciones alineadas a 16); byte `0x2e` = descriptor `crypt`; byte `0x2f` cero | `docs/TOC-RPF9.es.md` §1–2 |
| `0x30` | `u32` | `0x00000010` (`16`) | **Confirmada**: `digest_len`, bytes de la sección B tras el chunk de firma (`0x10` en las 77 cabeceras) | `docs/TOC-RPF9.es.md` §1–3 |
| `0x34..0x3c` | `3xu32` | `0, 0, 0` | **Cero confirmado**: Relleno reservado en las 77 cabeceras | `raw/cabeceras2.txt` líneas 31–140 |

**Coherencia con tamaño real**: En los 4 archivos completos y 2 reconstruidos por solapamiento (`appdata0` `8,880`, `story000_bvh4` `5,632`, `core_licenses_data` `13,536`, `core_restofworld001` `791,984`, `common` `6,642,192`, `script` `4,358,960`), se cumple `w04 + w0c <= real_size` y **ninguno** de los 16 campos `u32` almacena el tamaño total (`size_in_hdr=False`, `raw/cabeceras2.txt`, líneas 153–175).

## 4. Hallazgos en Payloads (`raw/payload.txt`)

- **Flujos zlib `78 da` válidos (`raw/payload.txt`, líneas 4–115)**: **16,213** flujos válidos en los 78 archivos: **477** XML (`CDataFileMgr__ContentChangeSetDef`, `CDataFileMgr__ContentDef`, `SSetupData`, metadatos de juego), **4,066** `PSIN` (scripts compilados), **872** `0DRP`, **4,357** `rsc50` (`\x00*8...0x50` recursos paginados RAGE, p. ej. 22 grupos / 29 chunks en `core_restofworld001 @0x1000`) y **6,441** binarios/otros (incluidos bloques de microcódigo shader en `shaders.q3/tail.bin`).
- **Bloque `SGD5` de shaders (`raw/payload.txt`, líneas 117–154)**: Localizado en `shaders.head.bin @0x9000` (`magic="SGD5"`, `u04=0xa08b72b3`, `u08=0x60555dc2`, `sub_count_u32=33`, `first_section_bytes=2112` terminando en `0x9858`). Contiene **31** tablas secuenciales de registros de 8 bytes (`2,419` registros `[b0, b1, idx_u16, hash_u32]` en `[0x9030..0xdf68)`), seguidos de **737** símbolos `[VDHGMCP]S_*_Wrapped` en `shaders.head.bin` (`133` en `shaders.q1.bin`).
- **Contenedores `RPF9` anidados (`raw/payload.txt`, líneas 156–212)**: **55** ocurrencias (**54** `archive_id` únicos). Se reconstruyó el tamaño exacto en **29** contenedores acotados (por bloque 0 conocido de tráiler o ceros previos al siguiente RPF9, p. ej. `core_licenses_data @0x1000` = `7,760` B, `core_restofworld001 @0x1000` = `785,200` B, `core_restofworld @0xaa0` = `912` B, `script @0x1000` = `797,584` B, `anim @0x5000` = `4,896` B, `levels @0x1c000` = `197,776` B, `textures @0x1000` = `2,249,840` B); los **26** restantes quedan truncados o sin cota superior en la ventana.
- **Otras firmas sin cifrar**: `KB2n` (`movies.head/tail.bin`), `EDUP` (`core_restofworld001 @0xc14a0` correspondiente a `ttdb/globalduplicates`, `shared_minigame000.tail @0x3fe8f0`, `story000.tail @0x3f7af0`), `LRSC`/`0DRP`/`CHKS`/`LGID`.

## 5. Criptografía, Ataque por lo Chico y Tabla de Hipótesis

- **Cifrado de TOC y Tráiler (`raw/toc.txt`; `raw/toc-chico.txt`)**:
  - Las 77 cabeceras presentan TOCs de alta entropía (`[0x40..w04)`) con prefijo idéntico de 32 bytes `5f08daab...` en `[0x40..0x60)` y divergencia sin duplicados internos ni reutilización de flujo (`XOR ent=7.57..7.71`) desde `0x60`.
  - Los tráileres `[EOF - w0c .. EOF)` muestran **colisiones exactas de bloque 0** gobernadas únicamente por `(w24, w20_hi)` (`w24=1 -> aa0405b9...`, `w24=2 -> b7da7c1d...`, `w24=3 -> f11ce775...`, `w24=4 -> 5a178c51...`, `w24=10 -> e0b5ed97...`, `w24=22 -> bae2486f...`, `w24=39 -> 9b038e98...`), y **colisiones exactas de 32 bytes (bloque 0 + bloque 1)** cuando coinciden `(w24, w20_hi, w0c)` entre archivos sin relación: `appdata0` vs `script @0x1000` (`w24=2, w0c=64`) y `core_licenses_data` vs `story000_bvh4` (`w24=4, w0c=144`), divergiendo en el bloque 2 (`[32..)`) donde inician los nombres propios de cada archivo (`raw/toc-chico.txt`, H-C4).
- **Estado tras descifrado (2026-12-21)**: el cifrado es una construcción AES-256 guiada por tablas en modo CBC; los key blobs, tablas e IVs fijos se leen en tiempo de ejecución del ejecutable del usuario con herramientas públicas y con nuestro `tools/toc_unlock.py`. Este repo no publica material de clave. El experimento con claves RPF7 era solo control negativo. Ver `docs/TOC-RPF9.es.md` §2 y `docs/TOC-UNLOCK.es.md`.

| ID | Hipótesis | Qué predice | Cómo se probó y evidencia | Resultado |
|---|---|---|---|---|
| H1 | RPF9 abre con cabecera en claro de 64 bytes y `w04` cierra la TOC | TOC no nula va de `0x40` a `w04 - 1`, seguida de ceros o payload #0 | Verificado en las 22 cabeceras externas (`raw/cabeceras.txt` §4; `raw/cabeceras2.txt` §5) | **confirmada** |
| H2 | Un campo de cabecera guarda el tamaño total del archivo | Alguno de los 16 `u32` iguala el tamaño exacto | Contrastado contra 4 archivos completos + 2 por solapamiento (`raw/cabeceras2.txt` §5, `size_in_hdr=False`) | **refutada** |
| H3 | Existen rutas ASCII en claro al final (`tail`) o en TOCs chicas | Rutas legibles de baja entropía en `[0x40..w04)` o `[EOF-w0c..EOF)` | Entropía `7.42`–`7.96` en EOF; 0 cadenas de ruta en `appdata0`, `story000_bvh4`, `core_licenses_data`, `core_restofworld001` (`raw/toc.txt` §5; `raw/toc-chico.txt` H-C1) | **refutada** |
| H4 | `w0c` es la longitud del tráiler cifrado en `[EOF - w0c .. EOF)` | Todo contenedor externo y anidado cierra con `w0c` bytes de alta entropía | Verificado en los 4 completos externos + 29 RPF9 anidados acotados (`raw/cabeceras2.txt` §5; `raw/payload.txt` §4) | **confirmada** |
| H5 | La TOC `[0x40..w04)` usa AES-ECB | Bloques de 16 B repetidos dentro de TOCs grandes | 0 duplicados intra-TOC en 62,487 bloques (`raw/toc.txt` §2) | **refutada** |
| H6 | La TOC `[0x40..w04)` usa cifrado de flujo / CTR de nonce fijo | `C1 ^ C2` desde `0x60` exhibe baja entropía y muchos ceros | `C1 ^ C2` da entropía `7.57`–`7.99` incluso en pares chicos `w24=2,4` (`raw/toc.txt` §3; `raw/toc-chico.txt` H-C6) | **refutada** |
| H7 | La TOC usa cifrado por bloques encadenado (ej. AES-CBC IV fijo) sobre prefijo de 32 B | `[0x40..0x60)` coincide entre archivos y diverge desde `0x60` | `5f08daab...` en `0x40..0x5f` en todos los RPF9; 0 duplicados internos (`raw/toc.txt` §2–§3) | **confirmada**; ahora resuelta como AES-256 guiado por tablas en CBC con claves externas (`docs/TOC-RPF9.es.md` §2) |
| H8 | El ancho de `[w08..w04)` sigue `9`/`10` B por entrada `w24` (`w20_hi==1`) | `w04-w08 == ceil(9*w24/16)*16` (`w2c_b0=1`) o `ceil(10*w24/16)*16` (`w2c_b0=2`) | Probado en las 77 cabeceras: **54/54** (`9 B`) y **15/15** (`10 B`) exactos para `w20_hi==1`; `8/77` `w20_hi==2` usan paso mayor | **confirmada como tamaño de sección trailer**; `[w08..w04)` es la sección trailer, no una tabla empaquetada (`docs/TOC-RPF9.es.md` §5) |
| H9 | Los payloads dentro de RPF9 van cifrados uniformemente | No existen cabeceras legibles ni flujos zlib | **16,213** flujos zlib `78 da` válidos, `SGD5`, `KB2n`, `EDUP`, `LRSC`, 55 `RPF9` anidados (`raw/payload.txt` §§1–5) | **refutada** |
| H10 | Las claves públicas de RPF7 descifran la TOC de RPF9 | Claves estáticas de RPF7 producen TOC legible | No aplica: RPF9 usa sus propias tablas AES-256 white-box y claves del ejecutable (`docs/TOC-RPF9.es.md` §2) | **refutada / superada** |
| H11 | `w24` es el conteo exacto de entradas del contenedor | Los payloads contables en archivos completos igualan `w24` | Medido `4==4` (`story000_bvh4`), `2==2` (`appdata0`), `4==4` (`core_licenses_data`), `2==2` (`core_licenses_data @0x1000`), `6==6` (`core_restofworld001`), `22==22` grupos (`core_restofworld001 @0x1000`) (`raw/cabeceras2.txt` §6) | **confirmada** |
| H12 | Archivos completos chicos guardan tamaños/offsets `u16`/`u32` en claro dentro de TOC o tráiler | Tamaños conocidos (`433`, `496`, `4720`, `0x340`, `0x1000`) aparecen en `[0x40..w04)` o `[EOF-w0c..EOF)` | 0 aciertos `u32le`/`u32be`/`u16le` en los 4 completos chicos; 1 coincidencia aleatoria `u16be` (`raw/toc-chico.txt` H-C2) | **refutada** |
| H13 | El tráiler `[0..32)` codifica `(w24, w20_hi, w0c)` y `[32..)` guarda los nombres | Mismo `(w24, w20_hi)` comparte `blk0`; mismo `(w24, w20_hi, w0c)` comparte `blk0..1` y diverge en `blk2`; `32 + sum(len(ruta)+1) <= w0c` | Confirmado en `(2,64)` `appdata0` vs `script @0x1000`, `(4,144)` `core_licenses` vs `story000_bvh4` y sumas `137<=144`, `143<=144`, `215<=240` (`raw/toc-chico.txt` H-C4, H-C5) | **confirmada** (rol de cabecera 32B y capacidad); formato interno de cadenas **indeterminada** sin clave |
