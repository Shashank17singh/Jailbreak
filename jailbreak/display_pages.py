"""Shared markup for the help desk and history pages."""

from pathlib import Path

from fastapi.responses import HTMLResponse


HEAD = """<link rel="icon" href="data:,">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500&family=Geist+Mono&family=Instrument+Serif&display=swap">
<link rel="stylesheet" href="static/style.css">"""
NAV = """<header class="bar">
  <div class="container">
    <a class="wordmark" href="red">jailbreak lab</a>
    <nav aria-label="Pages">
      <a href="red">console</a>
      <a href="blue">help desk</a>
      <a href="history">history</a>
    </nav>
  </div>
</header>"""


def display_page(static: Path, name: str) -> HTMLResponse:
    page = (static / f"{name}.html").read_text(encoding="utf-8")
    nav = NAV.replace(f'<a href="{name}">', f'<a href="{name}" aria-current="page">', 1)
    return HTMLResponse(page.replace("<!-- shared-head -->", HEAD).replace("<!-- shared-nav -->", nav))
