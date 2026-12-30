import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("build", ROOT / "demo/build.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def test_demo_is_complete_and_uses_only_its_own_files(tmp_path):
    site = tmp_path / "site"
    demo.build(site)
    html = (site / "index.html").read_text(encoding="utf-8")
    assert re.search(r'</title>\n<meta name="claude:search" content="[^"]+">', html)
    assert "Demo with made-up staff. The real one runs on your PC." in html
    assert html.index("./staff.js") < html.index("./office.js")
    text = {f.name: f.read_text(encoding="utf-8") for f in site.iterdir() if f.suffix in (".html", ".css", ".js")}
    used = {name for t in text.values() for name in re.findall(r"""(?:from |src=|href=|url\()['"]?\./([\w.-]+)""", t)}
    assert "layout.js" in used and "VT323.ttf" in used
    assert all((site / name).is_file() for name in used)
    for name, t in text.items():
        assert not re.search(r"""(?:src|href)=["'](?:/|https?:)|url\(["']?(?:/|https?:)""", t), name
