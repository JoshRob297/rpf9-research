# Tabla de contenidos de RPF9: column store cifrado

**Español** · [English](TOC-RPF9.md)

La tabla de contenidos de RPF9 no es una lista plana de registros de 16 bytes. En Xbox Series 1.0.2.1
es un flujo por etapas de secciones cifradas seguido de un column store: un directorio de
descriptores de columna de 24 bytes, tablas de índices por entrada y arreglos de valores por columna.
La escena pública ya la descifra; esta página registra la geometría y las columnas exactas, sin
claves, nombres, rutas ni payloads.

## 1. Campos de cabecera usados por el TOC

Todo contenedor, externo o anidado, empieza con la misma cabecera plana de 64 bytes (`docs/RPF9.es.md`).
La disposición de abajo es la que usan el juego y las implementaciones públicas que descifran la
tabla (`raw/toc_unlock_summary.txt`).

| offset | tipo | campo | papel |
|---|---|---|---|
| `0x00` | `char[4]` | magia | `9FPR` |
| `0x04` | `u32` | `toc_size` | bytes leídos de entrada: cabecera + TOC cifrado + sección trailer |
| `0x08` | `u32` | `toc_end` | fin del TOC principal; inicio de la sección trailer |
| `0x0c` | `u32` | `trailer_block_len` | largo del bloque tras la última entrada (el juego no lo lee) |
| `0x10` | `u64` | archive id | comparado por registros de enlace |
| `0x18` | `u16, u16` | `gen_letter`, `chunk_dir_len` | bytes bajos `00 <letra>` (`z` en Xbox Series); `u16` alto = nº de registros de chunk de la sección A |
| `0x1c` | `u32` | `chunk_data_len` | largo en bytes de la sección B |
| `0x20` | `u16` | `columns` | número de descriptores de columna |
| `0x22` | `u16` | `trailer_columns` | últimas N columnas que viven en la sección trailer |
| `0x24` | `u32` | `entries` | conteo declarado de entradas |
| `0x28` | `u32` | `class` | clase de archivo asignada por el build; el juego no la usa |
| `0x2c` | `u8` | `index_width` | ancho de índice por entrada: `1`, `2` o `4` bytes |
| `0x2d` | `u8` | `flags` | bit 0: las secciones están alineadas a 16 |
| `0x2e` | `u8` | `crypt` | descriptor del cifrado del TOC: `>> 1` selecciona clave/IV fijo; bit 0 = modo de flujo |
| `0x30` | `u32` | `digest_len` | bytes de la sección B tras el chunk de firma |

Las etiquetas previas al descifrado `w04`/`w08`/`w24` en `raw/cabeceras/` corresponden a
`toc_size`, `toc_end` y `entries`; las mediciones siguen siendo válidas, solo ahora su papel está
resuelto.

## 2. Cifrado y material de clave

El cifrado del TOC es una construcción AES-256 de 128 bits guiada por tablas en modo CBC (16
S-boxes de entrada, 16 T-tables, 60 palabras de ronda y 16 output S-boxes por clave; 13 rondas
T-table más la ronda final). Las tablas y los key blobs se leen del `game_scarlett_master.exe` del
usuario (o los aporta el usuario); este repositorio no publica material de clave.

Hay tres flujos cifrados:

1. `[0x40 .. ab_end)` con clave e IV fijos seleccionados por `crypt >> 1`
   (`ab_end = A_end + chunk_data_len - digest_len`).
2. El resto `[ab_end .. toc_end)` con la clave e IV guardados en el chunk id `1` del TOC.
3. La sección trailer `[toc_end .. toc_size)` como segundo flujo CBC con la clave e IV del chunk 1,
   reiniciando desde el mismo IV.

El chunk id `5` describe un bloque final protegido por la clave `0x10000003`, ausente en el ejecutable
1.0.2.1, y sigue sin poder leerse. La primera clave se elige por id; el campo `0x28` de la cabecera no
es un índice de clave.

## 3. Secciones dentro de `[0x40 .. toc_size)`

