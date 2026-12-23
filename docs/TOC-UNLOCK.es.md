# Desbloquear la TOC de RPF9: estado de la escena y herramienta

**Español** · [English](TOC-UNLOCK.md)

El layout exacto de la tabla de contenidos descifrada está en `docs/TOC-RPF9.es.md`. Esta página
cubre el contexto de la escena, el límite de material de clave y `tools/toc_unlock.py`, que
implementa el descifrado y el parser del column store sin publicar claves ni datos del juego.

## 1. Estado de la escena (2026-12-21)

| proyecto | estado TOC | material de clave |
|---|---|---|
| [zeozeozeo/rpf9](https://github.com/zeozeozeo/rpf9) v0.2.0 | descifra TOC, parsea column store y entradas | key blobs y tablas commiteados en su repo |
| [nineforge0/forge9](https://github.com/nineforge0/forge9) | descifra y re-cifra TOC; repack byte-idéntico | exige `tables.bin` y `keys.bin` aportados por el usuario |
| [0x000NULL/vicerpf](https://github.com/0x000NULL/vicerpf) | lectura exacta de TOC, columnas, chunk tables y entradas | extrae tablas, key blobs e IVs fijos del ejecutable del usuario en ejecución |
| [Two-Play/openRAGE](https://github.com/Two-Play/openRAGE) PR #145 | lectura exacta de TOC y extracción nombrada (PR cerrado) | extrae material de cifrado del ejecutable del usuario |
| [breadbbbb/rpf9-explorer](https://github.com/breadbbbb/rpf9-explorer) | modo indexado mediante decoder local externo | sin lector TOC propio |
| [SentinelInteractive/0x52504639](https://github.com/SentinelInteractive/0x52504639) | restricciones de cifrado y notas de contenedor independientes | sin claves; no usa material de clave público |
| [rpatty-dev/PercyStar](https://github.com/rpatty-dev/PercyStar) | scanner/explorer con decoders de contenido | sin descifrado TOC en su código |

Nuestras mediciones anteriores siguen siendo válidas como geometría. El ancho empírico 9/10 bytes
corresponde a la sección trailer (`8 + index_width` bytes por entrada con una columna trailer), no a
un registro empaquetado.

## 2. Qué hace `tools/toc_unlock.py`

```sh
# material de clave desde el ejecutable del usuario (PE de Xbox Series)
python3 tools/toc_unlock.py --exe /ruta/game_scarlett_master.exe /ruta/paquete --json

# o tablas/claves/IVs aportados por el usuario
python3 tools/toc_unlock.py --data-dir /ruta/data archive.rpf
python3 tools/toc_unlock.py --data-dir /ruta/data --list archive.rpf
```

Disposición de `--data-dir`:

- `tables.bin`: `0x5000` bytes (16 input S-boxes + 16 T-tables).
- `keys/<id-hex>.bin`: un key blob de `0x10F4` bytes por id, o `keys.bin` con blobs concatenados.
- `ivs.txt`: líneas `<cipher_type> <32-hex IV>` para los IVs fijos del TOC.

Con `--exe`, la herramienta escanea por forma la sección PE `.rdata` buscando registros de clave
(`{u64 id_flags, u64 blob_va, u64 length}`), key blobs de `0x10F4` bytes (magia `0x4E3B9B8E`
dirección decrypt / `0x2718CE5D` dirección encrypt), 16×256 tablas de permutación de entrada más
T-tables, y localiza el IV fijo que convierte el primer bloque de TOC en un chunk directory
plausible. No hay direcciones fijas hardcodeadas.

Por defecto imprime solo estructura agregada (`entries`, conteos chunked/encrypted/resource,
signature chunks, parse errors, fuera de límites/solapes, bytes de TOC) y no imprime nombres, rutas,
payloads ni bytes de clave. `--list` es optativo e imprime índice, hashes de nombre de 64/32 bits,
tipo, offset, tamaños almacenado/decodificado, número de chunks y flag de cifrado.

## 3. Cobertura implementada del formato

- Campos de cabecera `0x04`, `0x08`, `0x18` (`0x7A00` + `chunk_dir_len`), `0x1C`, `0x20`/`0x22`,
  `0x24`, `0x2C`/`0x2D`/`0x2E`, `0x30`.
- Descifrado por etapas: primer flujo CBC con clave/IV fijo; clave+IV del chunk 1 para el resto;
  segundo flujo CBC para el trailer.
- Secciones A/B/C/D/E: directorio y chunks, descriptores de columna de 24 bytes, índices de 1/2/4
  bytes, valores main y trailer.
- Columnas principales: nombre64 `0x73BC…`, joaat `0xB707…`, ubicación `0x33F7…`, recurso
  `0xBA18…`, ubicación alterna `0x4EAA…`, cipher `0x2860…`, chunk table `0xE0C1…`, digest trailer
  `0xB6F5…`; formatos de chunk 2, 3 y 4.
- Recorrido recursivo de archivos anidados para la validación agregada.

Columnas adicionales conocidas (la herramienta solo las acota): columnas de arrays
`0x14BB5EE5D9F29CA6`, `0x14DCDA113546FB3E`, `0x24555172AC4A2929`, `0x97C27D974803FFEC`,
`0xD07A10F04686160D`, `0xF87F70B45142A585`; columnas trailer/map `0x2B551F38BCA38F34`,
`0xEA2E64902A50E4B8`, `0x5A9C2ED48D5E0959`; columnas inline `0x90456C0FBC4D5746`,
`0x354D34A2F99040D1`, `0xEACDFB5A68C99445`, `0x658E1EF6E7B629CA`, `0x938FA71DA04CF30D`.

## 4. Validación

`raw/toc_unlock_summary.txt` registra una corrida agregada sobre el paquete retail. Contiene solo
conteos y geometría: sin rutas de archivos, nombres de entradas, payloads ni bytes de clave. El
parser reporta chequeos de límites y solapes, propiedades de chunk tables y los totales recursivos
de archivos anidados/entradas.

## 5. Límites y puntos abiertos

- La herramienta lee estructura, no payloads: no infla chunks, no verifica firmas RSA ni re-cifra o
  reescribe archivos.
- El bloque final descrito por el chunk 5 está protegido por la clave `0x10000003`, ausente del
  ejecutable 1.0.2.1; sigue siendo ilegible.
- Los nombres de entradas son hashes MurmurHash3 de 64 bits y joaat de 32 bits, no strings; la
  recuperación de nombres sigue siendo la capa de diccionario/patrones de `docs/NAMES.es.md`.
- Algunas columnas de arrays/trailer y chunk ids (`5`, `7`, `8`, `11`, `12`) siguen sin determinar.
- El extractor de ejecutable entiende PE de Xbox Series. Otras plataformas/builds se pueden aportar
  con `--data-dir` y tablas, key blobs e IVs que correspondan.
- Los archivos top-level reconstruidos enfrentan el chequeo de firma de cabecera que documentan las
  herramientas públicas; la lectura no depende de ello.
