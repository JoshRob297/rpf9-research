"""Synthetic fixture unit tests for tools/ttpf.py (compatible with pytest and unittest)."""

from __future__ import annotations

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import ttpf  # noqa: E402


def _build_synthetic_ttpf(
    *,
    textures: list[dict] | None = None,
    extra_bytes: bytes = b"",
    u0c_flags: int = 0x16000000,
    u14: int = 0,
    tail_zero_pad_bytes: int = 0,
    corrupt_pad: bool = False,
) -> bytes:
    """Construct a valid synthetic RDS5 + ETPF container from scratch."""
    if textures is None:
        # Default: two textures, 3 chunks (zlib, bcpack_bc1, raw)
        textures = [
            {
                "width": 256,
                "height": 256,
                "mip_top4": 0,
                "dxgi": 98,  # BC7_UNORM
                "slices": 1,
                "res_byte": 0x20,
                "chunks": [
                    (8, zlib.compress(b"\xaa" * 8192), 8192),
                ],
            },
            {
                "width": 512,
                "height": 512,
                "mip_top4": 5,
                "dxgi": 71,  # BC1_UNORM
                "slices": 1,
                "res_byte": 0x20,
                "chunks": [
                    (1, b"\x35\xde" + b"\x11" * 300, 4096),
                    (0, b"\x22" * 4096, 4096),
                ],
            },
        ]

    all_chunks: list[tuple[int, bytes, int]] = []
    for tex in textures:
        all_chunks.extend(tex["chunks"])

    u04 = len(all_chunks) + 2
    u10 = ttpf.expected_u10_blocks(u04)
    etpf_off = u10 * ttpf.RDS5_OFFSET_ALIGN

    etpf_cnt = len(textures)
    etpf_body_sz = etpf_cnt * ttpf.ETPF_ENTRY_SIZE + len(extra_bytes)
    tail_32b_sz = etpf_cnt * ttpf.ETPF_TAIL_RECORD_SIZE
    meta_end = etpf_off + ttpf.ETPF_HEADER_SIZE + etpf_body_sz + tail_32b_sz

    # Align first chunk to 256 bytes (or higher page if requested)
    first_chunk_off = ((meta_end + tail_zero_pad_bytes + 255) // 256) * 256
    # Use metadata pages as starting vpage, matching real files
    start_vpage = max(1, (first_chunk_off - etpf_off) // ttpf.RDS5_PAGE_SIZE)

    # Build chunks and RDS5 table entries
    chunk_blobs: list[bytes] = []
    rds5_pairs: list[tuple[int, int]] = []
    cur_off = first_chunk_off
    cur_vp = start_vpage
    tex_start_vpages: list[int] = []

    for tex in textures:
        tex_start_vpages.append(cur_vp)
        for codec, payload, vbytes in tex["chunks"]:
            assert vbytes % ttpf.RDS5_PAGE_SIZE == 0
            padded_len = ((len(payload) + 255) // 256) * 256
            if padded_len == 0:
                padded_len = 256
            trailing_pad = padded_len - len(payload)
            chunk_blobs.append(payload + b"\x00" * trailing_pad)

            w0 = ((cur_vp & 0x3) << 30) | ((codec & 0xF) << 26) | ((cur_off // 256) & 0x03FFFFFF)
            w1 = ((trailing_pad & 0xFFF) << 20) | ((cur_vp >> 2) & 0xFFFFF)
            rds5_pairs.append((w0, w1))

            cur_off += padded_len
            cur_vp += vbytes // ttpf.RDS5_PAGE_SIZE

    # Sentinel RDS5 entry
    w0_end = ((cur_vp & 0x3) << 30) | (0x6 << 28) | ((cur_off // 256) & 0x03FFFFFF)
    w1_end = (cur_vp >> 2) & 0xFFFFF
    rds5_pairs.append((w0_end, w1_end))

    full_vbytes = cur_vp * ttpf.RDS5_PAGE_SIZE
    u08 = full_vbytes & 0xFFFFFFFF
    u0c = (u0c_flags & 0xFFFFFF00) | ((full_vbytes >> 32) & 0xFF)

    rds5_hdr = struct.pack("<4s5I", ttpf.RDS5_MAGIC_BYTES, u04, u08, u0c, u10, u14)
    rds5_tbl = b"".join(struct.pack("<II", w0, w1) for w0, w1 in rds5_pairs)
    pre_etpf = (rds5_hdr + rds5_tbl).ljust(etpf_off, b"\x00")

    etpf_hdr = struct.pack(
        "<4s3I",
        ttpf.ETPF_MAGIC_BYTES,
        ttpf.ETPF_EXPECTED_VERSION,
        etpf_cnt,
        etpf_body_sz,
    )
    etpf_entries = bytearray()
    for idx, tex in enumerate(textures):
        d0 = (
            ((tex["mip_top4"] & 0xF) << 28)
            | (((tex["height"] - 1) & 0x3FFF) << 14)
            | ((tex["width"] - 1) & 0x3FFF)
        )
        d1 = (
            ((tex["res_byte"] & 0xFF) << 16)
            | (((tex["slices"] - 1) & 0x3F) << 10)
            | ((tex["dxgi"] & 0x7F) << 3)
            | (tex.get("lo3", 0) & 0x7)
        )
        d2 = tex_start_vpages[idx] & 0x1FFFFF
        d3 = tex.get("d3", 0)
        etpf_entries.extend(struct.pack("<4I", d0, d1, d2, d3))

    tail_32b = b"\x5a" * tail_32b_sz
    pad_len = first_chunk_off - meta_end
    pad_bytes = (b"\xff" * pad_len) if (corrupt_pad and pad_len > 0) else (b"\x00" * pad_len)

    return pre_etpf + etpf_hdr + bytes(etpf_entries) + extra_bytes + tail_32b + pad_bytes + b"".join(chunk_blobs)


class TestTtpfParser(unittest.TestCase):
    def test_valid_synthetic_multi_codec_container(self) -> None:
        extra = struct.pack("<2Q", 0x1122334455667788, 0x99AABBCCDDEEFF00)
        blob = _build_synthetic_ttpf(extra_bytes=extra, tail_zero_pad_bytes=256)
        report = ttpf.inspect_bytes(blob, name="synthetic.ttpf", include_entries=True)

        self.assertTrue(report["validation"]["valid"], report["validation"])
        rds = report["rds5_header"]
        self.assertEqual(rds["magic"], "RDS5")
        self.assertEqual(rds["chunk_count"], 3)
        self.assertEqual(rds["u04_table_count"], 5)
        self.assertEqual(rds["virtual_size_bytes"], (rds["virtual_pages"]) * 4096)

        etpf = report["etpf_header"]
        self.assertEqual(etpf["magic"], "ETPF")
        self.assertEqual(etpf["u04_version"], 0x27A)
        self.assertEqual(etpf["entry_count"], 2)
        self.assertEqual(etpf["extra_table_bytes"], 16)

        s = report["summary"]
        self.assertEqual(s["codec_counts"], {"bcpack_bc1": 1, "raw": 1, "zlib": 1})
        self.assertEqual(
            s["dxgi_format_counts"],
            {"DXGI_FORMAT_BC1_UNORM": 1, "DXGI_FORMAT_BC7_UNORM": 1},
        )
        self.assertEqual(report["rds5_entries"][0]["exact_payload_bytes"], len(zlib.compress(b"\xaa" * 8192)))
        self.assertEqual(report["rds5_entries"][2]["exact_payload_bytes"], 4096)
        self.assertEqual(report["etpf_entries"][0]["width"], 256)
        self.assertEqual(report["etpf_entries"][1]["width"], 512)
        self.assertEqual(report["etpf_entries"][1]["mip_count_candidate"], 6)

    def test_exact_256_boundary_u10_no_slack(self) -> None:
        # u04 = 30 -> 16 + 8*30 = 256 -> u10 = 1, 24 + 8*29 = 256 == etpf_off!
        textures = [
            {
                "width": 64,
                "height": 64,
                "mip_top4": 0,
                "dxgi": 98,
                "slices": 1,
                "res_byte": 0x20,
                "chunks": [(8, zlib.compress(b"\x00" * 4096), 4096) for _ in range(28)],
            }
        ]
        blob = _build_synthetic_ttpf(textures=textures)
        report = ttpf.inspect_bytes(blob)
        self.assertTrue(report["validation"]["valid"], report["validation"])
        self.assertEqual(report["rds5_header"]["u04_table_count"], 30)
        self.assertEqual(report["rds5_header"]["u10_etpf_offset_blocks"], 1)
        self.assertEqual(report["etpf_header"]["offset"], 256)

    def test_cubemap_and_3d_resource_types(self) -> None:
        textures = [
            {
                "width": 64,
                "height": 64,
                "mip_top4": 6,
                "dxgi": 98,
                "slices": 6,
                "res_byte": 0x40,
                "chunks": [(8, zlib.compress(b"\x01" * 4096), 4096)],
            },
            {
                "width": 32,
                "height": 64,
                "mip_top4": 1,
                "dxgi": 10,
                "slices": 32,
                "res_byte": 0x60,
                "chunks": [(8, zlib.compress(b"\x02" * 4096), 4096)],
            },
        ]
        blob = _build_synthetic_ttpf(textures=textures)
        report = ttpf.inspect_bytes(blob, include_entries=True)
        self.assertTrue(report["validation"]["valid"])
        self.assertEqual(report["summary"]["resource_type_counts"], {"3d": 1, "cubemap": 1})
        self.assertEqual(report["etpf_entries"][0]["slices_or_depth"], 6)
        self.assertEqual(report["etpf_entries"][1]["slices_or_depth"], 32)
        self.assertEqual(report["etpf_entries"][1]["dxgi_name"], "DXGI_FORMAT_R16G16B16A16_FLOAT")

    def test_4gib_virtual_size_flag_bit20_vpage(self) -> None:
        # Simulate a file whose virtual size has bit 32 set (u0c & 1 == 1) by testing parser bitfields
        blob = bytearray(_build_synthetic_ttpf())
        # Patch u0c low bit = 1, and verify parse_rds5_header extracts >4GiB virtual_size_bytes
        hdr = bytearray(blob[:24])
        magic, u04, u08, u0c, u10, u14 = struct.unpack("<4s5I", hdr)
        patched_hdr = struct.pack("<4s5I", magic, u04, 0x12345000, 0x16000001, u10, u14)
        parsed = ttpf.parse_rds5_header(patched_hdr)
        self.assertEqual(parsed["virtual_size_bytes"], (1 << 32) | 0x12345000)
        self.assertEqual(parsed["virtual_pages"], ((1 << 32) | 0x12345000) // 4096)

        # Verify 21-bit start_vpage (> 0xFFFFF) in ETPF entry
        etpf_hdr = ttpf.parse_etpf_header(b"ETPF" + struct.pack("<3I", 0x27A, 1, 16), 0)
        d0 = (127 << 14) | 127
        d1 = (0x20 << 16) | (98 << 3)
        d2 = (0x4 << 21) | 0x121746  # bit 20 set!
        etpf_buf = b"ETPF" + struct.pack("<3I", 0x27A, 1, 16) + struct.pack("<4I", d0, d1, d2, 0)
        entries = ttpf.parse_etpf_entries(etpf_buf, 0, etpf_hdr)
        self.assertEqual(entries[0]["start_vpage"], 0x121746)

    def test_validation_rejects_corrupt_invariants(self) -> None:
        # 1. Truncated header
        with self.assertRaises(ValueError):
            ttpf.parse_rds5_header(b"RDS5" + b"\x00" * 19)
        with self.assertRaises(ValueError):
            ttpf.parse_rds5_header(struct.pack("<4s5I", b"RDS5", 2, 0, 0x16000000, 1, 0))

        # 2. Bad magic
        with self.assertRaises(ValueError):
            ttpf.parse_rds5_header(b"RPF9" + b"\x00" * 20)

        # 3. Non-zero tail padding before first chunk fails invariant
        blob_bad_pad = _build_synthetic_ttpf(tail_zero_pad_bytes=512, corrupt_pad=True)
        rep_bad_pad = ttpf.inspect_bytes(blob_bad_pad)
        self.assertFalse(rep_bad_pad["validation"]["valid"])
        self.assertIn("zero_padding_before_first_chunk", rep_bad_pad["validation"]["errors"])

        # 4. File size mismatch against sentinel offset fails invariant
        blob_trunc = _build_synthetic_ttpf() + b"\x00" * 16
        rep_trunc = ttpf.inspect_bytes(blob_trunc)
        self.assertFalse(rep_trunc["validation"]["valid"])
        self.assertIn("rds5_last_offset_equals_file_size", rep_trunc["validation"]["errors"])

    def test_inspect_file_rejects_out_of_bounds_tables(self) -> None:
        # Huge u04 table count must fail before attempting a huge read.
        hdr = struct.pack("<4s5I", b"RDS5", 0xFFFFFFFF, 0, 0x16000000, 1, 0)
        with tempfile.NamedTemporaryFile(suffix=".ttpf", delete=False) as tf:
            tf.write(hdr + b"\x00" * 64)
            bad_u04 = Path(tf.name)
        try:
            with self.assertRaises(ValueError):
                ttpf.inspect_file(bad_u04)
        finally:
            os.unlink(bad_u04)

        # Huge ETPF entry_count with a tiny body must fail before reading entries.
        buf = bytearray(272)
        buf[:24] = struct.pack("<4s5I", b"RDS5", 3, 0x1000, 0x16000000, 1, 0)
        buf[256:272] = struct.pack("<4s3I", b"ETPF", 0x27A, 1_000_000, 16)
        with tempfile.NamedTemporaryFile(suffix=".ttpf", delete=False) as tf:
            tf.write(buf)
            bad_etpf = Path(tf.name)
        try:
            with self.assertRaises(ValueError):
                ttpf.inspect_file(bad_etpf)
        finally:
            os.unlink(bad_etpf)

    def test_file_inspection_and_cli(self) -> None:
        blob = _build_synthetic_ttpf()
        with tempfile.NamedTemporaryFile(suffix=".ttpf", delete=False) as tf:
            tf.write(blob)
            tmp_path = Path(tf.name)
        try:
            rep = ttpf.inspect_file(tmp_path)
            self.assertTrue(rep["validation"]["valid"])

            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "ttpf.py"), str(tmp_path), "--json", "--validate"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            parsed = json.loads(proc.stdout)
            self.assertTrue(parsed["validation"]["valid"])
            self.assertEqual(parsed["summary"]["texture_count"], 2)

            proc_txt = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "ttpf.py"), str(tmp_path)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_txt.returncode, 0, proc_txt.stderr)
            self.assertIn("Validation: PASS", proc_txt.stdout)
            self.assertIn("DXGI_FORMAT_BC7_UNORM", proc_txt.stdout)
        finally:
            os.unlink(tmp_path)


class TestDdsHeaderHelper(unittest.TestCase):
    def test_bcn_dds_headers(self) -> None:
        # BC1 1024x512, 6 mips -> top mip 512x256? No, 1024/4 * 512/4 * 8 = 262144 bytes
        hdr = ttpf.build_dds_header(1024, 512, 71, mip_count=6)
        self.assertEqual(len(hdr), 148)
        self.assertEqual(hdr[:4], b"DDS ")
        dw_size, dw_flags, height, width, linear_sz, depth, mips = struct.unpack("<7I", hdr[4:32])
        self.assertEqual(dw_size, 124)
        self.assertEqual((width, height, mips), (1024, 512, 6))
        self.assertEqual(linear_sz, (1024 // 4) * (512 // 4) * 8)
        self.assertEqual(hdr[84:88], b"DX10")
        dxgi_fmt, res_dim, misc, arr, misc2 = struct.unpack("<5I", hdr[128:148])
        self.assertEqual((dxgi_fmt, res_dim, misc, arr, misc2), (71, 3, 0, 1, 0))

        # BC7 cubemap 64x64, 7 mips, array_size=6 -> 1 cube
        cube_hdr = ttpf.build_dds_header(64, 64, 98, mip_count=7, array_size=6, is_cubemap=True)
        self.assertEqual(len(cube_hdr), 148)
        _, _, _, _, cube_lin, _, _ = struct.unpack("<7I", cube_hdr[4:32])
        self.assertEqual(cube_lin, (64 // 4) * (64 // 4) * 16)
        caps1, caps2 = struct.unpack("<2I", cube_hdr[108:116])
        self.assertTrue(caps2 & ttpf.DDSCAPS2_CUBEMAP)
        dxgi_c, _, misc_c, arr_c, _ = struct.unpack("<5I", cube_hdr[128:148])
        self.assertEqual((dxgi_c, misc_c, arr_c), (98, ttpf.DDS_RESOURCE_MISC_TEXTURECUBE, 1))

    def test_uncompressed_and_invalid_dds_args(self) -> None:
        rgba = ttpf.build_dds_header(128, 128, 28)
        self.assertEqual(len(rgba), 148)
        _, flags, _, _, pitch, _, _ = struct.unpack("<7I", rgba[4:32])
        self.assertTrue(flags & ttpf.DDSD_PITCH)
        self.assertEqual(pitch, 128 * 4)

        with self.assertRaises(ValueError):
            ttpf.build_dds_header(0, 128, 71)
        with self.assertRaises(ValueError):
            ttpf.build_dds_header(128, 128, 9999)
        with self.assertRaises(ValueError):
            ttpf.build_dds_header(128, 128, 71, mip_count=0)

    def test_dds_bounds_and_cli_errors(self) -> None:
        for kwargs in (
            {"width": 0x100000000},
            {"height": 0x100000000},
            {"mip_count": 0x100000000},
            {"array_size": 0x100000000},
        ):
            args = {"width": 128, "height": 128, "dxgi_format": 71}
            args.update(kwargs)
            with self.assertRaises(ValueError):
                ttpf.build_dds_header(**args)

        with self.assertRaises(ValueError):
            ttpf.build_dds_header(0xFFFFFFFF, 1, 28)

        for width in ("4294967296", "4294967295"):
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "ttpf.py"),
                    "--dds-header",
                    "--width",
                    width,
                    "--height",
                    "1",
                    "--dxgi",
                    "28",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("Error:", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)

        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "tools" / "ttpf.py"),
                "--dds-header",
                "--width",
                "128",
                "--height",
                "128",
                "--dxgi",
                "71",
                "--out",
                "/nonexistent/dir/out.dds",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Error:", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

        blob = _build_synthetic_ttpf()
        with tempfile.NamedTemporaryFile(suffix=".ttpf", delete=False) as tf:
            tf.write(blob)
            tmp_path = Path(tf.name)
        try:
            proc = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "tools" / "ttpf.py"),
                    str(tmp_path),
                    "--json",
                    "--entries",
                    "--max-entries",
                    "-1",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 1)
            self.assertIn("Error:", proc.stderr)
            self.assertNotIn("Traceback", proc.stderr)
        finally:
            os.unlink(tmp_path)

    def test_dds_header_cli(self) -> None:
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "tools" / "ttpf.py"),
                "--dds-header",
                "--width",
                "256",
                "--height",
                "256",
                "--dxgi",
                "98",
                "--json",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["size_bytes"], 148)
        self.assertEqual(data["dxgi_name"], "DXGI_FORMAT_BC7_UNORM")
        self.assertTrue(data["header_hex"].startswith("44445320"))


if __name__ == "__main__":
    unittest.main()
