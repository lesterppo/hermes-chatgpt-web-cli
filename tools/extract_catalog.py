#!/usr/bin/env python3
"""Extract chatgpt.com backend operation catalog from JS bundles.
Pattern: Request.safeGet|safePost|safePut|safePatch|safeDelete("/path", ...)
with base /backend-api. Also template-literal paths."""
import json, pathlib, re, sys
from collections import Counter

bundle_dir, out_path = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
METHODS = {"safeGet": "GET", "safePost": "POST", "safePut": "PUT",
           "safePatch": "PATCH", "safeDelete": "DELETE"}
ops = {}
for p in sorted(bundle_dir.glob("*.js")):
    s = p.read_text(errors="replace")
    for m in re.finditer(
            r'Request\.(safeGet|safePost|safePut|safePatch|safeDelete)'
            r'\(\s*["`]([^"`]+)["`]', s):
        method, path = METHODS[m.group(1)], m.group(2)
        if not path.startswith("/"):
            continue
        # normalize template interpolations to {param}
        path = re.sub(r"\$\{[^}]+\}", "{param}", path)
        full = "/backend-api" + path
        ops[(method, full)] = {
            "method": method, "path": full,
            "path_params": re.findall(r"\{([A-Za-z0-9_]+)\}", full),
        }
catalog = sorted(ops.values(), key=lambda e: (e["path"], e["method"]))
out_path.write_text(json.dumps({
    "source": "chatgpt.com JS bundles (Request.safe* client, base /backend-api)",
    "count": len(catalog), "operations": catalog}, indent=1))
print(len(catalog), "operations", Counter(e["method"] for e in catalog))
