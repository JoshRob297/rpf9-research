# Texture Containers and Geometry (TTPF & `textures.rpf`)

**English** · [Español](TEXTURES.es.md)

This document covers two measured layers of GTA VI texture storage:

1. **TTPF (`RDS5` + `ETPF`) containers** (`.ttpf` files under `ttdb/`): full header, chunk-table, and texture-descriptor specification measured read-only across all **57** retail `.ttpf` files (`raw/ttpf_summary.txt`).
2. **`textures.rpf` BCPack stream geometry**: population and 16-byte block-alignment measurements of headerless `raw` streams inside `textures.rpf` (preserved from the initial study).

Counts, offsets, and format histograms only — zero texture payloads and zero asset names are published.

---

## 1. TTPF Container Overview (`RDS5` + `ETPF`)

Across **57** retail `.ttpf` containers (**62,217,061,888** bytes / **57.944 GiB** on disk; **151,591,378,944** bytes / **141.180 GiB** virtual; `38,656` B to `2,828,296,704` B per file), every `.ttpf` file shares an unencrypted 5-region physical layout (`raw/ttpf_summary.txt`, §§1–2):

1. **`[0x00 .. 0x18)` (24 bytes)**: `RDS5` container header (`6 x uint32` little-endian).
2. **`[0x18 .. 0x18 + 8*(u04-1))`**: `RDS5` chunk table (`u04 - 1` entries of `8` bytes each: `u04 - 2` compressed/raw chunks plus `1` EOF sentinel), zero-padded to `u10 * 256`.
3. **`[u10 * 256 .. etpf_end)`**: `ETPF` texture directory: 16-byte header (`u04 = 0x27a` = `634`), `entry_count` × 16-byte texture descriptors, and `extra_bytes = body_size - 16 * entry_count` trailing bytes (always a multiple of 16).
4. **`[etpf_end .. etpf_end + 32 * entry_count)` + zero padding**: Fixed `32`-byte per-texture tail table followed by `0x00` padding up to `first_chunk_off` (**57/57** files).
5. **`[first_chunk_off .. file_size)`**: Contiguous 256-byte-aligned compressed or raw texture chunks (`1,026,833` chunks total), each capped at **4 MiB** (`4,194,304` B) virtual size (**57/57** files).

---

## 2. `RDS5` Header (`0x00 .. 0x17`, 24 bytes LE)

| Offset | Type | Observed Values (57 Files) | Role & Certainty | Source |
|---|---|---|---|---|
| `0x00` | `char[4]` | `b"RDS5"` (`0x35534452` LE) | **Confirmed**: Container magic (`57/57`) | `raw/ttpf_summary.txt` §2, §4 |
| `0x04` | `u32` | `3 .. 49,311` | **Confirmed**: Table sentinel count (`u04`). The chunk table at `0x18` holds `u04 - 1` 8-byte entries (`u04 - 2` chunks + `1` EOF sentinel) | `raw/ttpf_summary.txt` §§1–2 |
| `0x08` | `u32` | Low 32 bits of virtual size | **Confirmed**: Low 32 bits of total virtual byte size (`full_vbytes = ((u0c & 0xFF) << 32) | u08 == last_vpage * 4096`, `57/57`) | `raw/ttpf_summary.txt` §2 |
| `0x0c` | `u32` | `0x16000000` (`39/57`), `0x16000001` (`18/57`) | **Confirmed high bit / Plausible header tag**: High 24 bits constant `0x160000` (`57/57`); low byte carries bit 32 of `full_vbytes` for containers `>= 4 GiB` virtual (`18/18` in `maps`, `terrain`, `vehicles_loose`) | `raw/ttpf_summary.txt` §§2–3, §8 |
| `0x10` | `u32` | `1 .. 1,542` | **Confirmed**: `ETPF` directory offset in 256-byte blocks (`etpf_offset = u10 * 256`). Satisfies `u10 == ceil((16 + 8*u04) / 256)` in `57/57` files (including exact-boundary files with `24 + 8*(u04-1) == u10*256` where `ETPF` immediately follows the sentinel) | `raw/ttpf_summary.txt` §2 |
| `0x14` | `u32` | `0x0` (`55/57`), `0x10000000` (`1`), `0x20000000` (`1`) | **Not determined**: Observed non-zero only in `ttdb_maps_0_7.ttpf` and `ttdb_vfx.ttpf`; testing against file size, virtual size, and table bounds showed no structural shift | `raw/ttpf_summary.txt` §3, §8 |

---

## 3. `RDS5` Chunk Table (`0x18 ..`, 8 bytes/entry)

Across all **57** files there are **1,026,890** `RDS5` table entries (**1,026,833** chunks + **57** sentinels). Each 8-byte entry `(w0, w1)` unpacks as two little-endian `uint32` words:

| Word & Bits | Mask / Shift | Role & Certainty | Source |
|---|---|---|---|
| `w0[0..25]` | `w0 & 0x03FFFFFF` | **Confirmed**: Physical byte offset divided by `256` (`offset = (w0 & 0x03FFFFFF) * 256`). Monotonically non-decreasing (`57/57`); sentinel offset equals exact file size (`57/57`) | `raw/ttpf_summary.txt` §2 |
| `w0[26..29]` | `(w0 >> 26) & 0xF` | **Confirmed**: Chunk compression codec (`8` = zlib `78 da`; `1..7` = Xbox hardware BCPack keyed by BCn block format; `0` = raw/uncompressed) | `raw/ttpf_summary.txt` §5 |
| `w0[30..31]` | `w0 >> 30` | **Confirmed**: Low 2 bits `[0..1]` of the 22-bit virtual 4 KiB page index | `raw/ttpf_summary.txt` §2 |
| `w1[0..19]` | `w1 & 0xFFFFF` | **Confirmed**: High 20 bits `[2..21]` of the virtual 4 KiB page index (`vpage = ((w1 & 0xFFFFF) << 2) | (w0 >> 30)`). Monotonically non-decreasing (`57/57`); chunk virtual size `(next_vpage - vpage) * 4096 <= 4 MiB` (`57/57`) | `raw/ttpf_summary.txt` §§1–2 |
| `w1[20..31]` | `w1 >> 20` | **Confirmed**: Exact count of trailing `0x00` padding bytes at the end of the 256-byte-padded chunk span (`exact_payload_bytes = span_bytes - (w1 >> 20)`), verified against zlib `unused_data` on `281` sampled chunks (`281/281`; `raw/ttpf_summary.txt` §9) | `raw/ttpf_summary.txt` §4 |

### Observed Chunk Codec Distribution (`1,026,833` chunks, `raw/ttpf_summary.txt` §5)

| `codec` | Meaning | Chunks | Compressed Span (B) | Virtual Size (B) |
|---|---|---:|---:|---:|
| `0x0` | `raw` (uncompressed; verified `exact == vbytes` on `5/5`; `raw/ttpf_summary.txt` §9) | 5 | 70,912 | 69,632 |
| `0x1` | `bcpack_bc1` (matches DXGI 71/72) | 102,725 | 11,183,041,792 | 15,341,641,728 |
| `0x3` | `bcpack_bc3` (matches DXGI 77/78) | 35 | 7,797,504 | 10,575,872 |
| `0x4` | `bcpack_bc4` (matches DXGI 80) | 77 | 1,540,352 | 1,613,824 |
| `0x5` | `bcpack_bc5` (matches DXGI 83) | 333 | 63,622,656 | 78,245,888 |
| `0x6` | `bcpack_bc6h` (matches DXGI 95/96) | 268 | 71,202,304 | 82,935,808 |
| `0x7` | `bcpack_bc7` (matches DXGI 98/99) | 5,167 | 1,152,014,592 | 1,280,880,640 |
| `0x8` | `zlib` (`78 da` stream) | 918,223 | 49,706,867,456 | 134,772,736,000 |

Note: `codec = 0x2` (`bcpack_bc2`) did not appear in the 57 files (only `2` `DXGI_FORMAT_BC2_UNORM` textures exist across the corpus).

---

## 4. `ETPF` Texture Directory (`@ u10 * 256`)

### 4.1 `ETPF` Header (16 bytes LE)

| Offset | Type | Observed Values | Role & Certainty | Source |
|---|---|---|---|---|
| `0x00` | `char[4]` | `b"ETPF"` (`0x46505445` LE) | **Confirmed**: Texture directory magic at `u10 * 256` (`57/57`) | `raw/ttpf_summary.txt` §2, §4 |
| `0x04` | `u32` | `0x27a` (`634`) | **Confirmed constant**: Directory format version candidate (`57/57`) | `raw/ttpf_summary.txt` §2 |
| `0x08` | `u32` | `1 .. 17,840` (`357,115` total) | **Confirmed**: Number of 16-byte texture descriptors immediately following at `+0x10` | `raw/ttpf_summary.txt` §1 |
| `0x0c` | `u32` | `16 .. 543,888` | **Confirmed**: Byte length of directory body (`16 * entry_count + extra_bytes`). `extra_bytes` is a multiple of 16 in `57/57` files (`5,402,768` B total) | `raw/ttpf_summary.txt` §§1–2, §8 |

### 4.2 `ETPF` Texture Descriptor (`16` bytes/entry = `4 x u32` LE)

