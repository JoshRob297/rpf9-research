"""Synthetic unit tests for tools/pso_inspect.py (no external game files required)."""

from __future__ import annotations

import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import pso_inspect  # noqa: E402


def _chunk(tag: bytes, body: bytes) -> bytes:
    assert len(tag) == 4
    return tag + struct.pack(">I", 8 + len(body)) + body


def _align16(n: int) -> int:
    return (n + 15) & ~15


def build_synthetic_lsch_psin(
    instance_sizes: tuple[int, ...] = (8, 24),
    enum_counts: tuple[int, ...] = (2, 3),
    lsns_blocks: tuple[bytes, ...] = (b"\x11" * 16, b"\x22" * 32),
    guid_count: int = 2,
) -> bytes:
    """Build a valid synthetic 7-chunk LSCH-chain PSIN stream."""
    # 1. PSIN body: N * 16B headers + 8B 'pppppppp' + align16 chunk-relative payloads
    psin_body = bytearray()
    for idx, sz in enumerate(instance_sizes):
        psin_body += struct.pack("<II", 0x1000 + idx, sz) + (b"\xaa" * 8)
    psin_body += b"p" * 8
    cur = 8 + len(psin_body)
    for idx, sz in enumerate(instance_sizes):
        psin_body += bytes([(idx + 1) & 0xFF]) * sz
        cur += sz
        if idx < len(instance_sizes) - 1:
            pad = _align16(cur) - cur
            psin_body += b"\x00" * pad
            cur += pad

    # 2. LSCH body: 2 struct headers (32B) + field records (16B each)
    fields_per_struct = (2, 1)
    lsch_body = bytearray()
    for idx, nf in enumerate(fields_per_struct):
        lsch_body += struct.pack("<IIII", 0x2000 + idx, 0, 0, 0)
        lsch_body += b"\xaa" * 8
        lsch_body += struct.pack("<II", 0, (nf << 16) | 0x0001)
    lsch_body += b"\x00" * (16 * sum(fields_per_struct))

    # 3. LENM body: N enum headers (24B) + value records (16B each), two-phase
    lenm_body = bytearray()
    for idx, nv in enumerate(enum_counts):
        lenm_body += struct.pack("<II", 0x3000 + idx, 0)
        lenm_body += b"\xee" * 8
        lenm_body += struct.pack("<II", nv, 0)
    lenm_body += b"\x00" * (16 * sum(enum_counts))

    # 4. LSNS body: two-phase string table
    if not lsns_blocks:
        lsns_body = b"\x00" * 4
    else:
        lsns_body = bytearray(struct.pack("<I", len(lsns_blocks)))
        for blk in lsns_blocks:
            lsns_body += struct.pack("<HHI", 1, 1, len(blk))
        for blk in lsns_blocks:
            lsns_body += blk

    # 5. LGID body
    if guid_count == 0:
        lgid_body = b""
    else:
        lgid_body = struct.pack("<I", guid_count) + (b"\x55" * (16 * guid_count))

    # 6. LRSC body (80B starting with 0DRP)
    lrsc_body = (
        b"0DRP"
        + struct.pack("<I", 122)
        + (b"\x00" * 8)
        + struct.pack("<II", 3, 0)
        + (b"\xbb" * 32)
        + struct.pack("<II", 6, 3)
        + (b"\xbb" * 8)
        + (b"\x00" * 8)
    )
    assert len(lrsc_body) == 80

    prefix = (
        _chunk(b"PSIN", bytes(psin_body))
        + _chunk(b"LSCH", bytes(lsch_body))
        + _chunk(b"LENM", bytes(lenm_body))
        + _chunk(b"LSNS", bytes(lsns_body))
        + _chunk(b"LGID", lgid_body)
        + _chunk(b"LRSC", lrsc_body)
    )
    total_len = len(prefix) + 20
    chks_body = struct.pack(">II", total_len, 0xCAFEBABE) + b"zppp"
    return prefix + _chunk(b"CHKS", chks_body)


