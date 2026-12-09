# Dispositivos virtuales y el par de alias `nombre:` / `*crc:`

[English](DEVICES.md) · **Español**

Un loader que quiere sacar una ruta de RPF9 primero tiene que saber qué archivo abrir. En este
paquete esa decisión la toma una tabla de **dispositivos virtuales** que el ejecutable construye al
arrancar, antes de montar nada. Cada dispositivo se registra con dos entradas: un prefijo en texto
plano terminado en dos puntos (`platform:`, `common:`, `levels:`, `audio:`, …) y un **alias** cuyo
nombre empieza por el literal `*crc:`. Este documento registra lo que se sabe de esa tabla, qué parte
está medida, qué parte solo es coherente con la evidencia, y el experimento que resolvería el resto.

Esto no es un documento sobre la tabla de contenido de RPF9. La TOC del archivo está cifrada y se
documenta en `docs/RPF9.es.md` y `docs/TOC-RPF9.es.md`; la tabla de dispositivos que se describe aquí
la construye el código del propio título y no aparece nunca dentro de un contenedor.

## 1. Etiquetas de certeza usadas aquí

El vocabulario que usa `docs/CONTAINERS-ETPF-EDUP-PSIN.es.md` (entrada), más una etiqueta que ahí no
existe.

| etiqueta | significado |
|---|---|
| **verificado (bytes)** | medido sobre el paquete retail, con la muestra y el offset nombrados |
| **verificado (código)** | leído del loader del título; la disposición es lo que el código consume |
| **observado (runtime)** | visto en el log de arranque del título; la transcripción **no** se publica aquí (ver abajo) |
| **plausible** | coherente con las observaciones, pero no aislado por un experimento |
| **indeterminado** | se intentó o se puede intentar una prueba y no queda resuelto |

`observado (runtime)` es a propósito más débil que `verificado`. El log de arranque que muestra las
entradas de dispositivo también enumera las rutas que se van montando, así que publicarlo
publicaría el manifiesto de contenido que `README.md` excluye. Los conteos y el patrón de nombres se
citan aquí porque son hechos de formato; el log se retiene, lo cual significa que **ninguna
afirmación de runtime de este documento se puede reproducir solo con el repositorio**. Ese es el
coste honesto de la observación y se declara una vez, aquí, en lugar de repetirlo fila por fila.

## 2. Qué es un dispositivo virtual

Un dispositivo es una ranura de resolución con nombre. Una ruta del payload tiene la forma

```
<prefijo>:/<ruta relativa>
```

y el prefijo selecciona el dispositivo; el dispositivo decide contenedor y offset. Esa forma no es
nueva: `docs/NAMES.es.md` §2 la recupera de bytes inflados como el patrón `scheme:/...`, y
`docs/INDEX.es.md` §"Qué forma tienen los nombres" lista tres instancias reales (`pack:/...`,
`platform:/levels/...`, `common:/...`). Lo que añade este documento es la otra mitad: que ese mismo
prefijo es además una fila en un registro de runtime, y que la fila tiene una segunda grafía.

Tres propiedades medidas del vocabulario de prefijos, todas **verificado (bytes)** por las rutas
recuperadas en `docs/NAMES.es.md`, `docs/INDEX.es.md` y la muestra de 200 rutas de
`raw/muestra-rutas-v2.txt`:

1. **El prefijo no es el nombre del archivo.** `pack:/enter_front_lf.clip` y `pack:/biped_q5` se
   recuperaron de streams del archivo `anim` (`docs/NAMES.es.md` §3.4, §5). Un dispositivo llamado
   `pack:` responde por bytes que viven bajo `anim.rpf`.
2. **Un prefijo abarca varios archivos y varios prefijos coexisten.** En la muestra publicada,
   `pack:` aparece con streams de `anim`, `story000` y `story000_restofworld`, y `platform:` con
   `common` y `levels`, mientras que `docs/INDEX.es.md` cuenta 22 archivos externos. El mapeo
   prefijo a archivo no es por tanto uno a uno.
3. **No todo nombre recuperado lleva prefijo.** La misma muestra contiene nombres relativos desnudos,
   sin `scheme:/` alguno. De esas cadenas solas no se puede seleccionar un dispositivo; quien llama
   tiene que saber en qué espacio de nombres pregunta. Que el motor las resuelva por contexto y no
   por prefijo es **plausible**, no medido.

