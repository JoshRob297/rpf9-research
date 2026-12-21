# Audio Containers and Stream Framing (`ADAT`, Opus, XMA2, PCM)

**English** · [Español](AUDIO.es.md)

This document specifies the RAGE 9 audio bank container (`ADAT`) and embedded stream formats measured read-only across the retail package (`raw/audio_summary.txt`), alongside the initial negative-result measurement on `audio.head.bin` / the first 60 inflated zlib streams (`§7`).

Counts, offsets, and format histograms only — zero audio payloads, zero asset name lists, and zero decompiled code are published.

---

## 1. Where `ADAT` Lives (and Why `AWC` Is Absent)

Earlier sampling of `audio.rpf` (`§7`) inflated the first 60 zlib streams in `audio.head.bin` and found no `ADAT` or `AWC` magic, because the first **18.6 MiB** (`19,509,248` B, `[0x0 .. 0x129b000)`) of `audio.rpf` is a nested `RPF9` metadata region, not an audio bank region (`raw/audio_summary.txt` §§3–4). Scanning the full retail corpus settles where audio containers actually live:

1. **`audio.rpf` (`28,543,454,672` B / `26.58` GiB)** holds **104** valid `9FPR` headers (`1` outer + `103` nested containers) and **7,162** `ADAT` audio banks (**7,159** aligned to `4,096`-byte boundaries + **3** unaligned at 16-byte offsets `0x2354370`, `0x1129db950`, `0x28022ed20`; plus **12** false random 4-byte `ADAT` hits in compressed data) (`raw/audio_summary.txt` §§1, 4).
   - **Prefix `[0x0 .. 0x129b000)`**: Holds the outer `9FPR` (`0x0`), the first nested `9FPR` (`0x2000`), and **838** zlib streams (**820** of exact `65,536` B; **14** carrying the `0x045a88ea` `audMetadata` signature), followed by the second nested `9FPR` (`0x1294000`) (`raw/audio_summary.txt` §§3–4).
   - **Audio bank span `[0x129b000 .. EOF)`**: The **7,162** `ADAT` containers span **28,505,691,532** bytes (`26.55` GiB, **99.87%** of `audio.rpf`) and carry **1,606,241** stream slots and **7,652,865** chunks (`22,687,824,934` B / `21.13` GiB in `0x55` `DATA` chunks) (`raw/audio_summary.txt` §1).
2. **`pack/shared_minigame000/shared_minigame000.rpf` (`810,581,008` B)** holds **638** 4 KiB-aligned `ADAT` containers (**4,334** stream slots, **23,048** chunks, `359,078,504` B span), two of which also appear in repo samples (`shared_minigame000.head.bin` at `0x95000` and `shared_minigame000.q1.bin` at `0x1b60fc`) (`raw/audio_summary.txt` §§1–2, 4).
3. **`pack/story000_restofworld/story000_restofworld.rpf` (`198,354,992` B)** holds **15** 4 KiB-aligned `ADAT` containers (**76** stream slots, **115** chunks, `8,908,216` B span) (`raw/audio_summary.txt` §1).
4. **Negative scans**: Ten other root `.rpf` archives (`common`, `data`, `script`, `shaders`, `textures`, `appdata0`, `packs`, `anim`, `navmeshes`, `movies`) returned **0** 4 KiB-aligned `ADAT` containers and **0** 4 KiB-aligned `AWC` headers (`raw/audio_summary.txt` §3). Note: `levels.rpf` (`76,155,065,056` B = `70.9` GiB) and the remaining `pack/*` `.rpf` archives were not exhaustively scanned in `raw/audio_summary.txt` (`raw/audio_summary.txt` §4).

No standalone `AWC` header magic was observed anywhere in the scanned archives (`ADAT` is the RAGE 9 container format carrying the RAGE audio chunk layout).

---

## 2. `ADAT` Container Header and Stream/Chunk Tables

Every `ADAT` container across all **7,815** retail banks (`7,162 + 638 + 15`) parses with **0** parse errors and **0** validation failures (`raw/audio_summary.txt` §1).

