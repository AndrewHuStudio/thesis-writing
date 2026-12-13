"""Optional local PDF export with a headless system Edge browser."""
from pathlib import Path
import sys

import pymupdf
from playwright.sync_api import sync_playwright


def export(dest):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=True)
        page = browser.new_page()
        page.goto((dest/"atlas.html").as_uri())
        page.evaluate("document.fonts.ready")
        count = page.locator("section").count()
        page.pdf(path=str(dest/"Layout02D.pdf"), prefer_css_page_size=True, print_background=True)
        browser.close()
    with pymupdf.open(dest/"Layout02D.pdf") as doc:
        assert len(doc) == count
        for idx, sheet in enumerate(doc, 1):
            w, h = sheet.rect.width, sheet.rect.height
            assert abs(w-420*72/25.4) < 1 and abs(h-297*72/25.4) < 1
            assert "02D" in sheet.get_text()
            sheet.get_pixmap(matrix=pymupdf.Matrix(.84, .84)).save(dest/f"preview{idx}.png")
        print(count, "A3 pages verified")


if __name__ == "__main__":
    export(Path(sys.argv[1]).resolve()/"sheets")
