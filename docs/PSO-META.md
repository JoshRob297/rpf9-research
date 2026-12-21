# PSO / PSIN / RBF0 metadata across the retail package

**English** · [Español](PSO-META.es.md)

This document extends `docs/PSIN.md` (the chunk chain, walked on samples) and
`docs/CONTAINERS-ETPF-EDUP-PSIN.md` (the index tables) with a **full-package census**: every
`PSIN` and `RBF0` stream start found in the 22 RPF9 archives, classified by chunk shape. Every
number below is in `raw/pso_summary.txt`, produced by:

```sh
python3 tools/pso_inspect.py --summary <game_dir>
```

No asset names, game strings or payload bytes are recorded; only tags, counts and shapes.

## Scope

| measured | value |
|---|---|
| files scanned | 81 (223,525,022,656 bytes) |
| RPF9 archives | 22 |
| `.ttpf` (`RDS5`) files | 57 — not scanned here; their headers are covered by `tools/ttpf.py` / `docs/TEXTURES.md` |
| other files | 2 |

Streams are located at their raw start inside each archive. Streams longer than 64 KiB are
reassembled from contiguous 64 KiB blocks (`--no-reassemble` turns this off).

## PSIN: two families, not one

| measured | value |
|---|---|
| `PSIN` stream starts | 18,640 |
| of them reassembled (> 64 KiB) | 1,019 |
| logically valid (chain closes cleanly) | 18,465 / 18,640 |
| `lsch_chain` variant | 18,578 |
| `pmap_chain` variant | 62 |

Chunk shapes, whole package:

```
18,405  PSIN -> LSCH -> LENM -> LSNS -> LGID -> LRSC -> CHKS
   173  PSIN -> LSCH -> LENM -> LSNS
    55  PSIN -> PMAP -> PSCH -> PSIG -> STNS -> CHKS
     5  PSIN -> PMAP -> PSCH -> PSIG -> STDN -> STNS -> CHKS
     1  PSIN -> PMAP -> PSCH -> PSIG -> STFN -> STNS -> CHKS
     1  PSIN -> PMAP -> PSCH -> PSIG -> STDN -> STNS
```

- The **`lsch_chain`** family is the one `docs/PSIN.md` already describes on samples; the census
  confirms it is 99.7% of all `PSIN` streams.
- The **`pmap_chain`** family (`PMAP`, `PSCH`, `PSIG`, string tables `STNS` / `STDN` / `STFN`)
  appears only in `data.rpf` (56), `anim.rpf` (3) and `packs.rpf` (3). Its tags match the classic
  RAGE PSO section names (`PMAP` map, `PSCH` schema, `PSIG` signature), which makes it the
  closest relative of the GTA V / RDR2 PSO layout. Their structural header/table geometry is parsed
  by `tools/pso_inspect.py` (§Tool); the meaning and field-level semantics of their payloads are
  **not determined** here.
- The 173 short `PSIN -> LSCH -> LENM -> LSNS` chains end before `LGID` and `CHKS`; they are not
  counted as valid chains. Whether these are truncated reads or a legitimate shorter form is
  **not determined**.

Where `PSIN` lives (stream starts): `levels.rpf` 6,982 · `story000.rpf` 5,348 ·
`story000_script.rpf` 2,309 · `data.rpf` 2,281 · `script.rpf` 1,012 · `packs.rpf` 586 ·
`shared_minigame000.rpf` 73 · `navmeshes.rpf` 22 · `anim.rpf` 18 · `core_restofworld.rpf` 6 ·
`story000_restofworld.rpf` 3. The other 11 archives have none (including `audio.rpf`,
`movies.rpf`, `shaders.rpf`, `textures.rpf` and the `*_bvh4.rpf` files).

## RBF0: the RAGE binary-format tree

| measured | value |
|---|---|
| `RBF0` stream starts | 1,278 |
| of them reassembled (> 64 KiB) | 21 |
| logically valid | 1,268 / 1,278 |
| `rage9_ext` variant | 1,275 |
| `classic` variant | 3 |

`data.rpf` holds 1,263 of the 1,278 starts (all 1,263 valid). Node type census, whole package:

| node type | count |
|---|---|
| `0x00` (open element) | 505,386 |
| `close_0xffff` | 505,320 |
| `data_0xfdff` | 275,113 |
| `0x60` | 87,322 |
| `0x40` | 38,594 |
| `0x10` | 38,156 |
| `0x30` | 3,452 |
| `0x20` | 3,410 |
| `0x50` | 10 |

- Open and close counts differ by 66 across the package; in `data.rpf` alone they match exactly
  (475,461 / 475,461). The mismatch comes from the 10 streams that do not validate (`levels.rpf`
  0/9, `packs.rpf` 0/1), consistent with streams cut at a block edge.
- `classic` (3 streams, all in `data.rpf`) is the RBF0 node framing as known from earlier RAGE
  titles; `rage9_ext` adds the `data_0xfdff` node kind. Semantics of the `0x10`–`0x60` attribute
  kinds are **not determined** here.

## What this does not establish

- Field semantics inside `LSCH`/`LRSC` beyond `docs/PSIN.md`, and inside `PMAP`/`PSCH`/`PSIG`
  (beyond the structural geometry parsed by `tools/pso_inspect.py`).
- Any mapping from these structures to names or gameplay meaning.
- `EDUP` / `ETPF` 4-byte hits inside archives were counted (`4B hits`), but almost none pass
  the plausibility check; they are recorded only as negatives.

## Tool

`tools/pso_inspect.py` (stdlib only) parses `PSIN` chunk chains, `RBF0` node streams and the
`ETPF`/`EDUP` headers, validates structure and emits text or `--json`. Tests in
`tests/test_pso_inspect.py` use synthetic fixtures only.