Una cuarta propiedad se sigue del payload y no del índice: **el prefijo sobrevive dentro del
payload**. Los manifiestos y las referencias internas están escritos con el prefijo ya puesto
(`docs/NAMES.es.md` §3.2, `docs/INDEX.es.md`), así que un port no puede quitarlo y tratar el resto
como nombre de archivo. La afirmación de orden —que la tabla de dispositivos tiene que existir antes
de resolver esas cadenas— es **plausible** y forma parte de lo que §4 mide indirectamente.

Qué archivo resuelve cada prefijo, dispositivo por dispositivo, está **indeterminado** con el
material publicado. Dos casos están anclados por bytes: `pack:` llega a `anim` y a `story000`
(muestra de arriba), y `audio:` llega al archivo de audio, porque `raw/firmas.txt` registra una
cadena `audio:/sfx/...` dentro de un stream zlib de `audio.head.bin`. El resto del mapeo necesita
leer el registro, no inferirlo por co-ocurrencia.

## 3. El alias: `*crc:<token>`

El log de arranque imprime una línea por dispositivo registrado. Junto a cada entrada en texto plano
hay una segunda entrada, y su nombre empieza por `*crc:`:

```
<logico>        p. ej. un prefijo del vocabulario de arriba, terminado en dos puntos
*crc:<token>    una entrada así por dispositivo, impresa en el mismo bloque de registro
```

Propiedades observadas (**observado (runtime)**, todas):

| propiedad | observación |
|---|---|
| cardinalidad | un alias por dispositivo, ninguno impreso con dos alias |
| colocación | el alias se imprime con su dispositivo, no en un bloque aparte al final |
| grafía | el nombre empieza por los cuatro caracteres `*`, `c`, `r`, `c`, y luego dos puntos |
| carga | `<token>` es opaco: no lleva ninguna subcadena del nombre lógico visible en el log |
| efecto de la ausencia | quitar los alias cambia el resultado del arranque (§4) |

**Cómo se calcula `<token>` está indeterminado, y este documento no lo adivina.** Tres lecturas
encajan con lo observado, y cada una tiene una prueba de falsación distinta:

| # | lectura | qué predice | qué la refuta |
|---|---|---|---|
| R1 | el token es un hash del nombre lógico | recalcular un hash de cadenas conocido sobre el prefijo reproduce el token; cambiar el token rompe el montaje | un token que ninguna cadena candidata reproduce; un arranque válido con un token arbitrario |
| R2 | el token es un hash del destino del montaje (archivo o directorio) | dos dispositivos apuntados al mismo destino compartirían token; el token cambia si cambia el destino | dos dispositivos sobre un mismo destino con tokens distintos; o un token que ignora un cambio de destino |
| R3 | el token es un id de ranura opaco, no derivado de nada | cualquier valor distinto sirve, solo importan presencia y unicidad | un arranque que funciona con un token duplicado |

Hay una evidencia negativa que vale la pena registrar: la etiqueta dice `crc`, y el hash que este
repositorio ha medido en el formato —el plegado RAGE de 32 bits de
`docs/CONTAINERS-ETPF-EDUP-PSIN.es.md` §5, **verificado (código)**— no es un CRC. Es multiplicación,
desplazamiento y plegado por byte. Si la etiqueta es literal, el alias *no* es ese plegado, y R1
tendría que usar una variante CRC que nada en este repositorio ha medido. Si la etiqueta es solo un
nombre que eligieron los desarrolladores, R1 sigue abierta. Nada de lo publicado aquí distingue los
dos casos.

## 4. Por qué un montaje necesita ambos

La evidencia de comportamiento es corta y viene de la misma observación de runtime:

- con solo las entradas en texto plano registradas, el título **no** termina de construir su tabla de
  contenido y se detiene en un assert o en una violación de acceso al principio del arranque;
- con los alias `*crc:` también registrados, la tabla se completa y el paquete se monta.

