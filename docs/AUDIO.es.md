# Contenedores de audio y entramado de streams (`ADAT`, Opus, XMA2, PCM)

[English](AUDIO.md) · **Español**

Este documento especifica el contenedor de bancos de audio de RAGE 9 (`ADAT`) y los formatos de stream embebidos medidos en solo lectura sobre el paquete retail (`raw/audio_summary.txt`), junto con la medición inicial de resultado negativo en `audio.head.bin` / los primeros 60 streams zlib (`§7`).

Solo conteos, offsets e histogramas de formato — no se publica ningún payload de audio, ninguna lista de nombres de assets ni ningún código descompilado.

---

## 1. Dónde vive `ADAT` (y por qué falta `AWC`)

El muestreo inicial de `audio.rpf` (`§7`) infló los primeros 60 streams zlib en `audio.head.bin` y no encontró magia `ADAT` ni `AWC`, porque los primeros **18.6 MiB** (`19,509,248` B, `[0x0 .. 0x129b000)`) de `audio.rpf` son una región anidada `RPF9` de metadatos, no de bancos de audio (`raw/audio_summary.txt` §§3–4). El escaneo completo del corpus retail establece dónde residen los contenedores de audio:

1. **`audio.rpf` (`28,543,454,672` B / `26.58` GiB)** contiene **104** cabeceras `9FPR` válidas (`1` externa + `103` contenedores anidados) y **7,162** bancos de audio `ADAT` (**7,159** alineados a fronteras de `4,096` bytes + **3** sin alinear a 4 KiB en offsets de 16 bytes `0x2354370`, `0x1129db950`, `0x28022ed20`; además de **12** coincidencias aleatorias falsas de 4 bytes `ADAT` dentro de datos comprimidos) (`raw/audio_summary.txt` §§1, 4).
   - **Prefijo `[0x0 .. 0x129b000)`**: Contiene la cabecera `9FPR` externa (`0x0`), el primer `9FPR` anidado (`0x2000`) y **838** streams zlib (**820** de exactamente `65,536` B; **14** con la firma `0x045a88ea` de `audMetadata`), seguidos del segundo `9FPR` anidado (`0x1294000`) (`raw/audio_summary.txt` §§3–4).
   - **Tramo de bancos de audio `[0x129b000 .. EOF)`**: Los **7,162** contenedores `ADAT` abarcan **28,505,691,532** bytes (`26.55` GiB, **99.87%** de `audio.rpf`) y alojan **1,606,241** ranuras de stream y **7,652,865** chunks (`22,687,824,934` B / `21.13` GiB en chunks `0x55` `DATA`) (`raw/audio_summary.txt` §1).
2. **`pack/shared_minigame000/shared_minigame000.rpf` (`810,581,008` B)** contiene **638** contenedores `ADAT` alineados a 4 KiB (**4,334** ranuras de stream, **23,048** chunks, `359,078,504` B de tramo), dos de los cuales también aparecen en las muestras del repositorio (`shared_minigame000.head.bin` en `0x95000` y `shared_minigame000.q1.bin` en `0x1b60fc`) (`raw/audio_summary.txt` §§1–2, 4).
3. **`pack/story000_restofworld/story000_restofworld.rpf` (`198,354,992` B)** contiene **15** contenedores `ADAT` alineados a 4 KiB (**76** ranuras de stream, **115** chunks, `8,908,216` B de tramo) (`raw/audio_summary.txt` §1).
4. **Escaneos negativos**: Otros diez archivos `.rpf` raíz (`common`, `data`, `script`, `shaders`, `textures`, `appdata0`, `packs`, `anim`, `navmeshes`, `movies`) devolvieron **0** contenedores `ADAT` alineados a 4 KiB y **0** cabeceras `AWC` alineadas a 4 KiB (`raw/audio_summary.txt` §3). Nota: `levels.rpf` (`76,155,065,056` B = `70.9` GiB) y los restantes `.rpf` de `pack/*` no se escanearon exhaustivamente en `raw/audio_summary.txt` (`raw/audio_summary.txt` §4).

No se observó ninguna magia de cabecera `AWC` independiente en los archivos escaneados (`ADAT` es el formato contenedor de RAGE 9 que porta la disposición de chunks de audio de RAGE).

---

## 2. Cabecera `ADAT` y tablas de streams y chunks

