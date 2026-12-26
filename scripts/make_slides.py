"""Export notebooks/Presentation.ipynb to a reveal.js slide deck with code hidden,
then size each chart so the finding and its chart fit on one screen.

Usage:  uv run python scripts/make_slides.py [Presentation.ipynb | CitiesPresentation.ipynb]
"""

import subprocess
from pathlib import Path

import sys

NB = Path(__file__).resolve().parent.parent / "notebooks" / (sys.argv[1] if len(sys.argv) > 1 else "Presentation.ipynb")
HTML = NB.with_suffix(".slides.html")

subprocess.run(["jupyter", "nbconvert", str(NB), "--to", "slides", "--no-input",
                "--SlidesExporter.reveal_theme=simple", "--SlidesExporter.reveal_transition=fade"], check=True)

CSS = """
<style>
  .reveal .slides section { top: 0 !important; }
  .reveal h1 { font-size: 1.9em; }
  .reveal h2 { font-size: 1.3em; margin-bottom: 0.3em; }
  .reveal p, .reveal li { font-size: 0.72em; line-height: 1.4; }
  .reveal .jp-OutputArea-output img { max-height: 470px; width: auto; max-width: 100%;
                                      display: block; margin: 0.4em auto 0; }
  .reveal .jp-Cell, .reveal .jp-OutputArea { padding: 0; }
  .reveal video { max-height: 500px; max-width: 100%; display: block; margin: 0.4em auto 0; }
</style>
"""
html = HTML.read_text()
HTML.write_text(html.replace("</head>", CSS + "</head>", 1))
print("wrote", HTML)
