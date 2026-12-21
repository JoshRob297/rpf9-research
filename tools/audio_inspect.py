#!/usr/bin/env python3
"""RAGE 9 audio container inspector (`ADAT` banks, Opus / XMA2 / PCM streams).

Stdlib-only Python CLI and importable module for inspecting RAGE 9 `ADAT` audio
bank headers, chunk tables, stream format descriptors (`0x76` FORMAT, `0x48`
STREAMFORMAT, `0xa3` SEEKTABLE, `0x36` PEAK), and `0x55` DATA framing (Opus
2048-byte seek-blocks, XMA2 2048-byte packets, PCM_S16LE, PCM_F32LE).

Outputs aggregate structural statistics and header metadata only — never writes
or prints asset name lists or raw audio payloads.
"""

from __future__ import annotations

import argparse
import bisect
import json
import struct
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ADAT_MAGIC = b"ADAT"
RPF9_MAGIC_BYTES = b"9FPR"
HEADER_MIN_SIZE = 16
MAX_ADAT_HEADER_SIZE = 16 * 1024 * 1024
MAX_METADATA_CHUNK_SIZE = 1024 * 1024
SEEK_BLOCK_SIZE = 2048

FLAG_VARIABLE_CHUNKS = 0x01
FLAG_FLAT_STREAM_IDS = 0x02
FLAG_STREAMING_BANK = 0x04
FLAG_PACKED_20 = 0x20
FLAG_SPLIT_REGION = 0x40

KNOWN_ADAT_FLAGS = (0x02, 0x21, 0x25, 0x61)

CHUNK_TAGS: dict[int, str] = {
    0x36: "PEAK",
    0x48: "STREAMFORMAT",
    0x55: "DATA",
    0x5A: "TAG_0x5A",
    0x5C: "RSC8_META",
    0x68: "MIDI",
    0x76: "FORMAT",
    0xA3: "SEEKTABLE",
    0xB2: "ENVELOPE_F32",
    0xBD: "MARKERS",
    0xD9: "TAG_0xD9",
}

CODEC_NAMES: dict[int, str] = {
    0: "pcm_s16le",
    2: "pcm_f32le",
    5: "xma2",
    11: "opus",
}


def tag_label(tag: int) -> str:
    """Return human-readable label for an 8-bit ADAT chunk tag."""
    return CHUNK_TAGS.get(tag, f"TAG_0x{tag:02X}")


def codec_label(codec_id: int) -> str:
    """Return human-readable label for a stream codec ID."""
    return CODEC_NAMES.get(codec_id, f"unknown_{codec_id}")


def unpack_chunk_descriptor(qword: int) -> dict[str, Any]:
    """Unpack a 64-bit ADAT chunk descriptor (28b offset | 28b size | 8b tag)."""
    offset = qword & 0x0FFFFFFF
    size = (qword >> 28) & 0x0FFFFFFF
    tag = (qword >> 56) & 0xFF
    return {
        "tag": tag,
        "tag_hex": f"0x{tag:02x}",
        "tag_name": tag_label(tag),
        "offset": offset,
        "offset_hex": f"0x{offset:x}",
        "size": size,
    }


