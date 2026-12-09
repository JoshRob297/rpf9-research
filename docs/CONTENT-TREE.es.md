# El árbol de contenido: archivos, carpetas de pack y tablas bajo `ttdb`

[English](CONTENT-TREE.md) · **Español**

RPF9 describe cómo se empaquetan los bytes. Esta página describe qué está empaquetado y dónde: los
doce archivos que están en la raíz del paquete, el directorio `pack/` con sus nueve subcarpetas, los
sufijos que marcan una variante y el lugar que ocupan las tablas `ttdb`. Es un mapa de contenedores
y directorios.

La página publica nombres de contenedor, conteos y tamaños. Un nombre de contenedor es acomodo del
paquete, no contenido: los mismos doce más diez archivos ya están listados uno por uno en
`docs/INDEX.md` y en `raw/cabeceras/headers.tsv`. Todo lo que está por debajo del nivel de archivo
queda como marcador (`<pack>`, `…`), así que aquí no se reproduce ninguna ruta de asset ni ninguna
lista de packs.

Etiquetas de certeza usadas abajo:

- **verificado (bytes)** — ruta o conteo leído del paquete retail, en un offset o en un fixture
  con nombre.
- **verificado (índice)** — contado por el barrido completo de `docs/INDEX.md`; reproducible con
  `tools/`.
- **verificado (contenido)** — observado en el árbol de contenido extraído en la misma corrida que
  el barrido; los conteos se publican (`docs/TOC-RPF9.md` §5), las rutas no.
- **plausible** — consistente con las mediciones, no aislado por un experimento.
- **indeterminado** — se intentó una prueba y no lo resolvió.

## 1. El árbol

Los 22 contenedores no están en un solo directorio. Doce son archivos en la raíz del paquete y diez
viven dentro de `pack/`, en nueve subcarpetas. Las rutas y tamaños de abajo son las columnas
`archivo` y `bytes` de `raw/cabeceras/headers.tsv`; los conteos de entradas son `w24` de la misma
tabla.

```
raíz del paquete
├── anim.rpf         265 entradas      4.407.626.384 B
├── appdata0.rpf       2 entradas              8.880 B
├── audio.rpf        103 entradas     28.543.454.672 B
├── common.rpf       418 entradas          6.642.192 B
├── data.rpf         699 entradas        481.544.304 B
├── levels.rpf     2.078 entradas     76.155.065.056 B
├── movies.rpf       515 entradas      8.832.481.776 B
├── navmeshes.rpf     29 entradas      6.707.512.496 B
├── packs.rpf        172 entradas      4.798.213.264 B
├── script.rpf         2 entradas          4.358.960 B
├── shaders.rpf        3 entradas        411.695.600 B
├── textures.rpf      22 entradas        192.585.024 B
└── pack/
    ├── core_bvh4/core_bvh4.rpf                              1.286 entradas      8.297.921.520 B
    ├── core_licenses/core_licenses_data.rpf                     4 entradas             13.536 B
    ├── core_restofworld/core_restofworld.rpf                   39 entradas      1.295.760.752 B
    ├── core_restofworld001/core_restofworld001.rpf              6 entradas            791.984 B
    ├── shared_minigame000/shared_minigame000.rpf               68 entradas        810.581.008 B
    ├── shared_minigame000_bvh4/shared_minigame000_bvh4.rpf     13 entradas         61.987.040 B
    ├── story000/story000.rpf                                  763 entradas     20.022.508.672 B
    ├── story000/story000_script.rpf                             4 entradas         78.023.728 B
    ├── story000_bvh4/story000_bvh4.rpf                          4 entradas              5.632 B
    └── story000_restofworld/story000_restofworld.rpf           39 entradas        198.354.992 B
```

Tres propiedades de ese árbol importan más que el listado:

- **`pack/` figura como ruta, no como entrada.** El fixture registra
  `pack/core_bvh4/core_bvh4.rpf` como la ruta de donde salió la cabecera. Eso fija cómo llegó la
  extracción al archivo; si `packs.rpf` *además* enumera esas carpetas es otra pregunta (§7, Q1).
- **El nombre de la carpeta no siempre es el del archivo.** `core_licenses/` contiene
  `core_licenses_data.rpf`; `story000/` contiene dos archivos, `story000.rpf` y
  `story000_script.rpf`. Nueve carpetas, diez archivos: una carpeta de pack es una agrupación, no
  un envoltorio uno a uno.
- **El conteo de entradas no es un conteo de archivos.** `shaders.rpf` declara 3 entradas y el
  barrido encontró 29.248 streams; `movies.rpf` declara 515 y no devolvió ninguno. `w24` cuenta
  directorios y registros de payload juntos (`docs/TOC-RPF9.md` §1), así que puede quedar muy por
  debajo o muy por encima del conteo de streams. Un árbol dibujado desde `w24` se equivocaría en
  las dos direcciones.

Los 57,9 GiB restantes de los 208,5 GiB del paquete son **57 archivos `.ttpf` fuera de los 22
contenedores** (`docs/INDEX.md`). No están dentro de ningún archivo de los listados arriba, y por
eso `ttdb` aparece dos veces en §3.

## 2. Los doce archivos de la raíz

Los streams y los streams con nombre son las cifras del barrido (`docs/INDEX.md`); las entradas y
el tamaño son los de la cabecera.

| archivo | entradas | streams recorridos | con nombre | a nivel de formato |
|---|---:|---:|---:|---|
| `common.rpf` | 418 | 954 | 226 | denso en XML: aquí se tallaron los documentos de montaje muestreados en §5 |
| `data.rpf` | 699 | 28.509 | 4.700 | entradas de `ttdb`, meta compilado, recursos paginados |
| `packs.rpf` | 172 | 144.364 | 16.634 | 917.698 identificadores contra 166 menciones de ruta |
| `levels.rpf` | 2.078 | 1.086.499 | 62.743 | la mitad de los streams del paquete; la tabla declarada más ancha |
| `script.rpf` | 2 | 1.057 | 0 | scripts compilados, ninguno con nombre |
| `textures.rpf` | 22 | 2.749 | 41 | índices `rsc50` más payloads de bloques sin cabecera |
| `anim.rpf` | 265 | 130.509 | 64.785 | clips; la mayor cantidad de streams con nombre del paquete |
| `audio.rpf` | 103 | 838 | 68 | streams en offset cero, sin magia de contenedor |
| `navmeshes.rpf` | 29 | 90.304 | 96 | payloads `0DRP` |
| `shaders.rpf` | 3 | 29.248 | 25.050 | tres entradas sirven 25.043 programas de shader con nombre |
| `movies.rpf` | 515 | 0 | 0 | solo Bink 2: cero streams zlib en todo el archivo |
| `appdata0.rpf` | 2 | — | 0 | 8.880 B, leído completo, dos payloads |

`packs.rpf` es el atípico en identificadores: 917.698 contra 166 menciones de ruta. Un archivo cuyo
conteo de entradas (172) está más de tres órdenes de magnitud por debajo de su conteo de
identificadores no es una lista plana de archivos. `shaders.rpf` muestra la misma asimetría desde
el otro lado: tres entradas y 29.248 streams, o sea que una entrada abarca directorios.

## 3. `pack/<pack>/`: el segundo nivel

Cada carpeta de pack guarda su propio contenedor y, donde el título los necesita, sus propias
tablas clave/valor:

| elemento | forma | certeza |
|---|---|---|
| el contenedor del pack | `pack/<pack>/<pack>.rpf` | verificado (bytes), `raw/cabeceras/headers.tsv` |
| las tablas `ttdb` del pack | `pack/<pack>/data/ttdb/*.ttpf` | verificado (contenido); el lector es verificado (código) en `docs/CONTAINERS-ETPF-EDUP-PSIN.md` §2 |

