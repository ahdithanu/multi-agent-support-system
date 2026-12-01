"""Repair smart-quoted LLM JSON output and write validated files.

ChatGPT emits typographic quotes that json.load rejects. This normalizes them,
parses, and writes canonical JSON. Fails loudly rather than writing bad data.
"""
import json, pathlib, sys

SUBS = {"\u201c": '"', "\u201d": '"', "\u2018": "'", "\u2019": "'",
        "\u2013": "-", "\u2014": "-", "\u00a0": " "}

def main(src, dest):
    raw = pathlib.Path(src).read_text(encoding="utf-8")
    for bad, good in SUBS.items():
        raw = raw.replace(bad, good)
    data = json.loads(raw)
    out = pathlib.Path(dest)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"OK {dest}  n={len(data)}")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
