"""Export the current manifest's review notes from one consistent DB snapshot."""
from __future__ import annotations

import csv
import html
import json
import re
import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from . import paths
from .db import get_db
from .export import _csv_safe


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return json.dumps(value, ensure_ascii=False)


def collect_review_notes() -> list[dict]:
    db = get_db()
    with db.transaction():
        rows = db.query(
            "SELECT s.sample_id,s.building_name,r.status_reason,r.items_json,"
            "r.updated_at,r.review_stage,v.model_response_json "
            "FROM sample s LEFT JOIN review_revision r USING(sample_id) "
            "LEFT JOIN response_version v ON v.version_id=("
            "SELECT MAX(version_id) FROM response_version WHERE sample_id=s.sample_id) "
            "WHERE s.in_manifest=1"
        )
    rows.sort(key=lambda row: [int(part) if part.isdigit() else part
                              for part in re.split(r"(\d+)", row["sample_id"])])
    notes = []
    for serial, row in enumerate(rows, 1):
        reviewed = row["items_json"] is not None
        body = row["items_json"] if reviewed else row["model_response_json"]
        document = json.loads(body) if body else {}
        if not isinstance(document, dict):
            document = {}
        reason = _text(row["status_reason"])
        roi = _text(document.get("roi_notes"))
        issues = document.get("issues") or []
        issues = issues if isinstance(issues, list) else [issues]
        issues = list(dict.fromkeys(_text(issue) for issue in issues if _text(issue)))
        if not reason and not roi and not issues:
            continue
        notes.append({
            "serial": f"{serial:03d}",
            "sample_id": row["sample_id"],
            "building_name": row["building_name"] or "",
            "status_reason": reason,
            "roi_notes": roi,
            "issues": issues,
            "source": "人工复核记录" if reviewed else "自动识别记录（尚无人工复核）",
            "review_stage": row["review_stage"] or "unreviewed",
            "updated_at": row["updated_at"] or "",
        })
    return notes


def _markdown_text(value: str) -> str:
    text = html.escape(value)
    text = re.sub(r"([\\`*_{}\[\]<>#+.!|~-])", r"\\\1", text)
    return text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "  \n")


def export_review_notes() -> dict:
    notes = collect_review_notes()
    now = datetime.now().astimezone()
    export_id = f"review_notes_{now:%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}"
    paths.EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    destination = paths.EXPORTS_DIR / export_id
    md_name, csv_name = "复核随手记汇总.md", "复核随手记汇总.csv"
    # Publish both files together so an export never appears half complete.
    with tempfile.TemporaryDirectory(prefix=".review_notes_", dir=paths.EXPORTS_DIR) as temporary:
        directory = Path(temporary) / export_id
        directory.mkdir()
        lines = ["# 字典与复核随手记汇总", "", f"生成时间 {now:%Y-%m-%d %H:%M:%S %z}",
                 "", f"共 {len(notes)} 个样本有记录。", ""]
        for note in notes:
            title = f"{note['serial']} · {note['sample_id']} · {note['building_name']}"
            lines += [f"## {_markdown_text(title)}", ""]
            for key, label in (("status_reason", "随手记"), ("roi_notes", "界面备注")):
                if note[key]:
                    lines += [f"**{label}**", "", _markdown_text(note[key]), ""]
            if note["issues"]:
                lines += ["**问题记录**", ""]
                lines += [f"- {_markdown_text(issue)}" for issue in note["issues"]]
                lines += [""]
            lines += [f"资料来源 {_markdown_text(note['source'])}", ""]
        (directory / md_name).write_text("\n".join(lines), encoding="utf-8")
        with (directory / csv_name).open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(["序号", "样本编号", "建筑名称", "随手记", "界面备注", "问题记录", "资料来源", "更新时间"])
            for note in notes:
                writer.writerow([_csv_safe(value) for value in (
                    note["serial"], note["sample_id"], note["building_name"],
                    note["status_reason"], note["roi_notes"], "\n".join(note["issues"]),
                    note["source"], note["updated_at"],
                )])
        directory.rename(destination)
    return {"count": len(notes), "dir": str(destination.resolve()),
            "files": [str((destination / name).resolve()) for name in (md_name, csv_name)]}