Todos los **7,815** bancos `ADAT` retail (`7,162 + 638 + 15`) se analizan con **0** errores de parseo y **0** fallos de validación (`raw/audio_summary.txt` §1).

### 2.1 Prefijo fijo de 16 bytes (`0x00 .. 0x0F`, Little-Endian)

| Offset | Tipo | Valores observados | Rol y certeza | Fuente |
|---|---|---|---|---|
| `0x00` | `char[4]` | `b"ADAT"` (`0x54414441` LE) | **Confirmado**: Magia del banco de audio (`7,815 / 7,815`) | `raw/audio_summary.txt` §1 |
| `0x04` | `u16` | `1` | **Confirmado**: Versión del formato contenedor (`7,815 / 7,815`) | `raw/audio_summary.txt` §1 |
| `0x06` | `u8` | `0x02`, `0x21`, `0x25`, `0x61` | **Máscara de bits confirmada**: Flags de disposición que controlan las secciones de cabecera (`§2.2`) | `raw/audio_summary.txt` §1 |
| `0x07` | `u8` | `0xff` | **Constante confirmada**: `0xFF` en los `7,815` contenedores; su significado exacto está **no determinado** | `raw/audio_summary.txt` §1 |
| `0x08` | `u32` | `0 ..` (`1,606,241` en `audio.rpf`) | **Confirmado**: `stream_count` (dos bancos vacíos en `audio.rpf` tienen `stream_count = 0`, `header_size = 20`) | `raw/audio_summary.txt` §§1, 4 |
| `0x0c` | `u32` | `20 ..` | **Confirmado**: `header_size` en bytes; los chunks de metadatos/datos se ubican en `[header_size ..)` relativos al inicio del `ADAT` | `raw/audio_summary.txt` §1 |

### 2.2 Variantes de `flags` (`+0x06`) y disposición de tablas

Solo aparecen cuatro combinaciones de flags en los **7,815** contenedores (`audio.rpf`: `0x02` = `2,071`, `0x21` = `1,273`, `0x25` = `3,008`, `0x61` = `810`):

| Bit de flag | Nombre / Rol | Comportamiento observado y certeza |
|---|---|---|
| `0x01` | `VARIABLE_CHUNKS` (`0x21`, `0x25`, `0x61`) | **Confirmado**: Inserta tabla `u16[stream_count]` de índices de inicio de chunk, `u32` `bank_tag` (`0x04xxxxxx` en los `5,091` bancos con `flags & 0x01` de `audio.rpf`; `raw/audio_summary.txt` §4) y `u32[stream_count]` auxiliares antes de la tabla empaquetada `u32[stream_count]` de IDs de stream. Si está a `0` (`0x02`), los tres se omiten y solo está presente `u32[stream_count]`. |
| `0x02` | `FLAT_STREAM_IDS` (`0x02`) | **Confirmado**: Cabecera mínima (`16 + 4 * stream_count + 8 * chunk_count`). El rango de chunks de cada stream se decodifica directamente de los 3 bits altos (`entry >> 29`) de su ID de stream `u32` (`2,071 / 2,071` coinciden exactamente con `chunk_count` en `audio.rpf`; `raw/audio_summary.txt` §4). |
| `0x04` | `STREAMING_BANK` (`0x25`) | **Confirmado**: Banco multicanal de streaming que porta un chunk `0x48` `STREAMFORMAT` (`3,008 / 3,008` en `audio.rpf`, `7 / 7` en `shared_minigame000.rpf`, `13 / 13` en `story000_restofworld.rpf`). El stream `0` posee los chunks mientras los streams `1..N` actúan como ranuras de canal. |
| `0x20` | `PACKED_0x20` (`0x21`, `0x25`, `0x61`) | **No determinado**: Siempre activo junto con el bit `0x01` e inactivo cuando `0x02` está activo; no se aisló un efecto estructural independiente en los `7,815` contenedores. |
| `0x40` | `SPLIT_REGION` (`0x61`) | **Confirmado**: Inserta un `u32` `region2_meta_offset` en `+0x10` (justo antes de `u16[stream_count]`), apuntando al inicio de un segundo bloque de metadatos dentro del banco (`meta=True` en `810 / 810` contenedores `0x61`; `777 / 810` además tienen un chunk `0x55` `DATA` que termina exactamente en ese offset) (`raw/audio_summary.txt` §1). |

