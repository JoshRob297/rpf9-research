#!/usr/bin/env python3
"""Decrypt and parse the RPF9 table of contents using user-supplied key material.

The tool never ships keys, cipher tables or game files. It either reads the
cipher tables, key schedules and fixed IVs by shape from the user's own Xbox
Series ``game_scarlett_master.exe`` (``--exe``), or loads a user-provided
``tables.bin`` / ``keys/`` / ``ivs.txt`` directory (``--data-dir``).

Default output is aggregate structure only: counts, geometry and validation.
No names, paths, payloads or key bytes are printed.
"""

from __future__ import annotations

import argparse
import json
import os
import struct
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAGIC = b"9FPR"
HEADER_SIZE = 0x40
KEY_BLOB_SIZE = 0x10F4
TABLES_SIZE = 0x5000
MAGIC_DEC = 0x4E3B9B8E
MAGIC_ENC = 0x2718CE5D
MAX_TOC_SIZE = 1 << 28

COL_CIPHER = 0x286030A358A789FB
COL_LOC = 0x33F70DFAF2C50989
COL_LOC_RSC = 0xBA180AFB232D1B4B
COL_LOC_ALT = 0x4EAA16DD829995BC
COL_NAME = 0x73BCB72DCE74F11F
COL_HASH32 = 0xB7076B6245D35FB5
COL_CHUNKS = 0xE0C12D7A5D4884C5
COL_DIGEST = 0xB6F5BDB2C66DA2E9


