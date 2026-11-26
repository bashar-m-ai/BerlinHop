from fastapi.testclient import TestClient

from backend import main, sources


def test_search_parses_addresses_and_stops(monkeypatch):
    async def fake(q):
        return [
            {"type": "location", "id": "9721712", "latitude": 52.494064, "longitude": 13.418567,
             "address": "Graefestraße 10, 10967 Berlin-Kreuzberg"},
            {"type": "stop", "id": "900120004", "name": "S Warschauer Str. (Berlin)",
             "location": {"type": "location", "latitude": 52.5058, "longitude": 13.4497}},
        ]
    monkeypatch.setattr(sources, "search_places", fake)
    client = TestClient(main.app)
    found = client.get("/api/search", params={"q": "graefe"}).json()
    assert found[0]["kind"] == "address" and found[0]["lat"] == 52.494064
    assert found[1] == {"name": "S Warschauer Str.", "lat": 52.5058, "lon": 13.4497, "kind": "stop"}


def test_health_and_demo():
    client = TestClient(main.app)
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/demo").json()["demo"] is True
    assert client.get("/").status_code == 200