### 2.1 Fixed 16-Byte Prefix (`0x00 .. 0x0F`, Little-Endian)

| Offset | Type | Observed Values | Role & Certainty | Source |
|---|---|---|---|---|
| `0x00` | `char[4]` | `b"ADAT"` (`0x54414441` LE) | **Confirmed**: Audio bank magic (`7,815 / 7,815`) | `raw/audio_summary.txt` §1 |
| `0x04` | `u16` | `1` | **Confirmed**: Container format version (`7,815 / 7,815`) | `raw/audio_summary.txt` §1 |
| `0x06` | `u8` | `0x02`, `0x21`, `0x25`, `0x61` | **Confirmed bitmask**: Layout flags controlling header sections (`§2.2`) | `raw/audio_summary.txt` §1 |
| `0x07` | `u8` | `0xff` | **Confirmed constant**: Constant `0xFF` across all `7,815` containers; exact meaning **not determined** | `raw/audio_summary.txt` §1 |
| `0x08` | `u32` | `0 ..` (`1,606,241` total in `audio.rpf`) | **Confirmed**: `stream_count` (two empty banks in `audio.rpf` have `stream_count = 0`, `header_size = 20`) | `raw/audio_summary.txt` §§1, 4 |
| `0x0c` | `u32` | `20 ..` | **Confirmed**: `header_size` in bytes; metadata/data chunks sit at `[header_size ..)` relative to `ADAT` start | `raw/audio_summary.txt` §1 |

### 2.2 Header `flags` (`+0x06`) Variants and Table Layout

Only four flag combinations occur across all **7,815** containers (`audio.rpf`: `0x02` = `2,071`, `0x21` = `1,273`, `0x25` = `3,008`, `0x61` = `810`):

| Flag Bit | Name / Role | Observed Behavior & Certainty |
|---|---|---|
| `0x01` | `VARIABLE_CHUNKS` (`0x21`, `0x25`, `0x61`) | **Confirmed**: Inserts `u16[stream_count]` chunk-start index table, `u32` `bank_tag` (`0x04xxxxxx` across all `5,091` `flags & 0x01` banks in `audio.rpf`; `raw/audio_summary.txt` §4), and `u32[stream_count]` auxiliary values before the packed `u32[stream_count]` stream ID table. When clear (`0x02`), all three are omitted and only `u32[stream_count]` stream IDs are present. |
| `0x02` | `FLAT_STREAM_IDS` (`0x02`) | **Confirmed**: Minimal header (`16 + 4 * stream_count + 8 * chunk_count`). Each stream's chunk slice is decoded directly from the top 3 bits (`entry >> 29`) of its `u32` stream ID (`2,071 / 2,071` match exact `chunk_count` in `audio.rpf`; `raw/audio_summary.txt` §4). |
| `0x04` | `STREAMING_BANK` (`0x25`) | **Confirmed**: Multi-channel streaming bank carrying a `0x48` `STREAMFORMAT` chunk (`3,008 / 3,008` in `audio.rpf`, `7 / 7` in `shared_minigame000.rpf`, `13 / 13` in `story000_restofworld.rpf`). Stream `0` owns the chunks while streams `1..N` act as channel slots. |
| `0x20` | `PACKED_0x20` (`0x21`, `0x25`, `0x61`) | **Not determined**: Always set together with bit `0x01` and clear when `0x02` is set; no independent structural effect isolated across the `7,815` containers. |
| `0x40` | `SPLIT_REGION` (`0x61`) | **Confirmed**: Inserts a `u32` `region2_meta_offset` at `+0x10` (immediately before `u16[stream_count]`), pointing to the start of a second metadata cluster inside the bank (`meta=True` in `810 / 810` `0x61` containers; `777 / 810` also have a `0x55` `DATA` chunk ending at that exact offset) (`raw/audio_summary.txt` §1). |

Sequential header layout after `[0x00 .. 0x10)`:

1. If `flags & 0x40`: `u32 region2_meta_offset` (`4` bytes).
2. If `flags & 0x01`:
   - `u16 chunk_start_indices[stream_count]` (`2 * stream_count` bytes): cumulative starting index into the chunk descriptor table (`chunks[start[i] : start[i+1]]`).
   - `u32 bank_tag` (`4` bytes): `0x04xxxxxx` identifier/tag; exact derivation **not determined**.
   - `u32 stream_aux[stream_count]` (`4 * stream_count` bytes): auxiliary per-stream 32-bit value; exact role **not determined**.
3. `u32 stream_entries[stream_count]` (`4 * stream_count` bytes): sorted ascending by low 29 bits:
   - `bits [0..28]` (`entry & 0x1FFFFFFF`): **Confirmed** 29-bit stream name hash/key.
   - `bits [29..31]` (`entry >> 29`): **Confirmed** per-stream chunk count (`0..7`), matching `chunk_start_indices` differences when `flags & 0x01` and summing to `chunk_count` when `flags == 0x02`.
4. `u64 chunk_descriptors[chunk_count]` (`8 * chunk_count` bytes, spanning `[pos .. header_size)`):
   - `bits [0..27]` (`q & 0x0FFFFFFF`): **Confirmed** chunk byte offset relative to `ADAT` start.
   - `bits [28..55]` (`(q >> 28) & 0x0FFFFFFF`): **Confirmed** chunk byte size.
   - `bits [56..63]` (`(q >> 56) & 0xFF`): **Confirmed** 8-bit chunk tag (`§3`).

---

## 3. Chunk Tags and Population (`raw/audio_summary.txt` §1)

Eleven chunk tags appear across the **7,652,865** chunks in `audio.rpf`, **23,048** in `shared_minigame000.rpf`, and **115** in `story000_restofworld.rpf`:

| Tag | Label | `audio.rpf` Count | Role, Layout & Certainty |
|---|---|---:|---|
| `0x55` | `DATA` | 1,603,123 | **Confirmed**: Audio bitstream / sample payload (`22,687,824,934` B total; `99.9988%` multiple of `2,048` B; the `19` non-2048-aligned chunks match the `19` `pcm_s16le` streams). |
| `0x76` | `FORMAT` | 1,600,115 | **Confirmed**: Fixed `32`-byte per-stream audio format descriptor (`1,600,115 / 1,600,115` are `32` B) (`§4.1`). |
| `0xa3` | `SEEKTABLE` | 1,602,877 | **Confirmed**: Array of `u32` LE sample positions per `2,048`-byte block (`4 * (blocks + 1)` B for Opus on `769 / 769` inspected streams; `4 * blocks` B for XMA2; absent on PCM; `raw/audio_summary.txt` §§3, 6). |
| `0x36` | `PEAK` | 1,588,850 | **Plausible**: Array of `u16` LE peak/amplitude values per 4,096-sample window (`2 * max(0, (samples_per_channel // 4096) - 1)` B on `605 / 605` inspected Opus streams; `raw/audio_summary.txt` §6). |
| `0xbd` | `MARKERS` | 420,168 | **Plausible**: `16`-byte-aligned records containing `(u32 hash, u32 timestamp_or_offset)` marker/cue entries (`32` B = `330,777`, `16` B = `88,542` of the sampled descriptors; `raw/audio_summary.txt` §6). |
| `0xb2` | `ENVELOPE_F32` | 418,552 | **Plausible**: Sequence of `8`-byte `(u32 sample_offset, f32 value)` pairs stepped every `4,800` samples (`100` ms at `48` kHz, negative dB floats) in `49 / 49` sampled chunks (`raw/audio_summary.txt` §6). |
| `0x5c` | `RSC8_META` | 414,181 | **Confirmed container / Undetermined schema**: Embedded `RSC8` paged resource (`b"RSC8"` magic at `+0x00` in `100 / 100` sampled chunks; `raw/audio_summary.txt` §6) accompanying speech/dialogue streams. |
| `0x48` | `STREAMFORMAT` | 3,008 | **Confirmed**: Streaming bank header (`12` B) + `channel_count * 16` B channel descriptors (`§4.2`). |
| `0x5a` | `TAG_0x5A` | 1,185 | **Not determined**: Variable-size structured records observed in speech/XMA2 banks; schema not isolated. |
| `0xd9` | `TAG_0xD9` | 804 | **Not determined**: Variable-size indexed table observed alongside `0x5a`; schema not isolated. |
| `0x68` | `MIDI` | 2 | **Confirmed**: Standard MIDI File (`b"MThd"` / `b"MTrk"` magic verified on `@0x27dcd2000 + 0x33c6a0`, `453` B; `raw/audio_summary.txt` §4). |

