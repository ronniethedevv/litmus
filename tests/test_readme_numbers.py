"""The README's headline numbers must match results/ (CLAUDE.md rule 3)."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[1]


def test_readme_numbers_match_results() -> None:
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "readme_numbers.py"), "--check"],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 0, r.stdout + r.stderr


def test_check_catches_a_drifted_number(tmp_path: Path) -> None:
    bad = (ROOT / "README.md").read_text().replace("| 23.8% |", "| 31.0% |", 1)
    assert "31.0%" in bad
    p = tmp_path / "README.md"
    p.write_text(bad)
    r = subprocess.run(
        [
            sys.executable,
            str(ROOT / "scripts" / "readme_numbers.py"),
            "--check",
            "--readme",
            str(p),
        ],
        capture_output=True,
        text=True,
    )
    assert r.returncode == 1
