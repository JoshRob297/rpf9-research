# The content tree: archives, pack folders and the tables under `ttdb`

**English** · [Español](CONTENT-TREE.es.md)

RPF9 describes how bytes are packed. This page describes what is packed where: the twelve archives
that sit at the root of the package, the `pack/` directory and its nine subfolders, the suffixes
that mark a variant, and the place the `ttdb` tables occupy. It is a map of containers and
directories.

The page publishes container names, counts and sizes. A container name is package layout, not
content: the same twelve plus ten archives are already listed one by one in `docs/INDEX.md` and
`raw/cabeceras/headers.tsv`. Everything below the archive level stays as a placeholder (`<pack>`,
`…`), so no asset path and no list of packs is reproduced here.

Certainty labels used below:

- **verified (bytes)** — a path or a count read from the retail package, at a named offset or in a
  named fixture.
- **verified (index)** — counted by the full walk of `docs/INDEX.md`; reproducible with `tools/`.
- **verified (content)** — observed in the content tree extracted during the same run as the walk;
  the counts are published (`docs/TOC-RPF9.md` §5), the paths are not.
- **plausible** — consistent with the measurements, not isolated by an experiment.
- **undetermined** — a test was attempted and did not settle it.

## 1. The tree

The 22 containers are not in one directory. Twelve are files at the package root and ten live
inside `pack/`, in nine subfolders. The paths and sizes below are the `archivo` and `bytes`
columns of `raw/cabeceras/headers.tsv`; the entry counts are `w24` from the same table.

```
package root
├── anim.rpf         265 entries      4,407,626,384 B
├── appdata0.rpf       2 entries              8,880 B
├── audio.rpf        103 entries     28,543,454,672 B
├── common.rpf       418 entries          6,642,192 B
├── data.rpf         699 entries        481,544,304 B
├── levels.rpf     2,078 entries     76,155,065,056 B
├── movies.rpf       515 entries      8,832,481,776 B
├── navmeshes.rpf     29 entries      6,707,512,496 B
├── packs.rpf        172 entries      4,798,213,264 B
├── script.rpf         2 entries          4,358,960 B
├── shaders.rpf        3 entries        411,695,600 B
├── textures.rpf      22 entries        192,585,024 B
└── pack/
    ├── core_bvh4/core_bvh4.rpf                              1,286 entries      8,297,921,520 B
    ├── core_licenses/core_licenses_data.rpf                     4 entries             13,536 B
    ├── core_restofworld/core_restofworld.rpf                   39 entries      1,295,760,752 B
    ├── core_restofworld001/core_restofworld001.rpf              6 entries            791,984 B
    ├── shared_minigame000/shared_minigame000.rpf               68 entries        810,581,008 B
    ├── shared_minigame000_bvh4/shared_minigame000_bvh4.rpf     13 entries         61,987,040 B
    ├── story000/story000.rpf                                  763 entries     20,022,508,672 B
    ├── story000/story000_script.rpf                             4 entries         78,023,728 B
    ├── story000_bvh4/story000_bvh4.rpf                          4 entries              5,632 B
    └── story000_restofworld/story000_restofworld.rpf           39 entries        198,354,992 B
```

Three properties of that tree matter more than the listing:

- **`pack/` appears as a path, not as an entry.** The fixture records
  `pack/core_bvh4/core_bvh4.rpf` as the path the header came from. That fixes how the extraction
  reached the file; whether `packs.rpf` *also* enumerates those folders is a different question
  (§7, Q1).
- **The folder name is not always the archive stem.** `core_licenses/` holds
  `core_licenses_data.rpf`; `story000/` holds two archives, `story000.rpf` and
  `story000_script.rpf`. Nine folders, ten archives: a pack folder is a grouping, not a
  one-to-one wrapper.
- **The entry count is not a file count.** `shaders.rpf` declares 3 entries and the walk found
  29,248 streams; `movies.rpf` declares 515 and yielded none. `w24` counts directories and
  payload records together (`docs/TOC-RPF9.md` §1), so it can be far below or far above the
  stream count. A tree drawn from `w24` would be wrong in both directions.