---

## 4. Stream Format Descriptors (`0x76` and `0x48`)

### 4.1 `0x76` `FORMAT` (`32` bytes LE, `1,600,115` chunks in `audio.rpf`)

| Offset | Type | Field | Role & Certainty |
|---|---|---|---|
| `0x00` | `u32` | `total_samples` | **Confirmed**: Total samples across channels (`samples_per_channel * channels` for Opus/PCM_S16LE; `total_frames * 512` for XMA2; padded buffer samples for PCM_F32LE). |
| `0x04` | `i32` | `loop_point_samples` | **Confirmed**: `-1` (`0xFFFFFFFF`) when unlooped; `>= 0` loop start sample when looped. |
| `0x08` | `u16` | `sample_rate` | **Confirmed**: Sample rate in Hz (`32,000` Hz and `48,000` Hz account for `99.996%`). |
| `0x0a` | `i16` | `headroom` | **Plausible**: Signed peak headroom / gain scaling in centibels/millibels. |
| `0x0c` | `u32` | `samples_per_channel` | **Confirmed** for Opus/PCM_S16LE/XMA2 (exact unpadded single-channel sample count); in `pcm_f32le` (`0x02`) holds a smaller active sample count than `+0x00`. |
| `0x10` | `u16` | `unk_0x10` | **Not determined**: Observed `0` on sampled streams. |
| `0x12` | `u16` | `preskip_or_unk_0x12` | **Confirmed XMA2 correlation / Not determined general**: `0` on Opus/PCM; equals `ceil(samples_per_channel / 128)` (`128`-sample subframe count) on `1,818 / 1,818` XMA2 streams in `audio.rpf` (`raw/audio_summary.txt` §4). |
| `0x14` | `u16` | `loop_unk_0x14` | **Not determined**: Observed `0` on sampled streams. |
| `0x16` | `i16` | `loop_flag_0x16` | **Plausible**: `-1` (`0xFFFF`) on unlooped streams, `0` on looped streams (also `0` on sampled `pcm_s16le` / `xma2`). |
| `0x18` | `u16` | `end_sample_lo16` | **Confirmed**: `(samples_per_channel - 1) & 0xFFFF` (or `0xFFFF` on some looped-flag variants). |
| `0x1a` | `u16` | `unk_0x1a` | **Not determined**: `0xCB58` (`52,056`) appears on `119,539` entries across codecs; varies per stream on others (tested across codecs/rates, no single mapping isolated; `raw/audio_summary.txt` §4). |
| `0x1c` | `u8` | `codec_id` | **Confirmed**: `0` = `pcm_s16le`, `2` = `pcm_f32le`, `5` = `xma2`, `11` = `opus`. |
| `0x1d` | `u8` | `channels` | **Confirmed**: Channel count (`1` = mono, `2` = stereo). |
| `0x1e` | `u16` | `reserved_0x1e` | **Confirmed zero**: `0x0000` across `1,600,115 / 1,600,115` chunks in `audio.rpf` (`raw/audio_summary.txt` §6). |

### 4.2 `0x48` `STREAMFORMAT` (`12 + 16 * channel_count` bytes LE, `3,008` banks in `audio.rpf`)