def parse_adat_header(data: bytes, offset: int = 0) -> dict[str, Any]:
    """Parse an `ADAT` container header, stream table, and chunk table."""
    if offset < 0 or offset + HEADER_MIN_SIZE > len(data):
        raise ValueError(f"Insufficient bytes for ADAT header at 0x{offset:x}")
    if data[offset : offset + 4] != ADAT_MAGIC:
        raise ValueError(
            f"Invalid ADAT magic at 0x{offset:x}: {data[offset : offset + 4]!r}"
        )

    _, word1, stream_count, header_size = struct.unpack_from("<4sIII", data, offset)
    version = word1 & 0xFFFF
    flags = (word1 >> 16) & 0xFF
    header_tag_b7 = (word1 >> 24) & 0xFF

    if (
        header_size < HEADER_MIN_SIZE
        or header_size > MAX_ADAT_HEADER_SIZE
        or offset + header_size > len(data)
    ):
        raise ValueError(
            f"ADAT header_size 0x{header_size:x} out of bounds at 0x{offset:x} "
            f"(available={len(data) - offset}, max={MAX_ADAT_HEADER_SIZE})"
        )

    pos = offset + HEADER_MIN_SIZE
    region2_meta_offset: int | None = None
    if flags & FLAG_SPLIT_REGION:
        if pos + 4 > offset + header_size:
            raise ValueError("ADAT header truncated before region2_meta_offset")
        region2_meta_offset = struct.unpack_from("<I", data, pos)[0]
        pos += 4

    chunk_start_indices: list[int] | None = None
    bank_tag: int | None = None
    stream_aux_u32: list[int] | None = None
    stream_entries: list[int] = []

    if flags & FLAG_VARIABLE_CHUNKS:
        need = 2 * stream_count + 4 + 8 * stream_count
        if pos + need > offset + header_size:
            raise ValueError(
                f"ADAT variable header truncated: need {need} bytes, "
                f"have {offset + header_size - pos}"
            )
        chunk_start_indices = list(
            struct.unpack_from(f"<{stream_count}H", data, pos)
        )
        pos += 2 * stream_count
        bank_tag = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        stream_aux_u32 = list(struct.unpack_from(f"<{stream_count}I", data, pos))
        pos += 4 * stream_count
        stream_entries = list(struct.unpack_from(f"<{stream_count}I", data, pos))
        pos += 4 * stream_count
    else:
        need = 4 * stream_count
        if pos + need > offset + header_size:
            raise ValueError(
                f"ADAT flat header truncated: need {need} bytes, "
                f"have {offset + header_size - pos}"
            )
        stream_entries = list(struct.unpack_from(f"<{stream_count}I", data, pos))
        pos += 4 * stream_count

    rem = (offset + header_size) - pos
    if rem % 8 != 0:
        raise ValueError(
            f"ADAT chunk table size {rem} is not a multiple of 8 bytes"
        )
    chunk_count = rem // 8
    raw_chunks = struct.unpack_from(f"<{chunk_count}Q", data, pos)
    chunks = [unpack_chunk_descriptor(q) for q in raw_chunks]

    stream_hashes_29bit = [entry & 0x1FFFFFFF for entry in stream_entries]
    stream_declared_chunk_counts = [entry >> 29 for entry in stream_entries]

    stream_chunk_ranges: list[tuple[int, int]] = []
    if stream_count > 0:
        if chunk_start_indices is not None:
            for i in range(stream_count):
                s = chunk_start_indices[i]
                e = (
                    chunk_start_indices[i + 1]
                    if i + 1 < stream_count
                    else chunk_count
                )
                if s > e or e > chunk_count:
                    raise ValueError(
                        f"Invalid chunk_start_indices slice [{s}:{e}] for {chunk_count} chunks"
                    )
                stream_chunk_ranges.append((s, e))
        else:
            cursor_idx = 0
            for c_cnt in stream_declared_chunk_counts:
                s = cursor_idx
                e = cursor_idx + c_cnt
                if e > chunk_count:
                    raise ValueError(
                        f"ADAT stream chunk counts sum past chunk_count {chunk_count}"
                    )
                stream_chunk_ranges.append((s, e))
                cursor_idx = e
            if cursor_idx != chunk_count:
                raise ValueError(
                    f"ADAT stream chunk counts sum to {cursor_idx}, expected {chunk_count}"
                )

    max_chunk_end = header_size
    for ch in chunks:
        end = ch["offset"] + ch["size"]
        if end > max_chunk_end:
            max_chunk_end = end

    return {
        "offset": offset,
        "offset_hex": f"0x{offset:x}",
        "version": version,
        "flags": flags,
        "flags_hex": f"0x{flags:02x}",
        "header_tag_b7": header_tag_b7,
        "word1_hex": f"0x{word1:08x}",
        "stream_count": stream_count,
        "header_size": header_size,
        "region2_meta_offset": region2_meta_offset,
        "bank_tag": bank_tag,
        "bank_tag_hex": f"0x{bank_tag:08x}" if bank_tag is not None else None,
        "chunk_start_indices": chunk_start_indices,
        "stream_id_width_bytes": 8 if (flags & FLAG_VARIABLE_CHUNKS) else 4,
        "stream_aux_u32": stream_aux_u32,
        "stream_ids": stream_entries,
        "stream_hashes_29bit": stream_hashes_29bit,
        "stream_declared_chunk_counts": stream_declared_chunk_counts,
        "chunk_count": chunk_count,
        "chunks": chunks,
        "stream_chunk_ranges": stream_chunk_ranges,
        "max_chunk_end": max_chunk_end,
    }


def parse_format_chunk(data: bytes) -> dict[str, Any]:
    """Parse a 32-byte `0x76` FORMAT chunk."""
    if len(data) < 32:
        raise ValueError(f"FORMAT (0x76) chunk requires 32 bytes, got {len(data)}")
    (
        total_samples,
        loop_point_samples,
        sample_rate,
        headroom,
        samples_per_channel,
        unk_10,
        preskip_or_unk_12,
        loop_unk_14,
        loop_flag_16,
        end_sample_lo16,
        unk_1a,
        codec_id,
        channels,
        reserved_1e,
    ) = struct.unpack_from("<IiHhIHHHhHHBBH", data, 0)
    return {
        "total_samples": total_samples,
        "loop_point_samples": loop_point_samples,
        "sample_rate": sample_rate,
        "headroom": headroom,
        "samples_per_channel": samples_per_channel,
        "unk_0x10": unk_10,
        "preskip_or_unk_0x12": preskip_or_unk_12,
        "loop_unk_0x14": loop_unk_14,
        "loop_flag_0x16": loop_flag_16,
        "end_sample_lo16": end_sample_lo16,
        "unk_0x1a": unk_1a,
        "codec_id": codec_id,
        "codec_name": codec_label(codec_id),
        "channels": channels,
        "reserved_0x1e": reserved_1e,
    }


def parse_stream_format_chunk(data: bytes) -> dict[str, Any]:
    """Parse a `0x48` STREAMFORMAT chunk (12B header + 16B per channel)."""
    if len(data) < 12:
        raise ValueError(f"STREAMFORMAT (0x48) chunk requires >=12 bytes, got {len(data)}")
    block_count, block_size, channel_count = struct.unpack_from("<III", data, 0)
    expected = 12 + 16 * channel_count
    if len(data) < expected:
        raise ValueError(
            f"STREAMFORMAT (0x48) truncated: expected {expected} bytes for "
            f"{channel_count} channels, got {len(data)}"
        )
    channels: list[dict[str, Any]] = []
    for i in range(channel_count):
        (
            ch_hash,
            sample_count,
            headroom,
            sample_rate,
            codec_id,
            flags_0d,
            reserved_0e,
        ) = struct.unpack_from("<IIhHBBH", data, 12 + i * 16)
        channels.append(
            {
                "channel_hash_hex": f"0x{ch_hash:08x}",
                "sample_count": sample_count,
                "headroom": headroom,
                "sample_rate": sample_rate,
                "codec_id": codec_id,
                "codec_name": codec_label(codec_id),
                "flags_0x0d": flags_0d,
                "reserved_0x0e": reserved_0e,
            }
        )
    return {
        "block_count": block_count,
        "block_size": block_size,
        "channel_count": channel_count,
        "channels": channels,
    }