def align_up(x: int, a: int) -> int:
    return x if a == 0 else ((x + a - 1) // a) * a


def is_permutations(buf: bytes, offset: int) -> bool:
    if offset < 0 or offset + 0x1000 > len(buf):
        return False
    for row in range(16):
        seen = 0
        base = offset + row * 256
        for b in buf[base : base + 256]:
            bit = 1 << b
            if seen & bit:
                return False
            seen |= bit
        if seen.bit_count() != 256:
            return False
    return True


@dataclass
class TableSet:
    inb: list[bytes]
    t: list[list[int]]


@dataclass
class Key:
    magic: int
    rk: list[int]
    fin: list[bytes]


@dataclass
class Keyring:
    keys: dict[int, Key] = field(default_factory=dict)
    dec_keys: list[tuple[int | None, Key]] = field(default_factory=list)
    dec_sets: list[TableSet] = field(default_factory=list)
    rdata: bytes | None = None
    rdata_va: int = 0
    ivs: dict[int, bytes] = field(default_factory=dict)
    dec_tables: TableSet | None = None
    dec_offset: int | None = None
    iv_cache: dict[int, bytes] = field(default_factory=dict)

    def add_key(self, key_id: int | None, blob: bytes) -> Key:
        if len(blob) != KEY_BLOB_SIZE:
            raise ValueError(f"key blob must be {KEY_BLOB_SIZE} bytes, got {len(blob)}")
        magic = struct.unpack_from("<I", blob, 0)[0]
        if magic not in (MAGIC_DEC, MAGIC_ENC):
            raise ValueError(f"unknown key blob magic 0x{magic:08x}")
        key = Key(
            magic=magic,
            rk=list(struct.unpack_from("<60I", blob, 4)),
            fin=[blob[244 + i * 256 : 244 + (i + 1) * 256] for i in range(16)],
        )
        if key_id is not None:
            self.keys.setdefault(key_id, key)
        if magic == MAGIC_DEC:
            self.dec_keys.append((key_id, key))
        return key

    def key_candidates(self, key_id: int) -> list[Key]:
        if key_id in self.keys:
            return [self.keys[key_id]]
        return [k for _, k in self.dec_keys]


def parse_tables(data: bytes) -> TableSet:
    if len(data) != TABLES_SIZE:
        raise ValueError(f"tables.bin must be {TABLES_SIZE} bytes, got {len(data)}")
    inb = [data[i * 256 : (i + 1) * 256] for i in range(16)]
    t = [
        list(struct.unpack_from("<256I", data, 0x1000 + i * 1024))
        for i in range(16)
    ]
    return TableSet(inb, t)


def block_crypt(data: bytes, key: Key, tables: TableSet, decrypt: bool) -> bytes:
    """Apply the RAGE 9 table-driven AES-256 block transform in either direction."""
    if len(data) != 16:
        raise ValueError("block must be 16 bytes")
    inb, t, rk, fin = tables.inb, tables.t, key.rk, key.fin
    s0 = (
        (inb[0][data[0]] << 24)
        | (inb[1][data[1]] << 16)
        | (inb[2][data[2]] << 8)
        | inb[3][data[3]]
    ) ^ rk[0]
    s1 = (
        (inb[4][data[4]] << 24)
        | (inb[5][data[5]] << 16)
        | (inb[6][data[6]] << 8)
        | inb[7][data[7]]
    ) ^ rk[1]
    s2 = (
        (inb[8][data[8]] << 24)
        | (inb[9][data[9]] << 16)
        | (inb[10][data[10]] << 8)
        | inb[11][data[11]]
    ) ^ rk[2]
    s3 = (
        (inb[12][data[12]] << 24)
        | (inb[13][data[13]] << 16)
        | (inb[14][data[14]] << 8)
        | inb[15][data[15]]
    ) ^ rk[3]
    k = 4
    if decrypt:
        for _ in range(13):
            n0 = (
                rk[k]
                ^ t[0][(s0 >> 24) & 0xFF]
                ^ t[13][(s3 >> 16) & 0xFF]
                ^ t[10][(s2 >> 8) & 0xFF]
                ^ t[7][s1 & 0xFF]
            )
            n1 = (
                rk[k + 1]
                ^ t[4][(s1 >> 24) & 0xFF]
                ^ t[1][(s0 >> 16) & 0xFF]
                ^ t[14][(s3 >> 8) & 0xFF]
                ^ t[11][s2 & 0xFF]
            )
            n2 = (
                rk[k + 2]
                ^ t[8][(s2 >> 24) & 0xFF]
                ^ t[5][(s1 >> 16) & 0xFF]
                ^ t[2][(s0 >> 8) & 0xFF]
                ^ t[15][s3 & 0xFF]
            )
            n3 = (
                rk[k + 3]
                ^ t[12][(s3 >> 24) & 0xFF]
                ^ t[9][(s2 >> 16) & 0xFF]
                ^ t[6][(s1 >> 8) & 0xFF]
                ^ t[3][s0 & 0xFF]
            )
            s0, s1, s2, s3 = n0, n1, n2, n3
            k += 4
        return bytes(
            (
                fin[0][(s0 >> 24) & 0xFF],
                fin[1][(s3 >> 16) & 0xFF],
                fin[2][(s2 >> 8) & 0xFF],
                fin[3][s1 & 0xFF],
                fin[4][(s1 >> 24) & 0xFF],
                fin[5][(s0 >> 16) & 0xFF],
                fin[6][(s3 >> 8) & 0xFF],
                fin[7][s2 & 0xFF],
                fin[8][(s2 >> 24) & 0xFF],
                fin[9][(s1 >> 16) & 0xFF],
                fin[10][(s0 >> 8) & 0xFF],
                fin[11][s3 & 0xFF],
                fin[12][(s3 >> 24) & 0xFF],
                fin[13][(s2 >> 16) & 0xFF],
                fin[14][(s1 >> 8) & 0xFF],
                fin[15][s0 & 0xFF],
            )
        )
    for _ in range(13):
        n0 = (
            rk[k]
            ^ t[0][(s0 >> 24) & 0xFF]
            ^ t[5][(s1 >> 16) & 0xFF]
            ^ t[10][(s2 >> 8) & 0xFF]
            ^ t[15][s3 & 0xFF]
        )
        n1 = (
            rk[k + 1]
            ^ t[4][(s1 >> 24) & 0xFF]
            ^ t[9][(s2 >> 16) & 0xFF]
            ^ t[14][(s3 >> 8) & 0xFF]
            ^ t[3][s0 & 0xFF]
        )
        n2 = (
            rk[k + 2]
            ^ t[8][(s2 >> 24) & 0xFF]
            ^ t[13][(s3 >> 16) & 0xFF]
            ^ t[2][(s0 >> 8) & 0xFF]
            ^ t[7][s1 & 0xFF]
        )
        n3 = (
            rk[k + 3]
            ^ t[12][(s3 >> 24) & 0xFF]
            ^ t[1][(s0 >> 16) & 0xFF]
            ^ t[6][(s1 >> 8) & 0xFF]
            ^ t[11][s2 & 0xFF]
        )
        s0, s1, s2, s3 = n0, n1, n2, n3
        k += 4
    return bytes(
        (
            fin[0][(s0 >> 24) & 0xFF],
            fin[1][(s1 >> 16) & 0xFF],
            fin[2][(s2 >> 8) & 0xFF],
            fin[3][s3 & 0xFF],
            fin[4][(s1 >> 24) & 0xFF],
            fin[5][(s2 >> 16) & 0xFF],
            fin[6][(s3 >> 8) & 0xFF],
            fin[7][s0 & 0xFF],
            fin[8][(s2 >> 24) & 0xFF],
            fin[9][(s3 >> 16) & 0xFF],
            fin[10][(s0 >> 8) & 0xFF],
            fin[11][s1 & 0xFF],
            fin[12][(s3 >> 24) & 0xFF],
            fin[13][(s0 >> 16) & 0xFF],
            fin[14][(s1 >> 8) & 0xFF],
            fin[15][s2 & 0xFF],
        )
    )


def cbc_transform(data: bytes, key: Key, tables: TableSet, iv: bytes, decrypt: bool) -> bytes:
    if len(data) % 16:
        raise ValueError("CBC data length must be a multiple of 16")
    if len(iv) != 16:
        raise ValueError("IV must be 16 bytes")
    out = bytearray()
    prev = iv
    for i in range(0, len(data), 16):
        block = data[i : i + 16]
        if decrypt:
            plain_int = int.from_bytes(block_crypt(block, key, tables, True), "big") ^ int.from_bytes(prev, "big")
            out.extend(plain_int.to_bytes(16, "big"))
            prev = block
        else:
            xored_int = int.from_bytes(block, "big") ^ int.from_bytes(prev, "big")
            enc = block_crypt(xored_int.to_bytes(16, "big"), key, tables, False)
            out.extend(enc)
            prev = enc
    return bytes(out)


def cbc_decrypt(data: bytes, key: Key, tables: TableSet, iv: bytes) -> bytes:
    return cbc_transform(data, key, tables, iv, True)


def load_pe_rdata(path: Path) -> tuple[int, bytes]:
    with path.open("rb") as f:
        head = f.read(0x1000)
        if len(head) < 0x100 or head[:2] != b"MZ":
            raise ValueError(f"not a PE executable: {path}")
        pe = struct.unpack_from("<I", head, 0x3C)[0]
        if pe + 0x100 > len(head):
            head += f.read(pe + 0x100 - len(head))
        if head[pe : pe + 4] != b"PE\0\0":
            raise ValueError(f"not a PE executable: {path}")
        sections = struct.unpack_from("<H", head, pe + 6)[0]
        opt_size = struct.unpack_from("<H", head, pe + 20)[0]
        image_base = struct.unpack_from("<Q", head, pe + 24 + 24)[0]
        for i in range(sections):
            s = pe + 24 + opt_size + i * 40
            if s + 40 > len(head):
                head += f.read(s + 40 - len(head))
            if head[s : s + 6] == b".rdata":
                vsize, va, rsize, raw = struct.unpack_from("<4I", head, s + 8)
                f.seek(raw)
                data = f.read(rsize)
                if len(data) != rsize:
                    raise ValueError("short .rdata read")
                if len(data) < vsize:
                    data += b"\0" * (vsize - len(data))
                return image_base + va, data
    raise ValueError("no .rdata section")


def keyring_from_exe(path: Path) -> Keyring:
    va, rd = load_pe_rdata(path)
    kr = Keyring(rdata=rd, rdata_va=va)
    for o in range(0, len(rd) - 24 + 1, 8):
        tag, blob_va, blen = struct.unpack_from("<QQQ", rd, o)
        if tag & 0xFFFFFF:
            continue
        key_id = (tag >> 32) & 0xFFFFFFFF
        flags = (tag >> 24) & 0xFF
        if flags != 2 or blen != KEY_BLOB_SIZE:
            continue
        bo = blob_va - va
        if bo < 0 or bo + KEY_BLOB_SIZE > len(rd):
            continue
        blob = rd[bo : bo + KEY_BLOB_SIZE]
        if struct.unpack_from("<I", blob, 0)[0] not in (MAGIC_DEC, MAGIC_ENC):
            continue
        kr.add_key(key_id, blob)
    if not kr.dec_keys:
        raise ValueError("no decrypting key blobs found in executable .rdata")
    o = 0
    while o + 0x1000 + 16 * 1024 <= len(rd):
        if is_permutations(rd, o):
            kr.dec_sets.append(
                TableSet(
                    [rd[o + i * 256 : o + (i + 1) * 256] for i in range(16)],
                    [
                        list(struct.unpack_from("<256I", rd, o + 0x1000 + i * 1024))
                        for i in range(16)
                    ],
                )
            )
            o += 0x1000
        else:
            o += 16
    if not kr.dec_sets:
        raise ValueError("no cipher tables found in executable .rdata")
    return kr


def keyring_from_data_dir(directory: Path) -> Keyring:
    tables_path = directory / "tables.bin"
    if not tables_path.is_file():
        raise ValueError(f"missing {tables_path}")
    kr = Keyring()
    kr.dec_tables = parse_tables(tables_path.read_bytes())
    kr.dec_sets = [kr.dec_tables]
    keys_dir = directory / "keys"
    if keys_dir.is_dir():
        for p in sorted(keys_dir.iterdir()):
            if not p.is_file():
                continue
            try:
                key_id = int(p.stem, 16)
            except ValueError:
                continue
            kr.add_key(key_id, p.read_bytes())
    keys_bin = directory / "keys.bin"
    if keys_bin.is_file():
        data = keys_bin.read_bytes()
        if len(data) % KEY_BLOB_SIZE:
            raise ValueError("keys.bin length is not a multiple of 0x10F4")
        for i in range(0, len(data), KEY_BLOB_SIZE):
            kr.add_key(None, data[i : i + KEY_BLOB_SIZE])
    if not kr.dec_keys:
        raise ValueError("no decrypting keys in --data-dir (keys/ or keys.bin)")
    ivs_path = directory / "ivs.txt"
    if ivs_path.is_file():
        for line in ivs_path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) != 2:
                raise ValueError(f"bad line in ivs.txt: {line!r}")
            ty = int(parts[0], 0)
            iv = bytes.fromhex(parts[1])
            if len(iv) != 16:
                raise ValueError(f"IV for type {ty} is not 16 bytes")
            kr.ivs[ty] = iv
    return kr