Disposición secuencial de cabecera tras `[0x00 .. 0x10)`:

1. Si `flags & 0x40`: `u32 region2_meta_offset` (`4` bytes).
2. Si `flags & 0x01`:
   - `u16 chunk_start_indices[stream_count]` (`2 * stream_count` bytes): índice acumulativo de inicio en la tabla de descriptores de chunk (`chunks[start[i] : start[i+1]]`).
   - `u32 bank_tag` (`4` bytes): etiqueta/identificador `0x04xxxxxx`; su derivación exacta está **no determinada**.
   - `u32 stream_aux[stream_count]` (`4 * stream_count` bytes): valor auxiliar de 32 bits por stream; su rol exacto está **no determinado**.
3. `u32 stream_entries[stream_count]` (`4 * stream_count` bytes): ordenados ascendentemente por los 29 bits bajos:
   - `bits [0..28]` (`entry & 0x1FFFFFFF`): **Confirmado** hash/clave de nombre de stream de 29 bits.
   - `bits [29..31]` (`entry >> 29`): **Confirmado** conteo de chunks por stream (`0..7`), coincidiendo con las diferencias de `chunk_start_indices` cuando `flags & 0x01` y sumando `chunk_count` cuando `flags == 0x02`.
4. `u64 chunk_descriptors[chunk_count]` (`8 * chunk_count` bytes, cubriendo `[pos .. header_size)`):
   - `bits [0..27]` (`q & 0x0FFFFFFF`): **Confirmado** offset en bytes del chunk relativo al inicio de `ADAT`.
   - `bits [28..55]` (`(q >> 28) & 0x0FFFFFFF`): **Confirmado** tamaño en bytes del chunk.
   - `bits [56..63]` (`(q >> 56) & 0xFF`): **Confirmado** etiqueta de chunk de 8 bits (`§3`).

---

## 3. Etiquetas de chunk y población (`raw/audio_summary.txt` §1)

Aparecen once etiquetas de chunk en los **7,652,865** chunks de `audio.rpf`, **23,048** de `shared_minigame000.rpf` y **115** de `story000_restofworld.rpf`:

| Tag | Etiqueta | Conteo `audio.rpf` | Rol, disposición y certeza |
|---|---|---:|---|
| `0x55` | `DATA` | 1,603,123 | **Confirmado**: Bitstream de audio / payload de muestras (`22,687,824,934` B en total; `99.9988%` múltiplo de `2,048` B; los `19` chunks no alineados a 2048 B coinciden con los `19` streams `pcm_s16le`). |
| `0x76` | `FORMAT` | 1,600,115 | **Confirmado**: Descriptor fijo de formato de audio de `32` bytes por stream (`1,600,115 / 1,600,115` miden `32` B) (`§4.1`). |
| `0xa3` | `SEEKTABLE` | 1,602,877 | **Confirmado**: Arreglo de posiciones de muestra `u32` LE por bloque de `2,048` bytes (`4 * (bloques + 1)` B para Opus en `769 / 769` streams inspeccionados; `4 * bloques` B para XMA2; ausente en PCM; `raw/audio_summary.txt` §§3, 6). |
| `0x36` | `PEAK` | 1,588,850 | **Plausible**: Arreglo de valores de pico/amplitud `u16` LE por ventana de 4,096 muestras (`2 * max(0, (samples_per_channel // 4096) - 1)` B en `605 / 605` streams Opus inspeccionados; `raw/audio_summary.txt` §6). |
| `0xbd` | `MARKERS` | 420,168 | **Plausible**: Registros alineados a `16` bytes con entradas `(u32 hash, u32 timestamp_u_offset)` de marcadores/cues (`32` B = `330,777`, `16` B = `88,542` de los descriptores muestreados; `raw/audio_summary.txt` §6). |
| `0xb2` | `ENVELOPE_F32` | 418,552 | **Plausible**: Secuencia de pares de `8` bytes `(u32 sample_offset, f32 valor)` espaciados cada `4,800` muestras (`100` ms a `48` kHz, floats negativos en dB) en `49 / 49` chunks muestreados (`raw/audio_summary.txt` §6). |
| `0x5c` | `RSC8_META` | 414,181 | **Contenedor confirmado / Esquema no determinado**: Recurso paginado `RSC8` embebido (magia `b"RSC8"` en `+0x00` en `100 / 100` chunks muestreados; `raw/audio_summary.txt` §6) que acompaña a streams de diálogo/voz. |
| `0x48` | `STREAMFORMAT` | 3,008 | **Confirmado**: Cabecera de banco en streaming (`12` B) + `channel_count * 16` B de descriptores de canal (`§4.2`). |
| `0x5a` | `TAG_0x5A` | 1,185 | **No determinado**: Registros estructurados de tamaño variable observados en bancos de voz/XMA2; esquema sin aislar. |
| `0xd9` | `TAG_0xD9` | 804 | **No determinado**: Tabla indexada de tamaño variable observada junto a `0x5a`; esquema sin aislar. |
| `0x68` | `MIDI` | 2 | **Confirmado**: Archivo Standard MIDI (magia `b"MThd"` / `b"MTrk"` verificada en `@0x27dcd2000 + 0x33c6a0`, `453` B; `raw/audio_summary.txt` §4). |

