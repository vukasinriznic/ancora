import app.routers.chats as chats_module
from app.core.ai import build_system_prompt
from app.models.chat import Chat, Message
from app.models.user import User


# --- build_system_prompt ---

def test_prompt_includes_learned_profile_when_present():
    p = build_system_prompt("Ana", "A", "self", "situation", "likes directness; avoids conflict")
    assert "likes directness; avoids conflict" in p
    assert "learned about Ana" in p


def test_prompt_omits_learned_section_when_empty():
    p = build_system_prompt("Ana", "A", "self", "situation", "")
    assert "learned about" not in p


# --- maybe_update_profile (throttle + best-effort) ---

def _chat_with_messages(session_factory, user_id, n):
    with session_factory() as s:
        chat = Chat(user_id=user_id, title="t", person_description="d" * 10)
        s.add(chat)
        s.commit()
        s.refresh(chat)
        chat_id = chat.id
        for i in range(n):
            s.add(Message(chat_id=chat_id, role="user" if i % 2 == 0 else "assistant", content=f"m{i}"))
        s.commit()
    return chat_id


def test_profile_updates_at_threshold(monkeypatch, make_user, session_factory):
    user_id, _ = make_user()
    chat_id = _chat_with_messages(session_factory, user_id, 6)  # multiple of 6
    monkeypatch.setattr(chats_module, "extract_user_profile", lambda cur, hist: "calm; values honesty")
    chats_module.maybe_update_profile(chat_id, user_id)
    with session_factory() as s:
        assert s.get(User, user_id).ai_profile == "calm; values honesty"


def test_profile_not_updated_before_threshold(monkeypatch, make_user, session_factory):
    user_id, _ = make_user()
    chat_id = _chat_with_messages(session_factory, user_id, 4)  # not a multiple of 6
    calls = {"n": 0}

    def _extract(cur, hist):
        calls["n"] += 1
        return "should not be used"

    monkeypatch.setattr(chats_module, "extract_user_profile", _extract)
    chats_module.maybe_update_profile(chat_id, user_id)
    assert calls["n"] == 0
    with session_factory() as s:
        assert s.get(User, user_id).ai_profile == ""


def test_profile_best_effort_when_extraction_returns_none(monkeypatch, make_user, session_factory):
    user_id, _ = make_user()
    chat_id = _chat_with_messages(session_factory, user_id, 6)
    # None models being over quota / no API key: keep the old profile, don't crash.
    monkeypatch.setattr(chats_module, "extract_user_profile", lambda cur, hist: None)
    chats_module.maybe_update_profile(chat_id, user_id)
    with session_factory() as s:
        assert s.get(User, user_id).ai_profile == ""


def test_profile_best_effort_when_extraction_raises(monkeypatch, make_user, session_factory):
    user_id, _ = make_user()
    chat_id = _chat_with_messages(session_factory, user_id, 6)

    def _boom(cur, hist):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    monkeypatch.setattr(chats_module, "extract_user_profile", _boom)
    chats_module.maybe_update_profile(chat_id, user_id)  # must not raise
    with session_factory() as s:
        assert s.get(User, user_id).ai_profile == ""


# --- clear endpoint + UserOut exposure ---

def test_clear_ai_profile(client, make_user, session_factory):
    user_id, headers = make_user()
    with session_factory() as s:
        s.get(User, user_id).ai_profile = "some learned stuff"
        s.commit()

    assert client.get("/auth/me", headers=headers).json()["aiProfile"] == "some learned stuff"
    assert client.delete("/auth/me/ai-profile", headers=headers).status_code == 204

    with session_factory() as s:
        assert s.get(User, user_id).ai_profile == ""
    assert client.get("/auth/me", headers=headers).json()["aiProfile"] == ""
