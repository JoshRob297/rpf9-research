# RPF9 table of contents: packed entries, not 16-byte records

**English** · [Español](TOC-RPF9.es.md)

The table of contents of RPF9 is usually described by analogy with RPF7: a list of fixed
16-byte records whose count is the table length divided by 16. On the Xbox Series build
1.0.2.1 package neither half of that is true. The entry sub-table is packed at **9 or 10
bytes per declared entry** and padded up to a 16-byte multiple, and the **entry count is read
from the header**, never from the region size.

`docs/RPF9.md` documents the header field by field and states the size formula; this page only
develops its consequences for the TOC, with the three archives used as an end-to-end check.

## 1. Where the TOC sits

Every container, outer or nested, starts with the same 64-byte plaintext header. The head TOC
follows it and is encrypted as a single region; the header only declares where it starts, where
it splits, and how many entries it holds.

| offset | type | field | role in the TOC | source |
|---|---|---|---|---|
| `0x00` | `u32` | magic | `39 46 50 52` (`RPF9` little-endian) | `docs/RPF9.md` §3 |
| `0x04` | `u32` | `w04` | end of the head TOC; payload starts here, multiple of 16 | `docs/RPF9.md` §3 |
| `0x08` | `u32` | `w08` | split inside the TOC: first part ends, entry sub-table starts | `docs/RPF9.md` §3 |
| `0x24` | `u32` | `w24` | declared entry count, directories included | `raw/toc.txt:125-130` |
| `0x2c` | `u32` | flags | low byte `1` selects 9 bytes/entry, `2` selects 10 | `docs/RPF9.md` §3, H8 |
| `0x30` | `u32` | alignment | constant `16` in every observed header | `docs/RPF9.md` §3 |

The region `[0x40 .. w04)` therefore holds two parts: a fixed part at `[0x40 .. w08)` and the
entry sub-table at `[w08 .. w04)`. The formula only describes the second one. Across the 77
headers measured, every header with the high half of `0x20` equal to 1 follows it:
`w04 - w08` equals `ceil(9 * w24 / 16) * 16` in 54 of 54 cases with the 9-byte flag and
`ceil(10 * w24 / 16) * 16` in 15 of 15 cases with the 10-byte flag (`docs/RPF9.md:30`, H8;
`raw/cabeceras/README.md:42`). The 8 headers with the high half equal to 2 use a wider stride and
are covered in `docs/NESTED.md`. All 22 outer fixtures fit the 9/10-byte rule.

## 2. The sub-table is packed, then padded

The consequence is easier to see as an equation:

```
w04 - w08 = ceil(stride * w24 / 16) * 16      stride = 9 or 10
```

Three things follow, and each one breaks a 16-byte assumption:

1. **The width is per declared entry, not per region block.** An entry occupies 9 or 10 bytes on
   average. The region ends with between 0 and 15 padding bytes, so the last entry does not
   necessarily end on a 16-byte boundary, and no entry has a 16-byte stride.
2. **The padding is not an entry.** The `16` in the formula is the alignment the region is
   rounded up to, not the size of a record. Counting padding as records inflates the table.
3. **Dividing the region by 16 gives a different number.** `levels.rpf` declares `w24 = 2,078`
   and its sub-table is 20,784 bytes: `20,784 / 16 = 1,299`, not 2,078
   (`docs/COMPARATIVA.md:216-217`). The three archives in §4 show the same gap at a smaller
   scale.

This is why the header carries the count explicitly. `w24` is the number of entries; the region
size is an outcome of `w24` plus padding, and cannot be inverted to recover `w24` without
knowing which stride was used.

## 3. Counting entries from the header

```
count = u32_le(header[0x24 .. 0x28])
```

Two checks confirm the value, one without decrypting anything:

- **Forward:** `ceil(stride * count / 16) * 16` equals the observed `w04 - w08`. It does on
  69 of 69 headers with the high half of `0x20` equal to 1, and on all 22 outer fixtures
  (`docs/RPF9.md:30`).
- **Backward:** a reader that takes the declared count returns exactly that many entries on
  real archives; §4 does this on three.

What is *not* a valid count: `(w04 - 0x40) / 16`, `(w04 - w08) / 16`, or any other division by
16. The first includes the fixed part of the TOC, the second includes padding, and both assume
a record width the format does not use.

## 4. Validation on three retail archives

The header values below come from the published fixtures (`raw/cabeceras/headers.json`, fields
`toc_end`, `sub`, `w24`, `stride`, `region`, `formula_ok`). The parsed counts come from an
offline run of [zeozeozeo/rpf9](https://github.com/zeozeozeo/rpf9) **v0.2.0**
(commit `a201c47`, "0.2.0: full parser and decryption"), built at `/tmp/opencode/rpf9` with its
`target/release/examples/cli` example. That reader takes the count from `0x24` and returns that
many entries (`rpf9/src/header.rs:109`, `rpf9/src/keyring.rs:74-92`) [verified].

| archive | `w24` (declared) | stride | sub-table bytes | `/16` (wrong) | entries parsed | match |
|---|---:|---:|---:|---:|---:|:---:|
| `common.rpf` | 418 | 10 | 4,192 | 262 | 418 | yes |
| `data.rpf` | 699 | 10 | 6,992 | 437 | 699 | yes |
| `packs.rpf` | 172 | 9 | 1,552 | 97 | 172 | yes |

The third column is the trap: on these three archives a 16-byte division undercounts by 156,
262 and 75 entries. It also produces a number that does not match any header field, which is
the quickest way to spot the mistake in a port.

The arithmetic reproduces from the fixtures alone: `4192 = ceil(10 * 418 / 16) * 16`,
`6992 = ceil(10 * 699 / 16) * 16`, `1552 = ceil(9 * 172 / 16) * 16`. The parsed column needs
the archives, which are not part of this repository.

## 5. What the entries resolve to

In the content extracted during the same run, the counts by document type are:

| root element | documents | filename references |
|---|---:|---:|
| `CDataFileMgr__ContentChangeSetDef` | 23 | 3,102 |
| `SSetupData` | 1 | — |

The 3,102 figure counts filename references across those 23 documents, not unique files. Only
counts and element names are published here; the repository already names these roots in its
payload inventory (`raw/payload.txt`), and this page adds no paths, no names and no payload
bytes.

## 6. What this page does not cover

- **No keys, no decrypted tables.** The parsed counts were produced by a third-party build
  that carries its own key material; none of it is reproduced or described here. This
  page documents geometry and counts, which is what a port needs before it has a key.
- **No per-entry field layout.** The 9/10-byte width is measured; the internal fields of a
  packed entry are not. `docs/RPF9.md` H8 marks the size formula confirmed and the internal
  layout indeterminate, and that limit is unchanged.
- **Three archives, one build.** 418/699/172 is an end-to-end check on the build in the header,
  not a law. The 22-fixture formula check in `raw/cabeceras/README.md` covers the geometry
  across every outer archive; the parsed counts cover three.

## Related documents

| document | relation |
|---|---|
| `docs/RPF9.md` | header fields, the region formula, and the entropy/cipher results |
| `docs/NESTED.md` | the same stride applied to nested containers, including the high-half-2 cases |
| `docs/COMPARATIVA.md` | why public tools derived a 16-byte record count, and what it costs |
| `raw/toc.txt` | the `w24` values quoted in §1 and §4, with the per-archive census |
