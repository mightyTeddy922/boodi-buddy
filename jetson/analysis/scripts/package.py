"""Build a local, reviewable handoff. No model binaries, prompts, chat content or DB."""

import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from common import BASE, read

ALLOWED = {
    "config.json",
    "environment.json",
    "resources.json",
    "engine.json",
    "summary.json",
    "selection.json",
    "scores.json",
    "complete.json",
    "gpu.json",
    "limits.json",
}
CODE = [
    "*.sh",
    "*.md",
    "*.js",
    "*.yaml",
    "*.py",
    "*.csv",
    "*.png",
    "notebooks.json",
    "models/drive.json",
    "scripts/*.py",
    "tests/*.py",
    "inputs/benchmark.json",
    ".gitignore",
]


def build():
    path = BASE / "analysis-kit.zip"
    with ZipFile(path, "w", compression=ZIP_DEFLATED) as z:
        for pattern in CODE:
            for p in sorted(BASE.glob(pattern)):
                z.write(p, p.relative_to(BASE))
        for p in sorted((BASE / "results").rglob("*")):
            name = p.relative_to(BASE)
            if not p.is_file() or "development" in name.parts:
                continue
            if name.parts[1] == "llm":
                folder = p.parent
                if not (folder / "complete.json").exists():
                    continue
                if read(folder / "config.json")["task"] != "function":
                    continue
                if p.name == "rows.jsonl":
                    reduced = []
                    for line in p.read_text().splitlines():
                        row = json.loads(line)
                        text = row.pop("text", "")
                        row.setdefault(
                            "marker_in_text",
                            any(t in text for t in ["<start_function_call>", "<end_function_call>"]),
                        )
                        reduced.append(json.dumps(row, ensure_ascii=False))
                    z.writestr(str(name), "\n".join(reduced) + "\n")
                    continue
            if p.suffix in (".csv", ".png") or p.name in ALLOWED:
                if p.name not in ("events.csv", "raw.csv", "reports.csv"):
                    if p.suffix == ".csv":
                        z.writestr(str(name), p.read_bytes().replace(b"\r\n", b"\n"))
                    else:
                        z.write(p, name)
    with ZipFile(path) as z:
        assert z.testzip() is None
        print(path, len(z.namelist()), "files")


if __name__ == "__main__":
    build()