def parse_seektable_chunk(data: bytes) -> list[int]:
    """Parse a `0xa3` SEEKTABLE chunk (array of little-endian uint32 sample offsets)."""
    if len(data) % 4 != 0:
        raise ValueError(f"SEEKTABLE (0xa3) size {len(data)} is not a multiple of 4")
    return list(struct.unpack_from(f"<{len(data) // 4}I", data, 0))


def parse_peak_chunk(data: bytes) -> list[int]:
    """Parse a `0x36` PEAK envelope chunk (array of little-endian uint16 peaks)."""
    if len(data) % 2 != 0:
        raise ValueError(f"PEAK (0x36) size {len(data)} is not a multiple of 2")
    return list(struct.unpack_from(f"<{len(data) // 2}H", data, 0))


def inspect_opus_data_block(data: bytes) -> dict[str, Any]:
    """Inspect Opus `0x55` DATA payload arranged in 2048-byte seek-blocks.

    Each 2048-byte block holds back-to-back `[u16_le length][Opus packet]`
    records followed by `0x0000` (and zero padding) to the 2048-byte boundary.
    """
    n_blocks = len(data) // SEEK_BLOCK_SIZE
    trailing = len(data) % SEEK_BLOCK_SIZE
    total_packets = 0
    toc_configs: Counter[int] = Counter()
    stereo_counts: Counter[int] = Counter()
    framing_errors = 0

    if trailing:
        framing_errors += 1
    for b in range(n_blocks):
        blk = data[b * SEEK_BLOCK_SIZE : (b + 1) * SEEK_BLOCK_SIZE]
        pos = 0
        saw_terminator = False
        block_error = False
        while pos + 2 <= SEEK_BLOCK_SIZE:
            pkt_len = struct.unpack_from("<H", blk, pos)[0]
            if pkt_len == 0:
                if any(blk[pos:]):
                    framing_errors += 1
                    block_error = True
                saw_terminator = True
                break
            if pos + 2 + pkt_len > SEEK_BLOCK_SIZE:
                framing_errors += 1
                block_error = True
                break
            toc = blk[pos + 2]
            toc_configs[toc >> 3] += 1
            stereo_counts[(toc >> 2) & 1] += 1
            total_packets += 1
            pos += 2 + pkt_len
        if not saw_terminator and not block_error:
            framing_errors += 1

    return {
        "blocks_2048": n_blocks,
        "trailing_bytes": trailing,
        "packet_count": total_packets,
        "toc_configs": dict(sorted(toc_configs.items())),
        "toc_stereo_bits": dict(sorted(stereo_counts.items())),
        "framing_errors": framing_errors,
    }


def inspect_xma2_data_block(data: bytes) -> dict[str, Any]:
    """Inspect XMA2 `0x55` DATA payload arranged in 2048-byte XMA2 packets."""
    n_packets = len(data) // SEEK_BLOCK_SIZE
    trailing = len(data) % SEEK_BLOCK_SIZE
    total_frames = 0
    packet_headers: list[dict[str, int]] = []
    for p in range(n_packets):
        w = struct.unpack_from(">I", data, p * SEEK_BLOCK_SIZE)[0]
        frame_count = (w >> 26) & 0x3F
        bit_offset = (w >> 11) & 0x7FFF
        metadata = (w >> 8) & 0x7
        skip_count = w & 0xFF
        total_frames += frame_count
        if len(packet_headers) < 16:
            packet_headers.append(
                {
                    "packet_index": p,
                    "frame_count": frame_count,
                    "frame_offset_bits": bit_offset,
                    "metadata": metadata,
                    "skip_count": skip_count,
                }
            )
    return {
        "packets_2048": n_packets,
        "trailing_bytes": trailing,
        "total_xma2_frames": total_frames,
        "decoded_samples_upper_bound": total_frames * 512,
        "sample_packet_headers": packet_headers,
    }


def inspect_streaming_data_block(data: bytes, channel_count: int) -> dict[str, Any]:
    """Parse header of a streaming `0x55` DATA block (`flags & 0x04`)."""
    hdr_bytes = channel_count * 24
    if len(data) < hdr_bytes:
        raise ValueError(
            f"Streaming DATA block too small ({len(data)}B) for {channel_count} channels"
        )
    channels: list[dict[str, Any]] = []
    total_packet_entries = 0
    for ch in range(channel_count):
        f0, pkt_cnt, f2, f3, f4, f5 = struct.unpack_from("<iIIIII", data, ch * 24)
        total_packet_entries += pkt_cnt
        channels.append(
            {
                "channel_index": ch,
                "unk_0x00": f0,
                "packet_count": pkt_cnt,
                "unk_0x08": f2,
                "total_or_block_samples": f3,
                "unk_0x10": f4,
                "unk_0x14": f5,
            }
        )
    packet_table_end = hdr_bytes + total_packet_entries * 4
    if packet_table_end > len(data):
        raise ValueError(
            f"Streaming DATA packet table ends at {packet_table_end}, "
            f"past block size {len(data)}"
        )
    if packet_table_end > SEEK_BLOCK_SIZE:
        raise ValueError(
            f"Streaming DATA packet table ends at {packet_table_end}, "
            f"past documented {SEEK_BLOCK_SIZE}-byte table window"
        )
    return {
        "channel_count": channel_count,
        "channels": channels,
        "total_packet_entries": total_packet_entries,
        "packet_table_end_offset": packet_table_end,
    }


