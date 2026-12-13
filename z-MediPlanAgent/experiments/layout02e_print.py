"""Print the local atlas at actual paper size, with no browser window."""
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright
import pymupdf


def print_atlas(dest):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.goto((dest/"atlas.html").as_uri())
        page.evaluate("document.fonts.ready")
        page.pdf(path=str(dest/"Layout02E.pdf"), prefer_css_page_size=True, print_background=True)
        browser.close()
    with pymupdf.open(dest/"Layout02E.pdf") as doc:
        assert len(doc)==12
        for ix, page in enumerate(doc, 1):
            assert "02E" in page.get_text()
            assert abs(page.rect.width-420*72/25.4)<1 and abs(page.rect.height-297*72/25.4)<1
            page.get_pixmap(matrix=pymupdf.Matrix(.84,.84)).save(dest/f"preview{ix}.png")
        print(len(doc), "A3 pages verified")


if __name__ == "__main__":
    print_atlas(Path(sys.argv[1]).resolve()/"sheets")
