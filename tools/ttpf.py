#!/usr/bin/env python3
"""TTPF (RDS5 + ETPF) texture container inspector and DDS header helper.

Stdlib-only parser and invariant validator for GTA VI `.ttpf` texture containers.
Reads only the RDS5 header, RDS5 chunk table, ETPF header, ETPF entry table, and
metadata-to-first-chunk padding without loading multi-GiB chunk streams or
inventing undetermined field semantics.
"""

from __future__ import annotations

import argparse
import json
import math
import struct
import sys
from collections import Counter
from pathlib import Path
from typing import Any

RDS5_MAGIC = 0x35534452  # "RDS5" in little-endian uint32 (bytes: 52 44 53 35)
RDS5_MAGIC_BYTES = b"RDS5"
RDS5_HEADER_SIZE = 24
RDS5_ENTRY_SIZE = 8
RDS5_OFFSET_ALIGN = 256
RDS5_PAGE_SIZE = 4096
RDS5_MAX_CHUNK_VBYTES = 4 * 1024 * 1024

ETPF_MAGIC = 0x46505445  # "ETPF" in little-endian uint32 (bytes: 45 54 50 46)
ETPF_MAGIC_BYTES = b"ETPF"
ETPF_HEADER_SIZE = 16
ETPF_ENTRY_SIZE = 16
ETPF_TAIL_RECORD_SIZE = 32
ETPF_EXPECTED_VERSION = 0x27A  # 634

RDS5_CODEC_NAMES: dict[int, str] = {
    0: "raw",
    1: "bcpack_bc1",
    2: "bcpack_bc2",
    3: "bcpack_bc3",
    4: "bcpack_bc4",
    5: "bcpack_bc5",
    6: "bcpack_bc6h",
    7: "bcpack_bc7",
    8: "zlib",
}

ETPF_RESOURCE_TYPES: dict[int, str] = {
    0x20: "2d",
    0x40: "cubemap",
    0x60: "3d",
    0xA0: "2d_array",
}

# (name, kind, block_or_pixel_bytes)
# For "bcn", block_or_pixel_bytes is bytes per 4x4 block.
# For "uncompressed", block_or_pixel_bytes is bytes per texel.
DXGI_FORMAT_INFO: dict[int, tuple[str, str, int]] = {
    10: ("DXGI_FORMAT_R16G16B16A16_FLOAT", "uncompressed", 8),
    11: ("DXGI_FORMAT_R16G16B16A16_UNORM", "uncompressed", 8),
    28: ("DXGI_FORMAT_R8G8B8A8_UNORM", "uncompressed", 4),
    29: ("DXGI_FORMAT_R8G8B8A8_UNORM_SRGB", "uncompressed", 4),
    54: ("DXGI_FORMAT_R16_FLOAT", "uncompressed", 2),
    61: ("DXGI_FORMAT_R8_UNORM", "uncompressed", 1),
    65: ("DXGI_FORMAT_A8_UNORM", "uncompressed", 1),
    71: ("DXGI_FORMAT_BC1_UNORM", "bcn", 8),
    72: ("DXGI_FORMAT_BC1_UNORM_SRGB", "bcn", 8),
    74: ("DXGI_FORMAT_BC2_UNORM", "bcn", 16),
    75: ("DXGI_FORMAT_BC2_UNORM_SRGB", "bcn", 16),
    77: ("DXGI_FORMAT_BC3_UNORM", "bcn", 16),
    78: ("DXGI_FORMAT_BC3_UNORM_SRGB", "bcn", 16),
    80: ("DXGI_FORMAT_BC4_UNORM", "bcn", 8),
    81: ("DXGI_FORMAT_BC4_SNORM", "bcn", 8),
    83: ("DXGI_FORMAT_BC5_UNORM", "bcn", 16),
    84: ("DXGI_FORMAT_BC5_SNORM", "bcn", 16),
    87: ("DXGI_FORMAT_B8G8R8A8_UNORM", "uncompressed", 4),
    91: ("DXGI_FORMAT_B8G8R8A8_UNORM_SRGB", "uncompressed", 4),
    95: ("DXGI_FORMAT_BC6H_UF16", "bcn", 16),
    96: ("DXGI_FORMAT_BC6H_SF16", "bcn", 16),
    98: ("DXGI_FORMAT_BC7_UNORM", "bcn", 16),
    99: ("DXGI_FORMAT_BC7_UNORM_SRGB", "bcn", 16),
}