def plausible_chunk_dir(block: bytes) -> bool:
    if len(block) < 16:
        return False
    id0, id1 = struct.unpack_from("<H", block, 0)[0], struct.unpack_from("<H", block, 8)[0]
    off1 = struct.unpack_from("<I", block, 12)[0]
    return (
        1 <= id0 <= 32
        and 1 <= id1 <= 32
        and block[2:8] == b"\0" * 6
        and block[10:12] == b"\0\0"
        and 0 < off1 < 0x1000
        and off1 % 8 == 0
    )


def find_toc_key_iv(
    kr: Keyring, cipher_type: int, key_id: int, first_block: bytes
) -> tuple[Key, TableSet, bytes]:
    keys = kr.key_candidates(key_id)
    if not keys:
        raise ValueError(f"no decrypting key for id 0x{key_id:08x}")
    if kr.rdata is not None:
        if kr.dec_tables is not None and cipher_type in kr.iv_cache:
            return keys[0], kr.dec_tables, kr.iv_cache[cipher_type]
        sets = [kr.dec_tables] if kr.dec_tables is not None else kr.dec_sets
        for ts in sets:
            for key in keys:
                seed = block_crypt(first_block, key, ts, True)
                for o in range(0, len(kr.rdata) - 15, 16):
                    iv = kr.rdata[o : o + 16]
                    p = bytes(a ^ b for a, b in zip(seed, iv))
                    if plausible_chunk_dir(p):
                        kr.dec_tables = ts
                        kr.iv_cache[cipher_type] = iv
                        return key, ts, iv
        raise ValueError(f"could not locate key/IV for TOC cipher type {cipher_type}")
    if kr.dec_tables is None:
        raise ValueError("no cipher tables loaded")
    if cipher_type in kr.ivs:
        iv = kr.ivs[cipher_type]
    elif cipher_type in kr.iv_cache:
        iv = kr.iv_cache[cipher_type]
    else:
        raise ValueError(
            f"missing fixed IV for TOC cipher type {cipher_type} in ivs.txt"
        )
    for key in keys:
        p = cbc_decrypt(first_block, key, kr.dec_tables, iv)
        if plausible_chunk_dir(p):
            kr.iv_cache[cipher_type] = iv
            return key, kr.dec_tables, iv
    raise ValueError(f"no key decrypts TOC cipher type {cipher_type} to a chunk directory")


