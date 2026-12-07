"""証拠ログ：取得した原データを改変せずに保存し、取得日時・URL・ハッシュ値を記録する。

data/raw/<取得元>/<取得日時>_<ファイル名> に原データを保存し、
data/raw/manifest.jsonl に1行ずつ記録を追記する。集計は常に原データから再現できるようにする。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


def sha256_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def store_raw(
    content: bytes,
    *,
    data_dir: Path,
    source_id: str,
    filename: str,
    url: str,
    params: Optional[dict] = None,
    licence: str = "",
    note: str = "",
) -> dict:
    retrieved_at = utc_stamp()
    safe = filename.replace("/", "_").replace(" ", "_")
    folder = Path(data_dir) / "raw" / source_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{retrieved_at.replace(':', '').replace('-', '')}_{safe}"
    path.write_bytes(content)
    record = {
        "retrieved_at": retrieved_at,
        "source_id": source_id,
        "url": url,
        "params": params or {},
        "file": str(path.relative_to(Path(data_dir))),
        "bytes": len(content),
        "sha256": sha256_bytes(content),
        "licence": licence,
        "note": note,
    }
    manifest = Path(data_dir) / "raw" / "manifest.jsonl"
    with open(manifest, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record
