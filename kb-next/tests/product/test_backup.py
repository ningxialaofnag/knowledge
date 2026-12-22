"""A-14：活动目录写入期间备份，恢复哈希与 SQLite 完整性都必须通过。"""

from __future__ import annotations

import json
import sqlite3
import subprocess
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKUP = ROOT / "scripts" / "backup.sh"
RESTORE = ROOT / "scripts" / "restore.sh"


def test_backup_while_writing_restores_consistently(tmp_path: Path):
    source = tmp_path / "product"
    (source / "logs").mkdir(parents=True)
    db_path = source / "langbot.db"
    con = sqlite3.connect(db_path)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE t (x INTEGER, note TEXT)")
    con.execute("INSERT INTO t VALUES (0, 'seed')")
    con.commit()
    con.close()
    (source / "logs" / "append.txt").write_text("start\n", encoding="utf-8")

    stop = threading.Event()
    ready = threading.Event()
    errors: list[BaseException] = []

    def writer():
        conn = None
        try:
            conn = sqlite3.connect(db_path, timeout=30)
            conn.execute("PRAGMA journal_mode=WAL")
            n = 0
            with (source / "logs" / "append.txt").open("a", encoding="utf-8") as handle:
                while not stop.is_set():
                    n += 1
                    conn.execute("INSERT INTO t VALUES (?, ?)", (n, "x" * 200))
                    conn.commit()
                    handle.write(f"line {n} " + "y" * 200 + "\n")
                    handle.flush()
                    if n == 1:
                        ready.set()
                    time.sleep(0.003)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            if conn is not None:
                conn.close()

    thread = threading.Thread(target=writer)
    thread.start()
    assert ready.wait(10), "写入线程没有启动"
    out_dir = tmp_path / "backups"
    try:
        result = subprocess.run(
            ["bash", str(BACKUP), "--source", str(source), "--out-dir", str(out_dir), "--label", "test"],
            capture_output=True, text=True, timeout=120,
        )
    finally:
        stop.set()
        thread.join(timeout=20)
    assert not errors, errors
    assert result.returncode == 0, result.stderr[-2000:]
    snaps = list(out_dir.iterdir())
    assert len(snaps) == 1, snaps
    snap = snaps[0]
    manifest = json.loads((snap / "manifest.json").read_text(encoding="utf-8"))
    names = [item["path"] for item in manifest["files"]]
    assert "langbot.db" in names
    assert manifest["archive_sha256"]

    target = tmp_path / "restored"
    restored = subprocess.run(
        ["bash", str(RESTORE), str(snap), str(target)],
        capture_output=True, text=True, timeout=120,
    )
    assert restored.returncode == 0, restored.stderr[-2000:]
    assert "RESTORE_OK" in restored.stdout
    assert "sqlite integrity ok" in restored.stdout
    assert "langbot.db-wal" not in names and "langbot.db-shm" not in names