@dataclass
class Header:
    raw: bytes

    @property
    def toc_size(self) -> int:
        return struct.unpack_from("<I", self.raw, 4)[0]

    @property
    def toc_end(self) -> int:
        return struct.unpack_from("<I", self.raw, 8)[0]

    @property
    def archive_id(self) -> int:
        return struct.unpack_from("<Q", self.raw, 0x10)[0]

    @property
    def chunk_dir_len(self) -> int:
        return struct.unpack_from("<H", self.raw, 0x1A)[0]

    @property
    def chunk_data_len(self) -> int:
        return struct.unpack_from("<I", self.raw, 0x1C)[0]

    @property
    def columns(self) -> int:
        return struct.unpack_from("<H", self.raw, 0x20)[0]

    @property
    def trailer_columns(self) -> int:
        return struct.unpack_from("<H", self.raw, 0x22)[0]

    @property
    def entries(self) -> int:
        return struct.unpack_from("<I", self.raw, 0x24)[0]

    @property
    def index_width(self) -> int:
        return self.raw[0x2C]

    @property
    def flags(self) -> int:
        return self.raw[0x2D]

    @property
    def crypt(self) -> int:
        return self.raw[0x2E]

    @property
    def digest_len(self) -> int:
        return struct.unpack_from("<I", self.raw, 0x30)[0]

    def parse(self) -> None:
        if self.raw[:4] != MAGIC:
            raise ValueError("not an RPF9 archive (bad magic)")
        if self.raw[0x18] != 0:
            raise ValueError(f"unsupported platform byte 0x{self.raw[0x18]:02x}")
        if not (0x40 <= self.toc_size <= MAX_TOC_SIZE):
            raise ValueError(f"implausible TOC size 0x{self.toc_size:x}")
        if self.index_width not in (1, 2, 4):
            raise ValueError(f"unsupported index width {self.index_width}")
        if self.trailer_columns > self.columns:
            raise ValueError("trailer columns exceed columns")


@dataclass
class Entry:
    index: int
    name: int
    hash32: int | None
    ty: int | None
    offset: int
    stored: int
    size: int
    virt: int
    cipher: dict[str, Any] | None
    chunks: list[tuple[int, int, int, int]]
    chunk_fmt: int
    digest: int | None


@dataclass
class TocChunk:
    chunk_id: int
    data: bytes