def build_synthetic_pmap_psin(include_stdn: bool = False) -> bytes:
    """Build a valid synthetic PMAP-chain PSIN stream."""
    # PSIN chunk: 8B chunk hdr + 8B 'pppppppp' + two instances (20B and 16B)
    inst0 = b"\x01" * 20
    inst1 = b"\x02" * 16
    pad0 = b"\x00" * (_align16(0x10 + len(inst0)) - (0x10 + len(inst0)))
    psin_chunk = _chunk(b"PSIN", (b"p" * 8) + inst0 + pad0 + inst1)

    off0 = 0x10
    off1 = _align16(off0 + len(inst0))
    pmap_body = (
        struct.pack(">IIH", 3, 0, 2)
        + (b"p" * 6)
        + struct.pack(">IIII", 0xAAAA0001, off0, 0, len(inst0))
        + struct.pack(">IIII", 0xAAAA0002, off1, 0, len(inst1))
    )

    # PSCH: 1 struct (kind=0, flags=2, count=2 -> 12+24=36B) + 1 enum (kind=1, flags=0, count=3 -> 4+48=52B)
    rec0 = struct.pack(">BBHII", 0, 2, 2, 0x20, 0) + (b"\x00" * 24)
    rec1 = struct.pack(">BBH", 1, 0, 3) + (b"\x00" * 48)
    first_chunk_off = 8 + 4 + 8 * 2
    second_chunk_off = first_chunk_off + len(rec0)
    psch_body = (
        struct.pack(">I", 2)
        + struct.pack(">II", 0xAAAA0001, first_chunk_off)
        + struct.pack(">II", 0xAAAA0002, second_chunk_off)
        + rec0
        + rec1
    )

    psig_body = struct.pack(">II", 0x12345678, 0x9ABCDEF0)

    extra = b""
    blob = b"\x99" * 24
    if include_stdn:
        extra = _chunk(b"STDN", blob)

    stns_body = struct.pack("<IHHI", 1, 1, 1, len(blob)) + blob + (b"\x00" * 4)

    prefix = (
        psin_chunk
        + _chunk(b"PMAP", pmap_body)
        + _chunk(b"PSCH", psch_body)
        + _chunk(b"PSIG", psig_body)
        + extra
        + _chunk(b"STNS", stns_body)
    )
    total_len = len(prefix) + 20
    chks_body = struct.pack(">II", total_len, 0xDEADBEEF) + b"zppp"
    return prefix + _chunk(b"CHKS", chks_body)


def build_synthetic_rbf0(rage9_ext: bool = True) -> bytes:
    """Build a valid synthetic RBF0 stream (Classic or RAGE 9 Extended)."""
    out = bytearray(b"RBF0")
    if rage9_ext:
        out += pso_inspect.RBF0_RAGE9_EXT_HDR
        int_fmt, flt_fmt = "<q", "<d"
    else:
        int_fmt, flt_fmt = "<i", "<f"

    def desc(idx: int, dtype: int, name: bytes | None = None) -> bytes:
        b = bytes([idx, dtype])
        if name is not None:
            b += struct.pack("<H", len(name)) + name
        return b

    # Root element idx=0 with 1 string attribute idx=1
    out += desc(0, 0x00, b"Root") + struct.pack("<IH", 0, 1)
    out += desc(1, 0x60, b"ver") + struct.pack("<H", 1) + b"1"
    # Child scalar int idx=2, float idx=3, bool true idx=4, bool false idx=5
    out += desc(2, 0x10, b"iVal") + struct.pack(int_fmt, 42)
    out += desc(3, 0x40, b"fVal") + struct.pack(flt_fmt, 1.5)
    out += desc(4, 0x20, b"bTrue")
    out += desc(5, 0x30, b"bFalse")
    # Nested child idx=6 with data payload (0xFD 0xFF) and reused child idx=6
    out += desc(6, 0x00, b"Item") + struct.pack("<IH", 0, 0)
    out += b"\xfd\xff" + struct.pack("<I", 4) + b"test"
    out += b"\xff\xff"
    out += desc(6, 0x00, None) + struct.pack("<IH", 0, 0)
    out += b"\xff\xff"
    # Close root
    out += b"\xff\xff"
    return bytes(out)


