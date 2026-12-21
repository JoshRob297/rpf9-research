"""Synthetic unit and CLI tests for tools/audio_inspect.py (no retail game files required)."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import audio_inspect  # noqa: E402


def _pack_chunk_desc(tag: int, offset: int, size: int) -> int:
    assert 0 <= tag <= 0xFF
    assert 0 <= offset <= 0x0FFFFFFF
    assert 0 <= size <= 0x0FFFFFFF
    return ((tag & 0xFF) << 56) | ((size & 0x0FFFFFFF) << 28) | (offset & 0x0FFFFFFF)


def _build_format_chunk(
    *,
    total_samples: int = 48000,
    loop_point: int = -1,
    sample_rate: int = 48000,
    headroom: int = -120,
    samples_per_channel: int = 48000,
    preskip_or_unk12: int = 0,
    codec_id: int = 11,
    channels: int = 1,
) -> bytes:
    return struct.pack(
        "<IiHhIHHHhHHBBH",
        total_samples,
        loop_point,
        sample_rate,
        headroom,
        samples_per_channel,
        0,
        preskip_or_unk12,
        0,
        -1 if loop_point < 0 else 0,
        (samples_per_channel - 1) & 0xFFFF,
        0xCB58,
        codec_id,
        channels,
        0,
    )


def _build_opus_seek_block(packets: list[bytes]) -> bytes:
    buf = bytearray()
    for pkt in packets:
        buf += struct.pack("<H", len(pkt)) + pkt
    buf += b"\x00\x00"
    assert len(buf) <= audio_inspect.SEEK_BLOCK_SIZE
    return bytes(buf).ljust(audio_inspect.SEEK_BLOCK_SIZE, b"\x00")


def _build_xma2_packet(frame_count: int = 15, bit_offset: int = 0, metadata: int = 1, skip: int = 0) -> bytes:
    hdr = (
        ((frame_count & 0x3F) << 26)
        | ((bit_offset & 0x7FFF) << 11)
        | ((metadata & 0x7) << 8)
        | (skip & 0xFF)
    )
    return struct.pack(">I", hdr) + (b"\xAA" * (audio_inspect.SEEK_BLOCK_SIZE - 4))


def _build_adat(
    *,
    flags: int,
    streams_chunks: list[list[tuple[int, bytes]]],
    region2_split_after_stream: int | None = None,
    bank_tag: int = 0x041E428F,
) -> bytes:
    """Construct a complete valid ADAT container from per-stream (tag, bytes) chunks."""
    cnt = len(streams_chunks)
    has_var = bool(flags & audio_inspect.FLAG_VARIABLE_CHUNKS)
    has_split = bool(flags & audio_inspect.FLAG_SPLIT_REGION)

    flat_chunks: list[tuple[int, bytes]] = []
    start_indices: list[int] = []
    for ch_list in streams_chunks:
        start_indices.append(len(flat_chunks))
        flat_chunks.extend(ch_list)

    n_chunks = len(flat_chunks)
    hdr_len = 16
    if has_split:
        hdr_len += 4
    if has_var:
        hdr_len += 2 * cnt + 4 + 8 * cnt
    else:
        hdr_len += 4 * cnt
    hdr_len += 8 * n_chunks

    # Lay out metadata (non-0x55) before 0x55 DATA, or split into two regions if requested
    body = bytearray()
    descriptors: list[int] = [0] * n_chunks
    cursor = hdr_len

    def _emit_region(chunk_indices: list[int]) -> int | None:
        nonlocal cursor
        # Emit non-DATA chunks first, then 2048/16-aligned DATA chunks
        meta_idx = [i for i in chunk_indices if flat_chunks[i][0] != 0x55]
        data_idx = [i for i in chunk_indices if flat_chunks[i][0] == 0x55]
        first_meta_off = cursor if meta_idx else None
        for i in meta_idx:
            tag, payload = flat_chunks[i]
            descriptors[i] = _pack_chunk_desc(tag, cursor, len(payload))
            body.extend(payload)
            cursor += len(payload)
        if data_idx:
            pad = (-cursor) % 16
            body.extend(b"\x00" * pad)
            cursor += pad
            for i in data_idx:
                tag, payload = flat_chunks[i]
                descriptors[i] = _pack_chunk_desc(tag, cursor, len(payload))
                body.extend(payload)
                cursor += len(payload)
        return first_meta_off

    region2_off = 0
    if has_split and region2_split_after_stream is not None:
        split_chunk = start_indices[region2_split_after_stream]
        _emit_region(list(range(0, split_chunk)))
        r2_off = _emit_region(list(range(split_chunk, n_chunks)))
        region2_off = r2_off if r2_off is not None else cursor
    else:
        _emit_region(list(range(n_chunks)))

    header = bytearray(struct.pack("<4sIII", b"ADAT", (0xFF << 24) | (flags << 16) | 1, cnt, hdr_len))
    if has_split:
        header.extend(struct.pack("<I", region2_off))
    if has_var:
        header.extend(struct.pack(f"<{cnt}H", *start_indices))
        header.extend(struct.pack("<I", bank_tag))
        for i in range(cnt):
            header.extend(struct.pack("<I", 0xA0000000 + i))
        for i, ch_list in enumerate(streams_chunks):
            packed = ((len(ch_list) & 0x7) << 29) | (0x01000000 + i * 0x1000)
            header.extend(struct.pack("<I", packed))
    else:
        for i, ch_list in enumerate(streams_chunks):
            packed = ((len(ch_list) & 0x7) << 29) | (0x01000000 + i * 0x1000)
            header.extend(struct.pack("<I", packed))
    header.extend(struct.pack(f"<{n_chunks}Q", *descriptors))
    assert len(header) == hdr_len
    return bytes(header) + bytes(body)


class TestAdatParsing(unittest.TestCase):
    def test_variable_flags_0x21_opus_and_framing(self) -> None:
        opus_blk = _build_opus_seek_block([b"\xF8" + b"\x11" * 79, b"\xD8\xFF\xFE"])
        fmt = _build_format_chunk(total_samples=48000, samples_per_channel=48000, codec_id=11, channels=1)
        seek = struct.pack("<2I", 0, 48000)
        peak = struct.pack("<10H", *range(100, 110))
        blob = _build_adat(
            flags=0x21,
            streams_chunks=[[(0x36, peak), (0x76, fmt), (0xA3, seek), (0x55, opus_blk)]],
        )
        rep = audio_inspect.inspect_adat(blob, validate=True, check_data=True)
        self.assertTrue(rep["validation"]["ok"], rep["validation"]["issues"])
        self.assertEqual(rep["flags"], 0x21)
        self.assertEqual(rep["stream_id_width_bytes"], 8)
        self.assertEqual(rep["codec_counts"], {"opus": 1})
        self.assertEqual(rep["sample_rate_counts"], {48000: 1})
        self.assertEqual(rep["channel_counts"], {1: 1})
        st = rep["streams"][0]
        self.assertEqual(st["data_framing"]["packet_count"], 2)
        self.assertEqual(st["data_framing"]["framing_errors"], 0)
        self.assertEqual(st["data_framing"]["toc_configs"], {31: 1, 27: 1})

    def test_flat_flags_0x02_xma2_and_pcm_codecs(self) -> None:
        xma_fmt = _build_format_chunk(
            total_samples=15360, samples_per_channel=15360, sample_rate=32000, preskip_or_unk12=454, codec_id=5, channels=1
        )
        xma_data = _build_xma2_packet(frame_count=15) + _build_xma2_packet(frame_count=15)
        xma_seek = struct.pack("<2I", 0, 7680)

        pcm16_fmt = _build_format_chunk(total_samples=500, samples_per_channel=500, sample_rate=44100, codec_id=0, channels=1)
        pcm16_data = b"\x01\x00" * 500

        pcmf32_fmt = _build_format_chunk(total_samples=256, samples_per_channel=256, sample_rate=48000, codec_id=2, channels=1)
        pcmf32_data = b"\x00\x00\x80\x3F" * 256

        blob = _build_adat(
            flags=0x02,
            streams_chunks=[
                [(0x76, xma_fmt), (0xA3, xma_seek), (0x36, b""), (0x55, xma_data)],
                [(0x76, pcm16_fmt), (0xA3, b""), (0x36, b""), (0x55, pcm16_data)],
                [(0x76, pcmf32_fmt), (0xA3, b""), (0x36, b""), (0x55, pcmf32_data)],
            ],
        )
        rep = audio_inspect.inspect_adat(blob, validate=True, check_data=True)
        self.assertTrue(rep["validation"]["ok"], rep["validation"]["issues"])
        self.assertEqual(rep["stream_id_width_bytes"], 4)
        self.assertIsNone(rep["bank_tag_hex"])
        self.assertEqual(rep["codec_counts"], {"pcm_f32le": 1, "pcm_s16le": 1, "xma2": 1})
        self.assertEqual(rep["streams"][0]["data_framing"]["total_xma2_frames"], 30)
        self.assertTrue(rep["streams"][1]["data_framing"]["matches_data_size"])
        self.assertTrue(rep["streams"][2]["data_framing"]["matches_data_size"])

    def test_flat_flags_0x02_variable_chunk_counts_via_top3_bits(self) -> None:
        fmt = _build_format_chunk(total_samples=48000, samples_per_channel=48000, codec_id=11, channels=1)
        opus = _build_opus_seek_block([b"\xF8" + b"\x11" * 40])
        seek = struct.pack("<2I", 0, 48000)
        # Stream 0: 5 chunks, Stream 1: 4 chunks, Stream 2: 3 chunks (total=12, not uniform)
        blob = _build_adat(
            flags=0x02,
            streams_chunks=[
                [(0x76, fmt), (0xA3, seek), (0x36, b"\x10\x00"), (0xBD, b"\x00" * 16), (0x55, opus)],
                [(0x76, fmt), (0xA3, seek), (0x36, b"\x10\x00"), (0x55, opus)],
                [(0x76, fmt), (0xA3, seek), (0x55, opus)],
            ],
        )
        rep = audio_inspect.inspect_adat(blob, validate=True, check_data=True)
        self.assertTrue(rep["validation"]["ok"], rep["validation"]["issues"])
        self.assertEqual(rep["chunk_count"], 12)
        self.assertEqual([len(s["chunk_tags"]) for s in rep["streams"]], [5, 4, 3])

    def test_streaming_flags_0x25_streamformat(self) -> None:
        sf_hdr = struct.pack("<III", 2, 524288, 2)
        ch0 = struct.pack("<IIhHBBH", 0x11223344, 96000, 100, 48000, 11, 1, 0xFFFF)
        ch1 = struct.pack("<IIhHBBH", 0x55667788, 96000, 120, 48000, 11, 1, 0xFFFF)
        sf_chunk = sf_hdr + ch0 + ch1
        # Streaming 0x55 block header: 2 * 24B channel descriptors + packet offset table
        sdata = (
            struct.pack("<iIIIII", -1, 3, 0, 96000, 0, 0)
            + struct.pack("<iIIIII", -1, 3, 0, 96000, 0, 0)
            + struct.pack("<6I", 0, 960, 1920, 0, 960, 1920)
        )
        blob = _build_adat(
            flags=0x25,
            streams_chunks=[
                [(0x48, sf_chunk), (0x55, sdata), (0xA3, struct.pack("<2I", 0, 48000))],
                [],
                [],
            ],
        )
        rep = audio_inspect.inspect_adat(blob, validate=True, check_data=True)
        self.assertTrue(rep["validation"]["ok"], rep["validation"]["issues"])
        self.assertEqual(rep["stream_count"], 3)
        self.assertEqual(rep["codec_counts"], {"opus": 2})
        self.assertEqual(rep["streams"][0]["stream_format"]["block_size"], 524288)
        self.assertEqual(rep["streams"][0]["data_framing"]["total_packet_entries"], 6)

    def test_split_region_flags_0x61(self) -> None:
        fmt0 = _build_format_chunk(total_samples=24000, samples_per_channel=24000, codec_id=11, channels=1)
        fmt1 = _build_format_chunk(total_samples=48000, samples_per_channel=48000, codec_id=11, channels=2)
        opus0 = _build_opus_seek_block([b"\xF8" + b"\x01" * 40])
        opus1 = _build_opus_seek_block([b"\xFC" + b"\x02" * 60])
        blob = _build_adat(
            flags=0x61,
            streams_chunks=[
                [(0x76, fmt0), (0x55, opus0)],
                [(0x76, fmt1), (0x55, opus1)],
            ],
            region2_split_after_stream=1,
        )
        rep = audio_inspect.inspect_adat(blob, validate=True, check_data=True)
        self.assertTrue(rep["validation"]["ok"], rep["validation"]["issues"])
        self.assertIsNotNone(rep["region2_meta_offset"])
        self.assertEqual(rep["channel_counts"], {1: 1, 2: 1})

    def test_truncated_out_of_window_chunks_handled_gracefully(self) -> None:
        fmt = _build_format_chunk()
        opus = _build_opus_seek_block([b"\xF8" + b"\x11" * 50])
        blob = _build_adat(
            flags=0x21,
            streams_chunks=[[(0x76, fmt), (0x55, opus)]],
        )
        # Truncate away the 0x55 DATA payload while keeping header + 0x76 FORMAT intact
        truncated = blob[:-1024]
        rep = audio_inspect.inspect_adat(truncated, validate=True, check_data=True)
        self.assertEqual(rep["truncated_chunks"], 1)
        self.assertEqual(rep["codec_counts"], {"opus": 1})
        self.assertFalse(rep["validation"]["ok"])
        self.assertTrue(
            any("exceeds buffer" in issue for issue in rep["validation"]["issues"])
        )

    def test_opus_framing_requires_terminator_and_clean_residual(self) -> None:
        # A packet ends at byte 2047 with a non-zero trailing byte.
        residual = bytearray(2048)
        residual[:2] = struct.pack("<H", 2045)
        residual[2] = 0xF8
        residual[2047] = 0x99
        res = audio_inspect.inspect_opus_data_block(bytes(residual))
        self.assertEqual(res["framing_errors"], 1)

        # A block filled exactly to 2048 bytes with no 0x0000 terminator.
        full = bytearray(2048)
        full[:2] = struct.pack("<H", 2046)
        full[2] = 0xF8
        res_full = audio_inspect.inspect_opus_data_block(bytes(full))
        self.assertEqual(res_full["framing_errors"], 1)

        # Packet ends at byte 2047 and the single trailing byte is zero: still no u16 terminator.
        zero_tail = bytearray(2048)
        zero_tail[:2] = struct.pack("<H", 2045)
        zero_tail[2] = 0xF8
        res_zero = audio_inspect.inspect_opus_data_block(bytes(zero_tail))
        self.assertEqual(res_zero["framing_errors"], 1)

        # Partial trailing block is counted as a truncation error.
        res_partial = audio_inspect.inspect_opus_data_block(
            _build_opus_seek_block([b"\xF8" + b"\x11" * 8]) + b"\x00"
        )
        self.assertEqual(res_partial["trailing_bytes"], 1)
        self.assertEqual(res_partial["framing_errors"], 1)

    def test_inspect_adat_truncated_streamformat_no_crash(self) -> None:
        sf_hdr = struct.pack("<III", 1, 524288, 2)
        blob = _build_adat(flags=0x25, streams_chunks=[[(0x48, sf_hdr)]])
        rep = audio_inspect.inspect_adat(blob, validate=True, check_data=True)
        self.assertFalse(rep["validation"]["ok"])
        self.assertTrue(
            any("STREAMFORMAT" in issue for issue in rep["validation"]["issues"])
        )

    def test_streaming_data_block_bounds_are_checked(self) -> None:
        with self.assertRaises(ValueError):
            audio_inspect.inspect_streaming_data_block(b"\x00" * 8, 1)
        with self.assertRaises(ValueError):
            hdr = struct.pack("<iIIIII", 0, 1000, 0, 0, 0, 0)
            audio_inspect.inspect_streaming_data_block(hdr, 1)

        sf_hdr = struct.pack("<III", 1, 524288, 1)
        ch0 = struct.pack("<IIhHBBH", 0x11223344, 1000, 0, 48000, 11, 1, 0)
        blob = _build_adat(
            flags=0x25,
            streams_chunks=[[(0x48, sf_hdr + ch0), (0x55, b"\x00" * 8)]],
        )
        rep = audio_inspect.inspect_adat(blob, validate=True, check_data=True)
        self.assertIn("error", rep["streams"][0]["data_framing"])

    def test_error_cases(self) -> None:
        with self.assertRaises(ValueError):
            audio_inspect.parse_adat_header(b"ADAT\x01\x00")
        with self.assertRaises(ValueError):
            audio_inspect.parse_adat_header(b"AWC\x00" + b"\x00" * 32)
        # Bad header_size not aligned to 8-byte chunks
        bad_hdr = struct.pack("<4sIII", b"ADAT", 0xFF020001, 1, 23) + b"\x00" * 16
        with self.assertRaises(ValueError):
            audio_inspect.parse_adat_header(bad_hdr)
        # Non-zero trailing garbage in Opus block flags framing error
        bad_opus = b"\x04\x00\xF8\x01\x02\x03\x00\x00" + (b"\x99" * (2048 - 8))
        res = audio_inspect.inspect_opus_data_block(bad_opus)
        self.assertEqual(res["framing_errors"], 1)


class TestArchiveScanAndCli(unittest.TestCase):
    def test_scan_container_and_cli_modes(self) -> None:
        rpf_hdr = struct.pack(
            "<16I",
            0x52504639,
            128,
            112,
            32,
            1,
            2,
            0x47A00,
            0x150,
            0x10006,
            2,
            0xDA72573E,
            0x00090F01,
            16,
            0,
            0,
            0,
        )
        fmt = _build_format_chunk(total_samples=48000, samples_per_channel=48000, codec_id=11, channels=1)
        opus = _build_opus_seek_block([b"\xF8" + b"\x33" * 40])
        adat1 = _build_adat(flags=0x21, streams_chunks=[[(0x76, fmt), (0x55, opus)]])
        # False random "ADAT" hit inside padding before 4KB boundary
        false_hit = b"ADAT" + os.urandom(12)

        buf = bytearray(rpf_hdr.ljust(0x1000, b"\x00"))
        buf[0x800 : 0x800 + len(false_hit)] = false_hit
        adat_off = 0x1000
        buf.extend(adat1)
        # Align second ADAT to 4KB
        pad = (-len(buf)) % 4096
        buf.extend(b"\x00" * pad)
        buf.extend(
            _build_adat(
                flags=0x02,
                streams_chunks=[[(0x76, _build_format_chunk(codec_id=5, sample_rate=32000)), (0x55, _build_xma2_packet())]],
            )
        )

        with tempfile.NamedTemporaryFile(suffix=".rpf", delete=False) as tf:
            tf.write(buf)
            tmp_path = Path(tf.name)
        try:
            scan_rep = audio_inspect.scan_container_file(tmp_path, validate=True, check_data=True)
            self.assertEqual(scan_rep["rpf9_headers_found"], 1)
            self.assertEqual(scan_rep["adat_containers"], 2)
            self.assertEqual(scan_rep["adat_4kb_aligned"], 2)
            self.assertEqual(scan_rep["false_magic_hits"], 1)
            self.assertEqual(scan_rep["validation_failures"], 0)
            self.assertEqual(scan_rep["format_0x76"]["codecs"], {"opus": 1, "xma2": 1})
            self.assertEqual(scan_rep["opus_data_sample"]["packets_parsed"], 1)
            self.assertEqual(scan_rep["opus_data_sample"]["framing_errors"], 0)

            # CLI --scan --json
            proc_scan = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "audio_inspect.py"), str(tmp_path), "--scan", "--validate", "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            cli_scan = json.loads(proc_scan.stdout)
            self.assertEqual(cli_scan["adat_containers"], 2)

            # CLI --offset --json
            proc_off = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "audio_inspect.py"),
                    str(tmp_path),
                    "--offset",
                    hex(adat_off),
                    "--validate",
                    "--check-data",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            cli_off = json.loads(proc_off.stdout)
            self.assertEqual(cli_off["offset"], adat_off)
            self.assertTrue(cli_off["validation"]["ok"])
        finally:
            os.unlink(tmp_path)

    def test_scan_validation_catches_bad_format_and_truncated_data(self) -> None:
        bad_fmt = _build_adat(flags=0x21, streams_chunks=[[(0x76, b"\x00" * 31)]])
        with tempfile.NamedTemporaryFile(suffix=".rpf", delete=False) as tf:
            tf.write(bad_fmt)
            bad_fmt_path = Path(tf.name)
        try:
            rep = audio_inspect.scan_container_file(bad_fmt_path, validate=True)
            self.assertEqual(rep["validation_failures"], 1)
            self.assertEqual(rep["format_0x76"]["total_parsed"], 0)
        finally:
            os.unlink(bad_fmt_path)

        good = _build_adat(
            flags=0x21,
            streams_chunks=[
                [
                    (0x76, _build_format_chunk()),
                    (0x55, _build_opus_seek_block([b"\xF8" + b"\x11" * 8])),
                ]
            ],
        )
        with tempfile.NamedTemporaryFile(suffix=".rpf", delete=False) as tf:
            tf.write(good[:-1])
            trunc_path = Path(tf.name)
        try:
            rep = audio_inspect.scan_container_file(trunc_path, validate=True)
            self.assertEqual(rep["validation_failures"], 1)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "audio_inspect.py"),
                    str(trunc_path),
                    "--scan",
                    "--validate",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
        finally:
            os.unlink(trunc_path)

        bad_hdr = struct.pack("<4sIII", b"ADAT", 0xFF020001, 1, 0x100000) + b"\x00" * 16
        with tempfile.NamedTemporaryFile(suffix=".rpf", delete=False) as tf:
            tf.write(bad_hdr)
            bad_hdr_path = Path(tf.name)
        try:
            rep = audio_inspect.scan_container_file(bad_hdr_path, validate=True)
            self.assertEqual(rep["parse_errors"], 1)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "audio_inspect.py"),
                    str(bad_hdr_path),
                    "--scan",
                    "--validate",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
        finally:
            os.unlink(bad_hdr_path)

    def test_scan_boundary_magic_detection(self) -> None:
        adat_hdr = struct.pack("<4sIII", b"ADAT", 0xFF020001, 0, 24) + b"\x00" * 8
        rpf9_hdr = struct.pack(
            "<16I",
            0x52504639,
            0,
            0,
            0,
            0,
            0,
            0x47A00,
            0x150,
            0,
            0,
            0,
            0,
            16,
            0,
            0,
            0,
        )
        boundary = 16 * 1024 * 1024
        with tempfile.TemporaryDirectory() as tmp:
            for offset in (boundary - 67, boundary - 15, boundary - 10, boundary - 4):
                path = Path(tmp) / f"adat_{offset}.rpf"
                with path.open("wb") as f:
                    f.truncate(offset + len(adat_hdr) + 8)
                    f.seek(offset)
                    f.write(adat_hdr)
                rep = audio_inspect.scan_container_file(path, validate=False)
                self.assertEqual(rep["adat_containers"], 1, offset)
                self.assertEqual(rep["false_magic_hits"], 0, offset)

            for offset in (boundary - 63, boundary - 10, boundary - 4):
                path = Path(tmp) / f"rpf9_{offset}.rpf"
                with path.open("wb") as f:
                    f.truncate(offset + len(rpf9_hdr) + 8)
                    f.seek(offset)
                    f.write(rpf9_hdr)
                rep = audio_inspect.scan_container_file(path, validate=False)
                self.assertEqual(rep["rpf9_headers_found"], 1, offset)

    def test_read_adat_window_rejects_huge_header(self) -> None:
        bad_hdr = struct.pack("<4sIII", b"ADAT", 0xFF020001, 0, 0x100000) + b"\x00" * 16
        with tempfile.NamedTemporaryFile(suffix=".rpf", delete=False) as tf:
            tf.write(bad_hdr)
            path = Path(tf.name)
        try:
            with self.assertRaises(ValueError):
                audio_inspect._read_adat_window_at(path, 0)
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "audio_inspect.py"),
                    str(path),
                    "--offset",
                    "0",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("Error:", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
        finally:
            os.unlink(path)

    def test_scan_check_data_ignores_non_opus_codec(self) -> None:
        xma_data = bytearray(_build_xma2_packet(frame_count=15))
        xma_data[2] = 0xF8
        blob = _build_adat(
            flags=0x02,
            streams_chunks=[
                [
                    (0x76, _build_format_chunk(codec_id=5, sample_rate=32000)),
                    (0x55, bytes(xma_data)),
                ]
            ],
        )
        with tempfile.NamedTemporaryFile(suffix=".rpf", delete=False) as tf:
            tf.write(blob)
            path = Path(tf.name)
        try:
            rep = audio_inspect.scan_container_file(path, validate=True, check_data=True)
            self.assertEqual(rep["format_0x76"]["codecs"], {"xma2": 1})
            self.assertEqual(
                rep["opus_data_sample"], {"packets_parsed": 0, "framing_errors": 0}
            )
        finally:
            os.unlink(path)

    def test_cli_missing_file_exit_code(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "tools" / "audio_inspect.py"), "/nonexistent/audio.rpf"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