def _validate_adat(
    parsed: dict[str, Any],
    data: bytes | None = None,
    base_offset: int = 0,
    file_size: int | None = None,
) -> list[str]:
    """Check structural invariants on a parsed ADAT container; return issues."""
    issues: list[str] = []
    if parsed["version"] != 1:
        issues.append(f"unexpected version {parsed['version']} != 1")
    if parsed["flags"] not in KNOWN_ADAT_FLAGS:
        issues.append(f"unusual flags 0x{parsed['flags']:02x}")
    if parsed["header_tag_b7"] != 0xFF:
        issues.append(f"unexpected byte[7]=0x{parsed['header_tag_b7']:02x} != 0xff")

    for i, ((s, e), decl) in enumerate(
        zip(parsed["stream_chunk_ranges"], parsed["stream_declared_chunk_counts"])
    ):
        if (e - s) != decl:
            issues.append(
                f"stream[{i}] chunk count mismatch: range={e - s} != declared={decl}"
            )

    r2 = parsed["region2_meta_offset"]
    chunks = parsed["chunks"]
    if r2 is not None:
        has_meta = any(
            c["tag"] != 0x55 and c["size"] > 0 and c["offset"] == r2 for c in chunks
        )
        if not has_meta:
            issues.append(f"region2_meta_offset 0x{r2:x} has no starting metadata chunk")

    limit = len(data) if data is not None else file_size
    if limit is not None:
        kind = "buffer" if data is not None else "file size"
        for ch in chunks:
            co = ch["offset"]
            cs = ch["size"]
            if base_offset + co + cs > limit:
                issues.append(
                    f"{ch['tag_name']} chunk at 0x{co:x}+{cs} exceeds {kind} {limit}"
                )
    if data is not None:
        for ch in chunks:
            co = ch["offset"]
            cs = ch["size"]
            if base_offset + co + cs > len(data):
                continue
            if ch["tag"] == 0x76 and cs != 32:
                issues.append(f"FORMAT (0x76) chunk size {cs} != 32")
            elif ch["tag"] == 0x48:
                if cs < 12:
                    issues.append(f"STREAMFORMAT (0x48) chunk size {cs} < 12")
                else:
                    _, _, n_ch = struct.unpack_from("<III", data, base_offset + co)
                    if cs != 12 + 16 * n_ch:
                        issues.append(
                            f"STREAMFORMAT (0x48) size {cs} != 12 + 16*{n_ch}"
                        )
    return issues


def inspect_adat(
    data: bytes,
    offset: int = 0,
    *,
    validate: bool = False,
    check_data: bool = False,
) -> dict[str, Any]:
    """Inspect a single `ADAT` container from a byte buffer without leaking names/payloads."""
    parsed = parse_adat_header(data, offset=offset)
    chunks = parsed["chunks"]
    tag_counts: Counter[str] = Counter()
    codec_counts: Counter[str] = Counter()
    sample_rate_counts: Counter[int] = Counter()
    channel_counts: Counter[int] = Counter()
    truncated_chunks = 0
    stream_summaries: list[dict[str, Any]] = []

    for s_idx, (c_start, c_end) in enumerate(parsed["stream_chunk_ranges"]):
        s_tags: list[str] = []
        fmt_info: dict[str, Any] | None = None
        stream_fmt_info: dict[str, Any] | None = None
        seek_count: int | None = None
        peak_count: int | None = None
        data_size: int | None = None
        data_framing: dict[str, Any] | None = None
        data_slice: bytes | None = None

        for ch in chunks[c_start:c_end]:
            tag_counts[ch["tag_name"]] += 1
            s_tags.append(ch["tag_name"])
            co, cs = ch["offset"], ch["size"]
            in_bounds = offset + co + cs <= len(data)
            if not in_bounds:
                truncated_chunks += 1
                continue
            payload = data[offset + co : offset + co + cs]
            if ch["tag"] == 0x76 and cs >= 32:
                fmt_info = parse_format_chunk(payload)
                codec_counts[fmt_info["codec_name"]] += 1
                sample_rate_counts[fmt_info["sample_rate"]] += 1
                channel_counts[fmt_info["channels"]] += 1
            elif ch["tag"] == 0x48 and cs >= 12:
                try:
                    stream_fmt_info = parse_stream_format_chunk(payload)
                except ValueError:
                    stream_fmt_info = None
                if stream_fmt_info is not None:
                    for ch_rec in stream_fmt_info["channels"]:
                        codec_counts[ch_rec["codec_name"]] += 1
                        sample_rate_counts[ch_rec["sample_rate"]] += 1
            elif ch["tag"] == 0xA3 and cs % 4 == 0:
                seek_count = cs // 4
            elif ch["tag"] == 0x36 and cs % 2 == 0:
                peak_count = cs // 2
            elif ch["tag"] == 0x55:
                data_size = cs
                if check_data:
                    data_slice = payload

        if check_data and data_slice is not None:
            if fmt_info is not None:
                cid = fmt_info["codec_id"]
                if cid == 11:
                    data_framing = inspect_opus_data_block(data_slice)
                elif cid == 5:
                    data_framing = inspect_xma2_data_block(data_slice)
                elif cid == 0:
                    data_framing = {
                        "expected_pcm_s16_bytes": fmt_info["total_samples"] * 2,
                        "matches_data_size": len(data_slice) == fmt_info["total_samples"] * 2,
                    }
                elif cid == 2:
                    data_framing = {
                        "expected_pcm_f32_bytes": fmt_info["total_samples"] * 4,
                        "matches_data_size": len(data_slice) == fmt_info["total_samples"] * 4,
                    }
            elif stream_fmt_info is not None and (parsed["flags"] & FLAG_STREAMING_BANK):
                try:
                    data_framing = inspect_streaming_data_block(
                        data_slice, stream_fmt_info["channel_count"]
                    )
                except ValueError as exc:
                    data_framing = {"error": str(exc)}

        summary: dict[str, Any] = {
            "stream_index": s_idx,
            "chunk_tags": s_tags,
            "data_bytes": data_size,
            "seektable_entries": seek_count,
            "peak_entries": peak_count,
        }
        if fmt_info is not None:
            summary["format"] = fmt_info
        if stream_fmt_info is not None:
            summary["stream_format"] = stream_fmt_info
        if data_framing is not None:
            summary["data_framing"] = data_framing
        stream_summaries.append(summary)

    # Account for chunks when stream_count == 0 (if any)
    if parsed["stream_count"] == 0:
        for ch in chunks:
            tag_counts[ch["tag_name"]] += 1

    result: dict[str, Any] = {
        "offset": parsed["offset"],
        "offset_hex": parsed["offset_hex"],
        "version": parsed["version"],
        "flags": parsed["flags"],
        "flags_hex": parsed["flags_hex"],
        "header_tag_b7_hex": f"0x{parsed['header_tag_b7']:02x}",
        "stream_count": parsed["stream_count"],
        "header_size": parsed["header_size"],
        "region2_meta_offset": parsed["region2_meta_offset"],
        "bank_tag_hex": parsed["bank_tag_hex"],
        "stream_id_width_bytes": parsed["stream_id_width_bytes"],
        "chunk_count": parsed["chunk_count"],
        "max_chunk_end": parsed["max_chunk_end"],
        "truncated_chunks": truncated_chunks,
        "chunk_tag_counts": dict(sorted(tag_counts.items())),
        "codec_counts": dict(sorted(codec_counts.items())),
        "sample_rate_counts": dict(sorted(sample_rate_counts.items())),
        "channel_counts": dict(sorted(channel_counts.items())),
        "streams": stream_summaries,
    }
    if validate:
        issues = _validate_adat(parsed, data=data, base_offset=offset)
        result["validation"] = {"ok": len(issues) == 0, "issues": issues}
    return result


