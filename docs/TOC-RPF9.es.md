# Tabla de contenidos de RPF9: entradas empaquetadas, no registros de 16 bytes

**Español** · [English](TOC-RPF9.md)

La tabla de contenidos de RPF9 se suele describir por analogía con RPF7: una lista de registros
fijos de 16 bytes cuyo conteo es el largo de la tabla dividido entre 16. En el paquete del build
1.0.2.1 de Xbox Series ninguna de las dos mitades es cierta. La sub-tabla de entradas está
empaquetada a **9 o 10 bytes por entrada declarada** y rellenada hasta un múltiplo de 16, y el
**conteo de entradas se lee de la cabecera**, nunca del tamaño de la región.

`docs/RPF9.es.md` documenta la cabecera campo por campo y enuncia la fórmula de tamaño; esta
página solo desarrolla sus consecuencias para el TOC, con tres archivos como comprobación de
extremo a extremo.

## 1. Dónde vive el TOC

Todo contenedor, externo o anidado, empieza con la misma cabecera plana de 64 bytes. El TOC de
cabeza la sigue y va cifrado como una sola región; la cabecera solo declara dónde empieza, dónde
se parte y cuántas entradas contiene.

| offset | tipo | campo | papel en el TOC | fuente |
|---|---|---|---|---|
| `0x00` | `u32` | magia | `39 46 50 52` (`RPF9` little-endian) | `docs/RPF9.es.md` §3 |
| `0x04` | `u32` | `w04` | fin del TOC de cabeza; aquí empieza el payload, múltiplo de 16 | `docs/RPF9.es.md` §3 |
| `0x08` | `u32` | `w08` | corte dentro del TOC: termina la primera parte, empieza la sub-tabla de entradas | `docs/RPF9.es.md` §3 |
| `0x24` | `u32` | `w24` | conteo declarado de entradas, directorios incluidos | `raw/toc.txt:125-130` |
| `0x2c` | `u32` | flags | el byte bajo `1` selecciona 9 bytes/entrada, `2` selecciona 10 | `docs/RPF9.es.md` §3, H8 |
| `0x30` | `u32` | alineación | constante `16` en todas las cabeceras observadas | `docs/RPF9.es.md` §3 |

La región `[0x40 .. w04)` contiene entonces dos partes: una parte fija en `[0x40 .. w08)` y la
sub-tabla de entradas en `[w08 .. w04)`. La fórmula solo describe la segunda. En las 77 cabeceras
medidas, toda cabecera con la mitad alta de `0x20` igual a 1 la cumple: `w04 - w08` es igual a
`ceil(9 * w24 / 16) * 16` en 54 de 54 casos con la bandera de 9 bytes y a
`ceil(10 * w24 / 16) * 16` en 15 de 15 casos con la de 10 (`docs/RPF9.es.md:30`, H8;
`raw/cabeceras/README.md:42`). Las 8 cabeceras con la mitad alta igual a 2 usan un paso mayor y
se cubren en `docs/NESTED.es.md`. Los 22 fixtures externos cumplen la regla de 9/10 bytes.

## 2. La sub-tabla va empaquetada y luego rellenada

La consecuencia se ve mejor como ecuación:

```
w04 - w08 = ceil(stride * w24 / 16) * 16      stride = 9 o 10
```

De ahí salen tres cosas, y cada una rompe un supuesto de 16 bytes:

1. **El ancho es por entrada declarada, no por bloque de región.** Una entrada ocupa 9 o 10
   bytes en promedio. La región termina con entre 0 y 15 bytes de relleno, así que la última
   entrada no termina necesariamente en un límite de 16, y ninguna entrada tiene paso de 16.
2. **El relleno no es una entrada.** El `16` de la fórmula es la alineación a la que se redondea
   la región, no el tamaño de un registro. Contar el relleno como registros infla la tabla.
3. **Dividir la región entre 16 da otro número.** `levels.rpf` declara `w24 = 2.078` y su
   sub-tabla mide 20.784 bytes: `20.784 / 16 = 1.299`, no 2.078
   (`docs/COMPARATIVA.es.md:222-223`). Los tres archivos de §4 muestran la misma brecha a menor
   escala.

Por eso la cabecera lleva el conteo explícito. `w24` es el número de entradas; el tamaño de la
región es consecuencia de `w24` más el relleno, y no se puede invertir para recuperar `w24` sin
saber qué paso se usó.

## 3. Cómo contar entradas desde la cabecera

```
count = u32_le(header[0x24 .. 0x28])
```

Dos comprobaciones confirman el valor, una sin descifrar nada:

- **Hacia adelante:** `ceil(stride * count / 16) * 16` es igual al `w04 - w08` observado. Se
  cumple en 69 de 69 cabeceras con la mitad alta de `0x20` igual a 1, y en los 22 fixtures
  externos (`docs/RPF9.es.md:30`).
- **Hacia atrás:** un lector que toma el conteo declarado devuelve exactamente esa cantidad de
  entradas en archivos reales; §4 lo hace con tres.

Lo que *no* es un conteo válido: `(w04 - 0x40) / 16`, `(w04 - w08) / 16` o cualquier otra
división entre 16. La primera incluye la parte fija del TOC, la segunda incluye el relleno, y
ambas suponen un ancho de registro que el formato no usa.

## 4. Validación sobre tres archivos retail

Los valores de cabecera salen de los fixtures publicados (`raw/cabeceras/headers.json`, campos
`toc_end`, `sub`, `w24`, `stride`, `region`, `formula_ok`). Los conteos parseados salen de una
corrida offline de [zeozeozeo/rpf9](https://github.com/zeozeozeo/rpf9) **v0.2.0**
(commit `a201c47`, "0.2.0: full parser and decryption"), compilado en `/tmp/opencode/rpf9` con
su ejemplo `target/release/examples/cli`. Ese lector toma el conteo de `0x24` y devuelve esa
cantidad de entradas (`rpf9/src/header.rs:109`, `rpf9/src/keyring.rs:74-92`) [verified].

| archivo | `w24` (declarado) | paso | bytes de sub-tabla | `/16` (incorrecto) | entradas parseadas | coincide |
|---|---:|---:|---:|---:|---:|:---:|
| `common.rpf` | 418 | 10 | 4.192 | 262 | 418 | sí |
| `data.rpf` | 699 | 10 | 6.992 | 437 | 699 | sí |
| `packs.rpf` | 172 | 9 | 1.552 | 97 | 172 | sí |

La tercera columna es la trampa: en estos tres archivos la división entre 16 se queda corta por
156, 262 y 75 entradas. También produce un número que no coincide con ningún campo de la
cabecera, que es la forma más rápida de detectar el error en un port.

La aritmética se reproduce solo con los fixtures: `4192 = ceil(10 * 418 / 16) * 16`,
`6992 = ceil(10 * 699 / 16) * 16`, `1552 = ceil(9 * 172 / 16) * 16`. La columna de parseadas
necesita los archivos, que no forman parte de este repositorio.

## 5. A qué resuelven las entradas

En el contenido extraído durante la misma corrida, los conteos por tipo de documento son:

| elemento raíz | documentos | referencias a nombres de archivo |
|---|---:|---:|
| `CDataFileMgr__ContentChangeSetDef` | 23 | 3.102 |
| `SSetupData` | 1 | — |

La cifra 3.102 cuenta referencias a nombres de archivo en esos 23 documentos, no archivos
únicos. Aquí solo se publican conteos y nombres de elemento; el repositorio ya nombra esas
raíces en su inventario de payload (`raw/payload.txt`), y esta página no añade rutas, nombres ni
bytes de payload.

## 6. Lo que esta página no cubre

- **Sin claves, sin tablas descifradas.** Los conteos parseados los produjo un build de terceros
  que lleva su propio material de clave; nada de eso se reproduce ni describe aquí. Esta
  página documenta geometría y conteos, que es lo que un port necesita antes de tener una clave.
- **Sin layout de campos por entrada.** El ancho de 9/10 bytes está medido; los campos internos
  de una entrada empaquetada no. `docs/RPF9.es.md` H8 marca la fórmula de tamaño como confirmada
  y el layout interno como indeterminado, y ese límite no cambia.
- **Tres archivos, un build.** 418/699/172 es una comprobación de extremo a extremo sobre el
  build del encabezado, no una ley. La comprobación de la fórmula sobre 22 fixtures en
  `raw/cabeceras/README.md` cubre la geometría de todos los archivos externos; los conteos
  parseados cubren tres.

## Documentos relacionados

| documento | relación |
|---|---|
| `docs/RPF9.es.md` | campos de cabecera, la fórmula de la región y los resultados de entropía/cifrado |
| `docs/NESTED.es.md` | el mismo paso aplicado a contenedores anidados, incluidos los casos de mitad alta 2 |
| `docs/COMPARATIVA.es.md` | por qué las herramientas públicas derivaron un conteo de 16 bytes y qué cuesta |
| `raw/toc.txt` | los valores `w24` citados en §1 y §4, con el censo por archivo |