The remaining 57.9 GiB of the 208.5 GiB package are **57 `.ttpf` files outside the 22 containers**
(`docs/INDEX.md`). They are not inside any archive listed above, which is why `ttdb` appears twice
in §3.

## 2. The twelve root archives

Streams and named streams are the walk's numbers (`docs/INDEX.md`); entries and size are the
header's.

| archive | entries | streams walked | named | at format level |
|---|---:|---:|---:|---|
| `common.rpf` | 418 | 954 | 226 | XML-heavy: the mount documents sampled in §5 were carved here |
| `data.rpf` | 699 | 28,509 | 4,700 | `ttdb` entries, compiled meta, paged resources |
| `packs.rpf` | 172 | 144,364 | 16,634 | 917,698 identifiers against 166 path mentions |
| `levels.rpf` | 2,078 | 1,086,499 | 62,743 | half the package's streams; the widest declared table |
| `script.rpf` | 2 | 1,057 | 0 | compiled scripts, none of them named |
| `textures.rpf` | 22 | 2,749 | 41 | `rsc50` indexes plus headerless block payloads |
| `anim.rpf` | 265 | 130,509 | 64,785 | clips; the most named streams of any archive |
| `audio.rpf` | 103 | 838 | 68 | streams at offset zero, no container magic |
| `navmeshes.rpf` | 29 | 90,304 | 96 | `0DRP` payloads |
| `shaders.rpf` | 3 | 29,248 | 25,050 | three entries serve 25,043 named shader programs |
| `movies.rpf` | 515 | 0 | 0 | Bink 2 only: zero zlib streams across the whole file |
| `appdata0.rpf` | 2 | — | 0 | 8,880 B, read in full, two payloads |

`packs.rpf` is the outlier in identifiers: 917,698 of them against 166 path mentions. An archive
whose entry count (172) is more than three orders of magnitude below its identifier count is not a
flat file list. `shaders.rpf` shows the same asymmetry from the other side: three entries and
29,248 streams, so an entry spans directories.

## 3. `pack/<pack>/`: the second level

Each pack folder holds its own container and, where the title needs them, its own key/value
tables:

| element | shape | certainty |
|---|---|---|
| the pack's container | `pack/<pack>/<pack>.rpf` | verified (bytes), `raw/cabeceras/headers.tsv` |
| the pack's `ttdb` tables | `pack/<pack>/data/ttdb/*.ttpf` | verified (content); the reader is verified (code) in `docs/CONTAINERS-ETPF-EDUP-PSIN.md` §2 |

The folder mirrors what the title does: the loader's `insert_package(path)` takes a path of that
shape, opens it, reads 16 bytes and requires an `ETPF` magic
(`docs/CONTAINERS-ETPF-EDUP-PSIN.md` §1). A pack is therefore a folder and not a single file: the
container and its tables are separate, and only the tables are keyed by the RAGE string hash.

`data/ttdb/` has two homes, and they are not the same kind of thing:

- inside `data.rpf`, as entries under the `platform:/data/…` prefix (§6);
- under each pack folder, next to that pack's `.rpf`.

There is a measured tension here. The `.ttpf` files account for 57.9 GiB and sit **outside** the
22 containers (`docs/INDEX.md`), while the loader opens `ttdb` paths by name. Which copy it reaches
first — the entry inside an archive or the file on disk — is not visible in the index (§7, Q5).

## 4. The variant suffixes: `_bvh4` and `_restofworld`

Six of the ten pack archives carry a suffix that pairs them with a base:

| variant | entries | streams walked | named | base |
|---|---:|---:|---:|---|
| `core_bvh4` | 1,286 | 565,591 | 12 | — |
| `core_restofworld` | 39 | 2,371 | 386 | — |
| `core_restofworld001` | 6 | 33 | 33 | `core_restofworld` (name only) |
| `shared_minigame000_bvh4` | 13 | 2,560 | 5 | `shared_minigame000`: 68 / 5,074 / 163 |
| `story000_bvh4` | 4 | 4 | 4 | `story000`: 763 / 141,161 / 39,664 |
| `story000_restofworld` | 39 | 624 | 415 | `story000`: 763 / 141,161 / 39,664 |

Three things are measured, one is not.

- A variant is an **ordinary container**. Every one of the 22 headers, variants included, follows
  the same 64-byte header, the same `ceil(stride * w24 / 16) * 16` region and the 9- or 10-byte
  stride (`raw/cabeceras/README.md`, `docs/RPF9.md` H8). A suffix does not introduce a format.
- `_bvh4` is **not one behaviour**. `core_bvh4` holds a quarter of the package's streams
  (565,591) and names 12; `story000_bvh4` is a 5,632-byte file with four streams, all four named.
  The suffix groups two opposite shapes, so it does not describe a payload type.
- `_restofworld` keeps a **name rate near half** (386 of 2,371; 415 of 624), which is the rate of
  a level-bearing container, not the `_bvh4` pattern.
- What the suffixes *mean* is **plausible**, not measured. A directory or file name is not a
  layout, and the walk counts streams and names, not the semantics of a folder.

The folder placement is measured: each variant occupies a pack folder of its own
(`pack/story000_bvh4/story000_bvh4.rpf`), sibling to `pack/story000/story000.rpf`, never a
subfolder of it.

## 5. The two document roots that declare the mounts

Inside the XML population, two root elements account for essentially every path reference the
extraction could attribute:

| root element | documents | filename references | role as observed |
|---|---:|---:|---|
| `CDataFileMgr__ContentChangeSetDef` | 23 | 3,102 | a change set: a named group of path references mounted together |
| `SSetupData` | 1 | — | a setup document with no filename reference list |

Both figures come from the content tree and were published first in `docs/TOC-RPF9.md` §5. The
78-file sample census in `raw/etiquetas.txt` §4 sees the same roots at a smaller scale (52 and 11
documents), so the two measurements agree in kind while differing in size. The element names are
already part of the payload inventory in `raw/payload.txt`, which is where a port would first meet
them.

For a content tree, three distinctions in those labels matter:

- A `ContentChangeSetDef` lists **referenced** paths, never its own. `docs/NAMES.md` §6 states the
  same limit for `xml_mount` names: a manifest declares what it references, and the reference may
  live in another archive.
- 3,102 counts **references**, not unique files. A file mounted from two change sets counts twice,
  and no unique-file count was derived for the 23 documents.
- `SSetupData` appears with an identity and no reference list, which is why its column has no
  number. An empty list is a measurement, not a missing cell.

Neither root says which archive serves a reference. That is §6, and it is answered by the device
prefix, not by the document.

## 6. Virtual devices and the archive that serves them

The strings the title passes around are not filesystem paths. They carry a device prefix, and the
prefix — not the rest of the string — selects the archive. For a loader, this table is the useful
part of the page.

| prefix | serves it | evidence | certainty |
|---|---|---|---|
| `platform:/data/…` | `data.rpf` | literals of this shape resolve inside `data.rpf` in the extracted tree; compiled meta under the same prefix is `data.rpf` payload | verified (content) |
| `platform:/levels/…` | `levels.rpf` | same check, opposite archive | verified (content) |
| `common:/…`, `$(common)/…` | `common.rpf` | the manifest that declares the `$(common)/…` form is itself a `common.rpf` stream | plausible |
| `$(target)/…` | **several** | one document declares `$(target)/data/…`, `$(target)/anim/…`, `$(target)/levels/…` and `$(target)/ttdb/…`; the second segment names the archive | verified (content) that the segment varies; plausible that it selects the archive |
| `pack:/…` | **not** `packs.rpf` | a `pack:/…` literal was carved from `anim.rpf` payload (`docs/NAMES.md` §5), so the scheme labels a namespace and the serving archive is wherever the bytes were found | undetermined |
| `audio:/…` | `audio.rpf` | the prefix matches the archive name; no cross-archive read was logged | plausible |
| `assets:/…` | — | appears only as a path-shaped value in a non-mount XML fragment, labelled `probable` | undetermined |
| `*crc:` alias | — | an alias form, not a device: it names the same target by a checksum | undetermined |