def _is_plausible_adat_header_16(buf: bytes, idx: int) -> bool:
    """Fast structural filter for `ADAT` magic hits inside large archives."""
    if idx + HEADER_MIN_SIZE > len(buf):
        return False
    _, word1, cnt, hsz = struct.unpack_from("<4sIII", buf, idx)
    ver = word1 & 0xFFFF
    flags = (word1 >> 16) & 0xFF
    b7 = (word1 >> 24) & 0xFF
    return (
        ver == 1
        and b7 == 0xFF
        and flags in KNOWN_ADAT_FLAGS
        and HEADER_MIN_SIZE <= hsz <= MAX_ADAT_HEADER_SIZE
        and cnt < 100000
    )


def _is_valid_rpf9_header_64(buf: bytes, idx: int) -> bool:
    if idx + 64 > len(buf):
        return False
    w = struct.unpack_from("<16I", buf, idx)
    return (
        w[6] == 0x47A00
        and w[7] == 0x150
        and w[12] == 16
        and w[13] == 0
        and w[14] == 0
        and w[15] == 0
    )


def scan_container_file(
    path: Path,
    *,
    validate: bool = True,
    check_data: bool = False,
) -> dict[str, Any]:
    """Stream an archive/sample file and compute aggregate ADAT audio statistics."""
    file_size = path.stat().st_size
    buf_sz = 16 * 1024 * 1024
    overlap = 64
    adat_offsets: list[tuple[int, bool]] = []
    false_magic_hits = 0
    rpf9_headers = 0
    seen_adat: set[int] = set()
    seen_rpf9: set[int] = set()

    with path.open("rb") as f:
        prev = b""
        off = 0
        while True:
            chunk = f.read(buf_sz)
            if not chunk:
                break
            is_last = len(chunk) < buf_sz
            data = prev + chunk
            base = off - len(prev)

            pos = 0
            while True:
                idx = data.find(ADAT_MAGIC, pos)
                if idx == -1:
                    break
                abs_off = base + idx
                if abs_off in seen_adat:
                    pos = idx + 4
                    continue
                if idx + HEADER_MIN_SIZE > len(data):
                    if is_last:
                        false_magic_hits += 1
                        seen_adat.add(abs_off)
                    pos = idx + 4
                    continue
                if _is_plausible_adat_header_16(data, idx):
                    adat_offsets.append((abs_off, abs_off % 4096 == 0))
                else:
                    false_magic_hits += 1
                seen_adat.add(abs_off)
                pos = idx + 4

            pos = 0
            while True:
                idx = data.find(RPF9_MAGIC_BYTES, pos)
                if idx == -1:
                    break
                abs_off = base + idx
                if abs_off in seen_rpf9:
                    pos = idx + 4
                    continue
                if idx + 64 > len(data):
                    if is_last:
                        seen_rpf9.add(abs_off)
                    pos = idx + 4
                    continue
                if _is_valid_rpf9_header_64(data, idx):
                    rpf9_headers += 1
                seen_rpf9.add(abs_off)
                pos = idx + 4

            prev = data[-overlap:]
            off += len(chunk)

    ver_flags: Counter[str] = Counter()
    parse_errors = 0
    validation_failures = 0
    total_streams = 0
    total_chunks = 0
    total_adat_span_bytes = 0
    total_data_bytes = 0
    data_mod_2048_nonzero = 0
    truncated_metadata_chunks = 0
    chunk_tags: Counter[str] = Counter()
    codecs_0x76: Counter[str] = Counter()
    sample_rates_0x76: Counter[int] = Counter()
    channels_0x76: Counter[int] = Counter()
    codecs_0x48: Counter[str] = Counter()
    sample_rates_0x48: Counter[int] = Counter()
    block_sizes_0x48: Counter[int] = Counter()
    channels_per_0x48: Counter[int] = Counter()
    extra_r2_checks: Counter[str] = Counter()
    opus_packets_sampled = 0
    opus_framing_errors = 0

    with path.open("rb") as f:
        for aoff, _ in adat_offsets:
            if aoff + HEADER_MIN_SIZE > file_size:
                parse_errors += 1
                continue
            f.seek(aoff)
            hdr16 = f.read(HEADER_MIN_SIZE)
            _, _, _, hsz = struct.unpack("<4sIII", hdr16)
            if (
                aoff + hsz > file_size
                or hsz < HEADER_MIN_SIZE
                or hsz > MAX_ADAT_HEADER_SIZE
            ):
                parse_errors += 1
                continue
            f.seek(aoff)
            hbuf = f.read(hsz)
            try:
                parsed = parse_adat_header(hbuf, offset=0)
            except ValueError:
                parse_errors += 1
                continue

            vf_key = f"v{parsed['version']}_flags_{parsed['flags_hex']}_b7_0x{parsed['header_tag_b7']:02x}"
            ver_flags[vf_key] += 1
            total_streams += parsed["stream_count"]
            total_chunks += parsed["chunk_count"]
            total_adat_span_bytes += parsed["max_chunk_end"]

            issues: list[str] = (
                _validate_adat(parsed, base_offset=aoff, file_size=file_size)
                if validate
                else []
            )

            r2 = parsed["region2_meta_offset"]
            if r2 is not None:
                has_meta = any(
                    c["tag"] != 0x55 and c["size"] > 0 and c["offset"] == r2
                    for c in parsed["chunks"]
                )
                ends_data = any(
                    c["tag"] == 0x55 and (c["offset"] + c["size"]) == r2
                    for c in parsed["chunks"]
                )
                extra_r2_checks[f"meta={has_meta},end55={ends_data}"] += 1

            meta_targets: list[tuple[int, int]] = []
            c76_list: list[tuple[int, int]] = []
            c48_list: list[tuple[int, int]] = []
            codec_by_c76_offset: dict[int, int] = {}

            for ch in parsed["chunks"]:
                chunk_tags[ch["tag_name"]] += 1
                co, cs, ct = ch["offset"], ch["size"], ch["tag"]
                if ct == 0x55:
                    total_data_bytes += cs
                    if cs % SEEK_BLOCK_SIZE != 0:
                        data_mod_2048_nonzero += 1
                if ct in (0x76, 0x48):
                    if aoff + co + cs > file_size:
                        truncated_metadata_chunks += 1
                        continue
                    if cs > MAX_METADATA_CHUNK_SIZE:
                        if validate:
                            issues.append(
                                f"{ch['tag_name']} chunk size {cs} exceeds metadata cap"
                            )
                        continue
                    meta_targets.append((co, co + cs))
                    if ct == 0x76:
                        c76_list.append((co, cs))
                    else:
                        c48_list.append((co, cs))

            if meta_targets:
                meta_targets.sort()
                merged: list[list[int]] = []
                for s, e in meta_targets:
                    if merged and s <= merged[-1][1] + 65536:
                        if e > merged[-1][1]:
                            merged[-1][1] = e
                    else:
                        merged.append([s, e])
                starts = [m[0] for m in merged]
                bufs: list[bytes] = []
                for s, e in merged:
                    f.seek(aoff + s)
                    bufs.append(f.read(e - s))

                for co, cs in c76_list:
                    mi = bisect.bisect_right(starts, co) - 1
                    off_in = co - starts[mi]
                    cb = bufs[mi][off_in : off_in + cs]
                    if len(cb) < 32:
                        if validate:
                            issues.append(f"FORMAT (0x76) chunk truncated: {len(cb)} < 32")
                        continue
                    if cs != 32 and validate:
                        issues.append(f"FORMAT (0x76) chunk size {cs} != 32")
                    fmt = parse_format_chunk(cb)
                    codec_by_c76_offset[co] = fmt["codec_id"]
                    codecs_0x76[fmt["codec_name"]] += 1
                    sample_rates_0x76[fmt["sample_rate"]] += 1
                    channels_0x76[fmt["channels"]] += 1

                for co, cs in c48_list:
                    mi = bisect.bisect_right(starts, co) - 1
                    off_in = co - starts[mi]
                    cb = bufs[mi][off_in : off_in + cs]
                    try:
                        sf = parse_stream_format_chunk(cb)
                    except ValueError as exc:
                        if validate:
                            issues.append(f"STREAMFORMAT (0x48) invalid: {exc}")
                        continue
                    block_sizes_0x48[sf["block_size"]] += 1
                    channels_per_0x48[sf["channel_count"]] += 1
                    for rec in sf["channels"]:
                        codecs_0x48[rec["codec_name"]] += 1
                        sample_rates_0x48[rec["sample_rate"]] += 1

            if validate and issues:
                validation_failures += 1

            if check_data and not (parsed["flags"] & FLAG_STREAMING_BANK):
                for c_start, c_end in parsed["stream_chunk_ranges"]:
                    stream_chunks = parsed["chunks"][c_start:c_end]
                    codec_id = None
                    for ch in stream_chunks:
                        if ch["tag"] == 0x76:
                            codec_id = codec_by_c76_offset.get(ch["offset"])
                            break
                    if codec_id != 11:
                        continue
                    for ch in stream_chunks:
                        if (
                            ch["tag"] == 0x55
                            and aoff + ch["offset"] + ch["size"] <= file_size
                        ):
                            f.seek(aoff + ch["offset"])
                            d55 = f.read(min(ch["size"], 65536))
                            if (
                                ch["size"] > len(d55)
                                and ch["size"] % SEEK_BLOCK_SIZE != 0
                            ):
                                opus_framing_errors += 1
                            res = inspect_opus_data_block(d55)
                            opus_packets_sampled += res["packet_count"]
                            opus_framing_errors += res["framing_errors"]

    aligned_count = sum(1 for _, al in adat_offsets if al)
    unaligned_count = len(adat_offsets) - aligned_count

    report: dict[str, Any] = {
        "file": str(path),
        "file_size_bytes": file_size,
        "rpf9_headers_found": rpf9_headers,
        "adat_containers": len(adat_offsets),
        "adat_4kb_aligned": aligned_count,
        "adat_unaligned": unaligned_count,
        "false_magic_hits": false_magic_hits,
        "parse_errors": parse_errors,
        "validation_failures": validation_failures if validate else None,
        "total_streams": total_streams,
        "total_chunks": total_chunks,
        "total_adat_span_bytes": total_adat_span_bytes,
        "total_data_0x55_bytes": total_data_bytes,
        "data_0x55_non_2048_aligned": data_mod_2048_nonzero,
        "truncated_metadata_chunks": truncated_metadata_chunks,
        "header_variants": dict(sorted(ver_flags.items())),
        "region2_meta_offset_checks": dict(sorted(extra_r2_checks.items())),
        "chunk_tag_counts": dict(sorted(chunk_tags.items())),
        "format_0x76": {
            "total_parsed": sum(codecs_0x76.values()),
            "codecs": dict(sorted(codecs_0x76.items())),
            "sample_rates": {str(k): v for k, v in sorted(sample_rates_0x76.items())},
            "channels": {str(k): v for k, v in sorted(channels_0x76.items())},
        },
        "stream_format_0x48": {
            "total_banks": sum(block_sizes_0x48.values()),
            "total_channels": sum(codecs_0x48.values()),
            "block_sizes": {str(k): v for k, v in sorted(block_sizes_0x48.items())},
            "channels_per_bank": {
                str(k): v for k, v in sorted(channels_per_0x48.items())
            },
            "codecs": dict(sorted(codecs_0x48.items())),
            "sample_rates": {str(k): v for k, v in sorted(sample_rates_0x48.items())},
        },
    }
    if check_data:
        report["opus_data_sample"] = {
            "packets_parsed": opus_packets_sampled,
            "framing_errors": opus_framing_errors,
        }
    return report


