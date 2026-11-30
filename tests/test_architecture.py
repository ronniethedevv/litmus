"""CLAUDE.md rule 7: only litmus/chain imports bittensor; the core runs without a chain."""

import ast
from pathlib import Path


def test_only_chain_package_imports_bittensor() -> None:
    offenders = []
    for path in Path("litmus").rglob("*.py"):
        if path.parts[1] == "chain":
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            if any(n == "bittensor" or n.startswith("bittensor.") for n in names):
                offenders.append(str(path))
    assert offenders == []