```
A  directorio de chunks en 0x40: n × { u16 id, u16 0, u32 offset_into_B }, rellenado a 16
B  datos de chunks en A_end: por id (1 clave/IV, 3 archivos enlazados, 4 hashes,
   5 clave final, 6 firma RSA, 9 tipos de entrada, ...)
C  align(16) tras B: columns × descriptores de 24 bytes
D  align(index_width) tras C: índices por entrada, columnas main y luego trailer
E  align(8) tras D: valores por columna de la sección main; las filas trailer empiezan en toc_end
```

Los offsets que usa el parser son:

```
a_end = 0x40 + align(chunk_dir_len * 8, 16)
b_end = a_end + chunk_data_len
desc  = align(b_end, 16)
idx   = align(desc + columns * 24, index_width)
data  = align(idx + (columns - trailer_columns) * entries * index_width, 8)
tidx  = align(toc_end, index_width)
tdata = align(tidx + trailer_columns * entries * index_width, 8)
```

Un descriptor de columna es `{u64 column_id, u32 distinct_values, u32 offset, u16 stride, u16, u32}`.
La entrada `e` usa el índice `i` en `idx + (e * columnas_main + j) * index_width`; el valor está en
`data + descriptor.offset + i * descriptor.stride` (o la tabla trailer análoga desde `tdata`). Un
índice con todos los bits a 1 significa columna ausente para esa entrada.

## 4. Columnas conocidas

| id de columna | stride | significado |
|---|---:|---|
| `0x73BCB72DCE74F11F` | 8 | nombre: 64 bits bajos de MurmurHash3 x64_128 del nombre en minúsculas |
| `0xB7076B6245D35FB5` | 4 | joaat (Jenkins one-at-a-time) del mismo nombre |
| `0x33F70DFAF2C50989` | 24 | ubicación: offset, tamaño almacenado, tamaño decodificado, tipo, flag deflate |
| `0xBA180AFB232D1B4B` | 20 | ubicación de recurso: bloque virtual, bloque físico, tipo |
| `0x4EAA16DD829995BC` | 16 | ubicación alterna: offset, almacenado, tamaño, tipo |
| `0x286030A358A789FB` | 64 | descriptor del cifrado de archivo por entrada (`key id`, `alg 0x11`, IV, stripes) |
| `0xE0C12D7A5D4884C5` | 8 | descriptor de tabla de chunks (offset relativo a su propio valor, count, formato) |
| `0xB6F5BDB2C66DA2E9` | 8 | columna trailer: digest por entrada (función no identificada) |

Las columnas de arrays y las columnas trailer adicionales apuntan a runs fuera de fila tras los
arreglos; sus hashes y roles están en `docs/TOC-UNLOCK.es.md` y en los write-ups públicos del formato.

## 5. Por qué apareció una fórmula empírica de 9/10 bytes

Antes de descifrar, `[w08 .. w04)` (hoy `[toc_end .. toc_size)`) parecía una sub-tabla empaquetada:
su tamaño encajaba con `ceil(stride * count / 16) * 16` con paso `8 + index_width` cuando había una
columna trailer. Con el layout decodificado esa región es la sección trailer: índices trailer por
entrada de `index_width` bytes más valores trailer de 8 bytes. La fórmula es consecuencia de ese
layout, no un ancho de registro de entrada. El conteo siempre fue el `0x24` de la cabecera, nunca una
división del largo de una región.

## 6. Validación y herramienta

`tools/toc_unlock.py` implementa este layout. Lee tablas de cifrado, key blobs e IVs fijos por forma
desde el ejecutable aportado por el usuario (`--exe`) o desde un directorio de datos aportado por el
usuario (`--data-dir`), descifra los tres flujos del TOC, parsea el column store y reporta solo
conteos agregados por defecto. Nunca lleva claves ni datos del juego y solo imprime hashes/offsets
por entrada con `--list` explícito.

La validación agregada sobre el paquete retail está transcrita en `raw/toc_unlock_summary.txt`.
Los límites y lo que queda indeterminado están en `docs/TOC-UNLOCK.es.md`.
