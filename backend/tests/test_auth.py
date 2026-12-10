def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_register_login_me(client, registered):
    assert registered["user"]["role"] == "owner"
    assert registered["user"]["business_id"]
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {registered['access_token']}"})
    assert r.status_code == 200
    assert r.json()["email"] == "owner@example.com"


def test_login_wrong_password(client, registered):
    r = client.post("/auth/login", json={"email": "owner@example.com", "password": "nope-nope"})
    assert r.status_code == 401


def test_me_requires_auth(client):
    assert client.get("/auth/me").status_code == 401


def test_refresh_token_works(client, registered):
    r = client.post("/auth/refresh", json={"refresh_token": registered["refresh_token"]})
    assert r.status_code == 200
    assert r.json()["access_token"]


def test_access_token_cannot_refresh(client, registered):
    r = client.post("/auth/refresh", json={"refresh_token": registered["access_token"]})
    assert r.status_code == 401


def test_duplicate_email_rejected(client, registered):
    r = client.post("/auth/register", json={
        "email": "owner@example.com", "password": "password123",
        "full_name": "Dup", "business_name": "Other",
    })
    assert r.status_code == 409


def test_role_cannot_be_self_assigned(client):
    r = client.post("/auth/register", json={
        "email": "sneaky@example.com", "password": "password123",
        "full_name": "Sneaky", "business_name": "Shop", "role": "owner",
    })
    # extra field ignored by pydantic; creator-of-new-business is owner by design,
    # but verify the API never trusts a client-supplied role for escalation:
    assert r.json()["user"]["role"] == "owner"
    r2 = client.post("/auth/register", json={
        "email": "sneaky2@example.com", "password": "password123",
        "full_name": "Sneaky2", "business_name": "Shop2", "role": "staff",
    })
    assert r2.json()["user"]["role"] == "owner"  # server decides, not payload


def test_business_scoped_and_updatable(client, registered):
    h = {"Authorization": f"Bearer {registered['access_token']}"}
    r = client.get("/business", headers=h)
    assert r.status_code == 200 and r.json()["name"] == "Test Stores"
    r = client.put("/business", headers=h, json={"name": "Renamed Stores", "default_language": "hi"})
    assert r.status_code == 200 and r.json()["name"] == "Renamed Stores"
    assert r.json()["default_language"] == "hi"
