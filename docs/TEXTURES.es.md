# Contenedores de texturas y geometría (TTPF y `textures.rpf`)

[English](TEXTURES.md) · **Español**

Este documento cubre dos capas medidas del almacenamiento de texturas de GTA VI:

1. **Contenedores TTPF (`RDS5` + `ETPF`)** (archivos `.ttpf` bajo `ttdb/`): especificación completa de cabecera, tabla de chunks y descriptores de textura medida en solo lectura sobre los **57** archivos `.ttpf` retail (`raw/ttpf_summary.txt`).
2. **Geometría de streams BCPack en `textures.rpf`**: mediciones de población y alineación a bloques de 16 bytes de los streams `raw` sin cabecera dentro de `textures.rpf` (conservado del estudio inicial).

Solo conteos, offsets e histogramas de formato — no se publica ningún payload de textura ni ningún nombre de asset.

---

## 1. Visión general del contenedor TTPF (`RDS5` + `ETPF`)

A lo largo de **57** contenedores `.ttpf` retail (**62,217,061,888** bytes / **57.944 GiB** en disco; **151,591,378,944** bytes / **141.180 GiB** virtuales; de `38,656` B a `2,828,296,704` B por archivo), cada `.ttpf` sigue una disposición física sin cifrar de 5 regiones (`raw/ttpf_summary.txt`, §§1–2):

1. **`[0x00 .. 0x18)` (24 bytes)**: Cabecera del contenedor `RDS5` (`6 x uint32` little-endian).
2. **`[0x18 .. 0x18 + 8*(u04-1))`**: Tabla de chunks `RDS5` (`u04 - 1` entradas de `8` bytes cada una: `u04 - 2` chunks comprimidos o en bruto más `1` centinela de fin de archivo), rellenada con ceros hasta `u10 * 256`.
3. **`[u10 * 256 .. etpf_end)`**: Directorio de texturas `ETPF`: cabecera de 16 bytes (`u04 = 0x27a` = `634`), `entry_count` × descriptores de textura de 16 bytes, y `extra_bytes = body_size - 16 * entry_count` bytes adicionales al final (siempre múltiplo de 16).
4. **`[etpf_end .. etpf_end + 32 * entry_count)` + relleno a cero**: Tabla fija de cola de `32` bytes por textura seguida de relleno `0x00` hasta `first_chunk_off` (**57/57** archivos).
5. **`[first_chunk_off .. file_size)`**: Chunks contiguos alineados a 256 bytes, comprimidos o en bruto (`1,026,833` chunks en total), cada uno limitado a **4 MiB** (`4,194,304` B) de tamaño virtual (**57/57** archivos).

---

## 2. Cabecera `RDS5` (`0x00 .. 0x17`, 24 bytes LE)

| Offset | Tipo | Valores observados (57 archivos) | Rol y certeza | Fuente |
|---|---|---|---|---|
| `0x00` | `char[4]` | `b"RDS5"` (`0x35534452` LE) | **Confirmado**: Magia del contenedor (`57/57`) | `raw/ttpf_summary.txt` §2, §4 |
| `0x04` | `u32` | `3 .. 49,311` | **Confirmado**: Conteo con centinela (`u04`). La tabla en `0x18` contiene `u04 - 1` entradas de 8 bytes (`u04 - 2` chunks + `1` centinela EOF) | `raw/ttpf_summary.txt` §§1–2 |
| `0x08` | `u32` | 32 bits bajos del tamaño virtual | **Confirmado**: 32 bits bajos del tamaño virtual total en bytes (`full_vbytes = ((u0c & 0xFF) << 32) | u08 == last_vpage * 4096`, `57/57`) | `raw/ttpf_summary.txt` §2 |
| `0x0c` | `u32` | `0x16000000` (`39/57`), `0x16000001` (`18/57`) | **Bit alto confirmado / Etiqueta plausible**: Los 24 bits altos son constantes `0x160000` (`57/57`); el byte bajo aporta el bit 32 de `full_vbytes` para contenedores `>= 4 GiB` virtuales (`18/18` en `maps`, `terrain`, `vehicles_loose`) | `raw/ttpf_summary.txt` §§2–3, §8 |
| `0x10` | `u32` | `1 .. 1,542` | **Confirmado**: Offset del directorio `ETPF` en bloques de 256 bytes (`etpf_offset = u10 * 256`). Cumple `u10 == ceil((16 + 8*u04) / 256)` en `57/57` archivos (incluyendo archivos en frontera exacta con `24 + 8*(u04-1) == u10*256` donde `ETPF` sigue inmediatamente al centinela) | `raw/ttpf_summary.txt` §2 |
| `0x14` | `u32` | `0x0` (`55/57`), `0x10000000` (`1`), `0x20000000` (`1`) | **No determinado**: Observado distinto de cero solo en `ttdb_maps_0_7.ttpf` y `ttdb_vfx.ttpf`; las pruebas frente a tamaño de archivo, tamaño virtual y límites de tabla no mostraron desplazamiento estructural | `raw/ttpf_summary.txt` §3, §8 |