Eso es una afirmación fuerte sobre la **necesidad** y débil sobre el **mecanismo**. La necesidad se
observa directamente: el mismo build, el mismo paquete, y el único cambio son las filas de alias. El
mecanismo no: la firma del fallo (un assert antes de que termine el bucle de montaje) es compatible
con las tres lecturas de abajo.

| # | mecanismo | estado |
|---|---|---|
| M1 | dos consumidores, dos estilos de búsqueda: manifiestos y scripts preguntan por el prefijo en texto plano, una tabla interna pregunta por clave, y solo la fila del alias satisface la búsqueda por clave | **plausible**. Encaja con "hacen falta ambos"; exige que el consumidor por clave corra durante la construcción de la tabla |
| M2 | el registro se recorre por pares, y el constructor de la tabla consume un nodo raíz por nombre registrado; un dispositivo desparejado deja la marcha con una raíz colgando | **plausible**. También encaja; predice un punto de assert distinto al de M1 |
| M3 | el alias es la raíz de espacio de nombres de la que cuelgan las entradas, así que un dispositivo sin alias no tiene punto de enganche | **plausible**, el más débil de los tres: no explica por qué también hace falta el nombre en texto plano |

El mecanismo importa para un port porque M1 y M3 implican que el valor del token se consulta,
mientras que M2 y R3 implican que solo importa la presencia. Los experimentos de §6 los separan, y
ninguno se ha ejecutado todavía.

## 5. Relación con la tabla de contenido y con la TOC

En este repositorio hay dos tablas distintas que comparten el nombre "tabla de contenido", y el
registro de dispositivos toca solo una.

| tabla | dónde vive | qué dice este documento |
|---|---|---|
| TOC de RPF9, por contenedor | región cifrada `[0x40..w04)` de cada archivo (`docs/TOC-RPF9.es.md`) | nada. Aquí no se lee; no hay clave |
| tabla de contenido, por arranque | construida en memoria por el título | el registro de dispositivos es una entrada para ella (§4) |

La tabla de contenido se llena desde los contenedores. El conjunto de montaje reportado para este
build nombra once archivos (`common`, `data`, `packs`, `levels`, `script`, `textures`, `anim`,
`audio`, `navmeshes`, `movies`, `appdata0`), y todos ellos ya aparecen en `docs/INDEX.es.md`, diez de
ellos en su tabla por contenedor. El conteo que se imprime cuando la tabla se completa se reporta
como 2.523 entradas (**observado (runtime)**; sin transcripción en `raw/`, ver §1).

Lo que se sigue de eso, separado por cuánto aguanta la evidencia:

- **Observado:** la finalización de la tabla depende de que el registro de dispositivos esté
  completo; el modo de fallo cuando no lo está es un assert o una violación de acceso temprana, es
  decir, la tabla nunca termina.
- **Plausible:** cada dispositivo registrado aporta una raíz o espacio de nombres cuyas entradas son
  las alcanzables a través de él, así que el conteo impreso es una suma sobre dispositivos, y un
  dispositivo que falta deja una raíz corta — que es justo el tipo de invariante que un assert
  vigila.
- **Indeterminado:** si 2.523 cuenta contenedores, entradas de primer nivel o todas las entradas
  incluyendo anidadas; si registrar un dispositivo más cambia el número; si el alias `*crc:` aporta
  una entrada propia o solo una clave de búsqueda. El experimento de diferencia de §6 responde a las
  tres.

Una consecuencia para un port ya es firme: la tabla de dispositivos **no** está en el contenedor. La
construye el ejecutable. Por eso este repositorio puede publicar la forma de la tabla —es estructura
de runtime, no payload— y por eso la documentación de la TOC del archivo no la menciona.

## 6. Experimentos que resuelven los puntos abiertos

Ordenados por coste. E1 y E2 solo necesitan poder ejecutar el título; E3 y E4 necesitan el log de
arranque.