- **Header (`12` bytes)**: `u32 block_count`, `u32 block_size` (`524,288` B / `512` KiB in `2,979 / 3,008` `audio.rpf` banks, `6 / 7` in `shared_minigame000.rpf`, `13 / 13` in `story000_restofworld.rpf`; other observed values: `122,880`, `1,806,336`, `473,088`, `110,592`), `u32 channel_count` (`1 .. 8`).
- **Channel record (`16` bytes × `channel_count`)**: `u32 channel_hash`, `u32 sample_count`, `i16 headroom`, `u16 sample_rate`, `u8 codec_id`, `u8 flags_0x0d`, `u16 reserved_0x0e`.

### 4.3 Codec, Sample Rate, and Channel Census (`raw/audio_summary.txt` §1)

| Container | `0x76` Streams | Opus (`11`) | XMA2 (`5`) | PCM_F32LE (`2`) | PCM_S16LE (`0`) | `0x48` Streams (Ch) |
|---|---:|---:|---:|---:|---:|---:|
| `audio.rpf` | 1,600,115 | 1,598,051 | 1,818 | 227 | 19 | 3,008 (3,116 ch Opus 48 kHz) |
| `shared_minigame000.rpf` | 4,315 | 4,315 | 0 | 0 | 0 | 7 (12 ch Opus 48 kHz) |
| `story000_restofworld.rpf` | 9 | 9 | 0 | 0 | 0 | 13 (54 ch Opus 48 kHz) |

- **Sample rates (`audio.rpf` `0x76`)**: `32,000` Hz (`1,068,339`), `48,000` Hz (`531,705`), `12,000` Hz (`30`), `28,000` Hz (`20`), `22,050` Hz (`8`), `36,000` Hz (`4`), `32,007` Hz (`3`), `11,025` Hz (`2`), `44,100` Hz (`1`), `32,016` Hz (`1`), `32,035` Hz (`1`), `32,040` Hz (`1`).
- **Channels (`audio.rpf` `0x76`)**: `1` mono (`1,582,204` = `98.88%`), `2` stereo (`17,911` = `1.12%`). Multi-channel banks (`3..8` channels) use `0x48` `STREAMFORMAT` (`2,958` 1-ch, `24` 2-ch, `8` 3-ch, `13` 4-ch, `2` 5-ch, `3` 8-ch in `audio.rpf`; up to `6` ch in `story000_restofworld.rpf`).

---

## 5. `0x55` `DATA` Packet Framing by Codec

1. **Opus (`codec_id = 11`) — Confirmed**:
   - Stored in contiguous **`2,048`-byte seek-blocks**. Inside each `2,048`-byte block, packets are stored back-to-back as **`[u16_le packet_length][raw Opus packet]`** (TOC bytes observed: `0xF8`, `0xFC`, `0xDC`, `0x78`; `raw/audio_summary.txt` §6).
   - A `u16_le == 0x0000` marks the end of packets in that block, followed by `0x00` padding to the `2,048`-byte boundary.
   - Validated via `tools/audio_inspect.py --check-data` on repo samples: **46,726** Opus packets parsed (`30,558` in `audio.tail.bin`, `14,636` in `shared_minigame000.head.bin`, `1,532` in `shared_minigame000.q1.bin`) with **0** framing errors (`raw/audio_summary.txt` §2). The two `shared_minigame000` sample files are truncated windows of larger banks, so `--validate` reports `Validation fails: 1` for chunks outside the window while parse errors stay `0` (`raw/audio_summary.txt` §2).
2. **XMA2 (`codec_id = 5`) — Confirmed**:
   - Stored as contiguous **`2,048`-byte Xbox XMA2 packets**, each beginning with a **4-byte big-endian XMA2 packet header** (`frameCount` = 6 bits `[26..31]`, `frameOffsetInBits` = 15 bits `[11..25]`, `packetMetadata` = 3 bits `[8..10]`, `packetSkipCount` = 8 bits `[0..7]`), `512` samples per XMA2 frame.
   - Spot-checked on `audio.rpf @0x69dbc6000` (`11 / 11` streams): `total_xma2_frames * 512 == format.total_samples`, `len(0xa3) // 4 == packets_2048`, and cumulative `frameCount * 512` matches `0xa3` `SEEKTABLE` entries (`raw/audio_summary.txt` §3).
