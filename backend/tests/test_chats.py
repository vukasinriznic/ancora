from sqlalchemy import func, select

from app.models.chat import Chat, Message


def _create_chat(client, headers, desc="My sister and I disagree about our parents"):
    r = client.post("/chats", json={"personDescription": desc}, headers=headers)
    assert r.status_code == 201
    return r.json()


def test_create_chat_uses_generated_title(client, make_user):
    _, headers = make_user()
    data = _create_chat(client, headers)
    assert data["title"] == "Test title"  # from the mocked generate_title


def test_list_and_get_chat(client, make_user):
    _, headers = make_user()
    chat_id = _create_chat(client, headers)["id"]

    listed = client.get("/chats", headers=headers).json()
    assert any(c["id"] == chat_id for c in listed)
    assert client.get(f"/chats/{chat_id}", headers=headers).status_code == 200


def test_user_isolation(client, make_user):
    _, headers_a = make_user(email="a@example.com")
    _, headers_b = make_user(email="b@example.com")
    chat_id = _create_chat(client, headers_a)["id"]

    # User B must not be able to read, rename, or delete user A's chat.
    assert client.get(f"/chats/{chat_id}", headers=headers_b).status_code == 404
    assert client.patch(f"/chats/{chat_id}", json={"title": "hijacked"}, headers=headers_b).status_code == 404
    assert client.delete(f"/chats/{chat_id}", headers=headers_b).status_code == 404

    # The owner still has access.
    assert client.get(f"/chats/{chat_id}", headers=headers_a).status_code == 200


def test_send_message_streams_and_saves(client, make_user, set_stream):
    _, headers = make_user()
    chat_id = _create_chat(client, headers)["id"]
    set_stream(["Hello ", "there"])

    r = client.post(f"/chats/{chat_id}/messages", json={"content": "hi"}, headers=headers)
    assert r.status_code == 200
    assert r.text == "Hello there"

    msgs = client.get(f"/chats/{chat_id}", headers=headers).json()["messages"]
    assert [(m["role"], m["content"]) for m in msgs] == [("user", "hi"), ("assistant", "Hello there")]


def test_send_message_sentinel_does_not_save_assistant(client, make_user, set_stream_raises):
    _, headers = make_user()
    chat_id = _create_chat(client, headers)["id"]
    set_stream_raises(RuntimeError("429 RESOURCE_EXHAUSTED"))

    r = client.post(f"/chats/{chat_id}/messages", json={"content": "hi"}, headers=headers)
    assert r.status_code == 200
    assert r.text == "[[ANCORA_ERR:rate_limit]]"

    # The user message is kept, but the failed assistant reply is not saved.
    msgs = client.get(f"/chats/{chat_id}", headers=headers).json()["messages"]
    assert [(m["role"], m["content"]) for m in msgs] == [("user", "hi")]


def test_delete_account_cascades(client, make_user, session_factory):
    """Deleting the account removes its chats and messages (SQLite and Postgres)."""
    user_id, headers = make_user()
    chat_id = _create_chat(client, headers)["id"]
    with session_factory() as s:
        s.add(Message(chat_id=chat_id, role="user", content="hi"))
        s.commit()

    assert client.delete("/auth/me", headers=headers).status_code == 204

    with session_factory() as s:
        chats = s.scalar(select(func.count()).select_from(Chat).where(Chat.user_id == user_id))
        messages = s.scalar(select(func.count()).select_from(Message).where(Message.chat_id == chat_id))
    assert chats == 0
    assert messages == 0
