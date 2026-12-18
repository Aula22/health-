#!/usr/bin/env python3
"""Write data/review/contact-sheet.html: every downloaded photo with its credit, license and the
exact command to approve it. Open the file in your browser (it is for you; the site never serves it)."""
import html
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "review" / "contact-sheet.html"


def build(manifest: dict, lock: dict, media_dir: Path = ROOT / "frontend" / "media") -> str:
    e = html.escape
    cards = []
    for c in manifest["candidates"]:
        got = lock.get(c["id"])
        image = (f'<img src="../../frontend/media/{e(got["file"])}" alt="{e(c["alt_text"])}">'
                 if got and (media_dir / got["file"]).is_file() else '<p class="missing">Not downloaded yet.</p>')
        source = e(got["source_url"]) if got else ""
        cards.append(f"""<article>
<h2>{e(c['id'])}</h2>{image}
<p><strong>Caption:</strong> {e(c['caption'])}</p>
<p><strong>Credit:</strong> {e(c['credit'])} &middot; <strong>License:</strong> <a href="{e(c['license_url'])}">{e(c['license_name'])}</a>
 &middot; <a href="{source}">Commons page</a></p>
<p><strong>People (from the page text):</strong> {e(c['people_hint'])}</p>
<p class="note">{e(c['notes'])}</p>
<p>Look at the image. If it is suitable, run one of:</p>
<pre>cd backend
# no people visible:
python -m app.cli approve-media {e(c['id'])} --reviewer "YOUR NAME" --people none
# people visible (adults or minors) AND you can show consent is documented:
python -m app.cli approve-media {e(c['id'])} --reviewer "YOUR NAME" --people adults --consent-evidence "WHERE CONSENT IS DOCUMENTED"
# not suitable, or no consent evidence: do nothing. It stays hidden.</pre>
</article>""")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>Photo review: Global Awareness</title>
<style>body{{font:16px/1.5 system-ui;max-width:60rem;margin:2rem auto;padding:0 1rem}}article{{border-top:3px solid #888;padding:1rem 0;margin-top:1rem}}
img{{max-width:100%;max-height:28rem}}pre{{background:#eee;padding:.75rem;overflow:auto}}.note,.missing{{color:#555}}</style>
<h1>Photo review</h1><p>Nothing here is on the site until you approve it. Check the people, the dignity of the image, and that it matches its caption.</p>
{''.join(cards)}</html>"""


if __name__ == "__main__":
    manifest = json.loads((ROOT / "data" / "media_manifest.json").read_text(encoding="utf-8"))
    lock_path = ROOT / "data" / "media_lock.json"
    lock = json.loads(lock_path.read_text(encoding="utf-8")) if lock_path.exists() else {}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build(manifest, lock), encoding="utf-8")
    print(f"Wrote {OUT}")