def parse_toc_buffer(header: Header, buf: bytes) -> tuple[list[Entry], list[TocChunk]]:
    if len(buf) < header.toc_size:
        raise ValueError("TOC buffer shorter than header.toc_size")
    a_end = 0x40 + align_up(header.chunk_dir_len * 8, 16)
    b_start = a_end
    b_end = b_start + header.chunk_data_len
    desc = align_up(b_end, 16)
    ncol = header.columns
    ntr = header.trailer_columns
    count = header.entries
    w = header.index_width
    if header.flags & 1 == 0:
        raise ValueError("section alignment flag 0 is not supported")
    idx = align_up(desc + ncol * 24, w)
    data = align_up(idx + (ncol - ntr) * count * w, 8)
    tidx = align_up(header.toc_end, w)
    tdata = align_up(tidx + ntr * count * w, 8)
    if header.toc_end > len(buf) or desc + ncol * 24 > len(buf):
        raise ValueError("TOC sections out of range")
    if data > header.toc_end or tdata > len(buf):
        raise ValueError("TOC value sections out of range")

    chunk_dir = [
        (struct.unpack_from("<H", buf, 0x40 + i * 8)[0], struct.unpack_from("<I", buf, 0x40 + i * 8 + 4)[0])
        for i in range(header.chunk_dir_len)
    ]
    chunks: list[TocChunk] = []
    for i, (cid, off) in enumerate(chunk_dir):
        ends = [o for _, o in chunk_dir if o > off]
        end = min(ends) if ends else header.chunk_data_len
        start = b_start + off
        finish = b_start + min(end, header.chunk_data_len)
        if start <= finish <= len(buf):
            chunks.append(TocChunk(cid, buf[start:finish]))

    cols = [
        (
            struct.unpack_from("<Q", buf, desc + j * 24)[0],
            struct.unpack_from("<I", buf, desc + j * 24 + 8)[0],
            struct.unpack_from("<I", buf, desc + j * 24 + 12)[0],
            struct.unpack_from("<H", buf, desc + j * 24 + 16)[0],
        )
        for j in range(ncol)
    ]
    by_id = {c[0]: j for j, c in enumerate(cols)}

    def value_addr(e: int, j: int) -> int | None:
        if j < ncol - ntr:
            ib, vb, nc, jj = idx, data, ncol - ntr, j
        else:
            ib, vb, nc, jj = tidx, tdata, ntr, j - (ncol - ntr)
        o = ib + (e * nc + jj) * w
        if o + w > len(buf):
            return None
        if w == 1:
            i = buf[o]
        elif w == 2:
            i = struct.unpack_from("<H", buf, o)[0]
        else:
            i = struct.unpack_from("<I", buf, o)[0]
        null = (1 << (8 * w)) - 1
        if i == null:
            return None
        at = vb + cols[j][2] + i * cols[j][3]
        if at + cols[j][3] > len(buf):
            return None
        return at

    def get_col(e: int, col_id: int) -> int | None:
        j = by_id.get(col_id)
        return None if j is None else value_addr(e, j)

    def read_chunks(e: int, at: int, stride: int) -> tuple[list[tuple[int, int, int, int]], int]:
        rel = struct.unpack_from("<I", buf, at)[0]
        n = struct.unpack_from("<H", buf, at + 4)[0]
        fmt = buf[at + 7]
        table_at = at + rel
        if table_at + n * 8 > len(buf):
            raise ValueError(f"entry {e}: chunk table out of range")
        out: list[tuple[int, int, int, int]] = []
        for k in range(n):
            d = struct.unpack_from("<Q", buf, table_at + k * 8)[0]
            out.append(chunk_desc(d, fmt))
        return out, fmt

    entries: list[Entry] = []
    for e in range(count):
        name_at = get_col(e, COL_NAME)
        hash32_at = get_col(e, COL_HASH32)
        rsc_at = get_col(e, COL_LOC_RSC)
        loc_at = get_col(e, COL_LOC)
        alt_at = get_col(e, COL_LOC_ALT)
        cipher_at = get_col(e, COL_CIPHER)
        chunks_at = get_col(e, COL_CHUNKS)
        digest_at = get_col(e, COL_DIGEST)
        virt = 0
        if rsc_at is not None:
            u0 = struct.unpack_from("<I", buf, rsc_at)[0]
            u1 = struct.unpack_from("<I", buf, rsc_at + 4)[0]
            u2 = struct.unpack_from("<I", buf, rsc_at + 8)[0]
            u3 = struct.unpack_from("<I", buf, rsc_at + 12)[0]
            virt = u0 & 0x7FFFFFF0
            offset = u3 << 4
            stored = u2 << 4
            size = (u1 & 0xFFFFFFF0) + virt
            ty = buf[rsc_at + 0x10]
        elif loc_at is not None:
            w0 = struct.unpack_from("<Q", buf, loc_at)[0]
            w1 = struct.unpack_from("<Q", buf, loc_at + 8)[0]
            w2 = struct.unpack_from("<Q", buf, loc_at + 16)[0]
            offset = (w0 & 0xFFFFFFFFFF) << 4
            stored = (w1 & 0xFFFFFFFFFF) << 4
            size = w2 & 0xFFFFFFFFFFF
            ty = buf[loc_at + 5]
        elif alt_at is not None:
            u0 = struct.unpack_from("<I", buf, alt_at)[0]
            u1 = struct.unpack_from("<I", buf, alt_at + 4)[0]
            w1 = struct.unpack_from("<Q", buf, alt_at + 8)[0]
            offset = u1 << 4
            stored = u0 << 4
            size = w1 & 0xFFFFFFFFFFFF
            ty = buf[alt_at + 0xE]
        else:
            raise ValueError(f"entry {e} has no location column")
        cipher = None
        if cipher_at is not None:
            key_id = struct.unpack_from("<I", buf, cipher_at)[0]
            alg = struct.unpack_from("<H", buf, cipher_at + 4)[0]
            if alg != 0x11:
                raise ValueError(f"entry {e}: unsupported file cipher alg 0x{alg:x}")
            cipher = {
                "key_id": key_id,
                "alg": alg,
                "iv": buf[cipher_at + 6 : cipher_at + 22],
                "stripes": struct.unpack_from("<4Q", buf, cipher_at + 0x18),
            }
        chunks_list: list[tuple[int, int, int, int]] = []
        chunk_fmt = 0
        if chunks_at is not None:
            chunks_list, chunk_fmt = read_chunks(e, chunks_at, cols[by_id[COL_CHUNKS]][3])
        entries.append(
            Entry(
                index=e,
                name=struct.unpack_from("<Q", buf, name_at)[0] if name_at is not None else e,
                hash32=struct.unpack_from("<I", buf, hash32_at)[0] if hash32_at is not None else None,
                ty=ty if ty != 0xFF else None,
                offset=offset,
                stored=stored,
                size=size,
                virt=virt,
                cipher=cipher,
                chunks=chunks_list,
                chunk_fmt=chunk_fmt,
                digest=struct.unpack_from("<Q", buf, digest_at)[0] if digest_at is not None else None,
            )
        )
    return entries, chunks


