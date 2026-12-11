"""Publish the workbench and the verified model artifacts."""
import hashlib
import json
from pathlib import Path
import shutil

site = Path("_site")
shutil.copytree("fraudguard/web", site, dirs_exist_ok=True)
index = site / "index.html"
page = index.read_text(encoding="utf-8")
page = page.replace("<body>", '<body data-public-demo="true">')
page = page.replace('href="/api/docs">Swagger', 'href="https://github.com/Danniel0663/FraudGuard#readme">Proyecto y API')
index.write_text(page, encoding="utf-8")
shutil.copyfile(Path(__file__).with_name("public-demo.js"), site / "public-demo.js")
release = Path("release")
manifest = json.loads((release / "benchmark.json").read_text(encoding="utf-8"))
selected = manifest["selected"]
if selected not in {"logistic", "xgboost"}:
    raise SystemExit(f"Unsupported model: {selected}")
artifact = release / f"{selected}.json"
if hashlib.sha256(artifact.read_bytes()).hexdigest() != manifest["artifacts"][selected]["sha256"]:
    raise SystemExit("Model release failed its integrity check.")
(site / release).mkdir(exist_ok=True)
for source in [release / "benchmark.json", artifact]:
    shutil.copyfile(source, site / source)