DXGI_FORMAT_NAMES: dict[int, str] = {k: v[0] for k, v in DXGI_FORMAT_INFO.items()}

DDS_MAGIC = b"DDS "
DDSD_CAPS = 0x1
DDSD_HEIGHT = 0x2
DDSD_WIDTH = 0x4
DDSD_PITCH = 0x8
DDSD_PIXELFORMAT = 0x1000
DDSD_MIPMAPCOUNT = 0x20000
DDSD_LINEARSIZE = 0x80000
DDPF_FOURCC = 0x4
DDSCAPS_COMPLEX = 0x8
DDSCAPS_TEXTURE = 0x1000
DDSCAPS_MIPMAP = 0x400000
DDSCAPS2_CUBEMAP = 0x200
DDSCAPS2_CUBEMAP_ALLFACES = 0xFC00
D3D10_RESOURCE_DIMENSION_TEXTURE2D = 3
DDS_RESOURCE_MISC_TEXTURECUBE = 0x4


def expected_u10_blocks(u04: int) -> int:
    """Compute expected 256-byte metadata block count before ETPF: ceil((16 + 8*u04) / 256)."""
    return (16 + 8 * u04 + RDS5_OFFSET_ALIGN - 1) // RDS5_OFFSET_ALIGN


def parse_rds5_header(data: bytes) -> dict[str, Any]:
    """Parse the 24-byte RDS5 container header."""
    if len(data) < RDS5_HEADER_SIZE:
        raise ValueError(f"Data too small for RDS5 header: {len(data)} < {RDS5_HEADER_SIZE} bytes")

    magic_bytes = data[:4]
    magic_u32, u04, u08, u0c, u10, u14 = struct.unpack("<6I", data[:RDS5_HEADER_SIZE])
    if magic_bytes != RDS5_MAGIC_BYTES:
        raise ValueError(
            f"Invalid RDS5 magic {magic_bytes!r} (0x{magic_u32:08x}); expected {RDS5_MAGIC_BYTES!r}"
        )
    if u04 < 3:
        raise ValueError(
            f"Invalid RDS5 u04 table count {u04}; "
            "expected >= 3 (at least 1 chunk + sentinel)"
        )

    u0c_low8 = u0c & 0xFF
    full_virtual_bytes = (u0c_low8 << 32) | u08
    etpf_offset = u10 * RDS5_OFFSET_ALIGN

    return {
        "magic": magic_bytes.decode("ascii"),
        "magic_hex": f"0x{magic_u32:08x}",
        "u04_table_count": u04,
        "rds5_entry_count": u04 - 1,
        "chunk_count": u04 - 2,
        "u08_virtual_size_low": u08,
        "u0c_flags_and_vsize_hi": u0c,
        "u0c_flags_hi24_hex": f"0x{(u0c >> 8):06x}",
        "virtual_size_bytes": full_virtual_bytes,
        "virtual_pages": full_virtual_bytes // RDS5_PAGE_SIZE,
        "u10_etpf_offset_blocks": u10,
        "etpf_offset": etpf_offset,
        "expected_u10_blocks": expected_u10_blocks(u04),
        "u14_flags": u14,
        "u14_flags_hex": f"0x{u14:08x}",
    }


def parse_rds5_entries(data: bytes, count_field: int, *, offset: int = RDS5_HEADER_SIZE) -> list[dict[str, Any]]:
    """Parse the (count_field - 1) 8-byte RDS5 chunk table entries."""
    entry_count = count_field - 1
    needed = offset + entry_count * RDS5_ENTRY_SIZE
    if entry_count < 1 or len(data) < needed:
        raise ValueError(f"Buffer too small for {entry_count} RDS5 entries: need {needed}, have {len(data)}")

    raw_entries = list(struct.iter_unpack("<II", data[offset:needed]))
    entries: list[dict[str, Any]] = []
    for idx, (w0, w1) in enumerate(raw_entries):
        off_256 = w0 & 0x03FFFFFF
        phys_offset = off_256 * RDS5_OFFSET_ALIGN
        codec = (w0 >> 26) & 0xF
        vpage = ((w1 & 0xFFFFF) << 2) | (w0 >> 30)
        trailing_pad = w1 >> 20
        is_sentinel = idx == entry_count - 1

        entry: dict[str, Any] = {
            "index": idx,
            "is_sentinel": is_sentinel,
            "offset": phys_offset,
            "offset_hex": f"0x{phys_offset:x}",
            "vpage": vpage,
            "virtual_offset": vpage * RDS5_PAGE_SIZE,
            "codec": codec,
            "codec_name": RDS5_CODEC_NAMES.get(codec, f"unknown_{codec}") if not is_sentinel else "sentinel",
            "trailing_pad_bytes": trailing_pad,
        }
        entries.append(entry)

    for idx in range(len(entries) - 1):
        cur = entries[idx]
        nxt = entries[idx + 1]
        comp_span = nxt["offset"] - cur["offset"]
        virt_bytes = (nxt["vpage"] - cur["vpage"]) * RDS5_PAGE_SIZE
        cur["compressed_span_bytes"] = comp_span
        cur["exact_payload_bytes"] = comp_span - cur["trailing_pad_bytes"]
        cur["virtual_bytes"] = virt_bytes

    return entries


