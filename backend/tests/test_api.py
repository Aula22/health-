import pytest
from sqlalchemy.exc import OperationalError

from app.text import fold


def test_health_reports_database(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["database"] == "ok"


def test_list_is_alphabetical_and_complete(client):
    data = client.get("/api/countries").json()
    names = [c["name"] for c in data["items"]]
    assert data["total"] == len(names) >= 249
    assert names[0] == "Afghanistan"
    folded = [fold(n) for n in names]
    assert folded == sorted(folded)
    assert "Kenya" in names


def test_search_ignores_case_and_accents(client):
    assert any(c["iso2"] == "TR" for c in client.get("/api/countries", params={"q": "turkiye"}).json()["items"])
    assert any(c["iso2"] == "CI" for c in client.get("/api/countries", params={"q": "COTE"}).json()["items"])


def test_search_by_iso_code(client):
    items = client.get("/api/countries", params={"q": "ken"}).json()["items"]
    assert any(c["iso3"] == "KEN" for c in items)
    assert [c["iso2"] for c in client.get("/api/countries", params={"q": "ke"}).json()["items"]].count("KE") == 1


def test_search_with_no_match_is_empty_not_an_error(client):
    data = client.get("/api/countries", params={"q": "zzzzzz"}).json()
    assert data == {"total": 0, "items": []}


@pytest.mark.parametrize("q", ["%", "_", "'; DROP TABLE countries; --", "\\"])
def test_search_treats_special_characters_as_text(client, q):
    response = client.get("/api/countries", params={"q": q})
    assert response.status_code == 200
    assert response.json() == {"total": 0, "items": []}
    assert client.get("/api/countries").json()["total"] >= 249  # table still intact


def test_percent_does_not_act_as_wildcard(client):
    assert client.get("/api/countries", params={"q": "%"}).json()["total"] == 0


def test_pagination(client):
    page = client.get("/api/countries", params={"limit": 5, "offset": 5}).json()
    assert len(page["items"]) == 5 and page["total"] >= 249


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 301}, {"offset": -1}, {"q": "x" * 81}])
def test_list_rejects_invalid_parameters(client, params):
    assert client.get("/api/countries", params=params).status_code == 422


def test_country_by_alpha2_and_alpha3_any_case(client):
    for code in ("KE", "ke", "KEN", "ken"):
        body = client.get(f"/api/countries/{code}").json()
        assert body["iso2"] == "KE" and body["iso3"] == "KEN" and body["name"] == "Kenya"
    assert body["profile_status"] == "not_started"
    assert body["region"] is None


@pytest.mark.parametrize("code", ["ZZ", "ZZZ"])
def test_unknown_country_is_404(client, code):
    assert client.get(f"/api/countries/{code}").status_code == 404


@pytest.mark.parametrize("code", ["K", "KENY", "12", "K3", "%20"])
def test_malformed_code_is_422(client, code):
    assert client.get(f"/api/countries/{code}").status_code == 422


def test_sources_lists_only_approved(client):
    names = [s["name"] for s in client.get("/api/sources").json()]
    assert "WHO Global Health Observatory" in names and "UNICEF Data" in names
    assert "IHME Global Burden of Disease" not in names and "Orphanet" not in names


def test_api_is_read_only(client):
    for method in ("post", "put", "delete", "patch"):
        assert getattr(client, method)("/api/countries").status_code == 405


def test_security_headers(client):
    api = client.get("/api/health")
    assert api.headers["x-content-type-options"] == "nosniff"
    assert api.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in api.headers["content-security-policy"]
    page = client.get("/index.html")
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "unsafe-inline" not in page.headers["content-security-policy"]


def test_database_failure_gives_generic_503(client):
    from app.database import get_db

    class BrokenSession:
        def execute(self, *_a, **_k):
            raise OperationalError("SELECT 1", {}, Exception("password=hunter2 host=10.0.0.5"))

        def close(self):
            pass

    def broken_db():
        yield BrokenSession()

    client.app.dependency_overrides[get_db] = broken_db
    response = client.get("/api/health")
    assert response.status_code == 503
    assert response.json() == {"detail": "Database unavailable"}
    assert "hunter2" not in response.text and "10.0.0.5" not in response.text


def test_docs_hidden_in_production(engine):
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient

    app = create_app(Settings(environment="production", serve_frontend=False), engine=engine)
    with TestClient(app) as c:
        assert c.get("/api/docs").status_code == 404
        assert c.get("/api/openapi.json").status_code == 404
        assert "max-age" in c.get("/api/health").headers["strict-transport-security"]
