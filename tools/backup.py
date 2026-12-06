"""备份：dump mem / launcher 两个库到 backups/，保留 N 天。

用法：python tools/backup.py [--keep-days 14]
被 watchdog 每天调用一次，也可手动执行。
"""
from __future__ import annotations

import argparse
import datetime
import gzip
import os
import pathlib
import subprocess
import sys

_ROOT = pathlib.Path(__file__).resolve().parent.parent
ENV_FILE = pathlib.Path(r"D:\code\dsh-zhishu-memory\docker\.env")
CONTAINER = "zhishu-mem-pg"
OUT = _ROOT / "backups"


def _pw() -> str:
    try:
        for line in ENV_FILE.read_text(encoding="utf-8", errors="ignore").splitlines():
            if line.startswith("MEM_PG_PASSWORD="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def _docker() -> str:
    fixed = r"C:\Program Files\Docker\Docker\resources\bin\docker.exe"
    return fixed if os.path.exists(fixed) else "docker"


def dump(db: str, path: pathlib.Path) -> bool:
    env = dict(os.environ, PGPASSWORD=_pw())
    try:
        r = subprocess.run([_docker(), "exec", "-e", f"PGPASSWORD={_pw()}", CONTAINER,
                            "pg_dump", "-U", "postgres", "-d", db, "--no-owner", "--no-privileges"],
                           capture_output=True, env=env, timeout=900)
        if r.returncode != 0:
            print(f"[backup] {db} dump 失败：{r.stderr.decode('utf-8', 'replace')[:200]}")
            return False
        with gzip.open(path, "wb") as f:
            f.write(r.stdout)
        print(f"[backup] {db} -> {path.name} ({len(r.stdout)//1024} KiB)")
        return True
    except Exception as e:  # noqa: BLE001
        print(f"[backup] {db} 异常：{type(e).__name__}: {e}")
        return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep-days", type=int, default=14)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M")
    ok = dump("mem", OUT / f"mem-{stamp}.sql.gz")
    ok &= dump("launcher", OUT / f"launcher-{stamp}.sql.gz")
    # 清理过期
    cutoff = datetime.datetime.now() - datetime.timedelta(days=a.keep_days)
    for p in OUT.glob("*.sql.gz"):
        try:
            if datetime.datetime.fromtimestamp(p.stat().st_mtime) < cutoff:
                p.unlink()
                print(f"[backup] 清理过期 {p.name}")
        except OSError:
            pass
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
