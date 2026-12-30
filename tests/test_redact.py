import pytest

from bullpen.redact import HIDDEN, mark_unseen, redact

X = "tulip4boat"


# test_digest.py has the common shapes. Here are the rest, each split so that no scanner takes it for a real key.
@pytest.mark.parametrize(
    "secret",
    [
        "gh" + "p_" + "a1" * 18,
        "github" + "_pat_" + "a1" * 18,
        "gl" + "pat-" + "a1" * 10,
        "xox" + "b-1234567890-abcdef",
        "xapp" + "-1-A0123-456-abcdef",
        "https://hooks." + "slack.com/services/T0/B0/abc",
        "https://discord" + ".com/api/webhooks/1/abc",
        "AI" + "za" + "b2" * 17,
        "AS" + "IA" + "ABCDEFGHIJKLMNOP",
        "np" + "m_" + "a1" * 18,
        "Aa1" * 12,
    ],
)
def test_a_key_is_hidden_by_its_shape(secret):
    assert redact(f"It says {secret} here") == f"It says {HIDDEN} here"


@pytest.mark.parametrize(
    "text, shown",
    [
        (f"redis://:{X}@cache.example/0", f"redis://{HIDDEN}@cache.example/0"),
        (f"password:\n  default: {X}\n", f"password:\n  default: {HIDDEN}\n"),
        (f"api_key: >-\n    {X}\nport: 1", f"api_key: >-\n    {HIDDEN}\nport: 1"),
        (f"run --client-secret {X} --port 1", f"run --client-secret {HIDDEN} --port 1"),
        (f"curl --proxy-user=ann:{X} x", f"curl --proxy-user=ann:{HIDDEN} x"),
        (f"Bearer {X}{X}", f"Bearer {HIDDEN}"),
        (f"<ApiKey>{X}</ApiKey>", f"<ApiKey>{HIDDEN}</ApiKey>"),
        (f"credentials: ann / {X}", f"credentials: {HIDDEN} / {HIDDEN}"),
    ],
)
def test_only_the_secret_goes_and_the_rest_stays(text, shown):
    assert redact(text) == shown


@pytest.mark.parametrize(
    "sign", ["\u200b", "\u2066", "\r", "\x1b", "\u00a0", "\u3000", "\u2028", "\u3164", "\u115f", "\u2800", "\u034f"]
)
def test_what_looks_like_nothing_or_like_a_space_is_marked(sign):
    assert mark_unseen(f"rm{sign}-r x") == "rm\ufffd-r x"


def test_ordinary_signs_are_not_marked():
    text = "caf\u00e9 \u6f22\u5b57 \u2714\ufe0f\n\tend "
    assert mark_unseen(text) == text