| Word & Bits | Expression | Observed Values & Role | Certainty |
|---|---|---|---|
| `d0[0..13]` | `(d0 & 0x3FFF) + 1` | Width in texels (`4 .. 4096`) | **Confirmed** |
| `d0[14..27]` | `((d0 >> 14) & 0x3FFF) + 1` | Height in texels (`2 .. 4096`) | **Confirmed** |
| `d0[28..31]` | `d0 >> 28` | `0 .. 9` (`top4 + 1 = 1 .. 10`). Matches `mip_count - 1` on multi-mip textures; single-chunk textures appear with both `top4=0` and `top4=1` | **Plausible** |
| `d1[0..2]` | `d1 & 0x7` | Values `0, 1, 2, 3` (`bit 2` always `0`). `(d1 & 3) + 1` equals `RDS5` chunk count on `304,225 / 357,115` textures, but `52,890` entries differ (e.g. `(3, 3)` `41,846`, `(1, 1)` `10,818`, and `>4 MiB` textures split up to 128 chunks; `raw/ttpf_summary.txt` §9) — exact streaming-tier flag semantics **not determined** | **Partially determined / not determined** |
| `d1[3..9]` | `(d1 >> 3) & 0x7F` | Exact `DXGI_FORMAT` enum ID: **20** valid DXGI formats across `357,115 / 357,115` entries | **Confirmed** |
| `d1[10..15]` | `(d1 >> 10) & 0x3F` | `slices_or_depth - 1` (`0 -> 1` for `356,418` entries, `5 -> 6` for all `567` cubemaps, `31 -> 32` on `4` entries (`2` `3d`, `2` `2d_array`); all `12` entries with slices `> 6` are `3d`/`2d_array`; `raw/ttpf_summary.txt` §9) | **Confirmed** |
| `d1[16..23]` | `(d1 >> 16) & 0xFF` | Resource dimension/type: `0x20` (`2d`, `356,402`), `0x40` (`cubemap`, `567`), `0x60` (`3d`, `3`), `0xa0` (`2d_array`, `143`) | **Confirmed** |
| `d1[24..31]` | `d1 >> 24` | `12` distinct byte values (`0x00 .. 0x13`); testing against dimensions and DXGI showed no single-variable mapping (`raw/ttpf_summary.txt` §9) | **Not determined** |
| `d2[0..20]` | `d2 & 0x1FFFFF` | 21-bit starting virtual 4 KiB page index (`start_vpage`). Strictly increasing across `57/57` files; `etpf[0].start_vpage == rds5[0].vpage` across `57/57` files (handles `>= 4 GiB` bit 20 wraparound) | **Confirmed** |
| `d2[21..31]` | `d2 >> 21` | `36` distinct values; correlates with initial chunk page counts (`b21..25`, `b26..30`) on small splits, diverges on `>= 12`-page chunks | **Not determined** |
| `d3[0..31]` | `d3` | `0` on `50.0%` of entries (`178,453 / 357,115`); `23` distinct non-zero values on multi-tier mip-split entries (`raw/ttpf_summary.txt` §9) | **Not determined** |

### 4.3 `ETPF` Extra Table, 32-Byte Tail Table, and Zero Padding

- **Extra table** (`[etpf_off + 16 + 16*entry_count .. etpf_off + 16 + body_size)`): Total `5,402,768` bytes (`0` bytes in `data/ttdb/ui/platform.ttpf`; `64` B = `8 x u64` in `pack/core_restofworld001/data/ttdb/ui/ttdb_ui.ttpf`; `32` B = `4 x u64` in `pack/shared_minigame000/data/ttdb/terrain/ttdb_terrain_image_based.ttpf`; `2,448` B = `306 x u64` in `data/ttdb/graphics/ttdb_graphics.ttpf`). In `pack/shared_minigame000/data/ttdb/terrain/ttdb_terrain_image_based.ttpf` (`4 x u64`) and `data/ttdb/graphics/ttdb_graphics.ttpf` (`306 x u64`), values read as strictly ascending `uint64`s, whereas `pack/core_restofworld001/data/ttdb/ui/ttdb_ui.ttpf` (`8 x u64`) is unsorted; exact layout and purpose are **not determined** (`raw/ttpf_summary.txt` §9).
- **32-byte per-entry tail table** (`[body_end .. body_end + 32 * entry_count)`): Present in **57/57** files (`32` B in `data/ttdb/ui/platform.ttpf` with `1` texture, `160` B in `pack/core_restofworld001/data/ttdb/ui/ttdb_ui.ttpf` with `5` textures), followed strictly by `0x00` padding up to `first_chunk_off` (**57/57**). Printable ASCII runs of length `4..17` bytes occur in all `57` tail tables; no consistent string layout was isolated. Likely hashed/encrypted per-texture identifiers or GPU descriptors — exact contents **not determined** (`raw/ttpf_summary.txt` §9).