| # | experimento | resuelve | lectura del resultado |
|---|---|---|---|
| E1 | mantener todas las filas y sustituir el token de un alias por un valor arbitrario distinto | R1, R3, M1, M3 | arranque igual: el valor no se consulta (R3, M2). Arranque fallido: el valor se consulta, y R1 o R2 pasa a ser la lectura viva |
| E2 | dos corridas: dispositivo A solo con entrada lógica, dispositivo B solo con alias | M1, M2, M3 | cuál falla primero, y en qué assert, separa los dos consumidores |
| E3 | recalcular un hash de cadenas candidato sobre cada nombre lógico (con y sin los dos puntos finales, en caja original y en minúsculas) y compararlo con el token | R1 | un acierto identifica el algoritmo; un fallo sistemático en todos los dispositivos retira R1 |
| E4 | medir el ancho del token en todos los dispositivos | R1, y el punto abierto de ancho de `docs/CONTAINERS-ETPF-EDUP-PSIN.es.md` §5 | tokens que nunca pasan de 32 bits: coherente con un hash de 32; más anchos: coherente con la variante de clave de 64 bits que ese documento deja abierta |
| E5 | arrancar con el registro completo y con un dispositivo menos, y diferenciar el conteo reportado | la fila indeterminada de §5 | la unidad del conteo sale de la diferencia |

E3 tiene una advertencia que hay que decir antes de intentarlo: el plegado verificado distingue cajas
y su normalización de entrada está **indeterminada** (`docs/CONTAINERS-ETPF-EDUP-PSIN.es.md` §5). Un
fallo sobre `common` no retira R1 hasta haber probado `common:`, `COMMON` y las formas con
separadores normalizados, y el informe tiene que decir qué formas se probaron.

## 7. Hipótesis

| ID | hipótesis | predicción | prueba | resultado |
|---|---|---|---|---|
| H1 | un dispositivo se registra con un prefijo en texto plano y un alias `*crc:` | cada dispositivo del log tiene exactamente dos filas | log de arranque | **observado (runtime)** |
| H2 | ambas filas son necesarias para que la tabla de contenido se complete | quitar los alias detiene la construcción | arranque sin alias | **observado (runtime)**; la necesidad se sostiene, el mecanismo no |
| H3 | el token del alias es el plegado RAGE de 32 bits del nombre lógico | el recálculo reproduce el token en todos los dispositivos | E3 | **indeterminado**; la etiqueta dice `crc` y ese plegado no es un CRC |
| H4 | el token se deriva del destino del montaje, no del nombre | dispositivos con el mismo destino comparten token | comparar tokens por destino | **indeterminado** |
| H5 | solo importan la presencia y la unicidad del token | un token arbitrario distinto sigue arrancando | E1 | **indeterminado** |
| H6 | el conteo de la tabla de contenido es una suma sobre dispositivos registrados | quitar un dispositivo baja el conteo | E5 | **indeterminado** |

## 8. Límites

- **Sin transcripción en `raw/`.** Toda afirmación de runtime descansa en un log que no se publica,
  por el motivo de §1. La regla del repositorio ("cada número necesita su transcripción") se respeta
  etiquetando las afirmaciones en vez de promocionarlas.
- **No se publican valores de token.** Son cortos y son clave de un registro; publicarlos no aporta
  nada a un port (que tiene que calcular los suyos) y eliminaría la única forma limpia de probar R1.
- **Un build, un paquete.** La lista de dispositivos es propiedad de este build. Otro build puede
  registrar más, menos o prefijos distintos; nada aquí reclama una lista estable.
- **El mapeo prefijo a archivo no está medido.** §2 dice lo que se sabe: el prefijo no es el nombre
  del archivo. El mapeo completo necesita leer el registro, no inferirlo por co-ocurrencia.
- **No se midió ningún CRC en este repositorio.** La palabra aparece solo en la etiqueta del alias.

## Documentos relacionados

| documento | relación |
|---|---|
| `docs/NAMES.es.md` | cómo se recuperan las rutas `scheme:/...` que nombran un dispositivo, y con qué confianza |
| `docs/INDEX.es.md` | los 22 contenedores, los conteos por contenedor y las tres formas reales de prefijo |
| `docs/TOC-RPF9.es.md` | la TOC cifrada del archivo, que es una tabla distinta de la de aquí |
| `docs/CONTAINERS-ETPF-EDUP-PSIN.es.md` | el hash de cadenas de 32 bits que usan como clave `ETPF`/`EDUP`/`PSIN`, y su punto abierto de ancho |
| `docs/RESOLVER.es.md` | ruta a bytes una vez que un dispositivo ya decidió qué contenedor leer |