class TestPsoInspect(unittest.TestCase):
    def test_lsch_chain_raw_and_zlib(self) -> None:
        raw = build_synthetic_lsch_psin()
        res = pso_inspect.inspect_buffer(raw)
        self.assertEqual(res["format"], "PSIN")
        self.assertEqual(res["variant"], "lsch_chain")
        self.assertTrue(res["valid_structure"])
        self.assertEqual(res["chain"], list(pso_inspect.PSIN_MAIN_CHAIN))
        self.assertTrue(res["sections"]["PSIN"]["layout_exact"])
        self.assertTrue(res["sections"]["LSCH"]["layout_exact"])
        self.assertTrue(res["sections"]["LENM"]["layout_exact"])
        self.assertTrue(res["sections"]["LSNS"]["layout_exact"])
        self.assertTrue(res["sections"]["LGID"]["layout_exact"])
        self.assertTrue(res["sections"]["LRSC"]["layout_exact"])
        self.assertTrue(res["sections"]["CHKS"]["layout_exact"])

        comp = zlib.compress(raw, level=9)
        res_z = pso_inspect.inspect_buffer(comp)
        self.assertTrue(res_z["valid_structure"])
        self.assertEqual(res_z["zlib_compressed_bytes"], len(comp))

    def test_lsch_empty_lsns_and_lgid(self) -> None:
        raw = build_synthetic_lsch_psin(lsns_blocks=(), guid_count=0)
        res = pso_inspect.inspect_psin(raw)
        self.assertTrue(res["valid_structure"])
        self.assertTrue(res["sections"]["LSNS"]["empty"])
        self.assertEqual(res["sections"]["LGID"]["guid_count"], 0)

    def test_psin_truncated_and_corrupted(self) -> None:
        raw = build_synthetic_lsch_psin()
        trunc = pso_inspect.inspect_psin(raw[:100])
        self.assertFalse(trunc["valid_structure"])
        self.assertEqual(trunc["stop_reason"], "declared_past_end")
        self.assertEqual(trunc["variant"], "truncated_prefix")

        # Corrupt CHKS declared size
        bad = raw[:-12] + struct.pack(">I", 999999) + raw[-8:]
        res_bad = pso_inspect.inspect_psin(bad)
        self.assertFalse(res_bad["valid_structure"])
        self.assertFalse(res_bad["sections"]["CHKS"]["layout_exact"])

        # Corrupt chunk size < 8
        bad_lt8 = b"PSIN" + struct.pack(">I", 4) + b"1234"
        res_lt8 = pso_inspect.inspect_psin(bad_lt8)
        self.assertFalse(res_lt8["valid_structure"])
        self.assertEqual(res_lt8["stop_reason"], "size_lt_8")

    def test_pmap_chain_and_stdn(self) -> None:
        raw = build_synthetic_pmap_psin(include_stdn=True)
        res = pso_inspect.inspect_psin(raw)
        self.assertTrue(res["valid_structure"])
        self.assertEqual(res["variant"], "pmap_chain")
        self.assertEqual(
            res["chain"],
            ["PSIN", "PMAP", "PSCH", "PSIG", "STDN", "STNS", "CHKS"],
        )
        self.assertTrue(res["sections"]["PMAP"]["psin_tiling_exact"])
        self.assertEqual(res["sections"]["PSCH"]["struct_count"], 1)
        self.assertEqual(res["sections"]["PSCH"]["enum_count"], 1)
        self.assertEqual(res["sections"]["PSCH"]["field_count"], 2)
        self.assertEqual(res["sections"]["PSCH"]["enum_value_count"], 3)
        self.assertTrue(res["sections"]["PSIG"]["layout_exact"])
        self.assertTrue(res["sections"]["STNS"]["layout_exact"])
        self.assertTrue(res["sections"]["CHKS"]["layout_exact"])

    def test_rbf0_rage9_ext_and_classic(self) -> None:
        for ext, exp_var, exp_width in ((True, "rage9_ext", 8), (False, "classic", 4)):
            raw = build_synthetic_rbf0(rage9_ext=ext)
            res = pso_inspect.inspect_buffer(zlib.compress(raw, level=9))
            self.assertEqual(res["format"], "RBF0")
            self.assertEqual(res["variant"], exp_var)
            self.assertTrue(res["valid_structure"])
            self.assertEqual(res["descriptor_count"], 7)
            self.assertEqual(res["max_depth"], 2)
            self.assertEqual(res["scalar_widths"]["int_0x10"], exp_width)
            self.assertEqual(res["scalar_widths"]["float_0x40"], exp_width)

        # Truncated RBF0 fails cleanly
        bad = build_synthetic_rbf0(rage9_ext=True)[:-4]
        res_bad = pso_inspect.inspect_rbf0(bad)
        self.assertFalse(res_bad["valid_structure"])
        self.assertIsNotNone(res_bad["error"])

    def test_edup_etpf_rds5(self) -> None:
        edup = b"EDUP" + struct.pack("<I", 2) + (b"\x00" * 32)
        r_edup = pso_inspect.inspect_buffer(edup)
        self.assertEqual(r_edup["format"], "EDUP")
        self.assertEqual(r_edup["count"], 2)
        self.assertTrue(r_edup["valid_structure"])

        etpf = b"ETPF" + struct.pack("<III", 1, 2, 0x10) + (b"\x00" * 48)
        r_etpf = pso_inspect.inspect_buffer(etpf)
        self.assertEqual(r_etpf["format"], "ETPF")
        self.assertEqual(r_etpf["count"], 2)
        self.assertTrue(r_etpf["valid_structure"])

        rds5 = b"RDS5" + (b"\xab" * 60)
        r_rds5 = pso_inspect.inspect_buffer(rds5)
        self.assertEqual(r_rds5["format"], "RDS5")
        self.assertEqual(r_rds5["status"], "rds5_header_plaintext")
        self.assertFalse(r_rds5["valid_structure"])

        tex_etpf = b"ETPF" + struct.pack("<III", 0x27A, 1, 16) + (b"\x00" * 16)
        r_tex = pso_inspect.inspect_buffer(tex_etpf)
        self.assertEqual(r_tex["layout"], "ttpf_texture_directory")
        self.assertTrue(r_tex["valid_structure"])

    def test_inspect_path_reads_ttpf_etpf_directory(self) -> None:
        etpf_off = 256
        buf = bytearray(etpf_off + 16 + 16)
        buf[:24] = struct.pack("<4s5I", b"RDS5", 3, 0x1000, 0x16000000, 1, 0)
        buf[etpf_off : etpf_off + 16] = b"ETPF" + struct.pack("<III", 0x27A, 1, 16)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.ttpf"
            path.write_bytes(buf)
            rep = pso_inspect.inspect_path(path)
            self.assertEqual(rep["format"], "RDS5")
            self.assertEqual(rep["status"], "ttpf_metadata_readable")
            self.assertEqual(rep["etpf_offset"], etpf_off)
            self.assertEqual(rep["etpf"]["layout"], "ttpf_texture_directory")
            self.assertTrue(rep["valid_structure"])

    def test_reassembly_exact_multiple_does_not_eat_unrelated_stream(self) -> None:
        exact = build_synthetic_lsch_psin(instance_sizes=(130556,))
        self.assertEqual(len(exact), 131072)
        blk1 = exact[:65536]
        blk2 = exact[65536:]
        unrelated = b"<Metadata><Item>synthetic</Item></Metadata>"
        fake_rpf = (
            b"9FPR"
            + (b"\x00" * 60)
            + (b"\xff" * 64)
            + zlib.compress(blk1, level=9)
            + zlib.compress(blk2, level=9)
            + (b"\x00" * 16)
            + zlib.compress(unrelated, level=9)
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "exact_xml.rpf"
            path.write_bytes(fake_rpf)
            rep = pso_inspect.scan_rpf9(path, reassemble_64k=True)
            self.assertEqual(rep["raw_stream_starts"]["PSIN"], 1)
            self.assertEqual(rep["psin"]["total"], 1)
            self.assertEqual(rep["psin"]["valid"], 1)

    def test_psin_validation_requires_recognized_sections(self) -> None:
        chks = _chunk(b"CHKS", struct.pack(">II", 24, 0x12345678) + b"zppp")
        psin_only = _chunk(b"PSIN", b"p" * 8) + chks
        self.assertFalse(pso_inspect.inspect_psin(psin_only)["valid_structure"])

        pmap_no_psch = (
            _chunk(b"PSIN", b"p" * 8)
            + _chunk(b"PMAP", struct.pack(">IIH", 0, 0, 0) + b"p" * 6)
            + _chunk(b"PSIG", struct.pack(">I", 0))
            + _chunk(b"STNS", b"\x00" * 4)
            + chks
        )
        self.assertFalse(pso_inspect.inspect_psin(pmap_no_psch)["valid_structure"])

        full = build_synthetic_lsch_psin()
        walk = pso_inspect.walk_psin_chunks(full)
        short_pieces = [
            full[ch["offset"] : ch["offset"] + ch["size"]]
            for ch in walk["chunks"]
            if ch["tag"] in ("PSIN", "LSCH", "LENM", "LSNS")
        ]
        short = b"".join(short_pieces)
        self.assertFalse(pso_inspect.inspect_psin(short)["valid_structure"])

        pmap = bytearray(build_synthetic_pmap_psin())
        pmap[8:16] = b"XXXXXXXX"
        self.assertFalse(pso_inspect.inspect_psin(bytes(pmap))["valid_structure"])

    def test_rbf0_empty_header_and_truncated_tables(self) -> None:
        empty = pso_inspect.inspect_rbf0(b"RBF0" + pso_inspect.RBF0_RAGE9_EXT_HDR)
        self.assertFalse(empty["valid_structure"])
        self.assertEqual(empty["error"], "no_root_element")
        for raw in (b"EDUP", b"ETPF"):
            res = pso_inspect.inspect_buffer(raw)
            self.assertFalse(res["valid_structure"])
            self.assertEqual(res["error"], "header_too_short")

    def test_main_reports_missing_file_without_traceback(self) -> None:
        import io
        from contextlib import redirect_stderr

        err = io.StringIO()
        with redirect_stderr(err):
            rc = pso_inspect.main(["/nonexistent/does-not-exist.rpf"])
        self.assertEqual(rc, 1)
        self.assertIn("Error:", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_reassembly_exact_multiple_does_not_eat_next_psin(self) -> None:
        exact = build_synthetic_lsch_psin(instance_sizes=(130556,))
        self.assertEqual(len(exact), 131072)
        blk1 = exact[:65536]
        blk2 = exact[65536:]
        next_psin = build_synthetic_pmap_psin(include_stdn=False)
        fake_rpf = (
            b"9FPR"
            + (b"\x00" * 60)
            + (b"\xff" * 64)
            + zlib.compress(blk1, level=9)
            + zlib.compress(blk2, level=9)
            + (b"\x00" * 16)
            + zlib.compress(next_psin, level=9)
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "exact.rpf"
            path.write_bytes(fake_rpf)
            rep = pso_inspect.scan_rpf9(path, reassemble_64k=True)
            self.assertEqual(rep["raw_stream_starts"]["PSIN"], 2)
            self.assertEqual(rep["psin"]["total"], 2)
            self.assertEqual(rep["psin"]["valid"], 2)

    def test_rpf9_scan_with_64k_reassembly_and_cli(self) -> None:
        # Construct a synthetic 2-block (>64 KiB) PSIN stream + single PSIN + RBF0
        big_psin = build_synthetic_lsch_psin(instance_sizes=(70000,))
        self.assertGreater(len(big_psin), 65536)
        blk1 = big_psin[:65536]
        blk2 = big_psin[65536:]

        pmap_psin = build_synthetic_pmap_psin(include_stdn=False)
        rbf_ext = build_synthetic_rbf0(rage9_ext=True)

        fake_rpf = (
            b"9FPR"
            + (b"\x00" * 60)
            + (b"\xff" * 64)  # dummy encrypted TOC
            + zlib.compress(blk1, level=9)
            + zlib.compress(blk2, level=9)
            + (b"\x00" * 16)
            + zlib.compress(pmap_psin, level=9)
            + (b"\x00" * 16)
            + zlib.compress(rbf_ext, level=9)
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            rpf_path = tmp_dir / "synthetic.rpf"
            ttpf_path = tmp_dir / "synthetic.ttpf"
            rpf_path.write_bytes(fake_rpf)
            ttpf_path.write_bytes(b"RDS5" + b"\x00" * 60)

            rep = pso_inspect.scan_rpf9(rpf_path, reassemble_64k=True)
            self.assertEqual(rep["raw_stream_starts"]["PSIN"], 2)
            self.assertEqual(rep["raw_stream_starts"]["RBF0"], 1)
            self.assertEqual(rep["reassembled_multi_block"]["PSIN"], 1)
            self.assertEqual(rep["psin"]["total"], 2)
            self.assertEqual(rep["psin"]["valid"], 2)
            self.assertEqual(rep["rbf0"]["total"], 1)
            self.assertEqual(rep["rbf0"]["valid"], 1)

            rep_no_reasm = pso_inspect.scan_rpf9(rpf_path, reassemble_64k=False)
            self.assertEqual(rep_no_reasm["psin"]["valid"], 1)
            self.assertEqual(rep_no_reasm["psin"]["variants"].get("truncated_prefix"), 1)

            # CLI JSON + summary mode
            import io
            from contextlib import redirect_stdout

            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = pso_inspect.main([str(tmp_dir), "--summary", "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["aggregate"]["rpf9_files"], 1)
            self.assertEqual(parsed["aggregate"]["rds5_ttpf_files"], 1)
            self.assertEqual(parsed["aggregate"]["psin"]["valid"], 2)
            self.assertEqual(parsed["aggregate"]["rbf0"]["valid"], 1)


if __name__ == "__main__":
    unittest.main()
