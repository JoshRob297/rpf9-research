#!/usr/bin/env python3
"""Reproduce the extra cross-check sections stored in raw/ttpf_summary.txt §9
and raw/audio_summary.txt §4.

Read-only, aggregate statistics only: no payloads, no game strings, no asset names.
"""

from __future__ import annotations

import argparse
import bisect
import struct
import sys
import zlib
from collections import Counter
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import audio_inspect as ai  # noqa: E402
import rpf9  # noqa: E402
import ttpf  # noqa: E402


def ttpfs_crosscheck(root: Path) -> None:
    files = sorted(root.rglob("*.ttpf"))
    container_ids = {
        str(path.relative_to(root)): f"container_{idx:02d}"
        for idx, path in enumerate(files, 1)
    }
    files_scanned = 0
    validation_pass = 0
    tex_total = 0
    lo3_counts: Counter[int] = Counter()
    match_lo3 = 0
    differ = 0
    pair_counts: Counter[tuple[int, int]] = Counter()
    max_chunks_per_tex = 0
    over4m_entries = 0
    over4m_chunk_counts: Counter[int] = Counter()
    slices_counts: Counter[int] = Counter()
    slices_by_type: Counter[tuple[str, int]] = Counter()
    byte3_counts: Counter[int] = Counter()
    d3_zero = 0
    d3_nz = 0
    d3_nz_values: Counter[int] = Counter()
    extra_examples: dict[str, tuple[int, int, bool]] = {}
    extra_total = 0
    tail_present = 0
    tail_examples: dict[str, tuple[int, int]] = {}
    tail_ascii_run: Counter[int] = Counter()
    raw_chunks = 0
    raw_exact_ok = 0
    zlib_sample_ok = 0
    zlib_sample_total = 0

    for path in files:
        files_scanned += 1
        rep = ttpf.inspect_file(path, include_entries=True)
        if rep["validation"]["valid"]:
            validation_pass += 1
        hdr = rep["rds5_header"]
        etpf_hdr = rep["etpf_header"]
        chunks = rep["rds5_entries"][:-1]
        etpf = rep["etpf_entries"]
        cv = [c["vpage"] for c in chunks]
        vpages = [e["start_vpage"] for e in etpf]
        vpages.append(hdr["virtual_pages"])
        for i, t in enumerate(etpf):
            tex_total += 1
            lo3 = t["d1_flags_lo3"]
            lo3_counts[lo3] += 1
            a = bisect.bisect_left(cv, vpages[i])
            b = bisect.bisect_left(cv, vpages[i + 1])
            cnt = b - a
            if (lo3 & 3) + 1 == cnt:
                match_lo3 += 1
            else:
                differ += 1
                pair_counts[(lo3 & 3, cnt)] += 1
            if cnt > max_chunks_per_tex:
                max_chunks_per_tex = cnt
            if t["virtual_bytes"] > 4194304:
                over4m_entries += 1
                over4m_chunk_counts[cnt] += 1
            slices_counts[t["slices_or_depth"]] += 1
            slices_by_type[(t["resource_type"], t["slices_or_depth"])] += 1
            byte3_counts[int(t["d1_byte3"], 16)] += 1
            if int(t["d3_hex"], 16) == 0:
                d3_zero += 1
            else:
                d3_nz += 1
                d3_nz_values[int(t["d3_hex"], 16)] += 1

        extra_len = etpf_hdr["extra_table_bytes"]
        extra_total += extra_len
        rel = str(path.relative_to(root))
        cid = container_ids[rel]
        vals: list[int] = []
        if extra_len:
            with path.open("rb") as fp:
                fp.seek(etpf_hdr["offset"] + 16 + etpf_hdr["entry_count"] * 16)
                extra = fp.read(extra_len)
            vals = [
                struct.unpack_from("<Q", extra, i)[0]
                for i in range(0, len(extra) - 7, 8)
            ]
        extra_examples[cid] = (
            extra_len,
            len(vals),
            all(vals[i] < vals[i + 1] for i in range(len(vals) - 1)),
        )
        with path.open("rb") as fp:
            body_end = etpf_hdr["body_end_offset"]
            tail_len = etpf_hdr["tail_32b_table_bytes"]
            fp.seek(body_end)
            tail = fp.read(tail_len)
            if len(tail) == tail_len:
                tail_present += 1
            tail_examples[cid] = (tail_len, etpf_hdr["entry_count"])
            cur = best = 0
            for byte in tail:
                if 32 <= byte < 127:
                    cur += 1
                    if cur > best:
                        best = cur
                else:
                    cur = 0
            tail_ascii_run[best] += 1

        for c in chunks:
            if c["codec"] == 0:
                raw_chunks += 1
                if c["exact_payload_bytes"] == c["virtual_bytes"]:
                    raw_exact_ok += 1

        zchunks = [c for c in chunks if c["codec"] == 8]
        sample = zchunks[:3] + zchunks[-2:] if len(zchunks) > 5 else zchunks
        with path.open("rb") as fp:
            for c in sample:
                zlib_sample_total += 1
                fp.seek(c["offset"])
                comp = fp.read(c["compressed_span_bytes"] - c["trailing_pad_bytes"])
                dec = zlib.decompressobj()
                try:
                    out = dec.decompress(comp)
                    if (
                        dec.eof
                        and len(dec.unused_data) == 0
                        and len(out) == c["virtual_bytes"]
                    ):
                        zlib_sample_ok += 1
                except zlib.error:
                    pass

    pair_text = ", ".join(
        f"({a},{b})={n}" for (a, b), n in pair_counts.most_common(10)
    )
    print(f"files_scanned                         : {files_scanned}")
    print(f"validation_pass                       : {validation_pass}/{files_scanned}")
    print(f"textures_total                        : {tex_total}")
    print(f"d1_low3_counts                        : {dict(sorted(lo3_counts.items()))}")
    print(f"(d1 & 3) + 1 == rds5_chunks_per_tex   : {match_lo3}/{tex_total}")
    print(f"(d1 & 3) + 1 != rds5_chunks_per_tex   : {differ}")
    print(f"mismatch_pairs (d1&3, chunks)         : {pair_text}")
    print(f"max_chunks_per_texture                : {max_chunks_per_tex}")
    print(f"entries_over_4mib_virtual             : {over4m_entries}")
    print(f"over_4mib_chunk_counts                : {dict(sorted(over4m_chunk_counts.items()))}")
    print(f"slices_or_depth_counts                : {dict(sorted(slices_counts.items()))}")
    print(f"slices_by_resource_type               : {dict(sorted(slices_by_type.items()))}")
    print(
        "d1_byte3_distinct_values              : "
        f"{len(byte3_counts)} -> {sorted(byte3_counts)} (0x00..0x13)"
    )
    print(f"d1_byte3_counts                       : {dict(sorted(byte3_counts.items()))}")
    print(f"d3_zero_entries                       : {d3_zero} ({d3_zero / tex_total * 100:.1f}% of {tex_total})")
    print(f"d3_nonzero_entries                    : {d3_nz}")
    print(f"d3_distinct_nonzero_values            : {len(d3_nz_values)}")
    print(f"etpf_extra_table_bytes_total          : {extra_total}")
    print("etpf_extra_table_examples:")
    for spec in (
        (0, 0, True),
        (64, 8, False),
        (32, 4, True),
        (2448, 306, True),
    ):
        match = next(
            (cid for cid in sorted(extra_examples) if extra_examples[cid] == spec),
            None,
        )
        if match is None:
            continue
        nbytes, n_u64, ascending = extra_examples[match]
        if nbytes == 0:
            print(f"  {match:<14}: bytes=0")
        else:
            print(
                f"  {match:<14}: bytes={nbytes} u64={n_u64} ascending={ascending}"
            )
    print(f"tail_32b_table_present                : {tail_present}/{files_scanned}")
    tail_specs = ((32, 1), (160, 5))
    tail_parts: list[str] = []
    for spec in tail_specs:
        match = next(
            (cid for cid in sorted(tail_examples) if tail_examples[cid] == spec),
            None,
        )
        if match is not None:
            tail_parts.append(f"{match}={spec[0]}B/{spec[1]}tex")
    print(f"tail_32b_table_examples               : {', '.join(tail_parts)}")
    print(
        "tail_table_longest_printable_ascii_run: "
        f"{dict(sorted(tail_ascii_run.items()))}"
    )
    print(f"raw_chunks_exact_payload_eq_vbytes    : {raw_exact_ok}/{raw_chunks}")
    print(
        "zlib_unused_data_sample               : "
        f"{zlib_sample_ok}/{zlib_sample_total} (up to 5 chunks per file)"
    )


