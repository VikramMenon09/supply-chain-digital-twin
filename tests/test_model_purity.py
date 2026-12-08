"""backend/model.py is documented as pure ("no file or network access"). Inspect its source."""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

MODEL = Path(__file__).resolve().parent.parent / "backend" / "model.py"

# the only modules the model may import: language support, typing, and numpy
ALLOWED_TOP_LEVEL = {"__future__", "dataclasses", "typing", "numpy"}
# stdlib / third-party modules that do file, network, process or database I/O
IO_MODULES = {"os", "sys", "io", "pathlib", "shutil", "tempfile", "glob", "socket", "ssl", "http", "urllib",
              "httpx", "requests", "aiohttp", "sqlite3", "subprocess", "pickle", "json", "csv", "zipfile",
              "logging", "threading", "asyncio", "fastapi", "starlette", "scipy", "pandas", "rdata"}
IO_ATTRS = {"load", "save", "savez", "savez_compressed", "loadtxt", "savetxt", "genfromtxt", "fromfile",
            "tofile", "memmap", "read_text", "write_text", "read_bytes", "write_bytes", "urlopen"}
IO_NAMES = {"open", "print", "input", "exec", "eval", "__import__"}


@pytest.fixture(scope="module")
def tree() -> ast.Module:
    return ast.parse(MODEL.read_text(), filename=str(MODEL))


def imported_modules(tree):
    mods = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "model.py must not import sibling backend modules (db, ingest)"
            mods.append(node.module or "")
    return mods


def test_model_imports_only_numpy_and_language_support(tree):
    tops = {m.split(".")[0] for m in imported_modules(tree)}
    assert tops <= ALLOWED_TOP_LEVEL, f"unexpected imports: {sorted(tops - ALLOWED_TOP_LEVEL)}"
    assert "numpy" in tops


def test_model_imports_no_io_capable_module(tree):
    tops = {m.split(".")[0] for m in imported_modules(tree)}
    assert not (tops & IO_MODULES)


def test_model_has_no_function_level_imports(tree):
    # a lazy `import os` inside a function would slip past a top-of-file check
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        for inner in ast.walk(fn):
            assert not isinstance(inner, (ast.Import, ast.ImportFrom)), f"import inside {fn.name}()"


def test_model_makes_no_io_calls(tree):
    bad = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id in IO_NAMES:
                bad.append(f"{f.id}() at line {node.lineno}")
            if isinstance(f, ast.Attribute) and f.attr in IO_ATTRS:
                bad.append(f".{f.attr}() at line {node.lineno}")
    assert not bad, bad


def test_importing_model_in_a_clean_interpreter_loads_no_io_modules():
    """Runtime check: a fresh interpreter that only imports backend.model must not have pulled in
    sqlite3, httpx, or the other backend modules."""
    import subprocess
    import sys
    code = ("import sys; import backend.model; "
            "bad = [m for m in ('sqlite3','httpx','requests','backend.db','backend.ingest','backend.app') "
            "if m in sys.modules]; print(','.join(bad))")
    root = MODEL.parent.parent
    out = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == ""