---

## 4. Descriptores de formato de stream (`0x76` y `0x48`)

### 4.1 `0x76` `FORMAT` (`32` bytes LE, `1,600,115` chunks en `audio.rpf`)

| Offset | Tipo | Campo | Rol y certeza |
|---|---|---|---|
| `0x00` | `u32` | `total_samples` | **Confirmado**: Total de muestras entre canales (`samples_per_channel * channels` para Opus/PCM_S16LE; `total_frames * 512` para XMA2; muestras de búfer con relleno en PCM_F32LE). |
| `0x04` | `i32` | `loop_point_samples` | **Confirmado**: `-1` (`0xFFFFFFFF`) sin bucle; `>= 0` muestra de inicio de bucle cuando hay bucle. |
| `0x08` | `u16` | `sample_rate` | **Confirmado**: Frecuencia de muestreo en Hz (`32,000` Hz y `48,000` Hz suman el `99.996%`). |
| `0x0a` | `i16` | `headroom` | **Plausible**: Margen de pico / escala de ganancia con signo en centibelios/milibelios. |
| `0x0c` | `u32` | `samples_per_channel` | **Confirmado** para Opus/PCM_S16LE/XMA2 (conteo exacto de muestras sin relleno por canal); en `pcm_f32le` (`0x02`) guarda un conteo activo menor que `+0x00`. |
| `0x10` | `u16` | `unk_0x10` | **No determinado**: Observado como `0` en los streams muestreados. |
| `0x12` | `u16` | `preskip_or_unk_0x12` | **Correlación confirmada en XMA2 / No determinado general**: `0` en Opus/PCM; igual a `ceil(samples_per_channel / 128)` (conteo de subframes de `128` muestras) en `1,818 / 1,818` streams XMA2 de `audio.rpf` (`raw/audio_summary.txt` §4). |
| `0x14` | `u16` | `loop_unk_0x14` | **No determinado**: Observado como `0` en los streams muestreados. |
| `0x16` | `i16` | `loop_flag_0x16` | **Plausible**: `-1` (`0xFFFF`) en streams sin bucle, `0` en streams con bucle (también `0` en `pcm_s16le` / `xma2` muestreados). |
| `0x18` | `u16` | `end_sample_lo16` | **Confirmado**: `(samples_per_channel - 1) & 0xFFFF` (o `0xFFFF` en algunas variantes de flag de bucle). |
| `0x1a` | `u16` | `unk_0x1a` | **No determinado**: `0xCB58` (`52,056`) aparece en `119,539` entradas entre códecs; varía por stream en otras (probado frente a códecs/frecuencias sin mapeo único; `raw/audio_summary.txt` §4). |
| `0x1c` | `u8` | `codec_id` | **Confirmado**: `0` = `pcm_s16le`, `2` = `pcm_f32le`, `5` = `xma2`, `11` = `opus`. |
| `0x1d` | `u8` | `channels` | **Confirmado**: Número de canales (`1` = mono, `2` = estéreo). |
| `0x1e` | `u16` | `reserved_0x1e` | **Cero confirmado**: `0x0000` en `1,600,115 / 1,600,115` chunks de `audio.rpf` (`raw/audio_summary.txt` §6). |

### 4.2 `0x48` `STREAMFORMAT` (`12 + 16 * channel_count` bytes LE, `3,008` bancos en `audio.rpf`)