La carpeta refleja lo que hace el título: el `insert_package(path)` del loader recibe una ruta de
esa forma, la abre, lee 16 bytes y exige una magia `ETPF`
(`docs/CONTAINERS-ETPF-EDUP-PSIN.md` §1). Un pack es, por eso, una carpeta y no un solo archivo: el
contenedor y sus tablas están separados, y solo las tablas se indexan por el hash de cadenas de
RAGE.

`data/ttdb/` tiene dos casas, y no son la misma clase de cosa:

- dentro de `data.rpf`, como entradas bajo el prefijo `platform:/data/…` (§6);
- bajo cada carpeta de pack, junto al `.rpf` de ese pack.

Aquí hay una tensión medida. Los archivos `.ttpf` suman 57,9 GiB y están **fuera** de los 22
contenedores (`docs/INDEX.md`), mientras que el loader abre rutas `ttdb` por nombre. Cuál copia
alcanza primero —la entrada dentro de un archivo o el archivo en disco— no se ve en el índice
(§7, Q5).

## 4. Los sufijos de variante: `_bvh4` y `_restofworld`

Seis de los diez archivos de pack llevan un sufijo que los empareja con una base:

| variante | entradas | streams recorridos | con nombre | base |
|---|---:|---:|---:|---|
| `core_bvh4` | 1.286 | 565.591 | 12 | — |
| `core_restofworld` | 39 | 2.371 | 386 | — |
| `core_restofworld001` | 6 | 33 | 33 | `core_restofworld` (solo el nombre) |
| `shared_minigame000_bvh4` | 13 | 2.560 | 5 | `shared_minigame000`: 68 / 5.074 / 163 |
| `story000_bvh4` | 4 | 4 | 4 | `story000`: 763 / 141.161 / 39.664 |
| `story000_restofworld` | 39 | 624 | 415 | `story000`: 763 / 141.161 / 39.664 |

Tres cosas están medidas y una no.

- Una variante es un **contenedor ordinario**. Las 22 cabeceras, variantes incluidas, siguen la
  misma cabecera de 64 bytes, la misma región `ceil(stride * w24 / 16) * 16` y el paso de 9 o 10
  bytes (`raw/cabeceras/README.md`, `docs/RPF9.md` H8). Un sufijo no introduce un formato.
- `_bvh4` **no es un solo comportamiento**. `core_bvh4` guarda un cuarto de los streams del paquete
  (565.591) y nombra 12; `story000_bvh4` es un archivo de 5.632 B con cuatro streams, los cuatro
  con nombre. El sufijo agrupa dos formas opuestas, así que no describe un tipo de payload.
- `_restofworld` mantiene una **tasa de nombre cercana a la mitad** (386 de 2.371; 415 de 624), que
  es la tasa de un contenedor con niveles, no el patrón de `_bvh4`.
- Lo que los sufijos *significan* es **plausible**, no medido. Un nombre de directorio o de archivo
  no es un layout, y el barrido cuenta streams y nombres, no la semántica de una carpeta.

La ubicación en carpetas sí está medida: cada variante ocupa una carpeta de pack propia
(`pack/story000_bvh4/story000_bvh4.rpf`), hermana de `pack/story000/story000.rpf`, nunca una
subcarpeta de ella.

## 5. Los dos elementos raíz que declaran los montajes

Dentro de la población XML, dos elementos raíz concentran esencialmente toda referencia de ruta que
la extracción pudo atribuir:

| elemento raíz | documentos | referencias a archivos | rol observado |
|---|---:|---:|---|
| `CDataFileMgr__ContentChangeSetDef` | 23 | 3.102 | un change set: un grupo con nombre de referencias de ruta que se montan juntas |
| `SSetupData` | 1 | — | un documento de setup sin lista de referencias a archivos |