def chunk_desc(d: int, fmt: int) -> tuple[int, int, int, int]:
    """Return (stored, pad, size, codec) for an 8-byte chunk descriptor."""
    lo = d & 0xFFFFFFFF
    hi = (d >> 32) & 0xFFFFFFFF
    top = (d >> 56) & 0xFF
    if fmt == 2:
        pad = (hi >> 26) & 0xF
        total = ((d >> 28) & 0xFFF_FFF0)
        stored = total - pad
        size = (lo & 0xFFFFFF) << 4
        codec = top >> 6
    elif fmt == 3:
        stored = 0x10000 - ((d >> 16) & 0xFFFF)
        pad = (d >> 16) & 0xF
        size = 0x10000 - (lo & 0xFFFF)
        codec = (top >> 4) & 3
    elif fmt == 4:
        pad = (hi >> 20) & 0xF
        total = ((d >> 24) & 0xFFFFFF0)
        stored = total - pad
        size = lo & 0xFFFFFFF
        codec = top & 3
    else:
        raise ValueError(f"unknown chunk table format {fmt}")
    return stored, pad, size, codec


def decrypt_toc(buf: bytes, header: Header, kr: Keyring) -> bytes:
    if header.crypt == 0:
        return buf
    crypt = header.crypt
    ty = crypt >> 1
    if crypt & 1 != 1:
        raise ValueError(f"unsupported TOC cipher mode {crypt}")
    key_ids = {4: 0x10000001, 3: 0x10000005, 1: 1}
    if ty not in key_ids:
        raise ValueError(f"unknown TOC cipher type {ty}")
    first_block = buf[0x40:0x50]
    first_key, tables, iv = find_toc_key_iv(kr, ty, key_ids[ty], first_block)
    a_end = 0x40 + align_up(header.chunk_dir_len * 8, 16)
    ab_end = a_end + header.chunk_data_len - header.digest_len
    end = header.toc_end
    if not (ab_end <= end <= len(buf)) or (ab_end - 0x40) % 16 != 0:
        raise ValueError("TOC spans out of range")
    out = bytearray(buf)
    out[0x40:ab_end] = cbc_decrypt(bytes(out[0x40:ab_end]), first_key, tables, iv)
    n = header.chunk_dir_len
    chunk1 = None
    for i in range(n):
        cid = struct.unpack_from("<H", out, 0x40 + i * 8)[0]
        if cid == 1:
            off = struct.unpack_from("<I", out, 0x40 + i * 8 + 4)[0]
            at = a_end + off
            if at + 22 > len(out):
                raise ValueError("TOC chunk 1 out of range")
            chunk1 = at
            break
    if chunk1 is not None:
        rest_id = struct.unpack_from("<I", out, chunk1)[0]
        alg = struct.unpack_from("<H", out, chunk1 + 4)[0]
        civ = bytes(out[chunk1 + 6 : chunk1 + 22])
        if alg != 0x10:
            raise ValueError(f"TOC chunk 1 alg 0x{alg:x} is not CBC")
        rest_keys = kr.key_candidates(rest_id)
        if not rest_keys:
            raise ValueError(f"no decrypting key for TOC chunk 1 id 0x{rest_id:08x}")
        if (end - ab_end) % 16 or (len(out) - end) % 16:
            raise ValueError("TOC rest is not whole blocks")
        # Normally the id resolves the key; for an id-less keys.bin, try each DEC key.
        last_err: Exception | None = None
        for rk in rest_keys:
            cand = bytearray(out)
            try:
                cand[ab_end:end] = cbc_decrypt(bytes(cand[ab_end:end]), rk, tables, civ)
                cand[end:] = cbc_decrypt(bytes(cand[end:]), rk, tables, civ)
                if len(rest_keys) == 1:
                    return bytes(cand)
                parse_toc_buffer(header, bytes(cand))
                return bytes(cand)
            except Exception as exc:  # try next key for id-less keyrings
                last_err = exc
                continue
        if last_err is not None:
            raise last_err
    return bytes(out)


