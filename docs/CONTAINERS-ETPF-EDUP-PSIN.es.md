# ETPF, EDUP y PSIN: tres tablas que un loader se encuentra

**English** · [Español](CONTAINERS-ETPF-EDUP-PSIN.md)

RPF9 es el contenedor externo. Detrás hay estructuras de índice más pequeñas que un loader tiene que
entender antes de pedir bytes: `ETPF`, `EDUP` y la cadena de chunks `PSIN`. Este documento registra
su encuadre como geometría: magia, ancho de cabecera, disposición de entradas y el hash de cadenas
que usan como clave. Sin payload, sin material de clave y sin listas de nombres.

Etiquetas de certeza usadas abajo:

- **verificado (bytes)** — medido sobre el paquete retail, con la muestra y el offset nombrados.
- **verificado (código)** — leído del propio loader del ejecutable del título; la disposición es lo
  que el código consume, no una inferencia desde los datos.
- **plausible** — coherente con las mediciones, pero no aislado por un experimento.
- **indeterminado** — se intentó una prueba y no quedó resuelto.

## 1. Dónde vive cada uno

| estructura | hogar | cómo se llega | certeza |
|---|---|---|---|
| `ETPF` | archivos `.ttpf` bajo `data/ttdb/**` y `pack/<pack>/data/ttdb/**` | `insert_package(path)` en el ejecutable del título abre una ruta, lee 16 bytes y exige la magia | verificado (código) para el lector; la medición byte a byte de los 57 archivos `.ttpf` retail muestra un directorio de texturas `ETPF` legible en `u10 * 256` después de la cabecera `RDS5` y su tabla de chunks (`docs/TEXTURES.md` §4; `raw/ttpf_summary.txt` §2) |
| `EDUP` | entradas de payload de RPF9, sin cifrar | se encuentra por firma dentro de la región plana/inflada de un archivo | verificado (bytes) |
| `PSIN` | entradas de payload de RPF9 (streams zlib) y meta compilado bajo `platform:/data/deeplinks/…zmt` | inflar el stream; el cuerpo empieza con la magia del chunk | verificado (bytes), cadena ya medida en `docs/PSIN.md` |

Todo lo demás sale de esas tres filas. `tools/rpf9.py` hoy solo *etiqueta* `EDUP`
(`tools/rpf9.py:521`) y clasifica `PSIN`; ninguno se parsea.

## 2. `ETPF` — tabla clave/valor de paquete

Cabecera, 16 bytes:

| offset | tipo | campo |
|---|---|---|
| `0x00` | `u32` | magia, en disco `45 54 50 46` (`ETPF` en ASCII, `0x46505445` como entero little-endian) |
| `0x04` | `u32` | flags; el loader conserva el valor pero no se conoce ningún bit que cambie el comportamiento |
| `0x08` | `u32` | `count` |
| `0x0c` | `u32` | offset |

Después, en orden:

1. `count` registros de 16 bytes, cada uno `{u64 key, u64 value}`;
2. un segundo array de `count * 8` bytes;
3. el loader registra la tabla resultante en una ranura global del proceso, de modo que una consulta
   posterior la ve.

```
payload_size = 16 + 16*count + 8*count = 16 + 24*count
```

El mismo `count` dimensiona los dos arrays; los registros son contiguos, sin relleno entre cabecera y
pares ni entre pares y array final. El segundo array es de 8 bytes por entrada, lo que se lee
naturalmente como un `u64` por clave: un índice, una continuación del hash o un offset. Eso está
**indeterminado**; nada en el loader distingue las tres lecturas.

`offset` se conserva en la cabecera pero no se observó aplicándose al array de pares en el loader,
así que es más probable un campo de nivel de archivo (dónde empieza la tabla dentro del archivo
abierto) que un desplazamiento por registro. **plausible**, no aislado.

Todavía no hay fixture `ETPF` en `raw/` para esta disposición de paquete clave/valor; la disposición
de arriba está **verificada (código)**. La medición byte a byte de `.ttpf` en `docs/TEXTURES.md` §4
(`raw/ttpf_summary.txt` §§1–2, 4, 9) encontró una tabla `ETPF` en disco distinta en `u10 * 256`:
cabecera `{magic, 0x27a, entry_count, body_size}` seguida de `entry_count` descriptores de textura de
16 bytes, una tabla extra opcional y una tabla de cola de 32 bytes por entrada (57/57 archivos).
`tools/pso_inspect.py` acepta ambas disposiciones: versión/flags `0x27a` se parsea como directorio
de texturas (`16 + body_size`), en caso contrario como la tabla de paquete heredada (`16 + 24*count`).
Si la ruta `insert_package` del loader consume el mismo directorio de texturas o una tabla de paquete
distinta está **indeterminado**.

