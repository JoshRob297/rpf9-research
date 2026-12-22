"""Unified ``rpf9`` CLI delegating to the standalone scripts in ``tools/``."""

from __future__ import annotations

import argparse
import os
import sys
from importlib import resources
from pathlib import Path
from types import ModuleType
from typing import Sequence

from . import __version__

SUBCOMMANDS: tuple[tuple[str, str, str], ...] = (
    (
        "inspect",
        "rpf9.py",
        "Inspect RPF9 container header, TOC status, and readable payloads",
    ),
    (
        "resolve",
        "resolve_path.py",
        "Resolve manifest routes to asset bytes inside RPF9 containers",
    ),
    (
        "index",
        "index_full_sqlite.py",
        "Build consolidated TSV/JSON index from slice JSONs via SQLite",
    ),
    (
        "merge",
        "merge_index.py",
        "Merge heterogeneous name indexes and report conflicts",
    ),
    (
        "names",
        "name_recover.py",
        "Inflate RPF9 streams and recover resource names with provenance",
    ),
    (
        "toc",
        "toc_unlock.py",
        "Decrypt and parse an RPF9 TOC with key material read from the user's executable",
    ),
)

_COMMAND_MAP: dict[str, str] = {cmd: script for cmd, script, _ in SUBCOMMANDS}


def find_tools_dir() -> Path:
    """Locate the ``tools/`` directory containing the underlying scripts."""
    candidates: list[Path] = []
    env_dir = os.environ.get("RPF9_TOOLS_DIR")
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.append(Path(__file__).resolve().parents[2] / "tools")
    candidates.append(Path.cwd() / "tools")

    for candidate in candidates:
        if candidate.is_dir() and (candidate / "rpf9.py").is_file():
            return candidate
    raise FileNotFoundError(
        "Could not locate the 'tools/' directory; set RPF9_TOOLS_DIR or "
        "install a wheel that bundles rpf9_tools._tools."
    )


def _package_tool_resource(script_name: str):
    """Return the packaged ``rpf9_tools._tools`` resource, if available."""
    try:
        candidate = resources.files("rpf9_tools._tools").joinpath(script_name)
        if candidate.is_file():
            return candidate
    except (ModuleNotFoundError, FileNotFoundError):
        pass
    fallback = Path(__file__).resolve().parent / "_tools" / script_name
    if fallback.is_file():
        return fallback
    return None


def _read_tool_source(script_name: str) -> tuple[str, str]:
    """Read a tool script from an env override, the wheel resources, or ``tools/``."""
    env_dir = os.environ.get("RPF9_TOOLS_DIR")
    if env_dir:
        override = Path(env_dir) / script_name
        if override.is_file():
            return override.read_text(encoding="utf-8"), str(override)

    resource = _package_tool_resource(script_name)
    if resource is not None:
        return resource.read_text(encoding="utf-8"), str(resource)

    tools_dir = find_tools_dir()
    tool_path = tools_dir / script_name
    if not tool_path.is_file():
        raise FileNotFoundError(f"Tool script not found: {tool_path}")
    return tool_path.read_text(encoding="utf-8"), str(tool_path)


def load_tool_module(script_name: str) -> ModuleType:
    """Load a tool module without mutating ``sys.path``."""
    mod_name = f"rpf9_tools._tools.{Path(script_name).stem}"
    cached = sys.modules.get(mod_name)
    if cached is not None:
        return cached

    source, filename = _read_tool_source(script_name)
    module = ModuleType(mod_name)
    module.__file__ = filename
    module.__package__ = mod_name.rpartition(".")[0]
    sys.modules[mod_name] = module
    try:
        exec(compile(source, filename, "exec"), module.__dict__)
    except Exception:
        sys.modules.pop(mod_name, None)
        raise
    return module


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level ``rpf9`` argument parser."""
    parser = argparse.ArgumentParser(
        prog="rpf9",
        description=(
            "Unified CLI for RPF9 container inspection, path resolution, "
            "indexing, index merging, and name recovery."
        ),
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        metavar="COMMAND",
        title="subcommands",
        help="Tool subcommand to run",
    )
    for cmd, _script, summary in SUBCOMMANDS:
        subparsers.add_parser(cmd, help=summary, add_help=False)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the unified ``rpf9`` CLI."""
    argv_list = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()

    if not argv_list:
        parser.print_help(sys.stderr)
        return 2

    command = argv_list[0]
    script_name = _COMMAND_MAP.get(command)
    if script_name is not None:
        try:
            module = load_tool_module(script_name)
        except (FileNotFoundError, ImportError) as exc:
            print(f"rpf9: error: {exc}", file=sys.stderr)
            return 2

        rest = argv_list[1:]
        prev_argv0 = sys.argv[0]
        sys.argv[0] = f"rpf9 {command}"
        try:
            return int(module.main(rest))
        finally:
            sys.argv[0] = prev_argv0

    parser.parse_args(argv_list)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