---

## 3. Tabla de chunks `RDS5` (`0x18 ..`, 8 bytes/entrada)

Entre los **57** archivos hay **1,026,890** entradas en la tabla `RDS5` (**1,026,833** chunks + **57** centinelas). Cada entrada de 8 bytes `(w0, w1)` se decodifica como dos `uint32` little-endian:

| Palabra y bits | Máscara / Desplazamiento | Rol y certeza | Fuente |
|---|---|---|---|
| `w0[0..25]` | `w0 & 0x03FFFFFF` | **Confirmado**: Offset físico dividido por `256` (`offset = (w0 & 0x03FFFFFF) * 256`). Monótono no decreciente (`57/57`); el offset del centinela iguala al tamaño exacto del archivo (`57/57`) | `raw/ttpf_summary.txt` §2 |
| `w0[26..29]` | `(w0 >> 26) & 0xF` | **Confirmado**: Códec de compresión del chunk (`8` = zlib `78 da`; `1..7` = BCPack hardware de Xbox indexado por formato de bloque BCn; `0` = sin comprimir / en bruto) | `raw/ttpf_summary.txt` §5 |
| `w0[30..31]` | `w0 >> 30` | **Confirmado**: 2 bits bajos `[0..1]` del índice de página virtual de 4 KiB de 22 bits | `raw/ttpf_summary.txt` §2 |
| `w1[0..19]` | `w1 & 0xFFFFF` | **Confirmado**: 20 bits altos `[2..21]` del índice de página virtual de 4 KiB (`vpage = ((w1 & 0xFFFFF) << 2) | (w0 >> 30)`). Monótono no decreciente (`57/57`); tamaño virtual por chunk `(next_vpage - vpage) * 4096 <= 4 MiB` (`57/57`) | `raw/ttpf_summary.txt` §§1–2 |
| `w1[20..31]` | `w1 >> 20` | **Confirmado**: Conteo exacto de bytes de relleno `0x00` al final del tramo alineado a 256 bytes (`exact_payload_bytes = span_bytes - (w1 >> 20)`), verificado frente a `unused_data` de zlib en `281` chunks muestreados (`281/281`; `raw/ttpf_summary.txt` §9) | `raw/ttpf_summary.txt` §4 |

### Distribución observada de códecs de chunk (`1,026,833` chunks, `raw/ttpf_summary.txt` §5)

| `codec` | Significado | Chunks | Tramo comprimido (B) | Tamaño virtual (B) |
|---|---|---:|---:|---:|
| `0x0` | `raw` (sin comprimir; verificado `exact == vbytes` en `5/5`; `raw/ttpf_summary.txt` §9) | 5 | 70,912 | 69,632 |
| `0x1` | `bcpack_bc1` (coincide con DXGI 71/72) | 102,725 | 11,183,041,792 | 15,341,641,728 |
| `0x3` | `bcpack_bc3` (coincide con DXGI 77/78) | 35 | 7,797,504 | 10,575,872 |
| `0x4` | `bcpack_bc4` (coincide con DXGI 80) | 77 | 1,540,352 | 1,613,824 |
| `0x5` | `bcpack_bc5` (coincide con DXGI 83) | 333 | 63,622,656 | 78,245,888 |
| `0x6` | `bcpack_bc6h` (coincide con DXGI 95/96) | 268 | 71,202,304 | 82,935,808 |
| `0x7` | `bcpack_bc7` (coincide con DXGI 98/99) | 5,167 | 1,152,014,592 | 1,280,880,640 |
| `0x8` | `zlib` (stream `78 da`) | 918,223 | 49,706,867,456 | 134,772,736,000 |