Ambas cifras vienen del árbol de contenido y se publicaron primero en `docs/TOC-RPF9.md` §5. El
censo de 78 archivos de muestra en `raw/etiquetas.txt` §4 ve las mismas raíces a menor escala (52 y
11 documentos), así que las dos mediciones coinciden en clase y difieren en tamaño. Los nombres de
elemento ya forman parte del inventario de payload en `raw/payload.txt`, que es donde un port los
encuentra por primera vez.

Para un árbol de contenido importan tres distinciones de esas etiquetas:

- Un `ContentChangeSetDef` lista rutas **referenciadas**, nunca la suya. `docs/NAMES.md` §6 dice lo
  mismo de los nombres `xml_mount`: un manifiesto declara lo que referencia, y la referencia puede
  vivir en otro archivo.
- 3.102 cuenta **referencias**, no archivos únicos. Un archivo montado desde dos change sets cuenta
  dos veces, y no se derivó un conteo de archivos únicos para los 23 documentos.
- `SSetupData` aparece con una identidad y sin lista de referencias, y por eso su columna no lleva
  número. Una lista vacía es una medición, no una celda faltante.

Ninguna raíz dice qué archivo sirve una referencia. Eso es §6, y lo responde el prefijo de
dispositivo, no el documento.

## 6. Dispositivos virtuales y el archivo que los sirve

Las cadenas que maneja el título no son rutas de sistema de archivos. Llevan un prefijo de
dispositivo, y el prefijo —no el resto de la cadena— selecciona el archivo. Para un loader, esta
tabla es la parte útil de la página.

| prefijo | lo sirve | evidencia | certeza |
|---|---|---|---|
| `platform:/data/…` | `data.rpf` | los literales de esa forma resuelven dentro de `data.rpf` en el árbol extraído; el meta compilado del mismo prefijo es payload de `data.rpf` | verificado (contenido) |
| `platform:/levels/…` | `levels.rpf` | la misma comprobación, el archivo opuesto | verificado (contenido) |
| `common:/…`, `$(common)/…` | `common.rpf` | el manifiesto que declara la forma `$(common)/…` es en sí un stream de `common.rpf` | plausible |
| `$(target)/…` | **varios** | un mismo documento declara `$(target)/data/…`, `$(target)/anim/…`, `$(target)/levels/…` y `$(target)/ttdb/…`; el segundo segmento nombra el archivo | verificado (contenido) que el segmento varía; plausible que seleccione el archivo |
| `pack:/…` | **no** `packs.rpf` | un literal `pack:/…` se talló del payload de `anim.rpf` (`docs/NAMES.md` §5), así que el esquema etiqueta un espacio de nombres y el archivo que sirve es donde aparecieron los bytes | indeterminado |
| `audio:/…` | `audio.rpf` | el prefijo coincide con el nombre del archivo; no se registró una lectura cruzada | plausible |
| `assets:/…` | — | aparece solo como valor con forma de ruta en un fragmento XML que no es de montaje, etiquetado `probable` | indeterminado |
| alias `*crc:` | — | forma de alias, no de dispositivo: nombra el mismo destino por un checksum | indeterminado |

La fila negativa es la que conviene conservar. `pack:/…` parece que debería resolver a `packs.rpf`,
y el índice no lo respalda: los literales de esa forma aparecieron dentro de payload de animación,
en un contenedor que no es `packs.rpf`. `pack/` es un directorio de archivos `.rpf` en disco;
`pack:` es una etiqueta de espacio de nombres usada dentro de clips. Una palabra, dos cosas, y solo
la primera es una carpeta.

## 7. Preguntas abiertas

