#!/usr/bin/env python3
"""RAGE 9 binary metadata / PSO / PSIN / RBF0 structural inspector.

Parses and validates:
  - PSIN IFF-style chunk chains (both LSCH-mode and PMAP-mode, plus truncated 64 KiB prefixes)
  - RBF0 binary XML containers (Classic 4B header / 32-bit scalars and RAGE 9 8B header / 64-bit scalars)
  - ETPF / EDUP table headers and RDS5 encrypted container detection
  - RPF9 archive scanning (via mmap) for zlib-compressed PSIN and RBF0 streams

Reports structural geometry, section counts, and validation checks without emitting
game strings, asset names, or payload bytes.
"""

from __future__ import annotations

import argparse
import bisect
import json
import mmap
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path
from typing import Any

PSIN_MAGIC = b"PSIN"
RBF0_MAGIC = b"RBF0"
RBF0_RAGE9_EXT_HDR = b"\xfb\xff\x01\x00"
ETPF_MAGIC = b"ETPF"
EDUP_MAGIC = b"EDUP"
RDS5_MAGIC = b"RDS5"
RPF9_MAGIC_BYTES = b"9FPR"

PSIN_MAIN_CHAIN = ("PSIN", "LSCH", "LENM", "LSNS", "LGID", "LRSC", "CHKS")
PSIN_PMAP_CHAIN = ("PSIN", "PMAP", "PSCH", "PSIG", "STNS", "CHKS")


def _align16(n: int) -> int:
    return (n + 15) & ~15


def _u32_be(data: bytes | memoryview, offset: int) -> int:
    return struct.unpack_from(">I", data, offset)[0]