The negative row is the one worth keeping. `pack:/…` looks like it should resolve to `packs.rpf`,
and the index does not support that: the literals of that shape were found inside animation
payload, in a container that is not `packs.rpf`. `pack/` is a directory of `.rpf` files on disk;
`pack:` is a namespace label used inside clips. One word, two things, and only the first is a
folder.

## 7. Open questions

| ID | question | why it is open | test that would settle it |
|---|---|---|---|
| Q1 | Does `packs.rpf` enumerate the `pack/` folders? | 172 entries is more than the ten pack archives and their tables, and the fixtures already show `pack/…` as a path; the published evidence cannot tell a directory listing from an archive listing | resolve a `pack/…` name through `tools/resolve_path.py` against `packs.rpf` and require a container-shaped payload |
| Q2 | What is the naming rule for a pack folder and its archive(s)? | `core_licenses/` holds `core_licenses_data.rpf` and `story000/` holds two archives, so the folder name is neither the stem nor the count | an inventory of the folder names against the archive names, published as counts |
| Q3 | Does every pack carry its own `ttdb`? | the layout is observed per pack, but the number of packs and their tables is not part of any published count, so 57 `.ttpf` files cannot be divided here | counts of `data/ttdb/` entries per pack folder |
| Q4 | Is the device table a fixed prefix map, or does the title override entries per build? | checked on one package; a prefix map and a lookup table with overrides emit the same strings | the same extraction on a second build, diffing prefix → archive |
| Q5 | Why do the `.ttpf` files sit outside the 22 containers while a `data/ttdb/` path also exists inside `data.rpf`? | two copies of the namespace are measured, and the loader takes a name, not a handle | log one `insert_package` call and see which side it opens |
| Q6 | Do `_restofworld` containers repeat entries of their base, or only what the base omits? | the walk counts each container independently; no base-versus-variant diff was run | resolve the same path in both and compare payload sizes |
| Q7 | Is a `_bvh4` container payload or index? | `core_bvh4` names 12 streams out of 565,591 while `story000_bvh4` names all 4 of 4; the two ends of the same suffix disagree | sample the named streams of both and compare their size distribution |

## 8. What this page does not publish, and why

- **No asset paths.** The `platform:/…`, `common:/…` and `pack:/…` examples stop at the device or
  at the first segment.
- **No list of packs.** `pack/<pack>/` is a shape; the folder names that would appear there are
  content, even though the ten archive names above are already published one per row.
- **No per-folder entry counts.** Q2, Q3 and Q5 are open precisely because that count is missing.
- **No claim that a container holds a given asset.** Everything here is container against
  container, or prefix against archive.

## Related documents

| document | relation |
|---|---|
| `docs/INDEX.md` | the per-container stream and name counts this page quotes |
| `docs/TOC-RPF9.md` | where `w24`, the directory-inclusive entry count, comes from, and the 23/3,102 census |
| `docs/CONTAINERS-ETPF-EDUP-PSIN.md` | the `ETPF` reader that opens `data/ttdb/**`, and the hash it keys by |
| `docs/NESTED.md` | nested headers, which is how a `.rpf` inside another `.rpf` is found |
| `docs/NAMES.md` | the `xml_mount` / `literal` / `pattern` labels, and why a reference is not an entry |
| `docs/RESOLVER.md` | path to bytes, the operation Q1 and Q6 need |
| `raw/cabeceras/headers.tsv` | the path, size and `w24` of all 22 containers |
| `raw/etiquetas.txt` | the 78-file mount-root census |