## 3. `EDUP` — tabla de duplicados

Cabecera, 8 bytes:

| offset | tipo | campo |
|---|---|---|
| `0x00` | `u32` | magia, en disco `45 44 55 50` (`EDUP`, `0x50554445` little-endian) |
| `0x04` | `u32` | `count` |

Después exactamente `count` registros de 16 bytes, `{u64 key, u64 value}`, sin array final y sin
relleno de alineación:

```
payload_size = 8 + 16*count
```

**Verificado (bytes):** se encontraron tres ocurrencias en las regiones planas/infladas de las
muestras y una mide 32 bytes, lo que encaja con `count = 1` exacto (`8 + 16*1 = 32`). Su hermana en
el mismo archivo es una ruta de tabla bajo `ttdb` que nombra duplicados, que es lo que sugiere la
grafía del contenedor.

Los nombres compañeros usan una cadena de formato con la forma `%s.%ctdup`: un tallo, un punto, un
carácter sustituido y el sufijo `tdup`. El carácter sustituido es una letra de tipo por tabla —
**plausible**; el conjunto de letras y su significado están **indeterminados**.

Lo que guarda el par es la parte interesante y no está resuelto. Dos lecturas encajan con los mismos
bytes:

| lectura | `key` | `value` | estado |
|---|---|---|---|
| índice de duplicados | hash de la ruta origen | id de la entrada canónica | plausible; haría de `EDUP` una tabla de redirección |
| tabla de offsets | hash de la ruta origen | offset de byte o índice de página | plausible; la haría autocontenida |

El discriminante es el dominio de los valores: si en un `EDUP` grande los valores se quedan por
debajo del número de entradas son ids; si crecen con el tamaño del archivo son offsets. No medido
todavía.

## 4. `PSIN` — meta compilado

La cadena es `PSIN → LSCH → LENM → LSNS → LGID → LRSC → CHKS`, y la regla de encuadre que la hace
recorrible ya está documentada en `docs/PSIN.md`: cada chunk es `magia (4 bytes) + u32 big-endian de
longitud + cuerpo`, y la longitud **incluye** la cabecera de 8 bytes, así que el siguiente chunk
empieza en `offset + length`, no en `8 + length`.

Dos chunks de la cadena son tablas de claves y no bloques opacos:

- `LSCH` lleva `N` cabeceras de struct consecutivas de 32 bytes (marcador `[0xAA;8]` en `+0x10`)
  seguidas de un registro de campo de 16 bytes por cada cuenta guardada en `+0x1C` (mitad alta);
  `32*N + 16*sum(count)` iguala la longitud del cuerpo en los 3.983 chunks `LSCH` que caben en su
  stream.
- `LENM` repite el patrón con cabeceras de 24 bytes (marcador `[0xEE;8]` en `+0x08`) y registros de
  valor de 16 bytes; los 3.980 cuerpos medidos igualan `24*N + 16*sum(count)`.

La vista de tabla de claves es lo que importa para este documento: un meta compilado es una cadena de
chunks cuyas hojas son registros de ancho fijo con clave de hash de 32 bits, y la misma forma de
tabla reaparece en cada nivel. Dentro de un meta de deeplink, cuyo `PSIN` inflado mide 1.008 bytes,
tres claves se emparejaron con etiquetas durante la verificación; las etiquetas y los valores de las
claves no se reproducen aquí a propósito.

Nótese el doble esquema de claves: las magias de chunk son códigos ASCII de cuatro caracteres,
mientras que las claves de tabla son hashes numéricos. Un lector necesita ambos caminos.

## 5. El hash de cadenas

`ETPF`, `EDUP` y las tablas de claves de `PSIN` indexan sus registros por un hash y no por una cadena,
así que el hash es parte del formato. Es la variante RAGE: semilla 0, un paso
multiplicación-desplazamiento-multiplicación por byte de entrada, con vuelta a 32 bits.

```c
uint32_t step(uint32_t h, uint8_t c) {
    uint32_t v = h * 9u;
    v = v ^ (v >> 11);
    return v * 0x8001u;
}
/* hash(s): h = 0; por cada byte c de s: h = step(h, c); */
```

Propiedades que importan al emparejar claves:

