"""Publish complete analysis runs in isolated folders."""

import hashlib
import json
import platform
import tempfile
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4

from .columns import column_dictionary, rating_channels


def save_run(source, output_dir, prefix, results, analysis):
    """Write all tables and a provenance manifest before publishing the folder."""
    root = Path(output_dir)
    root.mkdir(parents=True, exist_ok=True)
    prefix = prefix or Path(source).stem
    if not prefix or prefix in (".", "..") or "/" in prefix or "\\" in prefix:
        raise ValueError("output_prefix must be a filename prefix")
    created = datetime.now(timezone.utc)
    name = f"{prefix}_{created:%Y%m%dT%H%M%S}_{uuid4().hex}"
    digest = hashlib.sha256()
    with Path(source).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    with tempfile.TemporaryDirectory(prefix=".resp_metrics-", dir=root) as temporary:
        staging = Path(temporary)
        files, exported = [], {}
        for number, tables in results.items():
            for kind, table in tables.items():
                if table is not None:
                    label = "metrics" if kind == "ventilatory" else kind
                    filename = f"{prefix}_{label}_block{number}.csv"
                    table.to_csv(staging / filename, index=False)
                    files.append(filename)
                    exported.setdefault(label, {}).update(dict.fromkeys(table.columns))
        ratings = rating_channels(analysis.get("parameters", {}))
        column_dictionary(exported, ratings).to_csv(
            staging / "columns.csv", index=False
        )
        files.append("columns.csv")
        manifest = dict(
            schema_version=1,
            created_utc=created.isoformat(),
            source_sha256=digest.hexdigest(),
            analysis=analysis,
            versions={
                package: version(package)
                for package in ("resp_metrics", "labchart_parser", "numpy", "pandas")
            },
            python=platform.python_version(),
            files=files,
        )
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        destination = root / name
        staging.rename(destination)
    return destination