def parse_etpf_header(data: bytes, offset: int = 0) -> dict[str, Any]:
    """Parse the 16-byte ETPF texture directory header."""
    if offset < 0 or offset + ETPF_HEADER_SIZE > len(data):
        raise ValueError(f"Buffer too small for ETPF header at 0x{offset:x}")

    magic_bytes = data[offset : offset + 4]
    magic_u32, u04_version, entry_count, body_size = struct.unpack(
        "<4I", data[offset : offset + ETPF_HEADER_SIZE]
    )
    if magic_bytes != ETPF_MAGIC_BYTES:
        raise ValueError(
            f"Invalid ETPF magic {magic_bytes!r} (0x{magic_u32:08x}) at 0x{offset:x}; expected {ETPF_MAGIC_BYTES!r}"
        )

    entries_bytes = entry_count * ETPF_ENTRY_SIZE
    extra_bytes = body_size - entries_bytes
    return {
        "offset": offset,
        "offset_hex": f"0x{offset:x}",
        "magic": magic_bytes.decode("ascii"),
        "magic_hex": f"0x{magic_u32:08x}",
        "u04_version": u04_version,
        "u04_version_hex": f"0x{u04_version:x}",
        "entry_count": entry_count,
        "body_size_bytes": body_size,
        "extra_table_bytes": extra_bytes,
        "body_end_offset": offset + ETPF_HEADER_SIZE + body_size,
        "tail_32b_table_bytes": entry_count * ETPF_TAIL_RECORD_SIZE,
        "metadata_end_offset": offset + ETPF_HEADER_SIZE + body_size + entry_count * ETPF_TAIL_RECORD_SIZE,
    }