- el plegado depende del orden de los bytes y no tiene término de longitud, así que `"ab"` y `"ba"`
  difieren;
- las dos rutinas del ejecutable del título que lo calculan coinciden con esta fórmula, que es por lo
  que se etiqueta **verificado (código)**;
- si la entrada se pasa a minúsculas, y si los separadores se normalizan antes de hashear, está
  **indeterminado** solo con los bytes: la misma cadena plegada de otra forma da otra clave, y una
  tabla construida con la caja equivocada simplemente falla la consulta.

Un punto abierto es aritmético, no semántico: `ETPF` y `EDUP` guardan claves de 64 bits, mientras que
este hash produce 32. O la clave es el valor de 32 bits extendido con ceros, o se usa una variante más
ancha de la misma función de ronda. Las muestras no lo resuelven, y es lo primero que hay que
comprobar cuando exista un fixture `EDUP`.

## 6. Relación con RPF9

- `EDUP` y `PSIN` son **payloads** de RPF9, no tablas del archivo. Van sin cifrar (planos o zlib), así
  que se pueden leer sin la clave de la TOC, que es la razón por la que se ven.
- La geometría de tabla de RPF9 —paso de entrada de 9 o 10 bytes, alineación a 16 de `[w08..w04)`—
  no tiene relación con las disposiciones de arriba. El único rasgo compartido es que los tres
  formatos usan registros de 16 bytes, lo que hace tentador y erróneo leerlos cruzados.
- `ETPF` se alcanza desde el runtime, por ruta, no desde el lector de archivos. En los 57 archivos
  `.ttpf` retail medidos, la cabecera `RDS5` y su tabla de chunks están en claro y el directorio de
  texturas `ETPF` se puede leer en `u10 * 256` sin clave (`docs/TEXTURES.md` §4;
  `raw/ttpf_summary.txt` §2); los payloads de chunks de textura siguen comprimidos/BCPack.
- Lo que un port obtiene hoy: `EDUP`, `PSIN` y los metadatos `RDS5`/`ETPF` de `.ttpf` son parseables
  sin clave.

## 7. Hipótesis

| ID | hipótesis | predicción | prueba | resultado |
|---|---|---|---|---|
| H1 | `ETPF` mide `16 + 24*count` (tabla de paquete heredada) | un archivo cuya longitud encaja para algún `count`, con magia en `0x00` | lectura del loader; sin fixture para la disposición heredada | **verificado (código)**; la variante de directorio de texturas `.ttpf` se midió como `16 + body_size` en 57/57 archivos (`docs/TEXTURES.md` §4) |
| H2 | `EDUP` mide `8 + 16*count` | una ocurrencia de 32 bytes implica `count = 1` | tres hits de firma, uno de 32 bytes | **confirmada** en cabecera y tamaño |
| H3 | los valores de `EDUP` son ids, no offsets | los valores se quedan por debajo de `count` en una tabla grande | no se muestreó ninguna tabla grande | **indeterminada** |
| H4 | el array final de `count * 8` en `ETPF` es un `u64` por clave | mide exactamente `count*8`, sin relleno | el bucle del loader lo lee así | **verificado (código)** |
| H5 | las claves de `ETPF` y `EDUP` son el hash RAGE extendido con ceros | nunca aparecen claves por encima de `0xFFFFFFFF` | no se recolectaron las claves de los fixtures existentes | **indeterminada** |
| H6 | el hash es el plegado RAGE medido | recalcular claves conocidas las reproduce | dos rutinas del ejecutable coinciden con la fórmula | **verificado (código)** |

## 8. Límites y siguientes pasos

- La disposición heredada de paquete clave/valor `ETPF` no tiene fixture en bytes, y no se muestreó
  ningún `EDUP` de más de una entrada. Las afirmaciones sobre esas dos disposiciones siguen siendo
  estructurales, no estadísticas.
- El directorio de texturas `ETPF` de `.ttpf` está medido en 57/57 archivos (`docs/TEXTURES.md` §4);
  la comprobación más barata para la disposición heredada es localizar su cabecera en una región
  legible, comprobar la longitud contra `16 + 24*count`, y ver si el array final de `u64` es una lista
  ordenada de claves o algo ajeno.
- Para `EDUP`, el discriminante es el dominio de valores frente al número de entradas en la tabla más
  grande disponible.
- `tools/rpf9.py` puede ganar una sección `edup` (cabecera + `count` + rango de valores) sin tocar el
  recorredor de archivos; eso convertiría H3 de plausible a medida en la siguiente pasada completa.
