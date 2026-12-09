"""向量两段式文件队列（t-20261208-227903）：A 识别落 embedded-*.jsonl，B 写库移 written/failed。

目录：DATA_DIR/vector_queue/
  embedded-<YYYYMMDD>.jsonl  A 产出，每行 {"id","vector","kind","name"}（尚未写库）
  written-<YYYYMMDD>.jsonl  B 成功移入（point id=uuid5("mem.entity", id)，重复写幂等覆盖）
  failed-<YYYYMMDD>.jsonl    B 失败移入（{"id","vector","kind","name","error"}，下一轮 B 再取重试）

口径：
- 不建表、不碰 DB 膨胀；单槽 concurrency=1，无文件锁需求。
- 「移」= 从 embedded/failed 文件删行 + 追加 written 文件；崩溃在 upsert 与移行之间
  也无妨：B 幂等（同 id 覆盖同一点），written 里已有 id 直接跳过。
- 坏行（JSON 解码失败）不炸队列，read 时丢弃。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

PREFIX_EMBEDDED = "embedded-"
PREFIX_WRITTEN = "written-"
PREFIX_FAILED = "failed-"


def queue_dir(data_dir: Path | str) -> Path:
    d = Path(data_dir) / "vector_queue"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _today() -> str:
    return datetime.now().strftime("%Y%m%d")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not path.exists():
        return out
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue  # 坏行不炸队列
            if isinstance(rec, dict):
                out.append(rec)
    return out


def _write_jsonl(path: Path, recs: Iterable[dict[str, Any]]) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for rec in recs:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _paths(data_dir: Path | str, prefix: str) -> list[Path]:
    return sorted(queue_dir(data_dir).glob(prefix + "*.jsonl"))


def embedded_paths(data_dir: Path | str) -> list[Path]:
    return _paths(data_dir, PREFIX_EMBEDDED)


def written_paths(data_dir: Path | str) -> list[Path]:
    return _paths(data_dir, PREFIX_WRITTEN)


def failed_paths(data_dir: Path | str) -> list[Path]:
    return _paths(data_dir, PREFIX_FAILED)


def read_embedded(data_dir: Path | str) -> list[dict[str, Any]]:
    """A 产出的全部未写库行（跨日期文件，按文件名升序）。"""
    out: list[dict[str, Any]] = []
    for p in embedded_paths(data_dir):
        out.extend(_read_jsonl(p))
    return out


def read_written_ids(data_dir: Path | str) -> set[str]:
    """written 里出现过的 id：幂等对账，已写过的 B 不再重复处理。"""
    ids: set[str] = set()
    for p in written_paths(data_dir):
        for rec in _read_jsonl(p):
            ids.add(str(rec.get("id")))
    return ids


def read_failed(data_dir: Path | str) -> list[dict[str, Any]]:
    """failed 里的行（带 vector，下一轮 B 可直接重试）。"""
    out: list[dict[str, Any]] = []
    for p in failed_paths(data_dir):
        out.extend(_read_jsonl(p))
    return out


def append_embedded(data_dir: Path | str, recs: Iterable[dict[str, Any]]) -> Path:
    """A 追加产出（逐条落盘，崩了不丢已识别的）。"""
    path = queue_dir(data_dir) / f"embedded-{_today()}.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        for rec in recs:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def append_written(data_dir: Path | str, recs: Iterable[dict[str, Any]]) -> Path:
    path = queue_dir(data_dir) / f"written-{_today()}.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        for rec in recs:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def append_failed(data_dir: Path | str, recs: Iterable[dict[str, Any]]) -> Path:
    path = queue_dir(data_dir) / f"failed-{_today()}.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        for rec in recs:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return path


def drop_ids(data_dir: Path | str, paths: Iterable[Path], ids: Iterable[str]) -> None:
    """把 paths 里 id ∈ ids 的行删掉（原地重写；空 ids / 文件不存在则不动）。"""
    ids = set(ids)
    if not ids:
        return
    for p in paths:
        if not p.exists():
            continue
        kept = [rec for rec in _read_jsonl(p) if str(rec.get("id")) not in ids]
        if len(kept) != len(_read_jsonl(p)):
            _write_jsonl(p, kept)


def counts(data_dir: Path | str) -> dict[str, int]:
    """stats 三数对账：embedded=待写库行数，written=已写库，failed=失败待重试。"""
    embedded = sum(len(_read_jsonl(p)) for p in embedded_paths(data_dir))
    written = sum(len(_read_jsonl(p)) for p in written_paths(data_dir))
    failed = sum(len(_read_jsonl(p)) for p in failed_paths(data_dir))
    return {"embedded": embedded, "written": written, "failed": failed}
