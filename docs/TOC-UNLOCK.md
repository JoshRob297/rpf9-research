# Unlocking the RPF9 TOC: scene status and tool

**English** · [Español](TOC-UNLOCK.es.md)

The exact layout of the decrypted table of contents is in `docs/TOC-RPF9.md`. This page covers the
scene context, the key-material boundary and `tools/toc_unlock.py`, which implements the decryption
and column-store parser without shipping keys or game data.

## 1. Scene status (2026-12-21)

| project | TOC status | key material |
|---|---|---|
| [zeozeozeo/rpf9](https://github.com/zeozeozeo/rpf9) v0.2.0 | decrypts TOC, parses column store and entries | key blobs and tables committed in its repository |
| [nineforge0/forge9](https://github.com/nineforge0/forge9) | decrypts and re-encrypts TOC; byte-identical repack | requires user-supplied `tables.bin` and `keys.bin` |
| [0x000NULL/vicerpf](https://github.com/0x000NULL/vicerpf) | exact TOC reading, columns, chunk tables and entry reading | extracts tables, key blobs and fixed IVs from the user's executable at run time |
| [Two-Play/openRAGE](https://github.com/Two-Play/openRAGE) PR #145 | exact TOC reading and named extraction (PR closed) | extracts cipher material from the user's executable |
| [breadbbbb/rpf9-explorer](https://github.com/breadbbbb/rpf9-explorer) | indexed mode through an external local decoder | no built-in TOC reader |
| [SentinelInteractive/0x52504639](https://github.com/SentinelInteractive/0x52504639) | independent cipher constraints and container notes | no keys; does not use public key material |
| [rpatty-dev/PercyStar](https://github.com/rpatty-dev/PercyStar) | scanner/explorer with content decoders | no TOC decrypt in its source |

Our earlier measurements remain valid as geometry. The empirical 9/10-byte width corresponds to the
trailer section (`8 + index_width` bytes per entry with one trailer column), not to a packed entry
record.

## 2. What `tools/toc_unlock.py` does

```sh
# key material from the user's own executable (Xbox Series PE)
python3 tools/toc_unlock.py --exe /path/to/game_scarlett_master.exe /path/to/package --json

# or user-supplied tables/keys/IVs
python3 tools/toc_unlock.py --data-dir /path/to/data archive.rpf
python3 tools/toc_unlock.py --data-dir /path/to/data --list archive.rpf
```

`--data-dir` layout:

- `tables.bin`: `0x5000` bytes (16 input S-boxes + 16 T-tables).
- `keys/<id-hex>.bin`: one `0x10F4`-byte key blob per key id, or `keys.bin` with concatenated blobs.
- `ivs.txt`: lines `<cipher_type> <32-hex IV>` for fixed TOC IVs.

With `--exe`, the tool scans the PE `.rdata` section by shape for key records
(`{u64 id_flags, u64 blob_va, u64 length}`), `0x10F4`-byte key blobs (magic `0x4E3B9B8E` decrypt /
`0x2718CE5D` encrypt direction), 16×256 permutation input tables plus T-tables, and locates the fixed
IV that turns the first TOC block into a plausible chunk directory. No address is hardcoded.

By default the tool prints aggregate structure only (`entries`, chunked/encrypted/resource counts,
signature chunks, parse errors, out-of-bounds/overlap counts, TOC bytes) and never prints names,
paths, payloads or key bytes. `--list` is opt-in and prints entry index, 64-bit/32-bit name hashes,
type, offset, stored/decoded sizes, chunk count and encryption flag.

## 3. Implemented format coverage

- Header fields `0x04`, `0x08`, `0x18` (`0x7A00` + `chunk_dir_len`), `0x1C`, `0x20`/`0x22`, `0x24`,
  `0x2C`/`0x2D`/`0x2E`, `0x30`.
- Staged TOC decrypt: first CBC stream with fixed key/IV; chunk 1 key+IV for the rest; second CBC
  stream for the trailer.
- Sections A/B/C/D/E: chunk directory and chunks, 24-byte column descriptors, 1/2/4-byte index
  tables, main and trailer values.
- Main columns: `0x73BC…` name64, `0xB707…` joaat, `0x33F7…` location, `0xBA18…` resource,
  `0x4EAA…` alternate location, `0x2860…` cipher descriptor, `0xE0C1…` chunk table, `0xB6F5…`
  trailer digest; chunk descriptor formats 2, 3 and 4.
- Recursive nested-archive traversal for aggregate validation.

Known additional columns (not interpreted beyond bounds by the tool): array columns
`0x14BB5EE5D9F29CA6`, `0x14DCDA113546FB3E`, `0x24555172AC4A2929`, `0x97C27D974803FFEC`,
`0xD07A10F04686160D`, `0xF87F70B45142A585`; trailer/map columns `0x2B551F38BCA38F34`,
`0xEA2E64902A50E4B8`, `0x5A9C2ED48D5E0959`; inline columns `0x90456C0FBC4D5746`,
`0x354D34A2F99040D1`, `0xEACDFB5A68C99445`, `0x658E1EF6E7B629CA`, `0x938FA71DA04CF30D`.

## 4. Validation

`raw/toc_unlock_summary.txt` records an aggregate run over the retail package. It contains counts
and geometry only: no archive paths, entry names, payloads or key bytes. The parser reports bounds
and overlap checks, chunk-table properties and the recursive nested-archive/count totals.

## 5. Limits and open points

- The tool reads structure, not payloads: it does not inflate chunks, verify RSA signatures or
  re-encrypt/rewrite archives.
- The trailing block described by chunk 5 is protected by key `0x10000003`, absent from the
  1.0.2.1 executable; it remains unreadable.
- The entry names are 64-bit MurmurHash3 and 32-bit joaat hashes, not strings; name recovery remains
  the dictionary/pattern layer of `docs/NAMES.md`.
- Some array/trailer columns and chunk ids (`5`, `7`, `8`, `11`, `12`) remain undetermined.
- The executable extractor understands Xbox Series PE files. Other platforms/builds can be supplied
  through `--data-dir` with matching tables, key blobs and IVs.
- Rebuilt top-level archives face the header signature check documented by public tools; reading
  does not depend on it.