def parse_etpf_entries(
    data: bytes,
    etpf_offset: int,
    etpf_header: dict[str, Any],
    *,
    full_virtual_bytes: int | None = None,
) -> list[dict[str, Any]]:
    """Parse the 16-byte ETPF texture descriptors."""
    count = etpf_header["entry_count"]
    start = etpf_offset + ETPF_HEADER_SIZE
    end = start + count * ETPF_ENTRY_SIZE
    if end > len(data):
        raise ValueError(f"Buffer too small for {count} ETPF entries: need {end}, have {len(data)}")

    entries: list[dict[str, Any]] = []
    for idx, (d0, d1, d2, d3) in enumerate(struct.iter_unpack("<4I", data[start:end])):
        width = (d0 & 0x3FFF) + 1
        height = ((d0 >> 14) & 0x3FFF) + 1
        mip_top4 = d0 >> 28
        dxgi_format = (d1 >> 3) & 0x7F
        slices_or_depth = ((d1 >> 10) & 0x3F) + 1
        res_byte = (d1 >> 16) & 0xFF
        start_vpage = d2 & 0x1FFFFF

        entries.append(
            {
                "index": idx,
                "width": width,
                "height": height,
                "mip_top4": mip_top4,
                "mip_count_candidate": mip_top4 + 1,
                "dxgi_format": dxgi_format,
                "dxgi_name": DXGI_FORMAT_NAMES.get(dxgi_format, f"DXGI_UNKNOWN_{dxgi_format}"),
                "resource_type_byte": f"0x{res_byte:02x}",
                "resource_type": ETPF_RESOURCE_TYPES.get(res_byte, f"unknown_0x{res_byte:02x}"),
                "slices_or_depth": slices_or_depth,
                "d1_flags_lo3": d1 & 0x7,
                "d1_byte3": f"0x{(d1 >> 24):02x}",
                "start_vpage": start_vpage,
                "start_virtual_offset": start_vpage * RDS5_PAGE_SIZE,
                "d2_hi_hex": f"0x{(d2 >> 21):03x}",
                "d3_hex": f"0x{d3:08x}",
            }
        )

    full_vpages = (full_virtual_bytes // RDS5_PAGE_SIZE) if full_virtual_bytes is not None else None
    for idx, item in enumerate(entries):
        next_vp = entries[idx + 1]["start_vpage"] if idx + 1 < len(entries) else full_vpages
        if next_vp is not None:
            vpages = next_vp - item["start_vpage"]
            item["virtual_pages"] = vpages
            item["virtual_bytes"] = vpages * RDS5_PAGE_SIZE

    return entries


def validate_invariants(
    file_size: int,
    rds5_header: dict[str, Any],
    rds5_entries: list[dict[str, Any]],
    etpf_header: dict[str, Any],
    etpf_entries: list[dict[str, Any]],
    *,
    tail_pad_nonzero: int | None = None,
) -> dict[str, Any]:
    """Validate structural invariants of a parsed TTPF container."""
    checks: dict[str, bool] = {}
    errors: list[str] = []

    checks["rds5_magic_valid"] = rds5_header["magic"] == "RDS5"
    checks["u10_matches_table_formula"] = (
        rds5_header["u10_etpf_offset_blocks"] == rds5_header["expected_u10_blocks"]
    )
    checks["rds5_offsets_monotonic"] = all(
        rds5_entries[i]["offset"] <= rds5_entries[i + 1]["offset"]
        for i in range(len(rds5_entries) - 1)
    )
    checks["rds5_last_offset_equals_file_size"] = rds5_entries[-1]["offset"] == file_size
    checks["rds5_vpages_monotonic"] = all(
        rds5_entries[i]["vpage"] <= rds5_entries[i + 1]["vpage"]
        for i in range(len(rds5_entries) - 1)
    )
    checks["rds5_last_vpage_equals_virtual_size"] = (
        rds5_entries[-1]["vpage"] * RDS5_PAGE_SIZE == rds5_header["virtual_size_bytes"]
    )
    checks["rds5_max_chunk_vbytes_le_4mib"] = all(
        e.get("virtual_bytes", 0) <= RDS5_MAX_CHUNK_VBYTES for e in rds5_entries[:-1]
    )
    checks["rds5_exact_payload_nonnegative"] = all(
        e.get("exact_payload_bytes", 0) >= 0 for e in rds5_entries[:-1]
    )

    checks["etpf_magic_valid"] = etpf_header["magic"] == "ETPF"
    checks["etpf_version_is_0x27a"] = etpf_header["u04_version"] == ETPF_EXPECTED_VERSION
    checks["etpf_extra_bytes_multiple_of_16"] = (
        etpf_header["extra_table_bytes"] >= 0 and etpf_header["extra_table_bytes"] % 16 == 0
    )

    first_chunk_off = rds5_entries[0]["offset"]
    checks["metadata_fits_before_first_chunk"] = etpf_header["metadata_end_offset"] <= first_chunk_off

    if etpf_entries:
        checks["etpf_start_vpages_strictly_increasing"] = all(
            etpf_entries[i]["start_vpage"] < etpf_entries[i + 1]["start_vpage"]
            for i in range(len(etpf_entries) - 1)
        ) and etpf_entries[-1]["start_vpage"] < rds5_header["virtual_pages"]
        checks["etpf_first_vpage_matches_rds5"] = etpf_entries[0]["start_vpage"] == rds5_entries[0]["vpage"]
    else:
        checks["etpf_start_vpages_strictly_increasing"] = False
        checks["etpf_first_vpage_matches_rds5"] = False

    if tail_pad_nonzero is not None:
        checks["zero_padding_before_first_chunk"] = tail_pad_nonzero == 0

    for name, ok in checks.items():
        if not ok:
            errors.append(name)

    return {
        "valid": len(errors) == 0,
        "checks": checks,
        "errors": errors,
    }


def _summarize_container(
    file_label: str,
    file_size: int,
    rds5_header: dict[str, Any],
    rds5_entries: list[dict[str, Any]],
    etpf_header: dict[str, Any],
    etpf_entries: list[dict[str, Any]],
    validation: dict[str, Any],
    *,
    include_entries: bool = False,
    max_entries: int | None = None,
) -> dict[str, Any]:
    codec_counts: Counter[str] = Counter()
    codec_comp_bytes: Counter[str] = Counter()
    codec_virt_bytes: Counter[str] = Counter()
    max_chunk_vbytes = 0
    max_chunk_comp = 0
    for e in rds5_entries[:-1]:
        cname = e["codec_name"]
        codec_counts[cname] += 1
        codec_comp_bytes[cname] += e["compressed_span_bytes"]
        codec_virt_bytes[cname] += e["virtual_bytes"]
        max_chunk_vbytes = max(max_chunk_vbytes, e["virtual_bytes"])
        max_chunk_comp = max(max_chunk_comp, e["compressed_span_bytes"])

    dxgi_counts: Counter[str] = Counter()
    res_counts: Counter[str] = Counter()
    mip_counts: Counter[int] = Counter()
    dim_counts: Counter[str] = Counter()
    d3_nonzero = 0
    for t in etpf_entries:
        dxgi_counts[t["dxgi_name"]] += 1
        res_counts[t["resource_type"]] += 1
        mip_counts[t["mip_count_candidate"]] += 1
        dim_counts[f"{t['width']}x{t['height']}"] += 1
        if t["d3_hex"] != "0x00000000":
            d3_nonzero += 1

    first_chunk_off = rds5_entries[0]["offset"]
    report: dict[str, Any] = {
        "file": file_label,
        "file_size_bytes": file_size,
        "rds5_header": rds5_header,
        "etpf_header": etpf_header,
        "layout": {
            "rds5_table_offset": RDS5_HEADER_SIZE,
            "rds5_table_bytes": rds5_header["rds5_entry_count"] * RDS5_ENTRY_SIZE,
            "etpf_offset": etpf_header["offset"],
            "etpf_offset_hex": etpf_header["offset_hex"],
            "tail_32b_table_offset": etpf_header["body_end_offset"],
            "tail_32b_table_bytes": etpf_header["tail_32b_table_bytes"],
            "first_chunk_offset": first_chunk_off,
            "first_chunk_offset_hex": f"0x{first_chunk_off:x}",
            "chunk_stream_bytes": file_size - first_chunk_off,
            "trailing_zero_pad_bytes": max(0, first_chunk_off - etpf_header["metadata_end_offset"]),
        },
        "summary": {
            "chunk_count": rds5_header["chunk_count"],
            "texture_count": etpf_header["entry_count"],
            "max_chunk_virtual_bytes": max_chunk_vbytes,
            "max_chunk_compressed_bytes": max_chunk_comp,
            "codec_counts": dict(sorted(codec_counts.items())),
            "codec_compressed_bytes": dict(sorted(codec_comp_bytes.items())),
            "codec_virtual_bytes": dict(sorted(codec_virt_bytes.items())),
            "dxgi_format_counts": dict(sorted(dxgi_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
            "resource_type_counts": dict(sorted(res_counts.items())),
            "mip_count_candidate_counts": {str(k): v for k, v in sorted(mip_counts.items())},
            "d3_nonzero_count": d3_nonzero,
            "top_dimensions": dict(dim_counts.most_common(10)),
        },
        "validation": validation,
    }

    if max_entries is not None and max_entries < 0:
        raise ValueError(f"max_entries must be >= 0, got {max_entries}")
    if include_entries:
        limit = max_entries
        report["rds5_entries"] = rds5_entries[:limit] if limit is not None else rds5_entries
        report["etpf_entries"] = etpf_entries[:limit] if limit is not None else etpf_entries

    return report


def inspect_bytes(
    data: bytes,
    *,
    name: str = "<memory>",
    include_entries: bool = False,
    max_entries: int | None = None,
) -> dict[str, Any]:
    """Inspect an in-memory TTPF byte buffer."""
    rds5_header = parse_rds5_header(data)
    rds5_entries = parse_rds5_entries(data, rds5_header["u04_table_count"])
    etpf_offset = rds5_header["etpf_offset"]
    etpf_header = parse_etpf_header(data, etpf_offset)
    etpf_entries = parse_etpf_entries(
        data,
        etpf_offset,
        etpf_header,
        full_virtual_bytes=rds5_header["virtual_size_bytes"],
    )
    first_chunk_off = rds5_entries[0]["offset"]
    meta_end = etpf_header["metadata_end_offset"]
    if meta_end <= first_chunk_off <= len(data):
        pad = data[meta_end:first_chunk_off]
        tail_pad_nonzero = len(pad) - pad.count(0)
    else:
        tail_pad_nonzero = None

    validation = validate_invariants(
        len(data),
        rds5_header,
        rds5_entries,
        etpf_header,
        etpf_entries,
        tail_pad_nonzero=tail_pad_nonzero,
    )
    return _summarize_container(
        name,
        len(data),
        rds5_header,
        rds5_entries,
        etpf_header,
        etpf_entries,
        validation,
        include_entries=include_entries,
        max_entries=max_entries,
    )


def inspect_file(
    path: Path,
    *,
    include_entries: bool = False,
    max_entries: int | None = None,
) -> dict[str, Any]:
    """Inspect a .ttpf file by reading only its header and metadata tables."""
    file_size = path.stat().st_size
    with path.open("rb") as fp:
        hdr_bytes = fp.read(RDS5_HEADER_SIZE)
        rds5_header = parse_rds5_header(hdr_bytes)

        rds_table_len = rds5_header["rds5_entry_count"] * RDS5_ENTRY_SIZE
        if RDS5_HEADER_SIZE + rds_table_len > file_size:
            raise ValueError(
                f"RDS5 table needs {RDS5_HEADER_SIZE + rds_table_len} bytes, "
                f"file has {file_size}"
            )
        rds_table_bytes = fp.read(rds_table_len)
        rds5_entries = parse_rds5_entries(
            hdr_bytes + rds_table_bytes,
            rds5_header["u04_table_count"],
        )

        etpf_offset = rds5_header["etpf_offset"]
        if etpf_offset + ETPF_HEADER_SIZE > file_size:
            raise ValueError(f"ETPF offset 0x{etpf_offset:x} exceeds file size {file_size}")

        fp.seek(etpf_offset)
        etpf_hdr_bytes = fp.read(ETPF_HEADER_SIZE)
        etpf_header = parse_etpf_header(etpf_hdr_bytes, 0)
        entry_bytes = etpf_header["entry_count"] * ETPF_ENTRY_SIZE
        body_bytes = etpf_header["body_size_bytes"]
        if entry_bytes > body_bytes:
            raise ValueError(
                f"ETPF entry table ({entry_bytes} bytes) exceeds body size {body_bytes}"
            )
        if etpf_offset + ETPF_HEADER_SIZE + body_bytes > file_size:
            raise ValueError(
                f"ETPF body ends at 0x{etpf_offset + ETPF_HEADER_SIZE + body_bytes:x}, "
                f"past file size {file_size}"
            )
        if (
            etpf_offset
            + ETPF_HEADER_SIZE
            + body_bytes
            + etpf_header["tail_32b_table_bytes"]
            > file_size
        ):
            raise ValueError("ETPF tail table exceeds file size")
        # Re-anchor offset metadata to the real file offset
        etpf_header["offset"] = etpf_offset
        etpf_header["offset_hex"] = f"0x{etpf_offset:x}"
        etpf_header["body_end_offset"] = etpf_offset + ETPF_HEADER_SIZE + etpf_header["body_size_bytes"]
        etpf_header["metadata_end_offset"] = (
            etpf_header["body_end_offset"] + etpf_header["tail_32b_table_bytes"]
        )

        etpf_entries_bytes = fp.read(etpf_header["entry_count"] * ETPF_ENTRY_SIZE)
        etpf_entries = parse_etpf_entries(
            etpf_hdr_bytes + etpf_entries_bytes,
            0,
            etpf_header,
            full_virtual_bytes=rds5_header["virtual_size_bytes"],
        )

        first_chunk_off = rds5_entries[0]["offset"]
        meta_end = etpf_header["metadata_end_offset"]
        if meta_end <= first_chunk_off <= file_size:
            fp.seek(meta_end)
            remaining = first_chunk_off - meta_end
            tail_pad_nonzero = 0
            while remaining > 0:
                block = fp.read(min(remaining, 1024 * 1024))
                if not block:
                    break
                tail_pad_nonzero += len(block) - block.count(0)
                remaining -= len(block)
        else:
            tail_pad_nonzero = None

    validation = validate_invariants(
        file_size,
        rds5_header,
        rds5_entries,
        etpf_header,
        etpf_entries,
        tail_pad_nonzero=tail_pad_nonzero,
    )
    return _summarize_container(
        str(path),
        file_size,
        rds5_header,
        rds5_entries,
        etpf_header,
        etpf_entries,
        validation,
        include_entries=include_entries,
        max_entries=max_entries,
    )


def build_dds_header(
    width: int,
    height: int,
    dxgi_format: int,
    *,
    mip_count: int = 1,
    array_size: int = 1,
    is_cubemap: bool = False,
) -> bytes:
    """Build a 148-byte DX10 DDS header (DDS  + DDS_HEADER + DDS_HEADER_DXT10).

    Pure format helper for supported BCn and uncompressed DXGI formats; contains no
    game assets or pixel payloads.
    """
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid texture dimensions: {width}x{height}")
    if width > 0xFFFFFFFF or height > 0xFFFFFFFF:
        raise ValueError(f"Texture dimensions exceed 32-bit field: {width}x{height}")
    if mip_count < 1:
        raise ValueError(f"Invalid mip_count: {mip_count}")
    if mip_count > 0xFFFFFFFF:
        raise ValueError(f"mip_count exceeds 32-bit field: {mip_count}")
    if array_size < 1:
        raise ValueError(f"Invalid array_size: {array_size}")
    if array_size > 0xFFFFFFFF:
        raise ValueError(f"array_size exceeds 32-bit field: {array_size}")
    if dxgi_format not in DXGI_FORMAT_INFO:
        raise ValueError(f"Unsupported DXGI format {dxgi_format}")

    _, fmt_kind, unit_bytes = DXGI_FORMAT_INFO[dxgi_format]
    flags = DDSD_CAPS | DDSD_HEIGHT | DDSD_WIDTH | DDSD_PIXELFORMAT
    if mip_count > 1:
        flags |= DDSD_MIPMAPCOUNT

    if fmt_kind == "bcn":
        flags |= DDSD_LINEARSIZE
        blocks_w = max(1, math.ceil(width / 4))
        blocks_h = max(1, math.ceil(height / 4))
        pitch_or_linear_size = blocks_w * blocks_h * unit_bytes
    else:
        flags |= DDSD_PITCH
        pitch_or_linear_size = width * unit_bytes
    if pitch_or_linear_size > 0xFFFFFFFF:
        raise ValueError(
            f"Pitch/linear size exceeds 32-bit field: {pitch_or_linear_size}"
        )

    caps1 = DDSCAPS_TEXTURE
    if mip_count > 1 or array_size > 1 or is_cubemap:
        caps1 |= DDSCAPS_COMPLEX
    if mip_count > 1:
        caps1 |= DDSCAPS_MIPMAP

    caps2 = 0
    misc_flag = 0
    effective_array = array_size
    if is_cubemap:
        caps2 = DDSCAPS2_CUBEMAP | DDSCAPS2_CUBEMAP_ALLFACES
        misc_flag = DDS_RESOURCE_MISC_TEXTURECUBE
        if effective_array % 6 == 0:
            effective_array //= 6

    # DDS_HEADER (124 bytes):
    # 7*I (28) + 11*I reserved (44) + DDS_PIXELFORMAT (32) + 5*I caps/reserved2 (20) = 124
    dds_pixelformat = struct.pack(
        "<2I4s5I",
        32,  # dwSize
        DDPF_FOURCC,  # dwFlags
        b"DX10",  # dwFourCC
        0,  # dwRGBBitCount
        0,
        0,
        0,
        0,
    )
    dds_header = (
        struct.pack(
            "<7I11I",
            124,  # dwSize
            flags,
            height,
            width,
            pitch_or_linear_size,
            1,  # dwDepth
            mip_count,
            *([0] * 11),
        )
        + dds_pixelformat
        + struct.pack("<5I", caps1, caps2, 0, 0, 0)
    )
    dxt10_header = struct.pack(
        "<5I",
        dxgi_format,
        D3D10_RESOURCE_DIMENSION_TEXTURE2D,
        misc_flag,
        effective_array,
        0,  # miscFlags2
    )
    return DDS_MAGIC + dds_header + dxt10_header


def format_human(report: dict[str, Any]) -> str:
    """Format a TTPF inspection report as concise human-readable text."""
    rds = report["rds5_header"]
    etpf = report["etpf_header"]
    lay = report["layout"]
    s = report["summary"]
    val = report["validation"]

    lines = [
        f"File: {report['file']} ({report['file_size_bytes']} bytes)",
        f"Validation: {'PASS' if val['valid'] else 'FAIL'}"
        + (f" (errors: {', '.join(val['errors'])})" if val["errors"] else ""),
        "",
        "RDS5 Header (24 bytes):",
        f"  magic             : {rds['magic']} ({rds['magic_hex']})",
        f"  u04 table count   : {rds['u04_table_count']} ({rds['chunk_count']} chunks + 1 sentinel = {rds['rds5_entry_count']} entries)",
        f"  virtual size      : {rds['virtual_size_bytes']} bytes ({rds['virtual_pages']} x 4 KiB pages; u0c={rds['u0c_flags_hi24_hex']})",
        f"  u10 ETPF block    : {rds['u10_etpf_offset_blocks']} -> offset {etpf['offset_hex']} (expected {rds['expected_u10_blocks']})",
        f"  u14 flags         : {rds['u14_flags_hex']}",
        "",
        "ETPF Directory Header (16 bytes):",
        f"  magic             : {etpf['magic']} ({etpf['magic_hex']})",
        f"  u04 version       : {etpf['u04_version']} ({etpf['u04_version_hex']})",
        f"  texture count     : {etpf['entry_count']}",
        f"  body size         : {etpf['body_size_bytes']} bytes (extra tail: {etpf['extra_table_bytes']} bytes)",
        f"  32B per-entry tbl : {lay['tail_32b_table_bytes']} bytes @0x{lay['tail_32b_table_offset']:x}",
        f"  first chunk off   : {lay['first_chunk_offset_hex']} (zero pad: {lay['trailing_zero_pad_bytes']} bytes)",
        "",
        "Chunk Codecs:",
    ]
    for cname, cnt in s["codec_counts"].items():
        lines.append(
            f"  {cname:<14} : {cnt:>7} chunks  comp={s['codec_compressed_bytes'][cname]:>12} B  virt={s['codec_virtual_bytes'][cname]:>12} B"
        )

    lines.append("")
    lines.append("DXGI Formats:")
    for fname, cnt in s["dxgi_format_counts"].items():
        lines.append(f"  {fname:<34} : {cnt:>7}")

    lines.append("")
    lines.append(f"Resource Types: {s['resource_type_counts']}")
    lines.append(f"Top Dimensions: {s['top_dimensions']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect GTA VI .ttpf (RDS5 + ETPF) texture containers or build DX10 DDS headers."
    )
    parser.add_argument("path", nargs="?", type=Path, help="Path to a .ttpf file")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--entries", action="store_true", help="Include parsed RDS5/ETPF entries in JSON output")
    parser.add_argument("--max-entries", type=int, default=None, help="Limit entries emitted when --entries is set")
    parser.add_argument("--validate", action="store_true", help="Exit with code 1 if any structural invariant fails")

    parser.add_argument("--dds-header", action="store_true", help="Generate a 148-byte DX10 DDS header (pure format math)")
    parser.add_argument("--width", type=int, help="Texture width for --dds-header")
    parser.add_argument("--height", type=int, help="Texture height for --dds-header")
    parser.add_argument("--dxgi", type=int, help="DXGI format ID (e.g. 71=BC1, 77=BC3, 83=BC5, 98=BC7)")
    parser.add_argument("--mips", type=int, default=1, help="Mipmap count for --dds-header (default: 1)")
    parser.add_argument("--array", type=int, default=1, help="Array/face count for --dds-header (default: 1)")
    parser.add_argument("--cubemap", action="store_true", help="Set cubemap flags for --dds-header")
    parser.add_argument("-o", "--out", type=Path, default=None, help="Output file path for --dds-header")
    args = parser.parse_args(argv)

    if args.dds_header:
        if args.width is None or args.height is None or args.dxgi is None:
            print("Error: --dds-header requires --width, --height, and --dxgi", file=sys.stderr)
            return 2
        try:
            hdr = build_dds_header(
                args.width,
                args.height,
                args.dxgi,
                mip_count=args.mips,
                array_size=args.array,
                is_cubemap=args.cubemap,
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if args.out is not None:
            try:
                args.out.write_bytes(hdr)
            except OSError as exc:
                print(f"Error: {exc}", file=sys.stderr)
                return 1
        elif args.json:
            print(
                json.dumps(
                    {
                        "size_bytes": len(hdr),
                        "dxgi_format": args.dxgi,
                        "dxgi_name": DXGI_FORMAT_NAMES[args.dxgi],
                        "width": args.width,
                        "height": args.height,
                        "mip_count": args.mips,
                        "header_hex": hdr.hex(),
                    },
                    indent=2,
                )
            )
        else:
            print(hdr.hex())
        return 0

    if args.path is None:
        parser.print_help(sys.stderr)
        return 2
    if not args.path.is_file():
        print(f"Error: file not found: {args.path}", file=sys.stderr)
        return 2

    try:
        report = inspect_file(
            args.path,
            include_entries=args.entries,
            max_entries=args.max_entries,
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(format_human(report))

    if args.validate and not report["validation"]["valid"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
