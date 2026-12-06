import re
import subprocess
import sys
from pathlib import Path


def test_lifecycle_walkthrough_blocks_reuse_without_claiming_erasure() -> None:
    guide = Path(__file__).resolve().parents[1] / "docs" / "content-lifecycle.md"
    (example,) = re.findall(r"```python\n(.*?)\n```", guide.read_text(), flags=re.DOTALL)
    result = subprocess.run(
        [sys.executable, "-"],
        input=example,
        text=True,
        capture_output=True,
        timeout=15,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == (
        "Recall blocked; audit, archive, export, and caller buffer retained."
    )
