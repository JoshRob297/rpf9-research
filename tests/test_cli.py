"""Tests for the unified rpf9 CLI package (synthetic fixtures only)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from rpf9_tools import __version__, cli  # noqa: E402


def _build_synthetic_rpf9(xml_payload: bytes) -> bytes:
    """Build a minimal valid RPF9 binary buffer with one zlib-compressed XML stream."""
    toc_end = 0x50  # 64-byte header + 16-byte encrypted/placeholder TOC
    toc_subtable = 0x40
    trailer_len = 16
    words = [
        0x52504639,  # magic "9FPR" LE
        toc_end,     # w04: toc_end_offset
        toc_subtable,  # w08: toc_subtable_offset
        trailer_len, # w0c: trailer_length
        0x11223344,  # w10: archive_id_lo
        0x55667788,  # w14: archive_id_hi
        0x00047A00,  # w18: format constant
        0x00000150,  # w1c: format constant
        0x00010003,  # w20: flags_or_version_u32
        1,           # w24: entry_count_candidate
        1,           # w28: build_or_key_tag
        0x00090F01,  # w2c: subtable stride flag
        16,          # w30: block_alignment
        0,           # w34
        0,           # w38
        0,           # w3c
    ]
    header = struct.pack("<16I", *words)
    toc = bytes(range(16))
    compressed = zlib.compress(xml_payload, level=9)
    assert compressed.startswith(b"\x78\xda")
    trailer = b"\xa5" * trailer_len
    return header + toc + compressed + trailer


class TestCliMeta(unittest.TestCase):
    def test_help_lists_all_subcommands(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["--help"])
        self.assertEqual(ctx.exception.code, 0)
        out = buf.getvalue()
        for cmd in ("inspect", "resolve", "index", "merge", "names", "toc"):
            self.assertIn(cmd, out)
        self.assertIn("--version", out)

    def test_version_flag(self) -> None:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertEqual(buf.getvalue().strip(), f"rpf9 {__version__}")

    def test_no_args_returns_2(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = cli.main([])
        self.assertEqual(code, 2)
        self.assertIn("usage: rpf9", err.getvalue())

    def test_unknown_subcommand_exits_2(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit) as ctx:
                cli.main(["not-a-command"])
        self.assertEqual(ctx.exception.code, 2)

    def test_subcommand_help_forwards_to_tool_parser(self) -> None:
        expected_flags = {
            "inspect": "--payload",
            "resolve": "--verify",
            "index": "--keep-db",
            "merge": "--source",
            "names": "--validate",
            "toc": "--exe",
        }
        for cmd, flag in expected_flags.items():
            with self.subTest(cmd=cmd):
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    with self.assertRaises(SystemExit) as ctx:
                        cli.main([cmd, "--help"])
                self.assertEqual(ctx.exception.code, 0)
                self.assertIn(flag, buf.getvalue())

    def test_module_invocation_via_subprocess(self) -> None:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(SRC)
        proc = subprocess.run(
            [sys.executable, "-m", "rpf9_tools.cli", "--version"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(proc.stdout.strip(), f"rpf9 {__version__}")

    def test_installed_wheel_runs_outside_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source"
            source.mkdir()
            for name in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copy2(ROOT / name, source / name)
            shutil.copytree(ROOT / "src", source / "src")
            shutil.copytree(ROOT / "tools", source / "tools")

            wheel_dir = root / "wheels"
            wheel_dir.mkdir()
            build_cmd = [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--wheel-dir",
                str(wheel_dir),
                str(source),
            ]
            build = subprocess.run(
                build_cmd[:4] + ["--no-build-isolation"] + build_cmd[4:],
                capture_output=True,
                text=True,
                check=False,
            )
            if build.returncode != 0 and "setuptools" in build.stderr:
                build = subprocess.run(
                    build_cmd,
                    capture_output=True,
                    text=True,
                    check=False,
                )
            self.assertEqual(build.returncode, 0, build.stderr)
            wheels = list(wheel_dir.glob("rpf9_tools-*.whl"))
            self.assertEqual(len(wheels), 1, build.stdout + build.stderr)
            import zipfile

            with zipfile.ZipFile(wheels[0]) as zf:
                names = zf.namelist()
            self.assertIn("rpf9_tools/_tools/__init__.py", names)
            self.assertIn("rpf9_tools/_tools/rpf9.py", names)

            site = root / "site"
            install = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "install",
                    "--no-deps",
                    "--target",
                    str(site),
                    str(wheels[0]),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(install.returncode, 0, install.stderr)

            env = os.environ.copy()
            env["PYTHONPATH"] = str(site)
            env.pop("RPF9_TOOLS_DIR", None)
            outside = root / "outside"
            outside.mkdir()
            for cmd, flag in (
                ("inspect", "--payload"),
                ("resolve", "--verify"),
                ("index", "--keep-db"),
                ("merge", "--source"),
                ("names", "--validate"),
                ("toc", "--exe"),
            ):
                with self.subTest(cmd=cmd):
                    proc = subprocess.run(
                        [sys.executable, "-m", "rpf9_tools.cli", cmd, "--help"],
                        cwd=outside,
                        env=env,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(proc.returncode, 0, proc.stderr)
                    self.assertIn(flag, proc.stdout)


class TestCliDispatchSynthetic(unittest.TestCase):
    def test_inspect_and_names_on_synthetic_rpf9(self) -> None:
        xml = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b"<CDataFileMgr__ContentDef>"
            b"<id>synthetic_mount_unit</id>"
            b"<filename>common:/synthetic/item.meta</filename>"
            b"</CDataFileMgr__ContentDef>"
        )
        data = _build_synthetic_rpf9(xml)
        with tempfile.TemporaryDirectory() as tmp:
            sample = Path(tmp) / "synthetic.full.bin"
            sample.write_bytes(data)

            inspect_out = io.StringIO()
            with contextlib.redirect_stdout(inspect_out):
                code = cli.main(["inspect", str(sample), "--json", "--payload"])
            self.assertEqual(code, 0)
            inspect_report = json.loads(inspect_out.getvalue())
            self.assertEqual(inspect_report["header"]["magic_hex"], "0x52504639")
            self.assertEqual(inspect_report["payload"]["zlib_stream_count"], 1)

            names_out = io.StringIO()
            with contextlib.redirect_stdout(names_out):
                code = cli.main(["names", str(sample), "--json"])
            self.assertEqual(code, 0)
            names_report = json.loads(names_out.getvalue())
            self.assertEqual(names_report["summary"]["total_streams"], 1)
            self.assertEqual(names_report["summary"]["named_streams"], 1)
            stream = names_report["streams"][0]
            self.assertIn("common:/synthetic/item.meta", stream["full_paths"])
            self.assertIn("synthetic_mount_unit", stream["identifiers"])

    def test_index_and_merge_on_synthetic_slice(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            slices_dir = root / "slices"
            index_out = root / "index_out"
            merge_out = root / "merge_out"
            slices_dir.mkdir()

            slice_payload = {
                "streams": [
                    {
                        "offset": 16,
                        "compressed_bytes": 42,
                        "inflated_bytes": 84,
                        "stream_type": "xml",
                        "status": "named",
                        "full_paths": ["common:/synthetic/unit.xml"],
                        "identifiers": ["synthetic_unit"],
                    }
                ]
            }
            (slices_dir / "alpha__100.json").write_text(
                json.dumps(slice_payload), encoding="utf-8"
            )

            with contextlib.redirect_stdout(io.StringIO()):
                code_idx = cli.main(["index", str(slices_dir), str(index_out), "--quiet"])
            self.assertEqual(code_idx, 0)
            self.assertTrue((index_out / "streams.tsv").is_file())
            self.assertTrue((index_out / "paths.tsv").is_file())
            summary = json.loads((index_out / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["streams"], 1)
            self.assertEqual(summary["paths_unicos"], 1)
            paths_tsv = (index_out / "paths.tsv").read_text(encoding="utf-8")
            self.assertIn("common:/synthetic/unit.xml\talpha\t116", paths_tsv)

            with contextlib.redirect_stdout(io.StringIO()):
                code_merge = cli.main(["merge", str(slices_dir), str(merge_out)])
            self.assertEqual(code_merge, 0)
            self.assertTrue((merge_out / "index.tsv").is_file())
            self.assertTrue((merge_out / "report.json").is_file())
            merge_report = json.loads((merge_out / "report.json").read_text(encoding="utf-8"))
            self.assertEqual(merge_report["summary"]["paths"], 1)

    def test_resolve_on_synthetic_container(self) -> None:
        raw_payload = b"<SyntheticAsset>ok</SyntheticAsset>"
        compressed = zlib.compress(raw_payload, level=9)
        offset = 64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            idx_dir = root / "index"
            rpf_dir = root / "rpf"
            idx_dir.mkdir()
            rpf_dir.mkdir()

            container = rpf_dir / "alpha.rpf"
            container.write_bytes((b"\x00" * offset) + compressed)

            (idx_dir / "streams-000.tsv").write_text(
                "rpf\tabs_offset\toffset_hex\tcompressed\tinflated\ttype\tstatus\tn_paths\tn_ids\n"
                f"alpha\t{offset}\t0x{offset:x}\t{len(compressed)}\t{len(raw_payload)}\txml\tnamed\t1\t0\n",
                encoding="utf-8",
            )
            (idx_dir / "paths-000.tsv").write_text(
                "ruta\trpf\tabs_offset\n"
                f"common:/synthetic/unit.xml\talpha\t{offset}\n",
                encoding="utf-8",
            )

            info_out = io.StringIO()
            with contextlib.redirect_stdout(info_out):
                code_info = cli.main(
                    [
                        "resolve",
                        "--index-dir",
                        str(idx_dir),
                        "--rpf-dir",
                        str(rpf_dir),
                        "--info",
                        "common:/synthetic/unit.xml",
                    ]
                )
            self.assertEqual(code_info, 0)
            self.assertIn("size_check: ok", info_out.getvalue())

            out_file = root / "resolved.bin"
            with contextlib.redirect_stderr(io.StringIO()):
                code_out = cli.main(
                    [
                        "resolve",
                        "--index-dir",
                        str(idx_dir),
                        "--rpf-dir",
                        str(rpf_dir),
                        "--out",
                        str(out_file),
                        "common:/synthetic/unit.xml",
                    ]
                )
            self.assertEqual(code_out, 0)
            self.assertEqual(out_file.read_bytes(), raw_payload)


if __name__ == "__main__":
    unittest.main()