| ID | pregunta | por qué está abierta | prueba que la cerraría |
|---|---|---|---|
| Q1 | ¿`packs.rpf` enumera las carpetas `pack/`? | 172 entradas es más que los diez archivos de pack y sus tablas, y los fixtures ya muestran `pack/…` como ruta; la evidencia publicada no distingue un listado de directorio de un listado de archivo | resolver un nombre `pack/…` con `tools/resolve_path.py` contra `packs.rpf` y exigir un payload con forma de contenedor |
| Q2 | ¿Cuál es la regla de nombres entre una carpeta de pack y su(s) archivo(s)? | `core_licenses/` guarda `core_licenses_data.rpf` y `story000/` guarda dos archivos, así que el nombre de la carpeta no es ni el tallo ni el conteo | un inventario de nombres de carpeta contra nombres de archivo, publicado como conteos |
| Q3 | ¿Todo pack trae su propio `ttdb`? | el acomodo se observa por pack, pero el número de packs y de sus tablas no forma parte de ningún conteo publicado, así que aquí no se pueden repartir 57 archivos `.ttpf` | conteos de entradas de `data/ttdb/` por carpeta de pack |
| Q4 | ¿La tabla de dispositivos es un mapa fijo de prefijos, o el título lo sobrescribe por build? | se comprobó en un paquete; un mapa de prefijos y una tabla con excepciones emiten las mismas cadenas | la misma extracción en un segundo build, diferenciando prefijo → archivo |
| Q5 | ¿Por qué los `.ttpf` están fuera de los 22 contenedores si también existe una ruta `data/ttdb/` dentro de `data.rpf`? | hay dos copias del espacio de nombres medidas, y el loader recibe un nombre, no un handle | registrar una llamada a `insert_package` y ver qué lado abre |
| Q6 | ¿Los contenedores `_restofworld` repiten entradas de su base, o solo lo que la base omite? | el barrido cuenta cada contenedor por separado; no se corrió un diff base contra variante | resolver la misma ruta en ambos y comparar tamaños de payload |
| Q7 | ¿Un contenedor `_bvh4` es payload o índice? | `core_bvh4` nombra 12 streams de 565.591 mientras `story000_bvh4` nombra los 4 de 4; los dos extremos del mismo sufijo no coinciden | muestrear los streams con nombre de ambos y comparar su distribución de tamaños |

## 8. Lo que esta página no publica, y por qué

- **Ninguna ruta de asset.** Los ejemplos `platform:/…`, `common:/…` y `pack:/…` se cortan en el
  dispositivo o en el primer segmento.
- **Ninguna lista de packs.** `pack/<pack>/` es una forma; los nombres de carpeta que irían ahí son
  contenido, aunque los diez nombres de archivo de arriba ya estén publicados fila por fila.
- **Ningún conteo de entradas por carpeta.** Q2, Q3 y Q5 están abiertas justamente porque falta ese
  conteo.
- **Ninguna afirmación de que un contenedor guarde un asset dado.** Todo aquí es contenedor contra
  contenedor, o prefijo contra archivo.

## Documentos relacionados

| documento | relación |
|---|---|
| `docs/INDEX.md` | los conteos de streams y nombres por contenedor que cita esta página |
| `docs/TOC-RPF9.md` | de dónde sale `w24`, el conteo de entradas que incluye directorios, y el censo 23/3.102 |
| `docs/CONTAINERS-ETPF-EDUP-PSIN.md` | el lector `ETPF` que abre `data/ttdb/**` y el hash con que indexa |
| `docs/NESTED.md` | cabeceras anidadas, que es cómo se encuentra un `.rpf` dentro de otro `.rpf` |
| `docs/NAMES.md` | las etiquetas `xml_mount` / `literal` / `pattern`, y por qué una referencia no es una entrada |
| `docs/RESOLVER.md` | ruta a bytes, la operación que necesitan Q1 y Q6 |
| `raw/cabeceras/headers.tsv` | la ruta, el tamaño y `w24` de los 22 contenedores |
| `raw/etiquetas.txt` | el censo de raíces de montaje sobre 78 archivos |
