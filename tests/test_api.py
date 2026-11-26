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
    assert len(found) == 1          # Warschauer Str. has nothing to do with "graefe"


def test_nonsense_search_gives_no_suggestions(monkeypatch):
    async def fake(q):   # VBB's fuzzy search returns something for almost anything
        return [{"type": "stop", "id": "1", "name": "S Grünau (Berlin)",
                 "location": {"latitude": 52.41, "longitude": 13.57}},
                {"type": "location", "id": "2", "address": "Gräfendorf-Dorfstraße 7, Niederer Fläming",
                 "latitude": 51.91, "longitude": 13.18}]
    monkeypatch.setattr(sources, "search_places", fake)
    found = TestClient(main.app).get("/api/search", params={"q": "xqzvbn"}).json()
    assert found == []


def test_stops_still_found(monkeypatch):
    async def fake(q):
        return [{"type": "stop", "id": "900120004", "name": "S Warschauer Str. (Berlin)",
                 "location": {"type": "location", "latitude": 52.5058, "longitude": 13.4497}}]
    monkeypatch.setattr(sources, "search_places", fake)
    found = TestClient(main.app).get("/api/search", params={"q": "warschauer"}).json()
    assert found == [{"name": "S Warschauer Str.", "lat": 52.5058, "lon": 13.4497, "kind": "stop"}]


def test_health_and_demo():
    client = TestClient(main.app)
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/demo").json()["demo"] is True
    assert client.get("/").status_code == 200


def test_search_falls_back_when_vbb_fails(monkeypatch):
    import asyncio
    from backend import sources
    async def broken(path, params): raise RuntimeError("VBB down")
    async def photon(q): return [{"type": "location", "name": "Lohmühlenstraße 65, Alt-Treptow", "latitude": 52.49, "longitude": 13.45}]
    monkeypatch.setattr(sources, "_vbb_get", broken)
    monkeypatch.setattr(sources, "photon_search", photon)
    found = asyncio.run(sources.search_places("Lohmühlenstraße 65"))
    assert found[0]["name"].startswith("Lohmühlenstraße 65")
