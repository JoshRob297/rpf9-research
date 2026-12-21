# ETPF, EDUP and PSIN: three tables a loader meets

**English** · [Español](CONTAINERS-ETPF-EDUP-PSIN.es.md)

RPF9 is the outer container. Behind it there are smaller index structures that a loader has to
understand before it can ask for bytes: `ETPF`, `EDUP` and the `PSIN` chunk chain. This document
records their framing as geometry only — magic, header width, entry layout and the string hash
used for keys. No payload, no key material, no name lists.

Certainty labels used below:

- **verified (bytes)** — measured on the retail package, with the sample and offset named.
- **verified (code)** — read from the title executable's own loader; the layout is what the code
  consumes, not an inference from data.
- **plausible** — consistent with the measurements but not isolated by an experiment.
- **undetermined** — a test was attempted and did not settle it.

## 1. Where each one lives

| structure | home | how it is reached | certainty |
|---|---|---|---|
| `ETPF` | `.ttpf` files under `data/ttdb/**` and `pack/<pack>/data/ttdb/**` | the title executable's `insert_package(path)` opens a path, reads 16 bytes and requires the magic | verified (code) for the reader; byte measurement of all 57 retail `.ttpf` files shows a readable `ETPF` texture directory at `u10 * 256` after the `RDS5` header and chunk table (`docs/TEXTURES.md` §4; `raw/ttpf_summary.txt` §2) |
| `EDUP` | RPF9 payload entries, unencrypted | found by signature inside the inflated/plain region of an archive | verified (bytes) |
| `PSIN` | RPF9 payload entries (zlib streams) and compiled meta under `platform:/data/deeplinks/…zmt` | inflate the stream, the body starts with the chunk magic | verified (bytes), chain already measured in `docs/PSIN.md` |

Everything else here follows from those three rows. `tools/rpf9.py` today only *labels* `EDUP`
(`tools/rpf9.py:521`) and classifies `PSIN`; neither is parsed.

## 2. `ETPF` — package key/value table

Header, 16 bytes:

| offset | type | field |
|---|---|---|
| `0x00` | `u32` | magic, on disk `45 54 50 46` (`ETPF` as ASCII, `0x46505445` as a little-endian integer) |
| `0x04` | `u32` | flags; the loader keeps the value but no bit is known to change behaviour |
| `0x08` | `u32` | `count` |
| `0x0c` | `u32` | offset |

Then, in order:

1. `count` records of 16 bytes, each `{u64 key, u64 value}`;
2. a second array of `count * 8` bytes;
3. the loader registers the resulting table in a process-global slot, so a later lookup sees it.

```
payload_size = 16 + 16*count + 8*count = 16 + 24*count
```

The same `count` sizes both arrays; the records are contiguous with no padding between the header
and the pairs and none between the pairs and the trailing array. The second array is 8 bytes per
entry, which reads naturally as one `u64` per key — an index, a hash continuation or an offset.
That is **undetermined**; nothing in the loader distinguishes the three.

`offset` is kept in the header but was not observed being applied to the pair array in the loader,
so it is more likely a file-level field (where the table begins inside the opened file) than an
in-record displacement. **plausible**, not isolated.

There is no `ETPF` fixture for this package key/value layout under `raw/` yet; the layout above is
**verified (code)**. The `.ttpf` byte measurement in `docs/TEXTURES.md` §4
(`raw/ttpf_summary.txt` §§1–2, 4, 9) found a different on-disk `ETPF` table at `u10 * 256`: header
`{magic, 0x27a, entry_count, body_size}` followed by `entry_count` 16-byte texture descriptors, an
optional extra table and a 32-byte-per-entry tail table (57/57 files). `tools/pso_inspect.py`
accepts both layouts: version/flags `0x27a` is parsed as the texture directory (`16 + body_size`),
otherwise as the legacy package table (`16 + 24*count`). Whether the loader's `insert_package` path
consumes the same texture directory or a distinct package table is **undetermined**.

## 3. `EDUP` — duplicate table

Header, 8 bytes:

| offset | type | field |
|---|---|---|
| `0x00` | `u32` | magic, on disk `45 44 55 50` (`EDUP`, `0x50554445` little-endian) |
| `0x04` | `u32` | `count` |

Then exactly `count` records of 16 bytes, `{u64 key, u64 value}`, with no trailing array and no
alignment padding:

```
payload_size = 8 + 16*count
```

**Verified (bytes):** three occurrences were found in the inflated/plain regions of the samples and
one of them is 32 bytes long, which fits `count = 1` exactly (`8 + 16*1 = 32`). Its sibling in the
same archive is a table path under `ttdb` that names duplicates, which is what the spelling of the
container suggests.

The companion names use a format string of the shape `%s.%ctdup`: a stem, a dot, one substituted
character and the suffix `tdup`. The substituted character is a per-table kind letter — **plausible**;
the set of letters and their meaning are **undetermined**.

What the pair holds is the interesting part and it is not settled. Two readings fit the same bytes:

| reading | `key` | `value` | status |
|---|---|---|---|
| index of duplicates | hash of the source path | id of the canonical entry | plausible; would make `EDUP` a redirect table |
| offset table | hash of the source path | byte offset or page index | plausible; would make it self-contained |

The discriminator is the value domain: if the values in a large `EDUP` stay below the entry count
they are ids; if they grow with file size they are offsets. Not measured yet.

## 4. `PSIN` — compiled meta

