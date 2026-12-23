# RPF9 table of contents: encrypted column store

**English** · [Español](TOC-RPF9.es.md)

The table of contents of RPF9 is not a flat list of 16-byte records. On Xbox Series 1.0.2.1 it is a
staged stream of encrypted sections followed by a column store: a directory of 24-byte column
descriptors, per-entry index tables, and per-column value arrays. The public scene now decrypts it;
this page records the exact geometry and column layout, without keys, names, paths or payloads.

## 1. Header fields used by the TOC

Every container, outer or nested, starts with the same 64-byte plaintext header (`docs/RPF9.md`).
The layout below is the one used by the game and by the public implementations that decrypt the
table (`raw/toc_unlock_summary.txt`).

| offset | type | field | role |
|---|---|---|---|
| `0x00` | `char[4]` | magic | `9FPR` |
| `0x04` | `u32` | `toc_size` | bytes read up front: header + encrypted TOC + trailer section |
| `0x08` | `u32` | `toc_end` | end of the main TOC; start of the trailer section |
| `0x0c` | `u32` | `trailer_block_len` | length of the block after the last entry (not read by the game) |
| `0x10` | `u64` | archive id | compared by link records |
| `0x18` | `u16, u16` | `gen_letter`, `chunk_dir_len` | low bytes `00 <letter>` (`z` on Xbox Series); high `u16` = number of section-A chunk records |
| `0x1c` | `u32` | `chunk_data_len` | byte length of section B |
| `0x20` | `u16` | `columns` | number of column descriptors |
| `0x22` | `u16` | `trailer_columns` | last N columns that live in the trailer section |
| `0x24` | `u32` | `entries` | declared entry count |
| `0x28` | `u32` | `class` | build-assigned archive class; not used by the game |
| `0x2c` | `u8` | `index_width` | per-entry index width: `1`, `2` or `4` bytes |
| `0x2d` | `u8` | `flags` | bit 0: sections are 16-byte aligned |
| `0x2e` | `u8` | `crypt` | TOC cipher descriptor: `>> 1` selects key/fixed IV; bit 0 selects stream mode |
| `0x30` | `u32` | `digest_len` | bytes of section B after the signature chunk |

The old pre-decryption labels `w04`/`w08`/`w24` in `raw/cabeceras/` correspond to `toc_size`,
`toc_end` and `entries`; the measurements remain valid, only their roles are now settled.

## 2. Encryption and key material

The TOC cipher is a 128-bit table-driven AES-256 construction in CBC mode (16 input S-boxes, 16
T-tables, 60 round-key words and 16 per-key output S-boxes; 13 T-table rounds plus the final round).
The tables and key blobs are read from the user's own `game_scarlett_master.exe` (or supplied by the
user); this repository publishes no key material.

Three streams are encrypted:

1. `[0x40 .. ab_end)` with a fixed key and fixed IV selected by `crypt >> 1`
   (`ab_end = A_end + chunk_data_len - digest_len`).
2. The rest `[ab_end .. toc_end)` with the key and IV stored in TOC chunk id `1`.
3. The trailer section `[toc_end .. toc_size)` as a second CBC stream with chunk 1's key and IV,
   restarting from the same IV.

Chunk id `5` describes a trailing block protected by key `0x10000003`, which is not present in the
1.0.2.1 executable and remains unreadable. Key selection is by key id for the first stream; the key
id in the header's `0x28` field is not an index.

## 3. Sections inside `[0x40 .. toc_size)`

```
A  chunk directory at 0x40: n × { u16 id, u16 0, u32 offset_into_B }, padded to 16
B  chunk data at A_end: by chunk id (1 key/IV, 3 linked files, 4 hashes,
   5 trailing key, 6 RSA signature, 9 entry types, ...)
C  align(16) after B: columns × 24-byte descriptors
D  align(index_width) after C: per-entry indices, main columns then trailer columns
E  align(8) after D: per-column values, main section; trailer rows start at toc_end
```

The offsets used by the parser are:

```
a_end = 0x40 + align(chunk_dir_len * 8, 16)
b_end = a_end + chunk_data_len
desc  = align(b_end, 16)
idx   = align(desc + columns * 24, index_width)
data  = align(idx + (columns - trailer_columns) * entries * index_width, 8)
tidx  = align(toc_end, index_width)
tdata = align(tidx + trailer_columns * entries * index_width, 8)
```

A column descriptor is `{u64 column_id, u32 distinct_values, u32 offset, u16 stride, u16, u32}`.
Entry `e` uses index `i` at `idx + (e * main_columns + j) * index_width`; the value sits at
`data + descriptor.offset + i * descriptor.stride` (or the analogous trailer table starting at
`tdata`). An all-ones index means the column is absent for that entry.

## 4. Known columns

| column id | stride | meaning |
|---|---:|---|
| `0x73BCB72DCE74F11F` | 8 | name: low 64 bits of MurmurHash3 x64_128 of the lowercase name |
| `0xB7076B6245D35FB5` | 4 | joaat (Jenkins one-at-a-time) of the same name |
| `0x33F70DFAF2C50989` | 24 | location: offset, stored size, decoded size, type byte, deflate flag |
| `0xBA180AFB232D1B4B` | 20 | resource location: virtual block, physical block, type |
| `0x4EAA16DD829995BC` | 16 | alternate location: offset, stored, size, type |
| `0x286030A358A789FB` | 64 | per-entry file cipher descriptor (`key id`, `alg 0x11`, IV, stripes) |
| `0xE0C12D7A5D4884C5` | 8 | chunk table descriptor (offset relative to its own value, count, format) |
| `0xB6F5BDB2C66DA2E9` | 8 | trailer column: per-entry digest (function not identified) |

Array columns and additional trailer columns point into out-of-line runs after the row arrays;
their hashes and roles are listed in `docs/TOC-UNLOCK.md` and in the public format write-ups.

## 5. Why an empirical 9/10-byte formula appeared

Before decryption, `[w08 .. w04)` (now `[toc_end .. toc_size)`) looked like a packed entry table:
its size fitted `ceil(stride * count / 16) * 16` with stride `8 + index_width` when there was one
trailer column. With the decoded layout this region is the trailer section: per-entry trailer
indices of `index_width` bytes plus 8-byte trailer values. The formula is a consequence of that
layout, not an entry record width. The entry count was always the header's `0x24`, never a division
of a region length.

## 6. Validation and tool

`tools/toc_unlock.py` implements this layout. It reads cipher tables, key blobs and fixed IVs by shape
from a user-supplied executable (`--exe`) or a user-supplied data directory (`--data-dir`), decrypts
the three TOC streams, parses the column store and reports only aggregate counts by default. It
never ships keys or game data and can print per-entry hashes/offsets only with explicit `--list`.

Aggregate validation over the retail package is transcribed in `raw/toc_unlock_summary.txt`.
Limits and remaining unknowns are listed in `docs/TOC-UNLOCK.md`.