def parse_archive_bytes(raw: bytes, kr: Keyring) -> tuple[Header, list[Entry], list[TocChunk]]:
    if len(raw) < HEADER_SIZE:
        raise ValueError("short archive header")
    header = Header(raw[:HEADER_SIZE])
    header.parse()
    size = header.toc_size
    if size > len(raw):
        raise ValueError(f"TOC size 0x{size:x} exceeds archive span")
    toc = raw[:size]
    toc = decrypt_toc(toc, header, kr)
    entries, chunks = parse_toc_buffer(header, toc)
    return header, entries, chunks


class FileSource:
    def __init__(self, path: Path):
        self.path = path
        self.fd = os.open(path, os.O_RDONLY)
        self.size = os.fstat(self.fd).st_size

    def close(self) -> None:
        os.close(self.fd)

    def read_at(self, off: int, length: int) -> bytes:
        if off < 0 or length < 0 or off + length > self.size:
            raise ValueError(f"read 0x{off:x}+0x{length:x} past file size 0x{self.size:x}")
        out = bytearray()
        while len(out) < length:
            chunk = os.pread(self.fd, length - len(out), off + len(out))
            if not chunk:
                raise ValueError("short read")
            out.extend(chunk)
        return bytes(out)


def archive_at(src: FileSource, base: int, length: int, kr: Keyring) -> tuple[Header, list[Entry], list[TocChunk]]:
    if base + HEADER_SIZE > src.size or length < HEADER_SIZE:
        raise ValueError("archive header out of range")
    hdr = src.read_at(base, HEADER_SIZE)
    header = Header(hdr)
    header.parse()
    size = header.toc_size
    if size > length or base + size > src.size:
        raise ValueError(f"TOC size 0x{size:x} exceeds archive span 0x{length:x}")
    toc = src.read_at(base, size)
    toc = decrypt_toc(toc, header, kr)
    entries, chunks = parse_toc_buffer(header, toc)
    return header, entries, chunks


@dataclass
class Summary:
    top_level: int = 0
    nested: int = 0
    entries: int = 0
    resources: int = 0
    location_entries: int = 0
    alt_entries: int = 0
    chunked_entries: int = 0
    encrypted_entries: int = 0
    nested_archive_entries: int = 0
    signature_chunks: int = 0
    parse_errors: int = 0
    out_of_bounds: int = 0
    overlapping: int = 0
    toc_bytes: int = 0
    columns_total: int = 0
    type_counts: dict[int, int] = field(default_factory=dict)


def summarize_archive(
    src: FileSource,
    base: int,
    length: int,
    kr: Keyring,
    stats: Summary,
    *,
    nested: bool,
    visited: set[tuple[int, int]],
    depth: int,
    max_depth: int,
    error_samples: list[str],
) -> None:
    if depth > max_depth:
        raise ValueError("nested archive depth limit exceeded")
    key = (id(src), base)
    if key in visited:
        return
    visited.add(key)
    try:
        header, entries, chunks = archive_at(src, base, length, kr)
    except Exception as exc:
        stats.parse_errors += 1
        if len(error_samples) < 10:
            error_samples.append(str(exc))
        return
    if nested:
        stats.nested += 1
    else:
        stats.top_level += 1
    stats.entries += len(entries)
    stats.toc_bytes += header.toc_size
    stats.columns_total += header.columns
    if any(c.chunk_id == 6 for c in chunks):
        stats.signature_chunks += 1
    spans: list[tuple[int, int]] = []
    for e in entries:
        stats.location_entries += 1
        if e.ty is not None:
            stats.type_counts[e.ty] = stats.type_counts.get(e.ty, 0) + 1
        if e.virt:
            stats.resources += 1
        if e.chunks:
            stats.chunked_entries += 1
        if e.cipher is not None:
            stats.encrypted_entries += 1
        if e.stored:
            spans.append((e.offset, e.offset + e.stored))
            if e.offset + e.stored > length:
                stats.out_of_bounds += 1
        is_nested = (
            e.cipher is None
            and not e.chunks
            and e.stored >= HEADER_SIZE
            and base + e.offset + 4 <= src.size
            and src.read_at(base + e.offset, 4) == MAGIC
        )
        if is_nested:
            stats.nested_archive_entries += 1
            summarize_archive(
                src,
                base + e.offset,
                e.stored,
                kr,
                stats,
                nested=True,
                visited=visited,
                depth=depth + 1,
                max_depth=max_depth,
                error_samples=error_samples,
            )
    spans.sort()
    for (_, prev_end), (start, _) in zip(spans, spans[1:]):
        if start < prev_end:
            stats.overlapping += 1