- **Cabecera (`12` bytes)**: `u32 block_count`, `u32 block_size` (`524,288` B / `512` KiB en `2,979 / 3,008` bancos de `audio.rpf`, `6 / 7` en `shared_minigame000.rpf`, `13 / 13` en `story000_restofworld.rpf`; otros valores observados: `122,880`, `1,806,336`, `473,088`, `110,592`), `u32 channel_count` (`1 .. 8`).
- **Registro de canal (`16` bytes × `channel_count`)**: `u32 channel_hash`, `u32 sample_count`, `i16 headroom`, `u16 sample_rate`, `u8 codec_id`, `u8 flags_0x0d`, `u16 reserved_0x0e`.

### 4.3 Censo de códecs, frecuencias de muestreo y canales (`raw/audio_summary.txt` §1)

| Contenedor | Streams `0x76` | Opus (`11`) | XMA2 (`5`) | PCM_F32LE (`2`) | PCM_S16LE (`0`) | Streams `0x48` (Canales) |
|---|---:|---:|---:|---:|---:|---:|
| `audio.rpf` | 1,600,115 | 1,598,051 | 1,818 | 227 | 19 | 3,008 (3,116 ch Opus 48 kHz) |
| `shared_minigame000.rpf` | 4,315 | 4,315 | 0 | 0 | 0 | 7 (12 ch Opus 48 kHz) |
| `story000_restofworld.rpf` | 9 | 9 | 0 | 0 | 0 | 13 (54 ch Opus 48 kHz) |

- **Frecuencias de muestreo (`audio.rpf` `0x76`)**: `32,000` Hz (`1,068,339`), `48,000` Hz (`531,705`), `12,000` Hz (`30`), `28,000` Hz (`20`), `22,050` Hz (`8`), `36,000` Hz (`4`), `32,007` Hz (`3`), `11,025` Hz (`2`), `44,100` Hz (`1`), `32,016` Hz (`1`), `32,035` Hz (`1`), `32,040` Hz (`1`).
- **Canales (`audio.rpf` `0x76`)**: `1` mono (`1,582,204` = `98.88%`), `2` estéreo (`17,911` = `1.12%`). Los bancos multicanal (`3..8` canales) usan `0x48` `STREAMFORMAT` (`2,958` de 1 ch, `24` de 2 ch, `8` de 3 ch, `13` de 4 ch, `2` de 5 ch, `3` de 8 ch en `audio.rpf`; hasta `6` ch en `story000_restofworld.rpf`).

---

## 5. Entramado de paquetes `0x55` `DATA` por códec

1. **Opus (`codec_id = 11`) — Confirmado**:
   - Almacenado en **bloques de búsqueda contiguos de `2,048` bytes**. Dentro de cada bloque de `2,048` bytes, los paquetes se guardan consecutivamente como **`[u16_le packet_length][paquete Opus crudo]`** (bytes TOC observados: `0xF8`, `0xFC`, `0xDC`, `0x78`; `raw/audio_summary.txt` §6).
   - Un `u16_le == 0x0000` marca el fin de paquetes del bloque, seguido de relleno `0x00` hasta la frontera de `2,048` bytes.
   - Validado mediante `tools/audio_inspect.py --check-data` sobre muestras del repositorio: **46,726** paquetes Opus analizados (`30,558` en `audio.tail.bin`, `14,636` en `shared_minigame000.head.bin`, `1,532` en `shared_minigame000.q1.bin`) con **0** errores de entramado (`raw/audio_summary.txt` §2). Los dos archivos de muestra `shared_minigame000` son ventanas truncadas de bancos mayores, así que `--validate` reporta `Validation fails: 1` por chunks fuera de la ventana mientras los errores de parseo siguen en `0` (`raw/audio_summary.txt` §2).
2. **XMA2 (`codec_id = 5`) — Confirmado**:
   - Almacenado como **paquetes Xbox XMA2 contiguos de `2,048` bytes**, iniciando cada uno con una **cabecera de paquete XMA2 big-endian de 4 bytes** (`frameCount` = 6 bits `[26..31]`, `frameOffsetInBits` = 15 bits `[11..25]`, `packetMetadata` = 3 bits `[8..10]`, `packetSkipCount` = 8 bits `[0..7]`), `512` muestras por trama XMA2.
   - Comprobado puntualmente en `audio.rpf @0x69dbc6000` (`11 / 11` streams): `total_xma2_frames * 512 == format.total_samples`, `len(0xa3) // 4 == packets_2048` y la suma acumulada de `frameCount * 512` coincide con las entradas de `0xa3` `SEEKTABLE` (`raw/audio_summary.txt` §3).