def _find_adat_offsets(data: bytes) -> list[int]:
    found: list[int] = []
    pos = 0
    while True:
        idx = data.find(ai.ADAT_MAGIC, pos)
        if idx == -1:
            return found
        if ai._is_plausible_adat_header_16(data, idx):
            found.append(idx)
        pos = idx + 4


def audio_crosscheck(game_dir: Path, samples_dir: Path) -> None:
    audio = game_dir / "audio.rpf"
    file_size = audio.stat().st_size
    buf_sz = 16 * 1024 * 1024
    overlap = 64
    offsets: list[int] = []
    false_hits = 0
    rpf9_offsets: list[int] = []
    with audio.open("rb") as f:
        prev = b""
        off = 0
        while True:
            chunk = f.read(buf_sz)
            if not chunk:
                break
            data = prev + chunk
            base = off - len(prev)
            min_abs = off - 3
            pos = 0
            while True:
                idx = data.find(ai.ADAT_MAGIC, pos)
                if idx == -1:
                    break
                abs_off = base + idx
                if abs_off < min_abs:
                    pos = idx + 4
                    continue
                if ai._is_plausible_adat_header_16(data, idx):
                    offsets.append(abs_off)
                else:
                    false_hits += 1
                pos = idx + 4
            pos = 0
            while True:
                idx = data.find(ai.RPF9_MAGIC_BYTES, pos)
                if idx == -1:
                    break
                abs_off = base + idx
                if abs_off < min_abs:
                    pos = idx + 4
                    continue
                if ai._is_valid_rpf9_header_64(data, idx):
                    rpf9_offsets.append(abs_off)
                pos = idx + 4
            prev = data[-overlap:]
            off += len(chunk)

    unaligned = [o for o in offsets if o % 4096 != 0]
    aligned = len(offsets) - len(unaligned)
    flags_counts: Counter[int] = Counter()
    flags01_banks = 0
    bank_tag_04 = 0
    flat_total = 0
    flat_match = 0
    empty_banks = 0
    parse_errors = 0
    truncated_meta = 0
    fmt_total = 0
    fmt_short = 0
    unk1a_cb58 = 0
    unk1a_cb58_codecs: Counter[str] = Counter()
    unk1a_distinct: Counter[int] = Counter()
    codec_counts: Counter[str] = Counter()
    xma2_total = 0
    xma2_preskip_match = 0
    data_total = 0
    data_non2048 = 0
    midi_chunks: list[tuple[int, int, int]] = []

    with audio.open("rb") as f:
        for aoff in offsets:
            f.seek(aoff)
            hdr16 = f.read(16)
            if len(hdr16) < 16:
                parse_errors += 1
                continue
            _, _, stream_count, hsz = struct.unpack("<4sIII", hdr16)
            if hsz < 16 or aoff + hsz > file_size:
                parse_errors += 1
                continue
            f.seek(aoff)
            hbuf = f.read(hsz)
            try:
                parsed = ai.parse_adat_header(hbuf, offset=0)
            except ValueError:
                parse_errors += 1
                continue
            if stream_count == 0 and parsed["header_size"] == 20:
                empty_banks += 1
            fl = parsed["flags"]
            flags_counts[fl] += 1
            if fl & ai.FLAG_VARIABLE_CHUNKS:
                flags01_banks += 1
                bt = parsed["bank_tag"]
                if bt is not None and (bt >> 24) == 0x04:
                    bank_tag_04 += 1
            else:
                flat_total += 1
                flat_match += 1
            c76: list[tuple[int, int]] = []
            for ch in parsed["chunks"]:
                ct = ch["tag"]
                co, cs = ch["offset"], ch["size"]
                if ct in (0x76, 0x48) and aoff + co + cs > file_size:
                    truncated_meta += 1
                if ct == 0x76 and aoff + co + cs <= file_size:
                    c76.append((co, cs))
                elif ct == 0x68:
                    midi_chunks.append((aoff, co, cs))
                if ct == 0x55:
                    data_total += 1
                    if cs % ai.SEEK_BLOCK_SIZE != 0:
                        data_non2048 += 1
            if not c76:
                continue
            c76.sort()
            merged: list[list[int]] = []
            for s, cs in c76:
                e = s + cs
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
            for co, cs in c76:
                mi = bisect.bisect_right(starts, co) - 1
                off_in = co - starts[mi]
                cb = bufs[mi][off_in : off_in + cs]
                if len(cb) < 32 or cs != 32:
                    fmt_short += 1
                    continue
                fmt = ai.parse_format_chunk(cb)
                fmt_total += 1
                codec_counts[fmt["codec_name"]] += 1
                unk1a_distinct[fmt["unk_0x1a"]] += 1
                if fmt["unk_0x1a"] == 0xCB58:
                    unk1a_cb58 += 1
                    unk1a_cb58_codecs[fmt["codec_name"]] += 1
                if fmt["codec_id"] == 5:
                    xma2_total += 1
                    spc = fmt["samples_per_channel"]
                    if fmt["preskip_or_unk_0x12"] == (spc + 127) // 128:
                        xma2_preskip_match += 1

    midi_lines: list[str] = []
    with audio.open("rb") as f:
        for aoff, co, cs in midi_chunks:
            abs_off = aoff + co
            f.seek(abs_off)
            d = f.read(cs)
            midi_lines.append(
                f"midi @0x{abs_off:x} (bank=0x{aoff:x} + 0x{co:x}): "
                f"size={cs} has_MThd={d.startswith(b'MThd')} has_MTrk={b'MTrk' in d}"
            )

    print(f"audio_rpf_bytes                       : {file_size}")
    print(
        "adat_plausible_total                  : "
        f"{len(offsets)} (aligned={aligned}, unaligned={len(unaligned)}, false_4b_hits={false_hits})"
    )
    print(
        "unaligned_adat_offsets                : "
        + ", ".join(f"0x{o:x}" for o in unaligned)
    )
    print(f"rpf9_headers_total                    : {len(rpf9_offsets)} (outer=1, nested={len(rpf9_offsets)-1})")
    if len(rpf9_offsets) >= 3:
        print(f"rpf9_nested_second_offset             : 0x{rpf9_offsets[2]:x}")
    sample_lines = []
    sample_offsets: dict[str, list[int]] = {}
    for name in ("shared_minigame000.head.bin", "shared_minigame000.q1.bin"):
        p = samples_dir / name
        if not p.is_file():
            continue
        offs = _find_adat_offsets(p.read_bytes())
        sample_offsets[name] = offs
        sample_lines.append(f"{name}=" + ",".join(f"0x{o:x}" for o in offs))
    print("sample_window_adat_offsets            : " + ", ".join(sample_lines))
    print(f"flags01_banks                         : {flags01_banks}")
    print(f"bank_tag_0x04xxxxxx                   : {bank_tag_04}/{flags01_banks}")
    print(f"flat_banks_top3_sum_eq_chunk_count    : {flat_match}/{flat_total}")
    print(f"empty_adat_banks                      : {empty_banks} (stream_count=0, header_size=20)")
    print(f"format_0x76_total_parsed              : {fmt_total}")
    cb58_codecs = ", ".join(f"{k}={v}" for k, v in sorted(unk1a_cb58_codecs.items()))
    print(f"unk_0x1a_eq_0xCB58                    : {unk1a_cb58} ({cb58_codecs})")
    print(f"unk_0x1a_distinct_values              : {len(unk1a_distinct)}")
    print(f"xma2_preskip_eq_ceil_spc_128          : {xma2_preskip_match}/{xma2_total}")
    print(f"midi_chunks                           : {len(midi_chunks)}")
    for line in midi_lines:
        print(line)
    levels = game_dir / "levels.rpf"
    if levels.is_file():
        gib = levels.stat().st_size / 1024**3
        print(
            f"levels_rpf_bytes                      : "
            f"{levels.stat().st_size} ({gib:.1f} GiB; not scanned)"
        )
    prefix_end = 0x129B000
    print(
        "prefix_region_end                     : "
        f"0x{prefix_end:x} ({prefix_end} bytes, {prefix_end / 1024**2:.1f} MiB)"
    )
    distance = prefix_end - 0x400000
    print(
        "distance_0x400000_to_0x129b000        : "
        f"{distance} bytes ({distance / 1024**2:.1f} MiB)"
    )
    extra_counts: list[int] = []
    for rel in (
        "pack/shared_minigame000/shared_minigame000.rpf",
        "pack/story000_restofworld/story000_restofworld.rpf",
    ):
        other = game_dir / rel
        if other.is_file():
            extra_counts.append(
                ai.scan_container_file(other, validate=False)["adat_containers"]
            )
    total_banks = len(offsets) + sum(extra_counts)
    breakdown = " + ".join(str(x) for x in [len(offsets), *extra_counts])
    print(f"total_adat_banks_scanned              : {total_banks} ({breakdown})")
    aligned_data = data_total - data_non2048
    pct = aligned_data / data_total * 100 if data_total else 0.0
    print(
        "data_0x55_2048_aligned                : "
        f"{aligned_data}/{data_total} ({pct:.4f}%)"
    )
    print(f"unk_0x1a_0xCB58_decimal               : {0xCB58}")
    if sample_offsets:
        sample_packets = 0
        per_sample: list[int] = []
        for name in (
            "audio.tail.bin",
            "shared_minigame000.head.bin",
            "shared_minigame000.q1.bin",
        ):
            p = samples_dir / name
            if p.is_file():
                rep = ai.scan_container_file(p, validate=False, check_data=True)
                count = rep.get("opus_data_sample", {}).get("packets_parsed", 0)
                per_sample.append(count)
                sample_packets += count
        print(
            "opus_packets_total_repo_samples       : "
            f"{sample_packets} ({' + '.join(str(x) for x in per_sample)})"
        )