Nota: `codec = 0x2` (`bcpack_bc2`) no apareció en los 57 archivos (solo existen `2` texturas `DXGI_FORMAT_BC2_UNORM` en todo el corpus).

---

## 4. Directorio de texturas `ETPF` (`@ u10 * 256`)

### 4.1 Cabecera `ETPF` (16 bytes LE)

| Offset | Tipo | Valores observados | Rol y certeza | Fuente |
|---|---|---|---|---|
| `0x00` | `char[4]` | `b"ETPF"` (`0x46505445` LE) | **Confirmado**: Magia del directorio de texturas en `u10 * 256` (`57/57`) | `raw/ttpf_summary.txt` §2, §4 |
| `0x04` | `u32` | `0x27a` (`634`) | **Constante confirmada**: Candidato a versión del formato de directorio (`57/57`) | `raw/ttpf_summary.txt` §2 |
| `0x08` | `u32` | `1 .. 17,840` (`357,115` en total) | **Confirmado**: Número de descriptores de textura de 16 bytes inmediatamente a continuación en `+0x10` | `raw/ttpf_summary.txt` §1 |
| `0x0c` | `u32` | `16 .. 543,888` | **Confirmado**: Longitud en bytes del cuerpo del directorio (`16 * entry_count + extra_bytes`). `extra_bytes` es múltiplo de 16 en `57/57` archivos (`5,402,768` B en total) | `raw/ttpf_summary.txt` §§1–2, §8 |

### 4.2 Descriptor de textura `ETPF` (`16` bytes/entrada = `4 x u32` LE)

| Palabra y bits | Expresión | Valores observados y rol | Certeza |
|---|---|---|---|
| `d0[0..13]` | `(d0 & 0x3FFF) + 1` | Ancho en texeles (`4 .. 4096`) | **Confirmado** |
| `d0[14..27]` | `((d0 >> 14) & 0x3FFF) + 1` | Alto en texeles (`2 .. 4096`) | **Confirmado** |
| `d0[28..31]` | `d0 >> 28` | `0 .. 9` (`top4 + 1 = 1 .. 10`). Coincide con `mip_count - 1` en texturas con múltiples mips; las texturas de un solo chunk aparecen tanto con `top4=0` como con `top4=1` | **Plausible** |
| `d1[0..2]` | `d1 & 0x7` | Valores `0, 1, 2, 3` (`bit 2` siempre `0`). `(d1 & 3) + 1` coincide con el número de chunks `RDS5` en `304,225 / 357,115` texturas, pero difiere en `52,890` entradas (p. ej. `(3, 3)` `41,846`, `(1, 1)` `10,818` y texturas `>4 MiB` partidas hasta en 128 chunks; `raw/ttpf_summary.txt` §9) — la semántica exacta de los bits de streaming está **no determinada** | **Parcialmente determinado / no determinado** |
| `d1[3..9]` | `(d1 >> 3) & 0x7F` | Identificador exacto de enum `DXGI_FORMAT`: **20** formatos DXGI válidos en `357,115 / 357,115` entradas | **Confirmado** |
| `d1[10..15]` | `(d1 >> 10) & 0x3F` | `slices_or_depth - 1` (`0 -> 1` en `356,418` entradas, `5 -> 6` en los `567` cubemaps, `31 -> 32` en `4` entradas (`2` `3d`, `2` `2d_array`); las `12` entradas con slices `> 6` son `3d`/`2d_array`; `raw/ttpf_summary.txt` §9) | **Confirmado** |
| `d1[16..23]` | `(d1 >> 16) & 0xFF` | Tipo de recurso: `0x20` (`2d`, `356,402`), `0x40` (`cubemap`, `567`), `0x60` (`3d`, `3`), `0xa0` (`2d_array`, `143`) | **Confirmado** |
| `d1[24..31]` | `d1 >> 24` | `12` valores de byte distintos (`0x00 .. 0x13`); las pruebas frente a dimensiones y DXGI no mostraron un mapeo unívoco (`raw/ttpf_summary.txt` §9) | **No determinado** |
| `d2[0..20]` | `d2 & 0x1FFFFF` | Índice de página virtual inicial de 4 KiB de 21 bits (`start_vpage`). Estrictamente creciente en `57/57` archivos; `etpf[0].start_vpage == rds5[0].vpage` en `57/57` archivos (soporta el salto del bit 20 en contenedores `>= 4 GiB`) | **Confirmado** |
| `d2[21..31]` | `d2 >> 21` | `36` valores distintos; correlaciona con los conteos de páginas de los chunks iniciales (`b21..25`, `b26..30`) en particiones pequeñas, pero diverge en chunks `>= 12` páginas | **No determinado** |
| `d3[0..31]` | `d3` | `0` en el `50.0%` de las entradas (`178,453 / 357,115`); `23` valores distintos de cero en entradas con partición de mips multi-nivel (`raw/ttpf_summary.txt` §9) | **No determinado** |