3. **PCM 16-bit Signed LE (`codec_id = 0`) — Confirmed**:
   - Unframed raw `int16` little-endian samples (`data_bytes == total_samples * 2`, no `0xa3` `SEEKTABLE`; `1 / 1` spot-checked at `@0x27871e000` in `audio.rpf`, matching the `19` non-2048-aligned `0x55` chunks across `audio.rpf`) (`raw/audio_summary.txt` §§1, 3).
4. **PCM 32-bit Float LE (`codec_id = 2`) — Confirmed**:
   - Unframed IEEE 754 `float32` little-endian samples (`data_bytes == total_samples * 4`, padded to `2,048`-byte multiples, no `0xa3` `SEEKTABLE`; `6 / 6` spot-checked at `@0x697c43000` in `audio.rpf`) (`raw/audio_summary.txt` §3).
5. **Streaming Multi-Channel `0x55` (`flags & 0x04`) — Partially Determined**:
   - Begins with `channel_count * 24`-byte channel block descriptors (`packet_count` and sample counts), followed by a `u32` packet sample-offset table padded with `0x00` to `2,048` bytes (`0x800`; zero-pad verified on `50 / 50` sampled streaming blocks), after which `2,048`-byte Opus blocks begin (`[u16_le len][Opus pkt]`). Exact semantics of the remaining fields inside the `24`-byte per-channel header are **not determined** (`raw/audio_summary.txt` §6).

---

## 6. Tooling (`tools/audio_inspect.py`) and Limits

`tools/audio_inspect.py` is a stdlib-only Python parser, validator, and archive scanner (`tests/test_audio_inspect.py` verifies all four `ADAT` flag variants, all four codecs, framing checks, and CLI modes on synthetic byte fixtures):

```bash
python3 tools/audio_inspect.py path/to/audio.rpf --offset 0x129b000 --validate --check-data
python3 tools/audio_inspect.py --scan --validate path/to/audio.rpf --json
```

**Limits and undetermined items**:
- The RAGE string-hash seed/normalization mapping `stream_entries[i] & 0x1FFFFFFF` and `bank_tag` to clip names requires an external name dictionary and is not attempted (`METHODOLOGY.md`).
- `flags` bit `0x20`, `ADAT` byte `+0x07` (`0xFF`), `0x76` `+0x1a` (`unk_0x1a`), `0x5a`/`0xd9` schemas, and the auxiliary `24`-byte streaming block header fields remain **not determined** without runtime or symbol correlation.
- Non-audio-centric large packs (`levels.rpf` and `pack/*` other than `shared_minigame000` and `story000_restofworld`) were not scanned in full.

---

## 7. Initial Sample Measurement (`audio.head.bin` / First 60 Zlib Streams)

Preserved from the initial investigation before full-file `ADAT` scanning (`raw/audio_summary.txt` §5):

- `audio.rpf` contains **838** zlib streams in its `[0x5000 .. 0x1294000)` prefix region (within the nested `RPF9` at `0x2000`; `raw/firmas.txt`, `raw/audio_summary.txt` §4).
- Inflating the first 60 streams from `audio.head.bin` yielded `0xffffffff` (`6`), `0x00000000` (`5`), `0x0000803f` (`2`, float `1.0`), printable ASCII prefix (`5`), and other float/PCM patterns (`42`), with **0** `ADAT` or `AWC` magics at stream offset zero.
- Full-archive scanning (`§1`) shows why: `audio.head.bin` (`[0x0 .. 0x400000)`) ends inside the `audMetadata` prefix region, **14.6 MiB** (`15,314,944` B) before the first `ADAT` audio bank appears at `0x129b000`.
