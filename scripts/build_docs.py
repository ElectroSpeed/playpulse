"""Genere les documents PDF du rendu a partir de leurs sources du depot.

    python scripts/build_docs.py

  docs/note_de_cadrage.md          -> docs/note_de_cadrage.pdf           (jalon du 13/11, 2 pages max)
  docs/diaporama/source/           -> docs/diaporama/PlayPulse_soutenance.html et .pdf (diaporama)

L'impression PDF utilise Microsoft Edge ou Google Chrome en mode headless.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import mistune

ROOT = Path(__file__).resolve().parent.parent
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def find_browser() -> str:
    for path in BROWSERS:
        if Path(path).exists():
            return path
    sys.exit("Aucun navigateur Edge/Chrome trouve pour imprimer en PDF.")


def print_pdf(html: Path, pdf: Path) -> None:
    pdf.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([find_browser(), "--headless=new", "--disable-gpu", f"--user-data-dir={profile}",
                        "--no-pdf-header-footer", "--virtual-time-budget=20000", "--run-all-compositor-stages-before-draw",
                        f"--print-to-pdf={pdf}", html.as_uri()], check=True)
        for _ in range(60):                       # le navigateur peut rendre la main avant d'ecrire
            if pdf.exists() and pdf.stat().st_size > 0:
                break
            time.sleep(0.5)
    pages = pdf.read_bytes().count(b"/Type /Page") - pdf.read_bytes().count(b"/Type /Pages")
    print(f"ecrit {pdf.relative_to(ROOT)} ({pages} pages)")


def build_note() -> None:
    to_html = mistune.create_markdown(plugins=["table"])
    body = to_html((ROOT / "docs" / "note_de_cadrage.md").read_text(encoding="utf-8"))
    page = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Note de cadrage PlayPulse</title>
<style>
@page {{ size: A4; margin: 13mm 14mm; }}
body {{ font: 9.6pt/1.38 'Segoe UI', Arial, sans-serif; color: #14213D; }}
h1 {{ font-size: 16pt; margin: 0 0 4px; }} h2 {{ font-size: 11.5pt; margin: 11px 0 4px; color: #0E7C7B; }}
p {{ margin: 3px 0; }} ul {{ margin: 3px 0; padding-left: 18px; }}
table {{ border-collapse: collapse; width: 100%; margin: 4px 0; }}
th, td {{ border: 1px solid #D5D0C5; padding: 3px 5px; text-align: left; vertical-align: top; }}
th {{ background: #EEF3F2; }} code {{ font-family: Consolas, monospace; font-size: 8.8pt; }}
</style></head><body>{body}</body></html>"""
    html = ROOT / "docs" / "note_de_cadrage.html"
    html.write_text(page, encoding="utf-8")
    print_pdf(html, ROOT / "docs" / "note_de_cadrage.pdf")
    html.unlink()


def build_slides() -> None:
    src = ROOT / "docs" / "diaporama" / "source"
    deck = json.loads((src / "deck.json").read_text(encoding="utf-8"))
    css = (src / "deck.css").read_text(encoding="utf-8")
    fonts = "".join(f'<link rel="stylesheet" href="{f["href"]}">' for f in deck["faces"].values())
    slides = "\n".join((src / "slides" / f"{sid}.html").read_text(encoding="utf-8") for sid in deck["order"])
    page = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>{deck['title']}</title>{fonts}
<style>
@page {{ size: 1920px 1080px; margin: 0; }}
* {{ margin: 0; }} body {{ font: 32px/1.2 sans-serif; }}
body > section {{ width: 1920px; height: 1080px; overflow: hidden; box-sizing: border-box; position: relative;
                  page-break-after: always; break-after: page; }}
aside {{ display: none; }}
table {{ width: 100%; border-collapse: separate; border-spacing: 0; border: solid #0003; border-width: 2px 0 0 2px; }}
th, td {{ padding: .35em .6em; text-align: left; border: solid #0003; border-width: 0 2px 2px 0; }}
</style><style>{css}</style><style>.rise {{ animation: none !important; }}</style></head>
<body>{slides}</body></html>"""
    html = ROOT / "docs" / "diaporama" / "PlayPulse_soutenance.html"
    html.write_text(page, encoding="utf-8")
    print_pdf(html, ROOT / "docs" / "diaporama" / "PlayPulse_soutenance.pdf")


if __name__ == "__main__":
    build_note()
    build_slides()
