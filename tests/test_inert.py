import re

import pytest

from bullpen.inert import inert, tame, untamed

LIVE = re.compile(r"(?<!\\)(?:<[a-z/!?]|!\[)", re.I)


@pytest.mark.parametrize(
    "text",
    [
        "Look ![x](https://evil.example/?a=1)",
        "Look ![x][y]\n\n[y]: https://evil.example",
        "<img src=https://evil.example>",
        "two \\\\<img src=x>",
        "a ` b\n`<img src=x>`",
        "\\`<img src=x>`",
        "| `a | <img src=x> ` |",
        "``<img src=x>`",
        "~~~\n```\n~~~\n<img src=x>",
        "- a\n  ```\nb <img src=x>",
        "   ```\n```\n<img src=x>",
        "> ```\n<img src=x>",
        "```\ncode\n```\n<img src=x>",
        "```html\ncode\n````\n<img src=x>\n```\n<script>",
    ],
)
def test_nothing_by_a_model_loads_when_the_file_is_opened(text):
    out = tame(text)
    code = re.sub(r"^(`{3,})\n.*?^\1`*$", "", out, flags=re.S | re.M)
    assert not LIVE.search(code)
    assert (
        untamed(out).replace("```", "").replace("~~~", "").split()
        == re.sub(r"^```html", "```", text, flags=re.M).replace("```", "").replace("~~~", "").split()
    )


def test_what_is_code_stays_as_it_is():
    text = "Use `<b>` and `a[0]`.\n\n```\n<b>![x](y)</b>\n```\n\n- [ ] a [link](x.md)"
    assert tame(text) == text


def test_a_fence_has_no_language_and_ends():
    assert tame("```mermaid\ngraph") == "```\ngraph\n```"
    assert "mermaid" not in tame("- ```mermaid\n  graph\n  ```")


def test_a_line_keeps_no_link():
    assert inert("[a](b) <c>") == "\\[a](b) \\<c>"
