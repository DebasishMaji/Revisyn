# Runnable operator recipes

These are disposable, offline examples for the research alpha. From a checkout,
run `uv sync --locked --extra langgraph`, then execute a complete Python block
with `uv run --locked --extra langgraph python`. Every block owns its temporary
files and requires no source service or model. They are not repair scripts.

## Consume status without confusing failure classes

`status` exit 0 means structural checks passed; exit 3 emits a failed structural
report. Exit 1 is an operational error and exit 2 is invalid command arguments.
Parse JSON only for 0/3, and keep stderr separate. A healthy graph is not proof
that evidence is fresh, complete, or true in the external world.

```python
import json
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from revisyn import MemoryStore


def diagnose(path, *options):
    result = subprocess.run(
        [
            sys.executable, "-m", "revisyn", "status", str(path),
            "--namespace", "demo", *options,
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    if result.returncode in (0, 3):
        report = json.loads(result.stdout)
        assert report["healthy"] is (result.returncode == 0)
        assert not result.stderr
        return result.returncode, report
    if result.returncode in (1, 2):
        assert not result.stdout and result.stderr
        return result.returncode, None
    raise RuntimeError(f"Unexpected status exit: {result.returncode}")


with TemporaryDirectory() as directory:
    root = Path(directory)
    path = root / "memory.db"
    with MemoryStore(path, namespace="demo"):
        pass
    assert diagnose(path)[0] == 0
    missing = root / "missing.db"
    assert diagnose(missing) == (1, None)
    assert not missing.exists()
    assert diagnose(path, "--timeout", "0") == (2, None)

    # Deliberately corrupt only this disposable fixture, never a live store.
    with sqlite3.connect(path) as fixture:
        fixture.execute(
            "INSERT INTO events "
            "(namespace, memory_id, state, reason, recorded_at) "
            "VALUES ('demo', 'absent', 'retracted', 'synthetic', 'fixture')"
        )
    code, report = diagnose(path)
    assert code == 3 and "Foreign key check failed." in report["issues"]
    print("Observed distinct status exits: 0, 1, 2, 3.")
```

The foreign-key violation is an intentional fixture, not a way to diagnose or
repair real memory. Do not initialize a replacement store after an open error,
or turn an audit report into permission to reuse a plan. The namespace selects
report counts, not access control; structural checks cover the database. See
[operations](operations.md) for freshness and storage boundaries.
