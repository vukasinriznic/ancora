from types import SimpleNamespace

from app.routers.chats import _dedupe_consecutive_roles


def _m(role, content=""):
    return SimpleNamespace(role=role, content=content)


def test_dedupe_collapses_consecutive_runs_to_the_last():
    msgs = [_m("user"), _m("user"), _m("assistant"), _m("user"), _m("user"), _m("user")]
    out = _dedupe_consecutive_roles(msgs)
    assert [m.role for m in out] == ["user", "assistant", "user"]


def test_dedupe_keeps_last_message_of_a_run():
    out = _dedupe_consecutive_roles([_m("user", "first"), _m("user", "second")])
    assert len(out) == 1
    assert out[0].content == "second"


def test_dedupe_leaves_already_alternating_untouched():
    msgs = [_m("user"), _m("assistant"), _m("user")]
    out = _dedupe_consecutive_roles(msgs)
    assert [m.role for m in out] == ["user", "assistant", "user"]


def test_dedupe_empty():
    assert _dedupe_consecutive_roles([]) == []