### 4.3 Tabla extra de `ETPF`, tabla de cola de 32 bytes y relleno a cero

- **Tabla extra** (`[etpf_off + 16 + 16*entry_count .. etpf_off + 16 + body_size)`): Total `5,402,768` bytes (`0` bytes en `data/ttdb/ui/platform.ttpf`; `64` B = `8 x u64` en `pack/core_restofworld001/data/ttdb/ui/ttdb_ui.ttpf`; `32` B = `4 x u64` en `pack/shared_minigame000/data/ttdb/terrain/ttdb_terrain_image_based.ttpf`; `2,448` B = `306 x u64` en `data/ttdb/graphics/ttdb_graphics.ttpf`). En `pack/shared_minigame000/data/ttdb/terrain/ttdb_terrain_image_based.ttpf` (`4 x u64`) y `data/ttdb/graphics/ttdb_graphics.ttpf` (`306 x u64`), los valores son `uint64` estrictamente crecientes, mientras que en `pack/core_restofworld001/data/ttdb/ui/ttdb_ui.ttpf` (`8 x u64`) no están ordenados; su estructura y propósito exactos están **no determinados** (`raw/ttpf_summary.txt` §9).
- **Tabla de cola de 32 bytes por entrada** (`[body_end .. body_end + 32 * entry_count)`): Presente en **57/57** archivos (`32` B en `data/ttdb/ui/platform.ttpf` con `1` textura, `160` B en `pack/core_restofworld001/data/ttdb/ui/ttdb_ui.ttpf` con `5` texturas), seguida estrictamente de relleno `0x00` hasta `first_chunk_off` (**57/57**). Aparecen runs ASCII imprimibles de `4..17` bytes en las `57` tablas de cola; no se aisló una disposición de cadenas consistente. Probablemente identificadores con hash/cifrados por textura o descriptores GPU — su contenido exacto está **no determinado** (`raw/ttpf_summary.txt` §9).

### 4.4 Censo de formatos DXGI y dimensiones (`357,115` entradas, `raw/ttpf_summary.txt` §§6–7)