The chain is `PSIN → LSCH → LENM → LSNS → LGID → LRSC → CHKS`, and the framing rule that makes it
walk is already documented in `docs/PSIN.md`: every chunk is `magic (4 bytes) + u32 big-endian
length + body`, and the length **includes** the 8-byte header, so the next chunk starts at
`offset + length`, not at `8 + length`.

Two chunks inside the chain are key tables rather than opaque blobs:

- `LSCH` holds `N` consecutive 32-byte struct headers (marker `[0xAA;8]` at `+0x10`) followed by one
  16-byte field record per count stored in `+0x1C` (high half); `32*N + 16*sum(count)` equals the
  body length in all 3,983 `LSCH` chunks that fit their stream.
- `LENM` repeats the pattern with 24-byte headers (marker `[0xEE;8]` at `+0x08`) and 16-byte value
  records; all 3,980 measured bodies equal `24*N + 16*sum(count)`.

The key table view is what matters for this document: a compiled meta is a chunk chain whose
leaves are fixed-width records keyed by a 32-bit string hash, and the same table shape reappears at
every level. Inside one deeplink meta, whose inflated `PSIN` is 1,008 bytes, three keys were matched
to labels during verification; the labels and the key values are deliberately not reproduced here.

Note the mixed keying: the chunk magics are plain ASCII four-character codes, while table keys are
numeric hashes. A reader needs both paths.

## 5. The string hash

`ETPF`, `EDUP` and the `PSIN` key tables all key their records by a hash rather than by a string, so
the hash is part of the format. It is the RAGE variant: seed 0, one multiply-shift-multiply step per
input byte, 32-bit wraparound.

```c
uint32_t step(uint32_t h, uint8_t c) {
    uint32_t v = h * 9u;
    v = v ^ (v >> 11);
    return v * 0x8001u;
}
/* hash(s): h = 0; for each byte c of s: h = step(h, c); */
```

Properties that matter when matching keys:

- the fold is byte order sensitive and has no length term, so `"ab"` and `"ba"` differ;
- the two routines in the title executable that compute it agree with this formula, which is why it
  is labelled **verified (code)**;
- whether the input is lowercased, and whether separators are normalised before hashing, is
  **undetermined** from the bytes alone — the same string case-folded differently yields a
  different key, and a lookup table built with the wrong case simply misses.

One open point is arithmetic, not semantics: `ETPF` and `EDUP` store 64-bit keys, while this hash
produces 32 bits. Either the key is the 32-bit value zero-extended, or a wider variant of the same
round function is used. The samples do not settle it, and it is the first thing to check once an
`EDUP` fixture exists.

## 6. Relation to RPF9

- `EDUP` and `PSIN` are **payloads** of RPF9, not archive tables. They are unencrypted (plain or
  zlib), so they can be read without the TOC key, which is why they are visible at all.
- The RPF9 table geometry — 9- or 10-byte entry stride, 16-byte alignment of `[w08..w04)` — is
  unrelated to the layouts above. The only shared trait is that all three formats use 16-byte
  records, which makes cross-reading tempting and wrong.
- `ETPF` is reached from the runtime, by path, not from the archive reader. In all 57 retail
  `.ttpf` files measured, the `RDS5` header and chunk table are plaintext and the `ETPF` texture
  directory is readable at `u10 * 256` without a key (`docs/TEXTURES.md` §4; `raw/ttpf_summary.txt`
  §2); the texture chunk payloads themselves remain compressed/BCPack.
- What a port gets today: `EDUP`, `PSIN` and the `.ttpf` `RDS5`/`ETPF` metadata are parseable
  without a key.

## 7. Hypotheses

| ID | hypothesis | prediction | test | result |
|---|---|---|---|---|
| H1 | `ETPF` is `16 + 24*count` bytes (legacy package table) | one file whose length matches for some `count`, magic at `0x00` | loader read; no fixture for the legacy layout | **verified (code)**; the `.ttpf` texture-directory variant is measured as `16 + body_size` in 57/57 files (`docs/TEXTURES.md` §4) |
| H2 | `EDUP` is `8 + 16*count` | a 32-byte occurrence means `count = 1` | three signature hits, one of 32 bytes | **confirmed** on the header and size |
| H3 | `EDUP` values are ids, not offsets | values stay below `count` in a large table | no large table sampled | **undetermined** |
| H4 | the trailing `count * 8` array in `ETPF` is one `u64` per key | length is exactly `count*8` with no padding | loader loop reads it that way | **verified (code)** |
| H5 | `ETPF` and `EDUP` keys are the RAGE hash, zero-extended | keys above `0xFFFFFFFF` never appear | keys of existing fixtures not collected | **undetermined** |
| H6 | the hash is the measured RAGE fold | recomputing known keys reproduces them | two routines in the executable agree with the formula | **verified (code)** |

## 8. Limits and next steps

- The legacy `ETPF` package key/value layout has no byte fixture, and no `EDUP` larger than one
  entry is sampled. Claims about those two layouts remain structural, not statistical.
- The `.ttpf` `ETPF` texture directory is measured on 57/57 files (`docs/TEXTURES.md` §4); the
  cheapest next check for the legacy layout is to locate its header in a readable region, check the
  length against `16 + 24*count`, and see whether the trailing `u64` array is a sorted list of keys
  or unrelated.
- For `EDUP`, the discriminator is the value domain vs. entry count on the largest table available.
- `tools/rpf9.py` can grow an `edup` section (header + `count` + value range) without touching the
  archive walker; that would turn H3 from plausible to measured on the next full pass.