def format_human(report: dict[str, Any]) -> str:
    """Format single-ADAT or archive-scan report as human-readable text."""
    if "adat_containers" in report:
        lines = [
            f"File: {report['file']} ({report['file_size_bytes']} bytes)",
            f"  RPF9 headers      : {report['rpf9_headers_found']}",
            f"  ADAT containers   : {report['adat_containers']} "
            f"(4KB-aligned={report['adat_4kb_aligned']}, unaligned={report['adat_unaligned']})",
            f"  False ADAT hits   : {report['false_magic_hits']}",
            f"  Parse errors      : {report['parse_errors']}",
            f"  Validation fails  : {report['validation_failures']}",
            f"  Total streams     : {report['total_streams']}",
            f"  Total chunks      : {report['total_chunks']}",
            f"  ADAT span bytes   : {report['total_adat_span_bytes']}",
            f"  DATA (0x55) bytes : {report['total_data_0x55_bytes']} "
            f"(non-2048B aligned={report['data_0x55_non_2048_aligned']})",
            f"  Truncated meta    : {report['truncated_metadata_chunks']}",
            f"  Header variants   : {report['header_variants']}",
            f"  Split-region (0x40): {report['region2_meta_offset_checks']}",
            f"  Chunk tags        : {report['chunk_tag_counts']}",
            f"  FORMAT (0x76)     : total={report['format_0x76']['total_parsed']} "
            f"codecs={report['format_0x76']['codecs']} "
            f"rates={report['format_0x76']['sample_rates']} "
            f"ch={report['format_0x76']['channels']}",
            f"  STREAMFORMAT(0x48): banks={report['stream_format_0x48']['total_banks']} "
            f"ch_total={report['stream_format_0x48']['total_channels']} "
            f"codecs={report['stream_format_0x48']['codecs']} "
            f"rates={report['stream_format_0x48']['sample_rates']} "
            f"blk_sz={report['stream_format_0x48']['block_sizes']} "
            f"ch_per_bank={report['stream_format_0x48']['channels_per_bank']}",
        ]
        if "opus_data_sample" in report:
            lines.append(f"  Opus DATA sample  : {report['opus_data_sample']}")
        return "\n".join(lines)

    lines = [
        f"ADAT @ {report['offset_hex']} (version={report['version']}, flags={report['flags_hex']}, b7={report['header_tag_b7_hex']})",
        f"  streams           : {report['stream_count']} (id_width={report['stream_id_width_bytes']}B)",
        f"  header_size       : {report['header_size']} (0x{report['header_size']:x})",
        f"  region2_meta_off  : {report['region2_meta_offset']}",
        f"  bank_tag          : {report['bank_tag_hex']}",
        f"  chunks            : {report['chunk_count']} (max_end=0x{report['max_chunk_end']:x}, truncated={report['truncated_chunks']})",
        f"  chunk_tags        : {report['chunk_tag_counts']}",
        f"  codecs            : {report['codec_counts']}",
        f"  sample_rates      : {report['sample_rate_counts']}",
        f"  channels          : {report['channel_counts']}",
    ]
    if "validation" in report:
        lines.append(
            f"  validation        : ok={report['validation']['ok']} issues={report['validation']['issues']}"
        )
    for st in report["streams"][:20]:
        fmt = st.get("format")
        if fmt:
            lines.append(
                f"  stream[{st['stream_index']:3d}]: {fmt['codec_name']} {fmt['sample_rate']}Hz "
                f"{fmt['channels']}ch samples={fmt['samples_per_channel']} data={st['data_bytes']}B"
            )
        elif "stream_format" in st:
            sf = st["stream_format"]
            lines.append(
                f"  stream[{st['stream_index']:3d}]: STREAMFORMAT ch={sf['channel_count']} blk={sf['block_size']}B"
            )
        else:
            lines.append(f"  stream[{st['stream_index']:3d}]: tags={st['chunk_tags']}")
    if len(report["streams"]) > 20:
        lines.append(f"  ... ({len(report['streams']) - 20} more streams; use --json)")
    return "\n".join(lines)


