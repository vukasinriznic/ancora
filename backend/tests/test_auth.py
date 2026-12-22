VALID_REGISTER = {
    "firstName": "Ana",
    "lastName": "Anic",
    "email": "ana@example.com",
    "password": "password123",
    "description": "I value honesty and calm, and I tend to overthink my decisions.",  # >= 40 chars
}


def test_register_returns_201_and_sends_verification(client, captured_emails):
    r = client.post("/auth/register", json=VALID_REGISTER)
    assert r.status_code == 201
    assert len(captured_emails) == 1
    kind, to_email, token = captured_emails[0]
    assert kind == "verify"
    assert to_email == "ana@example.com"
    assert token  # a real verification token was generated


def test_register_duplicate_email_returns_409(client, captured_emails):
    assert client.post("/auth/register", json=VALID_REGISTER).status_code == 201
    assert client.post("/auth/register", json=VALID_REGISTER).status_code == 409


def test_login_before_verification_returns_403(client, captured_emails):
    client.post("/auth/register", json=VALID_REGISTER)
    r = client.post("/auth/login", json={"email": VALID_REGISTER["email"], "password": "password123"})
    assert r.status_code == 403


def test_login_wrong_password_returns_401(client, captured_emails):
    client.post("/auth/register", json=VALID_REGISTER)
    r = client.post("/auth/login", json={"email": VALID_REGISTER["email"], "password": "wrongpass1"})
    assert r.status_code == 401


def test_verify_then_login_succeeds(client, captured_emails):
    client.post("/auth/register", json=VALID_REGISTER)
    _, _, token = captured_emails[0]

    rv = client.post("/auth/verify", json={"token": token})
    assert rv.status_code == 200
    assert "accessToken" in rv.json()

    rl = client.post("/auth/login", json={"email": VALID_REGISTER["email"], "password": "password123"})
    assert rl.status_code == 200
    assert rl.json()["user"]["isVerified"] is True


def test_me_without_header_returns_401(client):
    # Missing Authorization header is rejected as unauthorized.
    assert client.get("/auth/me").status_code == 401


def test_me_with_invalid_token_returns_401(client):
    r = client.get("/auth/me", headers={"Authorization": "Bearer not-a-real-token"})
    assert r.status_code == 401


def test_me_returns_current_user(client, make_user):
    _, headers = make_user(email="me@example.com")
    r = client.get("/auth/me", headers=headers)
    assert r.status_code == 200
    assert r.json()["email"] == "me@example.com"
