"""Test setup: load the pure modules without importing Home Assistant."""

from __future__ import annotations

from pathlib import Path
import sys
import types

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = ROOT / "custom_components" / "skidspar"
FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Register namespace packages so relative imports work without running
# custom_components/skidspar/__init__.py (which needs Home Assistant).
for name, path in (
    ("custom_components", ROOT / "custom_components"),
    ("custom_components.skidspar", PACKAGE_DIR),
):
    if name not in sys.modules:
        module = types.ModuleType(name)
        module.__path__ = [str(path)]
        sys.modules[name] = module


def load_fixture(name: str) -> str:
    """Return the text of a fixture file."""
    return (FIXTURES / name).read_text(encoding="utf-8")