def _parse_int_arg(value: str) -> int:
    return int(value, 0)


def _read_adat_window_at(path: Path, offset: int) -> bytes:
    """Read only the byte span needed to inspect a single ADAT at `offset`."""
    file_size = path.stat().st_size
    if offset < 0 or offset + HEADER_MIN_SIZE > file_size:
        raise ValueError(f"Offset 0x{offset:x} out of bounds for {path} ({file_size}B)")
    with path.open("rb") as f:
        f.seek(offset)
        hdr16 = f.read(HEADER_MIN_SIZE)
        if hdr16[:4] != ADAT_MAGIC:
            raise ValueError(f"Invalid ADAT magic at 0x{offset:x}: {hdr16[:4]!r}")
        _, _, _, hsz = struct.unpack("<4sIII", hdr16)
        if hsz < HEADER_MIN_SIZE or hsz > MAX_ADAT_HEADER_SIZE or hsz > file_size - offset:
            raise ValueError(
                f"ADAT header_size 0x{hsz:x} out of bounds at 0x{offset:x} "
                f"(available={file_size - offset}, max={MAX_ADAT_HEADER_SIZE})"
            )
        f.seek(offset)
        hbuf = f.read(hsz)
        parsed = parse_adat_header(hbuf, offset=0)
        total_need = min(file_size - offset, max(hsz, parsed["max_chunk_end"]))
        if total_need > len(hbuf):
            f.seek(offset)
            return f.read(total_need)
        return hbuf


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect RAGE 9 ADAT audio containers, stream descriptors, and framing."
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Path(s) to .adat, .rpf, or .bin sample files")
    parser.add_argument(
        "--offset",
        type=_parse_int_arg,
        default=None,
        help="Byte offset of a single ADAT container (decimal or 0x... hex)",
    )
    parser.add_argument(
        "--scan",
        action="store_true",
        help="Scan full container/archive file(s) and emit aggregate ADAT statistics",
    )
    parser.add_argument(
        "--validate",
        action="store_true",
        help="Validate structural invariants (header sizes, chunk sizes, split offsets)",
    )
    parser.add_argument(
        "--check-data",
        action="store_true",
        help="Inspect 0x55 DATA framing (Opus 2048B seek-blocks, XMA2 packets, PCM sizes)",
    )
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    args = parser.parse_args(argv)

    for p in args.paths:
        if not p.is_file():
            print(f"Error: file not found: {p}", file=sys.stderr)
            return 2

    reports: list[dict[str, Any]] = []
    try:
        for p in args.paths:
            if args.scan:
                reports.append(
                    scan_container_file(
                        p, validate=args.validate, check_data=args.check_data
                    )
                )
            elif args.offset is not None:
                window = _read_adat_window_at(p, args.offset)
                rep = inspect_adat(
                    window,
                    offset=0,
                    validate=args.validate,
                    check_data=args.check_data,
                )
                rep["offset"] = args.offset
                rep["offset_hex"] = f"0x{args.offset:x}"
                reports.append(rep)
            else:
                with p.open("rb") as f:
                    head = f.read(4)
                if head == ADAT_MAGIC:
                    window = _read_adat_window_at(p, 0)
                    reports.append(
                        inspect_adat(
                            window,
                            offset=0,
                            validate=args.validate,
                            check_data=args.check_data,
                        )
                    )
                else:
                    reports.append(
                        scan_container_file(
                            p, validate=args.validate, check_data=args.check_data
                        )
                    )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        out = reports[0] if len(reports) == 1 else reports
        print(json.dumps(out, indent=2))
    else:
        print("\n\n".join(format_human(r) for r in reports))

    if args.validate:
        for r in reports:
            if r.get("parse_errors"):
                return 1
            if r.get("validation_failures"):
                return 1
            if r.get("validation") and not r["validation"]["ok"]:
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