### 4.4 DXGI Format & Dimension Census (`357,115` entries, `raw/ttpf_summary.txt` §§6–7)

| DXGI ID | Format | Count |
|---:|---|---:|
| `71` | `DXGI_FORMAT_BC1_UNORM` | 174,674 |
| `72` | `DXGI_FORMAT_BC1_UNORM_SRGB` | 82,177 |
| `98` | `DXGI_FORMAT_BC7_UNORM` | 52,612 |
| `99` | `DXGI_FORMAT_BC7_UNORM_SRGB` | 25,226 |
| `83` | `DXGI_FORMAT_BC5_UNORM` | 6,904 |
| `80` | `DXGI_FORMAT_BC4_UNORM` | 4,656 |
| `78` | `DXGI_FORMAT_BC3_UNORM_SRGB` | 3,880 |
| `77` | `DXGI_FORMAT_BC3_UNORM` | 3,045 |
| `28` | `DXGI_FORMAT_R8G8B8A8_UNORM` | 1,774 |
| `95` | `DXGI_FORMAT_BC6H_UF16` | 1,000 |
| `54` | `DXGI_FORMAT_R16_FLOAT` | 947 |
| `65` | `DXGI_FORMAT_A8_UNORM` | 121 |
| `87` | `DXGI_FORMAT_B8G8R8A8_UNORM` | 50 |
| `96` | `DXGI_FORMAT_BC6H_SF16` | 25 |
| `61` | `DXGI_FORMAT_R8_UNORM` | 8 |
| `11` | `DXGI_FORMAT_R16G16B16A16_UNORM` | 5 |
| `91` | `DXGI_FORMAT_B8G8R8A8_UNORM_SRGB` | 4 |
| `10` | `DXGI_FORMAT_R16G16B16A16_FLOAT` | 3 |
| `29` | `DXGI_FORMAT_R8G8B8A8_UNORM_SRGB` | 2 |
| `74` | `DXGI_FORMAT_BC2_UNORM` | 2 |

Dominant dimensions: `1024x1024` (`97,910`), `512x512` (`80,975`), `256x256` (`58,442`), `128x128` (`38,151`), `1024x512` (`11,630`), `512x256` (`10,044`), `64x64` (`7,901`), `512x1024` (`7,863`), `256x512` (`6,033`), `2048x2048` (`5,980`).

---

## 5. Tooling (`tools/ttpf.py`)

`tools/ttpf.py` is a stdlib-only Python parser, invariant checker, and DX10 DDS header builder (`tests/test_ttpf.py` verifies synthetic fixtures; run with `--validate` on retail containers it passes `57/57`):

```bash
python3 tools/ttpf.py /path/to/container.ttpf --validate
python3 tools/ttpf.py /path/to/container.ttpf --json --entries --max-entries 10
python3 tools/ttpf.py --dds-header --width 1024 --height 512 --dxgi 98 --mips 6 --json
```

---

## 6. `textures.rpf` BCPack Stream Population (Legacy Measurement)

Before examining `.ttpf`, `textures.rpf` was measured separately to characterize the population of loose texture-bearing streams:

`textures.rpf` holds two kinds of stream: **1,365** `rsc50` records averaging `0.1 KiB`, and **1,384** `raw` streams averaging `132.7 KiB`. The `rsc50` ones are indexes; the data lives in the `raw` ones.

Every `raw` stream of that archive was inflated and measured: real inflated size, its remainder modulo 16, how many 4×4 blocks of 16 bytes fit, and which texture dimensions imply that block count.

```
streams raw           1,384
inflated without error 1,384 (0 failures)
inflated bytes         464.6 MiB
size mod 16            0 in 1,384 of 1,384
```

Blocks per stream:

| range | streams |
|---|---:|
| ≤ 512 | 4 |
| 513 – 2,048 | 1,317 |
| 2,049 – 8,192 | 22 |
| 8,193 – 32,768 | 7 |
| 32,769 – 131,072 | 6 |
| > 131,072 | 28 |

Median: **2,048 blocks** (`32,768` texels — `128×256` or rotation), with **1,313 of 1,384** streams carrying exactly `2,048` blocks and `16` carrying `4,096` (`256×256`).

Inflating the first forty `textures.rpf` `raw` streams showed **no container header** (`DDS `, `RSC5`, `RSC7`): they start directly with 16-byte block data, so size alone does not classify a `textures.rpf` loose stream as BCPack vs BC7 without a block-level decoder (whereas `.ttpf` containers explicitly record both DXGI format in `ETPF` and `zlib` vs `bcpack_bcN` codec flags in `RDS5`).
