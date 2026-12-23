"""Synthetic tests for tools/toc_unlock.py (no game files or key material)."""

from __future__ import annotations

import contextlib
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import toc_unlock as tu  # noqa: E402


def _xtime(a: int) -> int:
    return ((a << 1) ^ (0x1B if a & 0x80 else 0)) & 0xFF


def _gf_mul(a: int, b: int) -> int:
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r


def _aes_sbox() -> list[int]:
    inv = [0] * 256
    for x in range(1, 256):
        for y in range(1, 256):
            if _gf_mul(x, y) == 1:
                inv[x] = y
                break
    out = []
    for x in range(256):
        v = inv[x]
        s = v
        for k in range(1, 5):
            s ^= ((v << k) | (v >> (8 - k))) & 0xFF
        out.append(s ^ 0x63)
    return out


def _expand_key(key: bytes, sbox: list[int]) -> list[int]:
    w = [0] * 60
    rcon = 1
    def word(b):
        return (b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3]
    def byte(v, i):
        return (v >> (24 - 8 * i)) & 0xFF
    for i in range(60):
        if i < 8:
            w[i] = word(key[4 * i : 4 * i + 4])
        else:
            t = w[i - 1]
            if i % 8 == 0:
                t = word([sbox[byte(t, 1)], sbox[byte(t, 2)], sbox[byte(t, 3)], sbox[byte(t, 0)]]) ^ (rcon << 24)
                rcon = _xtime(rcon)
            elif i % 8 == 4:
                t = word([sbox[byte(t, 0)], sbox[byte(t, 1)], sbox[byte(t, 2)], sbox[byte(t, 3)]])
            w[i] = w[i - 8] ^ t
    return w


def _rotl32(v: int, n: int) -> int:
    return ((v << n) | (v >> (32 - n))) & 0xFFFFFFFF


def _rotr32(v: int, n: int) -> int:
    return ((v >> n) | (v << (32 - n))) & 0xFFFFFFFF