def emit_summary(stats: Summary, *, as_json: bool, error_samples: list[str]) -> None:
    data = {
        "top_level_archives": stats.top_level,
        "nested_archives": stats.nested,
        "total_archives": stats.top_level + stats.nested,
        "entries": stats.entries,
        "location_entries": stats.location_entries,
        "resource_entries": stats.resources,
        "chunked_entries": stats.chunked_entries,
        "encrypted_entries": stats.encrypted_entries,
        "nested_archive_entries": stats.nested_archive_entries,
        "signature_chunks": stats.signature_chunks,
        "parse_errors": stats.parse_errors,
        "out_of_bounds_entries": stats.out_of_bounds,
        "overlapping_entries": stats.overlapping,
        "toc_bytes_total": stats.toc_bytes,
        "columns_total": stats.columns_total,
        "type_counts": {str(k): v for k, v in sorted(stats.type_counts.items())},
    }
    if as_json:
        print(json.dumps(data, indent=2, sort_keys=True))
        return
    for k, v in data.items():
        if k == "type_counts":
            continue
        print(f"{k:<26}: {v}")
    if stats.type_counts and not as_json:
        print("type_counts              : " + ", ".join(f"{k}:{v}" for k, v in sorted(stats.type_counts.items())))
    for err in error_samples:
        print(f"error_sample             : {err}")


def list_entries(path: Path, kr: Keyring) -> int:
    src = FileSource(path)
    try:
        header, entries, _ = archive_at(src, 0, src.size, kr)
    finally:
        src.close()
    print(f"th_header_entries        : {header.entries}")
    print("idx\tname64\thash32\ttype\toffset\tstored\tsize\tchunks\tencrypted")
    for e in entries:
        print(
            f"{e.index}\t{e.name:016x}\t"
            f"{'' if e.hash32 is None else format(e.hash32, '08x')}\t"
            f"{'' if e.ty is None else e.ty}\t{e.offset:x}\t{e.stored}\t{e.size}\t"
            f"{len(e.chunks)}\t{int(e.cipher is not None)}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    src_group = parser.add_mutually_exclusive_group(required=True)
    src_group.add_argument("--exe", type=Path, help="user's own game_scarlett_master.exe")
    src_group.add_argument("--data-dir", type=Path, help="directory with tables.bin, keys/ or keys.bin, ivs.txt")
    parser.add_argument("targets", nargs="+", type=Path, help="RPF9 archive files or directories")
    parser.add_argument("--json", action="store_true", help="emit JSON aggregate")
    parser.add_argument("--list", action="store_true", help="list entry hashes/offsets for one archive")
    parser.add_argument("--max-depth", type=int, default=16)
    args = parser.parse_args(argv)

    try:
        if args.exe is not None:
            kr = keyring_from_exe(args.exe)
        else:
            kr = keyring_from_data_dir(args.data_dir)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.list:
        if len(args.targets) != 1 or not args.targets[0].is_file():
            print("Error: --list requires one archive file", file=sys.stderr)
            return 2
        try:
            return list_entries(args.targets[0], kr)
        except Exception as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

    files: list[Path] = []
    for target in args.targets:
        if target.is_dir():
            files.extend(sorted(p for p in target.rglob("*.rpf") if p.is_file()))
        elif target.is_file():
            files.append(target)
        else:
            print(f"Error: not found: {target}", file=sys.stderr)
            return 2

    stats = Summary()
    error_samples: list[str] = []
    for path in files:
        src = FileSource(path)
        try:
            visited: set[tuple[int, int]] = set()
            summarize_archive(
                src,
                0,
                src.size,
                kr,
                stats,
                nested=False,
                visited=visited,
                depth=0,
                max_depth=args.max_depth,
                error_samples=error_samples,
            )
        except Exception as exc:
            stats.parse_errors += 1
            if len(error_samples) < 10:
                error_samples.append(str(exc))
        finally:
            src.close()
    emit_summary(stats, as_json=args.json, error_samples=error_samples)
    return 0 if stats.parse_errors == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