| ID DXGI | Formato | Conteo |
|---:|---|---:|
| `71` | `DXGI_FORMAT_BC1_UNORM` | 174,674 |
| `72` | `DXGI_FORMAT_BC1_UNORM_SRGB` | 82,177 |
| `98` | `DXGI_FORMAT_BC7_UNORM` | 52,612 |
| `99` | `DXGI_FORMAT_BC7_UNORM_SRGB` | 25,226 |
| `83` | `DXGI_FORMAT_BC5_UNORM` | 6,904 |
| `80` | `DXGI_FORMAT_BC4_UNORM` | 4,656 |
| `78` | `DXGI_FORMAT_BC3_UNORM_SRGB` | 3,880 |
| `77` | `DXGI_FORMAT_BC3_UNORM` | 3,045 |
| `28` | `DXGI_FORMAT_R8G8B8A8_UNORM` | 1,774 |
| `95` | `DXGI_FORMAT_BC6H_UF16` | 1,000 |
| `54` | `DXGI_FORMAT_R16_FLOAT` | 947 |
| `65` | `DXGI_FORMAT_A8_UNORM` | 121 |
| `87` | `DXGI_FORMAT_B8G8R8A8_UNORM` | 50 |
| `96` | `DXGI_FORMAT_BC6H_SF16` | 25 |
| `61` | `DXGI_FORMAT_R8_UNORM` | 8 |
| `11` | `DXGI_FORMAT_R16G16B16A16_UNORM` | 5 |
| `91` | `DXGI_FORMAT_B8G8R8A8_UNORM_SRGB` | 4 |
| `10` | `DXGI_FORMAT_R16G16B16A16_FLOAT` | 3 |
| `29` | `DXGI_FORMAT_R8G8B8A8_UNORM_SRGB` | 2 |
| `74` | `DXGI_FORMAT_BC2_UNORM` | 2 |

Dimensiones dominantes: `1024x1024` (`97,910`), `512x512` (`80,975`), `256x256` (`58,442`), `128x128` (`38,151`), `1024x512` (`11,630`), `512x256` (`10,044`), `64x64` (`7,901`), `512x1024` (`7,863`), `256x512` (`6,033`), `2048x2048` (`5,980`).

---

## 5. Herramienta (`tools/ttpf.py`)

`tools/ttpf.py` es un analizador en Python puro (solo stdlib), validador de invariantes y generador de cabeceras DDS DX10 (`tests/test_ttpf.py` verifica fixtures sintéticos; ejecutado con `--validate` sobre contenedores retail supera `57/57`):

```bash
python3 tools/ttpf.py /ruta/al/contenedor.ttpf --validate
python3 tools/ttpf.py /ruta/al/contenedor.ttpf --json --entries --max-entries 10
python3 tools/ttpf.py --dds-header --width 1024 --height 512 --dxgi 98 --mips 6 --json
```

---

## 6. Población de streams BCPack en `textures.rpf` (medición previa)

Antes de examinar `.ttpf`, se midió `textures.rpf` por separado para caracterizar la población de streams sueltos portadores de textura:

`textures.rpf` tiene dos clases de stream: **1,365** registros `rsc50` de `0.1 KiB` de media, y **1,384** streams `raw` de `132.7 KiB` de media. Los `rsc50` son índices; los datos viven en los `raw`.

Se inflaron todos los streams `raw` de ese archivo y se midió: tamaño inflado real, su resto módulo 16, cuántos bloques de 4×4 de 16 bytes caben, y qué dimensiones de textura implican ese número de bloques.

```
streams raw             1,384
inflados sin error      1,384 (0 fallos)
bytes inflados          464.6 MiB
tamaño módulo 16        0 en 1,384 de 1,384
```

Bloques por stream:

| rango | streams |
|---|---:|
| ≤ 512 | 4 |
| 513 – 2,048 | 1,317 |
| 2,049 – 8,192 | 22 |
| 8,193 – 32,768 | 7 |
| 32,769 – 131,072 | 6 |
| > 131,072 | 28 |

Mediana: **2,048 bloques** (`32,768` texeles — `128×256` o cualquier rotación), con **1,313 de 1,384** streams llevando exactamente `2,048` bloques y `16` llevando `4,096` (`256×256`).

Al inflar los primeros cuarenta streams `raw` de `textures.rpf` no aparece **ninguna cabecera de contenedor** (`DDS `, `RSC5`, `RSC7`): empiezan directamente con datos de bloque de 16 bytes, de modo que el tamaño por sí solo no clasifica un stream suelto de `textures.rpf` como BCPack frente a BC7 sin un decodificador a nivel de bloque (mientras que los contenedores `.ttpf` registran explícitamente tanto el formato DXGI en `ETPF` como los flags de códec `zlib` frente a `bcpack_bcN` en `RDS5`).