def _whitebox_pair(key: bytes = bytes(range(32))) -> tuple[tu.TableSet, bytes, tu.TableSet, tu.Key]:
    s = _aes_sbox()
    si = [0] * 256
    for x, v in enumerate(s):
        si[v] = x
    w = _expand_key(key, s)
    ident = [bytes(range(256)) for _ in range(16)]

    def word(b):
        return (b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3]

    te0 = [word([_gf_mul(s[x], 2), s[x], s[x], _gf_mul(s[x], 3)]) for x in range(256)]
    td0 = [
        word([_gf_mul(si[x], 14), _gf_mul(si[x], 9), _gf_mul(si[x], 13), _gf_mul(si[x], 11)])
        for x in range(256)
    ]
    te = [[0] * 256 for _ in range(16)]
    td = [[0] * 256 for _ in range(16)]
    for c in range(4):
        for r in range(4):
            te[(4 * c + 5 * r) % 16] = [_rotr32(v, 8 * r) for v in te0]
            td[(4 * c + 13 * r) % 16] = [_rotr32(v, 8 * r) for v in td0]

    def byte(v: int, i: int) -> int:
        return (v >> (24 - 8 * i)) & 0xFF

    def mb(v: int, i: int) -> int:
        return (v >> (8 * i)) & 0xFF

    def word_from_be(b):
        return (b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3]

    def imc(v: int) -> int:
        b = [(v >> 24) & 0xFF, (v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF]
        out = [
            _gf_mul(b[r], 14) ^ _gf_mul(b[(r + 1) % 4], 11) ^ _gf_mul(b[(r + 2) % 4], 13) ^ _gf_mul(b[(r + 3) % 4], 9)
            for r in range(4)
        ]
        return word_from_be(out)

    enc_key = tu.Key(
        magic=tu.MAGIC_ENC,
        rk=w,
        fin=[bytes(s[x] ^ byte(w[56 + i // 4], i % 4) for x in range(256)) for i in range(16)],
    )
    dk = [0] * 60
    for rnd in range(15):
        for c in range(4):
            v = w[4 * (14 - rnd) + c]
            dk[4 * rnd + c] = v if rnd in (0, 14) else imc(v)
    dec_key = tu.Key(
        magic=tu.MAGIC_DEC,
        rk=dk,
        fin=[bytes(si[x] ^ byte(w[i // 4], i % 4) for x in range(256)) for i in range(16)],
    )
    dec_tables = tu.TableSet(ident, td)
    enc_tables = tu.TableSet(ident, te)
    blob = bytearray()
    blob += struct.pack("<I", tu.MAGIC_DEC)
    blob += struct.pack("<60I", *dec_key.rk)
    blob += b"".join(dec_key.fin)
    assert len(blob) == tu.KEY_BLOB_SIZE
    return dec_tables, bytes(blob), enc_tables, enc_key


def _pack_tables(ts: tu.TableSet) -> bytes:
    return b"".join(ts.inb) + b"".join(struct.pack("<256I", *row) for row in ts.t)


def _build_archive(
    dec_tables: tu.TableSet,
    dec_blob: bytes,
    enc_tables: tu.TableSet,
    enc_key: tu.Key,
    *,
    key_id: int = 0x10000001,
    iv_fixed: bytes = bytes(range(16)),
    iv_rest: bytes = bytes(range(16, 32)),
) -> bytes:
    buf = bytearray(0x140)
    header = bytearray(0x40)
    header[:4] = b"9FPR"
    struct.pack_into("<I", header, 0x04, len(buf))
    struct.pack_into("<I", header, 0x08, 0x120)
    struct.pack_into("<Q", header, 0x10, 0x1122334455667788)
    header[0x18] = 0
    header[0x19] = ord("z")
    struct.pack_into("<H", header, 0x1A, 2)
    struct.pack_into("<I", header, 0x1C, 0x20)
    struct.pack_into("<H", header, 0x20, 4)
    struct.pack_into("<H", header, 0x22, 1)
    struct.pack_into("<I", header, 0x24, 2)
    header[0x2C] = 1
    header[0x2D] = 0x0F
    header[0x2E] = 0x09
    struct.pack_into("<I", header, 0x30, 0)
    buf[:0x40] = header
    # Section A: chunk directory (id, 0, offset into B)
    struct.pack_into("<HHI", buf, 0x40, 1, 0, 0)
    struct.pack_into("<HHI", buf, 0x48, 9, 0, 24)
    # Section B: chunk 1 {key, alg=0x10, iv} + chunk 9 (2 bytes) padded to 32
    b_at = 0x50
    struct.pack_into("<IH", buf, b_at, key_id, 0x10)
    buf[b_at + 6 : b_at + 22] = iv_rest
    buf[b_at + 24 : b_at + 26] = b"\x01\x05"
    # Columns at 0x70: loc24, name8, hash32 4 (main); digest8 (trailer)
    desc = 0x70
    cols = [
        (tu.COL_LOC, 2, 0, 24),
        (tu.COL_NAME, 2, 48, 8),
        (tu.COL_HASH32, 2, 64, 4),
        (tu.COL_DIGEST, 2, 0, 8),
    ]
    for j, (cid, distinct, off, stride) in enumerate(cols):
        struct.pack_into("<QIIHHI", buf, desc + j * 24, cid, distinct, off, stride, 0, 0)
    idx = 0xD0
    for e in range(2):
        for j in range(3):
            buf[idx + e * 3 + j] = e
    data = 0xD8
    # Location values: w0 = (offset>>4) | (ty<<40), w1 = stored>>4, w2 = size
    for e, (off, stored, size, ty) in enumerate(
        ((0x1000, 0x100, 0x100, 5), (0x1200, 0x80, 0x80, 0xFF))
    ):
        o = data + e * 24
        w0 = (off >> 4) | ((ty & 0xFF) << 40)
        w1 = stored >> 4
        w2 = size
        struct.pack_into("<QQQ", buf, o, w0, w1, w2)
    struct.pack_into("<QQ", buf, data + 48, 0x1122334455667788, 0x99AABBCCDDEEFF00)
    struct.pack_into("<II", buf, data + 64, 0xDEADBEEF, 0xCAFEBABE)
    # Trailer index table and digest values
    struct.pack_into("<BB", buf, 0x120, 0, 1)
    struct.pack_into("<QQ", buf, 0x128, 0x1111111111111111, 0x2222222222222222)
    # Encrypt: first stream [0x40..0x70), rest [0x70..0x120), trailer [0x120..0x140)
    first = tu.cbc_transform(bytes(buf[0x40:0x70]), enc_key, enc_tables, iv_fixed, False)
    rest = tu.cbc_transform(bytes(buf[0x70:0x120]), enc_key, enc_tables, iv_rest, False)
    trailer = tu.cbc_transform(bytes(buf[0x120:0x140]), enc_key, enc_tables, iv_rest, False)
    out = bytearray(buf)
    out[0x40:0x70] = first
    out[0x70:0x120] = rest
    out[0x120:0x140] = trailer
    return bytes(out)


def _build_pe(rdata: bytes, image_base: int = 0x140000000, rdata_rva: int = 0x1000) -> bytes:
    raw_off = 0x400
    pe_off = 0x80
    opt_size = 0xE0
    total = raw_off + len(rdata)
    out = bytearray(total)
    out[:2] = b"MZ"
    struct.pack_into("<I", out, 0x3C, pe_off)
    out[pe_off : pe_off + 4] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", out, pe_off + 4, 0x8664, 1, 0, 0, 0, opt_size, 0x22)
    opt = pe_off + 24
    struct.pack_into("<H", out, opt, 0x20B)
    struct.pack_into("<Q", out, opt + 24, image_base)
    sec = opt + opt_size
    out[sec : sec + 8] = b".rdata\0\0"
    struct.pack_into("<IIII", out, sec + 8, len(rdata), rdata_rva, len(rdata), raw_off)
    out[raw_off : raw_off + len(rdata)] = rdata
    return bytes(out)


class TestTocUnlock(unittest.TestCase):
    def test_chunk_desc_known_vectors(self) -> None:
        self.assertEqual(tu.chunk_desc(0x30000000FE12FC30, 3), (494, 2, 976, 3))
        # Round trip format 2 and 4 through the documented word packing.
        for codec, pad, stored, size, fmt in (
            (0, 0, 0x1000, 0x2000, 2),
            (3, 5, 0x1233B, 0x20000, 2),
            (3, 2, 0x40E, 0x1000, 4),
        ):
            total = stored + pad
            if fmt == 2:
                d = (codec << 62) | (pad << 58) | ((total >> 4) << 32) | (size >> 4)
            else:
                d = (codec << 56) | (pad << 52) | ((total >> 4) << 28) | size
            self.assertEqual(tu.chunk_desc(d, fmt), (stored, pad, size, codec))

    def test_cipher_roundtrip_and_cbc(self) -> None:
        dec_tables, dec_blob, enc_tables, enc_key = _whitebox_pair()
        # Dec key object from the blob.
        dec_key = tu.Key(
            magic=tu.MAGIC_DEC,
            rk=list(struct.unpack_from("<60I", dec_blob, 4)),
            fin=[dec_blob[244 + i * 256 : 244 + (i + 1) * 256] for i in range(16)],
        )
        block = bytes(range(16))
        enc = tu.block_crypt(block, enc_key, enc_tables, False)
        self.assertNotEqual(enc, block)
        self.assertEqual(tu.block_crypt(enc, dec_key, dec_tables, True), block)
        iv = bytes(range(16, 32))
        plain = bytes(range(64))
        cipher = tu.cbc_transform(plain, enc_key, enc_tables, iv, False)
        self.assertEqual(tu.cbc_transform(cipher, dec_key, dec_tables, iv, True), plain)

    def test_synthetic_archive_via_exe_extraction(self) -> None:
        dec_tables, dec_blob, enc_tables, enc_key = _whitebox_pair()
        iv_fixed = bytes(range(16))
        archive = _build_archive(dec_tables, dec_blob, enc_tables, enc_key, iv_fixed=iv_fixed)
        va = 0x140001000
        rdata = bytearray(0x7400)
        tables_blob = _pack_tables(dec_tables)
        rdata[0x100 : 0x100 + len(tables_blob)] = tables_blob
        blob_off = 0x6000
        rdata[blob_off : blob_off + len(dec_blob)] = dec_blob
        iv_off = 0x7200
        rdata[iv_off : iv_off + 16] = iv_fixed
        rec_off = 0x7250
        struct.pack_into(
            "<QQQ",
            rdata,
            rec_off,
            (0x10000001 << 32) | (2 << 24),
            va + blob_off,
            tu.KEY_BLOB_SIZE,
        )
        pe = _build_pe(bytes(rdata), image_base=0x140000000, rdata_rva=0x1000)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / "game_scarlett_master.exe"
            exe.write_bytes(pe)
            arc = root / "synthetic.rpf"
            arc.write_bytes(archive)
            kr = tu.keyring_from_exe(exe)
            self.assertIn(0x10000001, kr.keys)
            src = tu.FileSource(arc)
            try:
                header, entries, chunks = tu.archive_at(src, 0, src.size, kr)
            finally:
                src.close()
            self.assertEqual(header.entries, 2)
            self.assertEqual(entries[0].name, 0x1122334455667788)
            self.assertEqual((entries[0].offset, entries[0].stored, entries[0].size, entries[0].ty), (0x1000, 0x100, 0x100, 5))
            self.assertEqual(entries[1].hash32, 0xCAFEBABE)
            self.assertEqual(entries[1].digest, 0x2222222222222222)
            self.assertEqual([c.chunk_id for c in chunks], [1, 9])
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = tu.main(["--exe", str(exe), "--json", str(arc)])
            self.assertEqual(rc, 0)
            data = json.loads(out.getvalue())
            self.assertEqual(data["entries"], 2)
            self.assertEqual(data["parse_errors"], 0)

    def test_synthetic_archive_via_data_dir(self) -> None:
        dec_tables, dec_blob, enc_tables, enc_key = _whitebox_pair()
        iv_fixed = bytes(range(16))
        archive = _build_archive(dec_tables, dec_blob, enc_tables, enc_key, iv_fixed=iv_fixed)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir = root / "data"
            (data_dir / "keys").mkdir(parents=True)
            (data_dir / "tables.bin").write_bytes(_pack_tables(dec_tables))
            (data_dir / "keys" / "10000001.bin").write_bytes(dec_blob)
            (data_dir / "ivs.txt").write_text(f"4 {iv_fixed.hex()}\n")
            arc = root / "synthetic.rpf"
            arc.write_bytes(archive.ljust(0x1300, b"\0"))
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = tu.main(["--data-dir", str(data_dir), "--json", str(arc)])
            self.assertEqual(rc, 0)
            data = json.loads(out.getvalue())
            self.assertEqual(data["entries"], 2)
            self.assertEqual(data["type_counts"], {"5": 1})
            self.assertEqual(data["out_of_bounds_entries"], 0)
            list_out = io.StringIO()
            with contextlib.redirect_stdout(list_out):
                rc_list = tu.main(["--data-dir", str(data_dir), "--list", str(arc)])
            self.assertEqual(rc_list, 0)
            self.assertIn("1122334455667788", list_out.getvalue())


if __name__ == "__main__":
    unittest.main()