3. **PCM de 16 bits con signo LE (`codec_id = 0`) — Confirmado**:
   - Muestras crudas `int16` little-endian sin entramado (`data_bytes == total_samples * 2`, sin `0xa3` `SEEKTABLE`; comprobado `1 / 1` en `@0x27871e000` de `audio.rpf`, coincidiendo con los `19` chunks `0x55` no alineados a 2048 B de `audio.rpf`) (`raw/audio_summary.txt` §§1, 3).
4. **PCM float de 32 bits LE (`codec_id = 2`) — Confirmado**:
   - Muestras crudas IEEE 754 `float32` little-endian sin entramado (`data_bytes == total_samples * 4`, rellenadas a múltiplos de `2,048` B, sin `0xa3` `SEEKTABLE`; comprobado `6 / 6` en `@0x697c43000` de `audio.rpf`) (`raw/audio_summary.txt` §3).
5. **`0x55` multicanal de streaming (`flags & 0x04`) — Parcialmente determinado**:
   - Comienza con `channel_count * 24` bytes de descriptores de bloque por canal (`packet_count` y conteos de muestras), seguidos de una tabla `u32` de offsets de muestra de paquete rellenada con `0x00` hasta `2,048` bytes (`0x800`; relleno cero verificado en `50 / 50` bloques streaming muestreados), tras la cual comienzan bloques Opus de `2,048` bytes (`[u16_le len][paquete Opus]`). La semántica exacta del resto de campos en la cabecera de `24` bytes por canal está **no determinada** (`raw/audio_summary.txt` §6).

---

## 6. Herramienta (`tools/audio_inspect.py`) y límites

`tools/audio_inspect.py` es un analizador, validador y escáner de archivos en Python puro (solo stdlib) (`tests/test_audio_inspect.py` verifica las cuatro variantes de flags `ADAT`, los cuatro códecs, comprobaciones de entramado y modos CLI sobre fixtures sintéticos):

```bash
python3 tools/audio_inspect.py path/to/audio.rpf --offset 0x129b000 --validate --check-data
python3 tools/audio_inspect.py --scan --validate path/to/audio.rpf --json
```

**Límites y elementos sin determinar**:
- La semilla y normalización del hash de cadenas RAGE que mapea `stream_entries[i] & 0x1FFFFFFF` y `bank_tag` a nombres de clip requiere un diccionario externo de nombres y no se intenta (`METHODOLOGY.md`).
- El bit `0x20` de `flags`, el byte `+0x07` (`0xFF`) de `ADAT`, `+0x1a` (`unk_0x1a`) de `0x76`, los esquemas de `0x5a`/`0xd9` y los campos auxiliares de la cabecera de bloque de streaming de `24` bytes permanecen **no determinados** sin correlación con el ejecutable o símbolos.
- Los archivos grandes no centrados en audio (`levels.rpf` y `pack/*` distintos de `shared_minigame000` y `story000_restofworld`) no se escanearon en su totalidad.

---

## 7. Medición inicial de muestra (`audio.head.bin` / primeros 60 streams zlib)

Conservado del estudio inicial previo al escaneo completo de `ADAT` (`raw/audio_summary.txt` §5):

- `audio.rpf` contiene **838** streams zlib en su región prefijo `[0x5000 .. 0x1294000)` (dentro del `RPF9` anidado en `0x2000`; `raw/firmas.txt`, `raw/audio_summary.txt` §4).
- Inflar los primeros 60 streams de `audio.head.bin` produjo `0xffffffff` (`6`), `0x00000000` (`5`), `0x0000803f` (`2`, float `1.0`), prefijo ASCII imprimible (`5`) y otros patrones float/PCM (`42`), con **0** magias `ADAT` o `AWC` en el offset cero de stream.
- El escaneo completo del archivo (`§1`) muestra por qué: `audio.head.bin` (`[0x0 .. 0x400000)`) termina dentro de la región prefijo `audMetadata`, **14.6 MiB** (`15,314,944` B) antes de que aparezca el primer banco de audio `ADAT` en `0x129b000`.
