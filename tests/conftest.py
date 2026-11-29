"""pytest 会话级隔离（WO-F3，2026-11-28）。

问题：`tests/test_rules.py` 自己在 import 前设 `MEM_RULES_PATH`，但整套一起跑时，
排在它前面的测试文件先 `import app.service → app.rules`，路径在 import 时已经定死，
于是 test_rules 把 `cloud/u/a.md`、`cloud/u/b.md` 这类假规则**写进了生产 rules.jsonl**
（2026-11-29 00:10 实测生产文件末尾 18 行测试数据）。

conftest 在所有测试模块 import 之前执行，所以语料路径必须在这里统一指到临时目录。
同时给规则层灌一条种子规则，让「规则置顶」这类契约测试跑确定性数据，不依赖生产语料。
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import tempfile
import time

_TMP = pathlib.Path(tempfile.mkdtemp(prefix="dsh-tests-"))
_DATA = _TMP / "data"

for _key, _val in {
    "MEM_DATA_DIR": _DATA,
    "MEM_ISSUES_DIR": _DATA / "issues",
    "MEM_RULES_PATH": _DATA / "audit" / "rules.jsonl",
    "MEM_OBS_PATH": _DATA / "audit" / "observations.jsonl",
    "MEM_ACTIONS_DIR": _DATA / "actions",
    "MEM_AUDIT_DIR": _DATA / "audit",
    "MEM_CURATOR_DIR": _DATA / "curator",
    "MEM_SESSIONS_DIR": _DATA / "sessions",
    "MEM_TOPICS": _DATA / "topics",
}.items():
    os.environ.setdefault(_key, str(_val))

# 测试期间不要往宿主日志里灌噪音
os.environ.setdefault("JSONL_READ_LOG", "0")

_SEED = {
    "ts": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime()),
    # 规则正文在 mem.doc 里，doc_get 类契约测试要能读到 body，所以借用一条真实存在的文档路径
    "path": "cloud/owner/20261121-b0ce3bfd.md",
    "uid": "owner",
    "kind": "rule",
    "title": "（测试种子）TABLE_REUSE_FIRST 建表先盘点",
    "summary": "TABLE_REUSE_FIRST：建表前先查已有表和字段，能复用不新建。",
    "priority": 100,
    "pinned": True,
    "mandatory": False,
    "project": "zhishu-memory",
    "topics": ["TABLE_REUSE_FIRST", "建表"],
    "approved": True,
    "source": "tests/conftest.py",
    "anchor": "",
    "by": "test-seed",
    "deleted": False,
}


def pytest_configure(config):
    (_DATA / "audit").mkdir(parents=True, exist_ok=True)
    path = pathlib.Path(os.environ["MEM_RULES_PATH"])
    if not path.exists():
        path.write_text(json.dumps(_SEED, ensure_ascii=False) + "\n", encoding="utf-8")


def pytest_unconfigure(config):
    shutil.rmtree(_TMP, ignore_errors=True)