def _u32_le(data: bytes | memoryview, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _u16_be(data: bytes | memoryview, offset: int) -> int:
    return struct.unpack_from(">H", data, offset)[0]


def _u16_le(data: bytes | memoryview, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


MAX_INSPECT_BUFFER_BYTES = 64 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024


def try_decompress_zlib(data: bytes) -> tuple[bytes, int, bool]:
    """Attempt zlib decompression if data begins with a valid CMF/FLG header.

    Returns (output_bytes, compressed_bytes_consumed, was_zlib).
    """
    if len(data) < 2 or (data[0] & 0x0F) != 8 or ((data[0] << 8) | data[1]) % 31 != 0:
        return data, 0, False
    dec = zlib.decompressobj()
    try:
        out = dec.decompress(data, MAX_DECOMPRESSED_BYTES)
        if dec.eof:
            return out, len(data) - len(dec.unused_data), True
        if len(out) >= MAX_DECOMPRESSED_BYTES or dec.unconsumed_tail:
            return data, 0, False
    except zlib.error:
        pass
    return data, 0, False


def parse_psin_body_lsch(body: bytes) -> dict[str, Any]:
    """Parse LSCH-mode PSIN chunk body: 16B instance headers + 8B 'p' pad + align16 payloads."""
    pos = 0
    sizes: list[int] = []
    while pos + 16 <= len(body) and body[pos + 8 : pos + 16] == b"\xaa" * 8:
        sizes.append(_u32_le(body, pos + 4))
        pos += 16

    has_p_pad = len(body) >= pos + 8 and body[pos : pos + 8] == b"p" * 8
    cur = 8 + pos + (8 if has_p_pad else 0)
    for idx, sz in enumerate(sizes):
        if idx < len(sizes) - 1:
            cur = _align16(cur + sz)
        else:
            cur = cur + sz

    chunk_end = 8 + len(body)
    layout_exact = (
        len(sizes) > 0
        and has_p_pad
        and (cur == chunk_end or _align16(cur) == chunk_end)
    )
    return {
        "instance_count": len(sizes),
        "has_p_separator": has_p_pad,
        "layout_exact": layout_exact,
        "declared_payload_sum": sum(sizes),
    }


def parse_psin_body_pmap(body: bytes) -> dict[str, Any]:
    """Parse PMAP-mode PSIN chunk body header (8B 'pppppppp' padding before instances)."""
    has_p_pad = len(body) >= 8 and body[:8] == b"p" * 8
    return {
        "has_p_separator": has_p_pad,
        "body_bytes": len(body),
        "layout_exact": has_p_pad,
    }


def parse_lsch_body(body: bytes) -> dict[str, Any]:
    """Parse LSCH body: N 32B struct headers ([AA*8] at +0x10), then 16B field records."""
    pos = 0
    struct_count = 0
    field_count = 0
    while pos + 32 <= len(body) and body[pos + 16 : pos + 24] == b"\xaa" * 8:
        struct_count += 1
        field_count += _u32_le(body, pos + 28) >> 16
        pos += 32
    expected_len = 32 * struct_count + 16 * field_count
    return {
        "struct_count": struct_count,
        "field_count": field_count,
        "expected_bytes": expected_len,
        "actual_bytes": len(body),
        "layout_exact": expected_len == len(body),
    }


def parse_lenm_body(body: bytes) -> dict[str, Any]:
    """Parse LENM body: N 24B enum headers ([EE*8] at +0x08), then 16B value records."""
    pos = 0
    enum_count = 0
    value_count = 0
    while pos + 24 <= len(body) and body[pos + 8 : pos + 16] == b"\xee" * 8:
        enum_count += 1
        value_count += _u32_le(body, pos + 16)
        pos += 24
    expected_len = 24 * enum_count + 16 * value_count
    return {
        "enum_count": enum_count,
        "value_count": value_count,
        "expected_bytes": expected_len,
        "actual_bytes": len(body),
        "layout_exact": expected_len == len(body),
    }


def parse_string_table_body(body: bytes) -> dict[str, Any]:
    """Parse LSNS / STNS two-phase string table without exposing string payloads."""
    if len(body) == 4 and body == b"\x00" * 4:
        return {"empty": True, "block_count": 0, "layout_exact": True, "payload_status": "empty"}
    if len(body) == 16 and body == b"\x00" * 16:
        return {"empty": True, "block_count": 0, "layout_exact": True, "payload_status": "empty"}
    if len(body) < 12:
        return {"empty": False, "block_count": 0, "layout_exact": False, "payload_status": "truncated"}

    block_count = _u32_le(body, 0)
    header_end = 4 + 8 * block_count
    if len(body) < header_end:
        return {
            "empty": False,
            "block_count": block_count,
            "layout_exact": False,
            "payload_status": "truncated_headers",
        }

    total_payload = sum(_u32_le(body, 4 + 8 * k + 4) for k in range(block_count))
    trailing = len(body) - (header_end + total_payload)
    return {
        "empty": False,
        "block_count": block_count,
        "header_bytes": header_end,
        "declared_payload_bytes": total_payload,
        "trailing_padding_bytes": trailing,
        "layout_exact": 0 <= trailing < 16,
        "payload_status": "obfuscated_or_encrypted_no_key",
    }


def parse_lgid_body(body: bytes) -> dict[str, Any]:
    """Parse LGID body: empty (0B) or u32 LE count followed by count * 16B GUIDs."""
    if len(body) == 0:
        return {"guid_count": 0, "layout_exact": True}
    if len(body) < 4:
        return {"guid_count": 0, "layout_exact": False}
    count = _u32_le(body, 0)
    return {
        "guid_count": count,
        "expected_bytes": 4 + 16 * count,
        "actual_bytes": len(body),
        "layout_exact": len(body) == 4 + 16 * count,
    }


def parse_lrsc_body(body: bytes) -> dict[str, Any]:
    """Parse LRSC body (80B resource descriptor beginning with '0DRP')."""
    has_0drp = len(body) >= 4 and body[:4] == b"0DRP"
    version = _u32_le(body, 4) if len(body) >= 8 else None
    return {
        "actual_bytes": len(body),
        "has_0drp_magic": has_0drp,
        "version_u32": version,
        "layout_exact": len(body) == 80 and has_0drp,
    }


def parse_pmap_body(body: bytes, psin_chunk_size: int | None = None) -> dict[str, Any]:
    """Parse PMAP body: 16B header + count * 16B big-endian instance map entries."""
    if len(body) < 16:
        return {"layout_exact": False, "reason": "header_too_short"}
    root_id = _u32_be(body, 0)
    flags = _u32_be(body, 4)
    count = _u16_be(body, 8)
    pad6 = body[10:16]
    expected_len = 16 + 16 * count
    if len(body) != expected_len:
        return {
            "root_id": root_id,
            "flags": flags,
            "entry_count": count,
            "has_p_pad": pad6 == b"p" * 6,
            "layout_exact": False,
        }

    tiling_exact: bool | None = None
    if psin_chunk_size is not None and count > 0:
        cur = 0x10
        ok = True
        for i in range(count):
            _, ioff, _, isz = struct.unpack_from(">IIII", body, 16 + 16 * i)
            if ioff != cur:
                ok = False
                break
            if i < count - 1:
                cur = _align16(ioff + isz)
            else:
                cur = ioff + isz
        tiling_exact = ok and (cur == psin_chunk_size or _align16(cur) == psin_chunk_size)
    elif psin_chunk_size is not None and count == 0:
        tiling_exact = psin_chunk_size == 16

    return {
        "root_id": root_id,
        "flags": flags,
        "entry_count": count,
        "has_p_pad": pad6 == b"p" * 6,
        "layout_exact": pad6 == b"p" * 6,
        "psin_tiling_exact": tiling_exact,
    }


def parse_psch_body(body: bytes) -> dict[str, Any]:
    """Parse PSCH body: u32 BE schema_count, index pairs, and struct/enum schema records."""
    if len(body) < 4:
        return {"layout_exact": False, "reason": "header_too_short"}
    schema_count = _u32_be(body, 0)
    index_end = 4 + 8 * schema_count
    if len(body) < index_end:
        return {"schema_count": schema_count, "layout_exact": False, "reason": "truncated_index"}

    offsets: list[int] = []
    for k in range(schema_count):
        _, chunk_off = struct.unpack_from(">II", body, 4 + 8 * k)
        offsets.append(chunk_off - 8)

    if schema_count > 0 and offsets[0] != index_end:
        return {"schema_count": schema_count, "layout_exact": False, "reason": "bad_first_offset"}

    struct_count = 0
    enum_count = 0
    field_count = 0
    enum_value_count = 0
    all_records_exact = True

    for k in range(schema_count):
        s0 = offsets[k]
        s1 = offsets[k + 1] if k + 1 < schema_count else len(body)
        if s0 < index_end or s1 > len(body) or s1 - s0 < 4:
            all_records_exact = False
            break
        rec = body[s0:s1]
        kind = rec[0]
        cnt = _u16_be(rec, 2)
        if kind == 0:
            struct_count += 1
            field_count += cnt
            if len(rec) != 12 + 12 * cnt:
                all_records_exact = False
        elif kind == 1:
            enum_count += 1
            enum_value_count += cnt
            if len(rec) != 4 + 16 * cnt:
                all_records_exact = False
        else:
            all_records_exact = False

    return {
        "schema_count": schema_count,
        "struct_count": struct_count,
        "enum_count": enum_count,
        "field_count": field_count,
        "enum_value_count": enum_value_count,
        "layout_exact": all_records_exact,
    }


def parse_psig_body(body: bytes, schema_count: int | None = None) -> dict[str, Any]:
    """Parse PSIG body: 4-byte per-schema signature table."""
    valid_width = (len(body) % 4) == 0
    count_matches = True if schema_count is None else (len(body) == 4 * schema_count)
    return {
        "entry_count": len(body) // 4,
        "actual_bytes": len(body),
        "layout_exact": valid_width and count_matches,
    }


def parse_chks_body(body: bytes, total_stream_bytes: int | None = None) -> dict[str, Any]:
    """Parse CHKS body: u32 BE total_stream_bytes, u32 checksum, 4B tail marker ('zppp')."""
    if len(body) != 12:
        return {"actual_bytes": len(body), "layout_exact": False}
    decl_total = _u32_be(body, 0)
    checksum = _u32_be(body, 4)
    tail = body[8:12]
    size_matches = True if total_stream_bytes is None else (decl_total == total_stream_bytes)
    return {
        "declared_total_bytes": decl_total,
        "checksum_hex": f"0x{checksum:08x}",
        "has_zppp_tail": tail == b"zppp",
        "layout_exact": size_matches and tail == b"zppp",
    }


def walk_psin_chunks(data: bytes) -> dict[str, Any]:
    """Walk big-endian length-prefixed PSIN chunk chain (size includes 8B header)."""
    pos = 0
    chunks: list[dict[str, Any]] = []
    stop_reason = "less_than_8_left"
    while pos + 8 <= len(data):
        raw_tag = data[pos : pos + 4]
        tag = raw_tag.decode("latin-1", "replace")
        size = _u32_be(data, pos + 4)
        truncated = size < 8 or pos + size > len(data)
        chunks.append(
            {
                "tag": tag,
                "offset": pos,
                "size": size,
                "truncated": truncated,
            }
        )
        if size < 8:
            stop_reason = "size_lt_8"
            break
        if pos + size > len(data):
            stop_reason = "declared_past_end"
            break
        if pos + size == len(data):
            stop_reason = "exact_end"
            break
        pos += size

    tags = [c["tag"] for c in chunks]
    return {
        "total_bytes": len(data),
        "chunks": chunks,
        "chain": tags,
        "stop_reason": stop_reason,
    }


def inspect_psin(data: bytes) -> dict[str, Any]:
    """Parse and validate a PSIN stream (LSCH-chain, PMAP-chain, or truncated)."""
    if not data.startswith(PSIN_MAGIC):
        raise ValueError("Not a PSIN stream")
    walk = walk_psin_chunks(data)
    complete_bodies: dict[str, tuple[int, bytes]] = {}
    for ch in walk["chunks"]:
        if not ch["truncated"]:
            off = ch["offset"]
            sz = ch["size"]
            complete_bodies[ch["tag"]] = (sz, data[off + 8 : off + sz])

    if "PMAP" in complete_bodies:
        variant = "pmap_chain"
    elif "LSCH" in complete_bodies:
        variant = "lsch_chain"
    elif walk["stop_reason"] == "declared_past_end":
        variant = "truncated_prefix"
    else:
        variant = "partial_or_other"

    sections: dict[str, Any] = {}
    psin_sz = complete_bodies["PSIN"][0] if "PSIN" in complete_bodies else None
    if "PSIN" in complete_bodies:
        if variant == "pmap_chain":
            sections["PSIN"] = parse_psin_body_pmap(complete_bodies["PSIN"][1])
        else:
            sections["PSIN"] = parse_psin_body_lsch(complete_bodies["PSIN"][1])
    if "LSCH" in complete_bodies:
        sections["LSCH"] = parse_lsch_body(complete_bodies["LSCH"][1])
    if "LENM" in complete_bodies:
        sections["LENM"] = parse_lenm_body(complete_bodies["LENM"][1])
    if "LSNS" in complete_bodies:
        sections["LSNS"] = parse_string_table_body(complete_bodies["LSNS"][1])
    if "LGID" in complete_bodies:
        sections["LGID"] = parse_lgid_body(complete_bodies["LGID"][1])
    if "LRSC" in complete_bodies:
        sections["LRSC"] = parse_lrsc_body(complete_bodies["LRSC"][1])
    if "PMAP" in complete_bodies:
        sections["PMAP"] = parse_pmap_body(complete_bodies["PMAP"][1], psin_sz)
    schema_cnt: int | None = None
    if "PSCH" in complete_bodies:
        psch = parse_psch_body(complete_bodies["PSCH"][1])
        sections["PSCH"] = psch
        schema_cnt = psch.get("schema_count")
    if "PSIG" in complete_bodies:
        sections["PSIG"] = parse_psig_body(complete_bodies["PSIG"][1], schema_cnt)
    if "STDN" in complete_bodies:
        sections["STDN"] = {
            "actual_bytes": len(complete_bodies["STDN"][1]),
            "payload_status": "obfuscated_or_encrypted_no_key",
            "layout_exact": True,
        }
    if "STFN" in complete_bodies:
        sections["STFN"] = {
            "actual_bytes": len(complete_bodies["STFN"][1]),
            "payload_status": "obfuscated_or_encrypted_no_key",
            "layout_exact": True,
        }
    if "STNS" in complete_bodies:
        sections["STNS"] = parse_string_table_body(complete_bodies["STNS"][1])
    if "CHKS" in complete_bodies:
        sections["CHKS"] = parse_chks_body(complete_bodies["CHKS"][1], len(data))

    required_sections = {
        "lsch_chain": ("LSCH", "LENM", "LSNS", "LGID", "LRSC", "CHKS"),
        "pmap_chain": ("PMAP", "PSCH", "PSIG", "STNS", "CHKS"),
    }.get(variant, ())
    chain = walk["chain"]
    if variant == "lsch_chain":
        chain_ok = tuple(chain) == PSIN_MAIN_CHAIN
    elif variant == "pmap_chain":
        chain_ok = (
            len(chain) >= 6
            and tuple(chain[:4]) == ("PSIN", "PMAP", "PSCH", "PSIG")
            and (
                chain[4:] == ["STNS", "CHKS"]
                or (
                    chain[4] in ("STDN", "STFN")
                    and chain[5:] == ["STNS", "CHKS"]
                )
            )
        )
    else:
        chain_ok = False
    recognized_chain = (
        chain_ok
        and len(chain) == len(set(chain))
        and all(tag in complete_bodies for tag in required_sections)
    )
    all_sections_exact = (
        recognized_chain
        and walk["stop_reason"] == "exact_end"
        and all(
            sec.get("layout_exact", True)
            and (sec.get("psin_tiling_exact", True) is not False)
            for sec in sections.values()
        )
    )

    return {
        "format": "PSIN",
        "variant": variant,
        "total_bytes": len(data),
        "chunk_endianness": "big",
        "body_endianness": "big_tables_with_le_stns" if variant == "pmap_chain" else "little",
        "stop_reason": walk["stop_reason"],
        "chain": walk["chain"],
        "chunks": walk["chunks"],
        "sections": sections,
        "valid_structure": all_sections_exact,
    }


def inspect_rbf0(data: bytes) -> dict[str, Any]:
    """Parse and validate an RBF0 binary XML stream (Classic or RAGE 9 Extended)."""
    if not data.startswith(RBF0_MAGIC):
        raise ValueError("Not an RBF0 stream")
    if len(data) < 8:
        return {
            "format": "RBF0",
            "variant": "truncated",
            "total_bytes": len(data),
            "valid_structure": False,
            "error": "header_too_short",
        }

    if data[4:8] == RBF0_RAGE9_EXT_HDR:
        variant = "rage9_ext"
        pos = 8
        header_bytes = 8
        int_size = 8
        float_size = 8
        vec3_size = 24
    else:
        variant = "classic"
        pos = 4
        header_bytes = 4
        int_size = 4
        float_size = 4
        vec3_size = 12

    descs = 0
    type_counts: Counter[str] = Counter()
    depth = 0
    max_depth = 0
    error: str | None = None

    while pos < len(data):
        if pos + 2 > len(data):
            error = f"eof_at_tag@{pos}"
            break
        idx = data[pos]
        dtype = data[pos + 1]
        pos += 2

        if idx == 0xFF and dtype == 0xFF:
            type_counts["close_0xffff"] += 1
            depth -= 1
            if depth < 0:
                error = f"negative_depth@{pos - 2}"
                break
            if depth == 0:
                break
            continue

        if idx == 0xFD and dtype == 0xFF:
            type_counts["data_0xfdff"] += 1
            if pos + 4 > len(data):
                error = f"eof_data_len@{pos}"
                break
            dlen = _u32_le(data, pos)
            pos += 4 + dlen
            if pos > len(data):
                error = f"data_overrun@{pos}>{len(data)}"
                break
            continue

        if idx == descs:
            if pos + 2 > len(data):
                error = f"eof_name_len@{pos}"
                break
            nlen = _u16_le(data, pos)
            pos += 2 + nlen
            if pos > len(data):
                error = f"name_overrun@{pos}>{len(data)}"
                break
            descs += 1
        elif idx > descs:
            error = f"bad_descriptor_index={idx}>={descs}@{pos - 2}"
            break

        type_counts[f"0x{dtype:02x}"] += 1
        if dtype == 0x00:
            if pos + 6 > len(data):
                error = f"eof_element_hdr@{pos}"
                break
            pos += 6
            depth += 1
            if depth > max_depth:
                max_depth = depth
        elif dtype == 0x10:
            pos += int_size
        elif dtype in (0x20, 0x30):
            pass
        elif dtype == 0x40:
            pos += float_size
        elif dtype == 0x50:
            pos += vec3_size
        elif dtype == 0x60:
            if pos + 2 > len(data):
                error = f"eof_str_len@{pos}"
                break
            slen = _u16_le(data, pos)
            pos += 2 + slen
        else:
            error = f"unknown_type=0x{dtype:02x}@{pos - 2}"
            break

        if pos > len(data):
            error = f"value_overrun@{pos}>{len(data)}"
            break

    if error is None and (descs == 0 or max_depth == 0):
        error = "no_root_element"
    valid = error is None and depth == 0 and pos == len(data)
    if error is None and not valid:
        error = f"trailing_or_unclosed(pos={pos}/{len(data)},depth={depth})"

    return {
        "format": "RBF0",
        "variant": variant,
        "header_bytes": header_bytes,
        "endianness": "little",
        "scalar_widths": {"int_0x10": int_size, "float_0x40": float_size, "vec3_0x50": vec3_size},
        "total_bytes": len(data),
        "descriptor_count": descs,
        "max_depth": max_depth,
        "type_counts": dict(type_counts),
        "valid_structure": valid,
        "error": error,
    }


def inspect_edup(data: bytes) -> dict[str, Any]:
    """Parse an EDUP duplicate table header (8B header + count * 16B records)."""
    if not data.startswith(EDUP_MAGIC):
        raise ValueError("Not an EDUP table")
    if len(data) < 8:
        return {
            "format": "EDUP",
            "endianness": "little",
            "count": None,
            "expected_bytes": None,
            "actual_bytes": len(data),
            "valid_structure": False,
            "error": "header_too_short",
        }
    count = _u32_le(data, 4)
    expected = 8 + 16 * count
    return {
        "format": "EDUP",
        "endianness": "little",
        "count": count,
        "expected_bytes": expected,
        "actual_bytes": len(data),
        "valid_structure": len(data) >= expected,
    }


def inspect_etpf(data: bytes) -> dict[str, Any]:
    """Parse an ETPF table header (16B header + count * 24B records)."""
    if not data.startswith(ETPF_MAGIC):
        raise ValueError("Not an ETPF table")
    if len(data) < 16:
        return {
            "format": "ETPF",
            "endianness": "little",
            "flags": None,
            "count": None,
            "offset": None,
            "expected_bytes": None,
            "actual_bytes": len(data),
            "valid_structure": False,
            "error": "header_too_short",
        }
    flags, count, offset = struct.unpack_from("<III", data, 4)
    if flags == 0x27A:
        # .ttpf texture-directory ETPF measured in docs/TEXTURES.md.
        expected = 16 + offset
        return {
            "format": "ETPF",
            "endianness": "little",
            "layout": "ttpf_texture_directory",
            "version": "0x27a",
            "count": count,
            "body_size": offset,
            "expected_bytes": expected,
            "actual_bytes": len(data),
            "valid_structure": len(data) >= expected and offset >= 16 * count,
        }
    # Legacy package key/value ETPF layout read from the loader code.
    expected = 16 + 24 * count
    return {
        "format": "ETPF",
        "endianness": "little",
        "layout": "package_kv_legacy",
        "flags": f"0x{flags:08x}",
        "count": count,
        "offset": offset,
        "expected_bytes": expected,
        "actual_bytes": len(data),
        "valid_structure": len(data) >= expected,
    }


def inspect_buffer(data: bytes) -> dict[str, Any]:
    """Inspect a raw or zlib-compressed metadata buffer."""
    body, comp_bytes, was_zlib = try_decompress_zlib(data)
    if body.startswith(PSIN_MAGIC):
        res = inspect_psin(body)
    elif body.startswith(RBF0_MAGIC):
        res = inspect_rbf0(body)
    elif body.startswith(EDUP_MAGIC):
        res = inspect_edup(body)
    elif body.startswith(ETPF_MAGIC):
        res = inspect_etpf(body)
    elif body.startswith(RDS5_MAGIC):
        res = {
            "format": "RDS5",
            "status": "rds5_header_plaintext",
            "total_bytes": len(body),
            "valid_structure": False,
        }
    else:
        res = {
            "format": "unknown",
            "prefix_hex": body[:8].hex(),
            "total_bytes": len(body),
            "valid_structure": False,
        }
    if was_zlib:
        res["zlib_compressed_bytes"] = comp_bytes
    return res


def scan_rpf9(path: Path, reassemble_64k: bool = True) -> dict[str, Any]:
    """Scan an RPF9 archive via mmap for zlib PSIN and RBF0 streams and validate them."""
    size = path.stat().st_size
    streams: list[tuple[int, int, bytes]] = []
    edup_raw_hits = 0
    etpf_raw_hits = 0
    edup_plausible = 0
    etpf_plausible = 0

    if size >= 3:
        with path.open("rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            p0 = 0
            while True:
                idx = mm.find(EDUP_MAGIC, p0)
                if idx == -1:
                    break
                edup_raw_hits += 1
                if idx + 8 <= size:
                    cnt = _u32_le(mm, idx + 4)
                    if 0 < cnt <= 1_000_000 and idx + 8 + 16 * cnt <= size:
                        edup_plausible += 1
                p0 = idx + 4

            p0 = 0
            while True:
                idx = mm.find(ETPF_MAGIC, p0)
                if idx == -1:
                    break
                etpf_raw_hits += 1
                if idx + 16 <= size:
                    cnt = _u32_le(mm, idx + 8)
                    if 0 < cnt <= 1_000_000 and idx + 16 + 24 * cnt <= size:
                        etpf_plausible += 1
                p0 = idx + 4

            i = 0
            while i < size - 2:
                idx = mm.find(b"\x78\xda", i, size - 2)
                if idx == -1:
                    break
                dec_head = zlib.decompressobj()
                try:
                    head = dec_head.decompress(mm[idx : min(size, idx + 512)])
                    if not head and not dec_head.eof:
                        i = idx + 2
                        continue
                    if not (head.startswith(PSIN_MAGIC) or head.startswith(RBF0_MAGIC)):
                        # If reassembling 64k blocks, we also need continuation blocks immediately
                        # following a 65,536-byte PSIN/RBF0 stream.
                        if not (
                            reassemble_64k
                            and streams
                            and len(streams[-1][2]) == 65536
                            and idx - (streams[-1][0] + streams[-1][1]) < 64
                        ):
                            i = idx + 2
                            continue
                except zlib.error:
                    i = idx + 2
                    continue

                dec = zlib.decompressobj()
                end = min(size, idx + 1048576)
                try:
                    out = dec.decompress(mm[idx:end])
                    while not dec.eof and end < size:
                        nxt = min(size, end + 1048576)
                        out += dec.decompress(mm[end:nxt])
                        end = nxt
                    if dec.eof:
                        comp = end - idx - len(dec.unused_data)
                        streams.append((idx, comp, out))
                        i = idx + comp
                        continue
                except zlib.error:
                    pass
                i = idx + 2

    def _logical_complete(is_psin: bool, blob: bytes) -> bool:
        try:
            if is_psin:
                info = inspect_psin(blob)
            else:
                info = inspect_rbf0(blob)
        except ValueError:
            return False
        return bool(info.get("valid_structure"))

    def _is_contiguous_continuation(j: int) -> bool:
        return (
            j < len(streams)
            and streams[j][0] - (streams[j - 1][0] + streams[j - 1][1]) < 64
            and not streams[j][2].startswith((PSIN_MAGIC, RBF0_MAGIC))
        )

    # Group contiguous 64 KiB streams if requested
    logical_streams: list[bytes] = []
    reassembled_psin = 0
    reassembled_rbf0 = 0
    idx_s = 0
    while idx_s < len(streams):
        off, comp, out = streams[idx_s]
        if not (out.startswith(PSIN_MAGIC) or out.startswith(RBF0_MAGIC)):
            idx_s += 1
            continue
        is_psin = out.startswith(PSIN_MAGIC)
        if reassemble_64k and len(out) == 65536:
            buf = bytearray(out)
            j = idx_s + 1
            while (
                not _logical_complete(is_psin, bytes(buf))
                and j < len(streams)
                and len(streams[j][2]) == 65536
                and _is_contiguous_continuation(j)
            ):
                buf.extend(streams[j][2])
                j += 1
            if (
                not _logical_complete(is_psin, bytes(buf))
                and _is_contiguous_continuation(j)
            ):
                buf.extend(streams[j][2])
                j += 1
            if j - idx_s > 1:
                if is_psin:
                    reassembled_psin += 1
                else:
                    reassembled_rbf0 += 1
            logical_streams.append(bytes(buf))
            idx_s = j
            continue
        logical_streams.append(out)
        idx_s += 1

    psin_variants: Counter[str] = Counter()
    psin_shapes: Counter[str] = Counter()
    psin_valid = 0
    psin_total = 0
    psin_chunk_counts: Counter[str] = Counter()
    rbf_variants: Counter[str] = Counter()
    rbf_types: Counter[str] = Counter()
    rbf_valid = 0
    rbf_total = 0

    for blob in logical_streams:
        if blob.startswith(PSIN_MAGIC):
            psin_total += 1
            info = inspect_psin(blob)
            psin_variants[info["variant"]] += 1
            psin_shapes[" -> ".join(info["chain"])] += 1
            if info["valid_structure"]:
                psin_valid += 1
            for tag in info["chain"]:
                psin_chunk_counts[tag] += 1
        elif blob.startswith(RBF0_MAGIC):
            rbf_total += 1
            info = inspect_rbf0(blob)
            rbf_variants[info["variant"]] += 1
            if info["valid_structure"]:
                rbf_valid += 1
            rbf_types.update(info["type_counts"])

    return {
        "file": path.name,
        "file_bytes": size,
        "raw_stream_starts": {
            "PSIN": sum(1 for _, _, o in streams if o.startswith(PSIN_MAGIC)),
            "RBF0": sum(1 for _, _, o in streams if o.startswith(RBF0_MAGIC)),
            "EDUP_raw_4b_hits": edup_raw_hits,
            "EDUP_plausible_headers": edup_plausible,
            "ETPF_raw_4b_hits": etpf_raw_hits,
            "ETPF_plausible_headers": etpf_plausible,
        },
        "reassembled_multi_block": {
            "PSIN": reassembled_psin,
            "RBF0": reassembled_rbf0,
        },
        "psin": {
            "total": psin_total,
            "valid": psin_valid,
            "variants": dict(psin_variants),
            "chunk_counts": dict(psin_chunk_counts),
            "shapes": dict(psin_shapes.most_common()),
        },
        "rbf0": {
            "total": rbf_total,
            "valid": rbf_valid,
            "variants": dict(rbf_variants),
            "type_counts": dict(rbf_types),
        },
    }


def inspect_path(path: Path, reassemble_64k: bool = True) -> dict[str, Any]:
    """Inspect any supported file (.rpf, .ttpf, .pso/.rbf, or raw metadata stream)."""
    with path.open("rb") as f:
        prefix = f.read(16)
    if prefix.startswith(RPF9_MAGIC_BYTES):
        return scan_rpf9(path, reassemble_64k=reassemble_64k)
    if prefix.startswith(RDS5_MAGIC):
        file_bytes = path.stat().st_size
        result: dict[str, Any] = {
            "file": path.name,
            "file_bytes": file_bytes,
            "format": "RDS5",
            "status": "rds5_header_plaintext",
            "valid_structure": False,
        }
        with path.open("rb") as f:
            hdr = f.read(24)
        if len(hdr) >= 24:
            _, _, _, _, u10, _ = struct.unpack("<6I", hdr)
            etpf_offset = u10 * 256
            if etpf_offset + 16 <= file_bytes:
                with path.open("rb") as f:
                    f.seek(etpf_offset)
                    etpf_hdr = f.read(16)
                if etpf_hdr.startswith(ETPF_MAGIC):
                    version, count, body_size = struct.unpack("<III", etpf_hdr[4:16])
                    if (
                        version == 0x27A
                        and body_size >= 16 * count
                        and etpf_offset + 16 + body_size <= file_bytes
                    ):
                        with path.open("rb") as f:
                            f.seek(etpf_offset)
                            etpf_data = f.read(16 + body_size)
                        etpf_info = inspect_etpf(etpf_data)
                        result.update(
                            {
                                "status": "ttpf_metadata_readable",
                                "valid_structure": bool(etpf_info.get("valid_structure")),
                                "etpf_offset": etpf_offset,
                                "etpf_header": {
                                    "version": f"0x{version:x}",
                                    "entry_count": count,
                                    "body_size": body_size,
                                },
                                "etpf": etpf_info,
                            }
                        )
        return result
    file_bytes = path.stat().st_size
    if file_bytes > MAX_INSPECT_BUFFER_BYTES:
        raise ValueError(
            f"file too large for single-buffer inspection: {file_bytes} > "
            f"{MAX_INSPECT_BUFFER_BYTES}"
        )
    return {
        "file": path.name,
        "file_bytes": file_bytes,
        **inspect_buffer(path.read_bytes()),
    }


def _format_text_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    if "raw_stream_starts" in report:
        lines.append(f"=== RPF9 Metadata Scan: {report['file']} ({report['file_bytes']:,} bytes) ===")
        raw = report["raw_stream_starts"]
        lines.append(
            f"Raw stream starts : PSIN={raw['PSIN']}, RBF0={raw['RBF0']} "
            f"(4B hits: EDUP={raw['EDUP_raw_4b_hits']} [plausible={raw['EDUP_plausible_headers']}], "
            f"ETPF={raw['ETPF_raw_4b_hits']} [plausible={raw['ETPF_plausible_headers']}])"
        )
        rm = report["reassembled_multi_block"]
        lines.append(f"Reassembled >64KiB: PSIN={rm['PSIN']}, RBF0={rm['RBF0']}")
        ps = report["psin"]
        lines.append(f"PSIN logical      : {ps['valid']}/{ps['total']} valid | variants={ps['variants']}")
        if ps["chunk_counts"]:
            lines.append(f"PSIN chunk counts : {ps['chunk_counts']}")
        for sh, cnt in ps["shapes"].items():
            lines.append(f"  {cnt:>6}  {sh}")
        rb = report["rbf0"]
        lines.append(f"RBF0 logical      : {rb['valid']}/{rb['total']} valid | variants={rb['variants']}")
        if rb["type_counts"]:
            lines.append(f"RBF0 type counts  : {rb['type_counts']}")
    else:
        fmt = report.get("format", "unknown")
        lines.append(f"Format            : {fmt} ({report.get('variant', report.get('status', 'n/a'))})")
        lines.append(f"Total bytes       : {report.get('total_bytes', report.get('file_bytes', 0)):,}")
        lines.append(f"Valid structure   : {report.get('valid_structure')}")
        if fmt == "PSIN":
            lines.append(f"Stop reason       : {report['stop_reason']}")
            lines.append("Chain             : " + " -> ".join(report["chain"]))
            for tag, sec in report["sections"].items():
                lines.append(f"  [{tag}] {sec}")
        elif fmt == "RBF0":
            lines.append(f"Descriptors       : {report.get('descriptor_count')} (max_depth={report.get('max_depth')})")
            lines.append(f"Scalar widths     : {report.get('scalar_widths')}")
            lines.append(f"Type counts       : {report.get('type_counts')}")
            if report.get("error"):
                lines.append(f"Error             : {report['error']}")
    return "\n".join(lines)


def aggregate_reports(reports: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-file reports into a single summary without asset names or strings."""
    rpf_count = 0
    rds5_count = 0
    other_count = 0
    total_bytes = 0
    raw_psin = 0
    raw_rbf0 = 0
    reassembled_psin = 0
    reassembled_rbf0 = 0
    psin_total = 0
    psin_valid = 0
    psin_variants: Counter[str] = Counter()
    psin_chunks: Counter[str] = Counter()
    psin_shapes: Counter[str] = Counter()
    rbf_total = 0
    rbf_valid = 0
    rbf_variants: Counter[str] = Counter()
    rbf_types: Counter[str] = Counter()

    for rep in reports:
        total_bytes += rep.get("file_bytes", rep.get("total_bytes", 0))
        if "raw_stream_starts" in rep:
            rpf_count += 1
            raw_psin += rep["raw_stream_starts"]["PSIN"]
            raw_rbf0 += rep["raw_stream_starts"]["RBF0"]
            reassembled_psin += rep["reassembled_multi_block"]["PSIN"]
            reassembled_rbf0 += rep["reassembled_multi_block"]["RBF0"]
            ps = rep["psin"]
            psin_total += ps["total"]
            psin_valid += ps["valid"]
            psin_variants.update(ps["variants"])
            psin_chunks.update(ps["chunk_counts"])
            psin_shapes.update(ps["shapes"])
            rb = rep["rbf0"]
            rbf_total += rb["total"]
            rbf_valid += rb["valid"]
            rbf_variants.update(rb["variants"])
            rbf_types.update(rb["type_counts"])
        elif rep.get("format") == "RDS5":
            rds5_count += 1
        else:
            other_count += 1

    return {
        "files_scanned": len(reports),
        "rpf9_files": rpf_count,
        "rds5_ttpf_files": rds5_count,
        "other_files": other_count,
        "total_bytes": total_bytes,
        "raw_stream_starts": {"PSIN": raw_psin, "RBF0": raw_rbf0},
        "reassembled_multi_block": {"PSIN": reassembled_psin, "RBF0": reassembled_rbf0},
        "psin": {
            "total": psin_total,
            "valid": psin_valid,
            "variants": dict(psin_variants),
            "chunk_counts": dict(psin_chunks),
            "shapes": dict(psin_shapes.most_common()),
        },
        "rbf0": {
            "total": rbf_total,
            "valid": rbf_valid,
            "variants": dict(rbf_variants),
            "type_counts": dict(rbf_types),
        },
    }


def _format_aggregate_report(agg: dict[str, Any]) -> str:
    lines = [
        f"=== Aggregate Metadata Summary ({agg['files_scanned']} files, {agg['total_bytes']:,} bytes) ===",
        f"RPF9 archives     : {agg['rpf9_files']}",
        f"RDS5 .ttpf files  : {agg['rds5_ttpf_files']} (headers parsed by tools/ttpf.py; not scanned here)",
        f"Other files       : {agg['other_files']}",
        f"Raw stream starts : PSIN={agg['raw_stream_starts']['PSIN']}, RBF0={agg['raw_stream_starts']['RBF0']}",
        f"Reassembled >64KiB: PSIN={agg['reassembled_multi_block']['PSIN']}, RBF0={agg['reassembled_multi_block']['RBF0']}",
        f"PSIN logical      : {agg['psin']['valid']}/{agg['psin']['total']} valid | variants={agg['psin']['variants']}",
        f"PSIN chunk counts : {agg['psin']['chunk_counts']}",
        "PSIN shapes:",
    ]
    for sh, cnt in agg["psin"]["shapes"].items():
        lines.append(f"  {cnt:>6}  {sh}")
    lines.append(
        f"RBF0 logical      : {agg['rbf0']['valid']}/{agg['rbf0']['total']} valid | variants={agg['rbf0']['variants']}"
    )
    lines.append(f"RBF0 type counts  : {agg['rbf0']['type_counts']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect RAGE 9 PSO / PSIN / RBF0 / ETPF / EDUP metadata containers."
    )
    parser.add_argument("paths", nargs="+", type=Path, help="Files or directories to inspect")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument(
        "--summary",
        action="store_true",
        help="Emit an aggregate structural summary across all input files",
    )
    parser.add_argument(
        "--no-reassemble",
        action="store_true",
        help="Disable contiguous 64 KiB multi-block reassembly during RPF9 scans",
    )
    args = parser.parse_args(argv)

    targets: list[Path] = []
    for p in args.paths:
        if p.is_dir():
            targets.extend(sorted(f for f in p.rglob("*") if f.is_file() and f.suffix in (".rpf", ".ttpf", ".pso", ".rbf", ".bin")))
        else:
            targets.append(p)

    reports: list[dict[str, Any]] = []
    errors = 0
    for target in targets:
        try:
            reports.append(inspect_path(target, reassemble_64k=not args.no_reassemble))
        except (OSError, ValueError) as exc:
            print(f"Error: {target}: {exc}", file=sys.stderr)
            errors += 1
    if errors and not reports:
        return 1
    if args.summary:
        agg = aggregate_reports(reports)
        if args.json:
            print(json.dumps({"files": reports, "aggregate": agg}, indent=2))
        else:
            for rep in reports:
                if "raw_stream_starts" in rep:
                    ps = rep["psin"]
                    rb = rep["rbf0"]
                    raw = rep["raw_stream_starts"]
                    if ps["total"] == 0 and rb["total"] == 0 and raw["EDUP_plausible_headers"] == 0 and raw["ETPF_plausible_headers"] == 0:
                        print(
                            f"=== RPF9 Metadata Scan: {rep['file']} ({rep['file_bytes']:,} bytes) === "
                            f"PSIN=0 RBF0=0 (EDUP_plausible=0, ETPF_plausible=0)"
                        )
                    else:
                        print(_format_text_report(rep))
                        print()
            print()
            print(_format_aggregate_report(agg))
    elif args.json:
        payload: Any = reports[0] if len(reports) == 1 else reports
        print(json.dumps(payload, indent=2))
    else:
        for idx, rep in enumerate(reports):
            if idx:
                print()
            print(_format_text_report(rep))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