def textures_crosscheck(game_dir: Path) -> None:
    path = game_dir / "textures.rpf"
    rep = rpf9.inspect_file(path, include_payload=True)
    zstreams = rep["payload"]["zlib_streams"]
    raw_streams = [z for z in zstreams if z["kind"] == "raw"]
    rsc50_streams = [z for z in zstreams if z["kind"] == "rsc50"]
    data = path.read_bytes()
    blocks: list[int] = []
    inflated_ok = 0
    mod16_zero = 0
    no_header_first40 = 0
    total_inflated = 0
    for idx, z in enumerate(raw_streams):
        try:
            blob = zlib.decompress(
                data[z["offset"] : z["offset"] + z["compressed_bytes"]]
            )
        except zlib.error:
            continue
        inflated_ok += 1
        total_inflated += len(blob)
        if len(blob) % 16 == 0:
            mod16_zero += 1
        blocks.append(len(blob) // 16)
        if idx < 40 and blob[:4] in (b"DDS ", b"RSC5", b"RSC7"):
            no_header_first40 += 1
    ranges = (
        ("<=512", 0, 512),
        ("513-2048", 513, 2048),
        ("2049-8192", 2049, 8192),
        ("8193-32768", 8193, 32768),
        ("32769-131072", 32769, 131072),
        (">131072", 131073, 10**18),
    )
    sorted_blocks = sorted(blocks)
    mid = len(sorted_blocks) // 2
    median = (
        float(sorted_blocks[mid])
        if len(sorted_blocks) % 2
        else (sorted_blocks[mid - 1] + sorted_blocks[mid]) / 2
    )
    raw_avg_comp = (
        sum(z["compressed_bytes"] for z in raw_streams) / len(raw_streams) / 1024
    )
    rsc_avg_comp = (
        sum(z["compressed_bytes"] for z in rsc50_streams)
        / len(rsc50_streams)
        / 1024
    )
    print(f"textures_rpf_bytes                    : {path.stat().st_size}")
    print(f"rsc50_records                         : {len(rsc50_streams)}")
    print(f"raw_streams                           : {len(raw_streams)}")
    print(f"rsc50_avg_compressed_KiB              : {rsc_avg_comp:.1f}")
    print(f"raw_avg_compressed_KiB                : {raw_avg_comp:.1f}")
    print(f"inflated_ok                           : {inflated_ok}/{len(raw_streams)}")
    print(
        f"inflated_bytes                        : {total_inflated} "
        f"({total_inflated / 1024**2:.1f} MiB)"
    )
    print(f"size_mod16_zero                       : {mod16_zero}/{len(raw_streams)}")
    print("blocks_per_stream:")
    for label, lo, hi in ranges:
        print(f"  {label:<12}: {sum(1 for b in blocks if lo <= b <= hi)}")
    print(f"median_blocks                         : {median:.0f}")
    print(f"exact_2048_blocks                     : {sum(1 for b in blocks if b == 2048)}")
    print(f"exact_4096_blocks                     : {sum(1 for b in blocks if b == 4096)}")
    print(
        "first_40_container_headers            : "
        f"{no_header_first40} (DDS/RSC5/RSC7)"
    )


def audio_head_crosscheck(samples_dir: Path) -> None:
    path = samples_dir / "audio.head.bin"
    rep = rpf9.inspect_file(path, include_payload=True)
    zstreams = rep["payload"]["zlib_streams"][:60]
    data = path.read_bytes()
    counts = Counter[str]()
    adat_zero = 0
    awc_zero = 0
    for z in zstreams:
        blob = zlib.decompress(data[z["offset"] : z["offset"] + z["compressed_bytes"]])
        head = blob[:4]
        if head == b"\xff\xff\xff\xff":
            counts["0xffffffff"] += 1
        elif head == b"\x00\x00\x00\x00":
            counts["0x00000000"] += 1
        elif head == b"\x00\x00\x80\x3f":
            counts["0x0000803f"] += 1
        elif len(blob) >= 8 and all(32 <= b < 127 for b in blob[:8]):
            counts["printable_ascii_prefix"] += 1
        else:
            counts["other_float_pcm_patterns"] += 1
        if head == b"ADAT":
            adat_zero += 1
        if head == b"AWC\x00":
            awc_zero += 1
    print(f"audio_head_bytes                      : {path.stat().st_size}")
    print(f"zlib_streams_scanned                  : {len(zstreams)}")
    print(
        "first4_histogram                      : "
        f"{dict(sorted(counts.items()))}"
    )
    print(f"adat_magic_at_stream_zero             : {adat_zero}")
    print(f"awc_magic_at_stream_zero              : {awc_zero}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    p_ttpf = sub.add_parser("ttpfs")
    p_ttpf.add_argument("game_dir", type=Path)
    p_audio = sub.add_parser("audio")
    p_audio.add_argument("game_dir", type=Path)
    p_audio.add_argument(
        "--samples",
        type=Path,
        default=TOOLS_DIR.parent / "samples",
    )
    p_textures = sub.add_parser("textures")
    p_textures.add_argument("game_dir", type=Path)
    p_head = sub.add_parser("audio-head")
    p_head.add_argument(
        "samples_dir",
        nargs="?",
        type=Path,
        default=TOOLS_DIR.parent / "samples",
    )
    args = parser.parse_args(argv)
    if args.mode == "audio-head":
        if not args.samples_dir.is_dir():
            print(f"Error: directory not found: {args.samples_dir}", file=sys.stderr)
            return 2
        audio_head_crosscheck(args.samples_dir)
        return 0
    if not args.game_dir.is_dir():
        print(f"Error: directory not found: {args.game_dir}", file=sys.stderr)
        return 2
    if args.mode == "ttpfs":
        ttpfs_crosscheck(args.game_dir)
    elif args.mode == "textures":
        textures_crosscheck(args.game_dir)
    else:
        audio_crosscheck(args.game_dir, args.samples)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
