import json

import pytest
import respx

from tests.conftest import DEMO_ADDRESSES


def overpass_ok():
    return {
        "elements": [
            {
                "type": "node",
                "id": 1001,
                "lat": 17.8425,
                "lon": 83.3378,
                "tags": {"name": "Ganesh Temple", "amenity": "place_of_worship", "religion": "hindu"},
            },
            {
                "type": "node",
                "id": 1002,
                "lat": 17.8440,
                "lon": 83.3390,
                "tags": {"name": "Madhurawada Bus Stop", "highway": "bus_stop"},
            },
        ]
    }


def mock_overpass():
    blocker = respx.post(url__regex=r"https://overpass-api\.de/api/interpreter").respond(
        200, json=overpass_ok()
    )
    return blocker


@pytest.mark.asyncio
async def test_health(api_client):
    client, _ = api_client
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] in ("ok", "degraded")
    assert body["dataset_loaded"] is True
    assert body["dataset_records"] > 0


@pytest.mark.asyncio
async def test_config(api_client):
    client, _ = api_client
    resp = await client.get("/api/config")
    assert resp.status_code == 200
    cfg = resp.json()
    assert cfg["confidence_thresholds"]["high"] == 80
    assert cfg["scoring_weights"]["pincode"] == 25
    assert cfg["max_address_chars"] == 400


@pytest.mark.asyncio
async def test_resolve_validation_errors(api_client):
    client, _ = api_client
    resp = await client.post("/api/resolve", json={"address": ""})
    assert resp.status_code == 422
    resp = await client.post("/api/resolve", json={"address": "x" * 500})
    assert resp.status_code == 422
    resp = await client.post("/api/resolve", json={})
    assert resp.status_code == 422


@pytest.mark.asyncio
@respx.mock
async def test_resolve_happy_path_with_osm(api_client):
    client, _ = api_client
    respx.post(url__regex=r"https://overpass-api\.de/api/interpreter").respond(200, json=overpass_ok())
    address = "Opposite Ganesh Temple, near Ramesh Colony, Madhurawada, Visakhapatnam 530048"
    resp = await client.post("/api/resolve", json={"address": address})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["original_address"] == address
    assert body["parsed"]["pincode"] == "530048"
    assert body["parsed"]["landmark"] and "ganesh" in body["parsed"]["landmark"].lower()
    assert body["pincode_evidence"]["valid"] is True
    assert len(body["landmark_evidence"]) >= 1
    assert body["landmark_evidence"][0]["source"] == "osm"
    assert body["coordinates"] is not None
    assert body["confidence_level"] in ("HIGH", "MEDIUM")
    assert body["needs_verification"] is False or body["confidence_level"] != "LOW"
    assert body["timing"]["total_ms"] >= 0
    assert any("Selected" in r for r in body["reasons"])
    rid = body["request_id"]
    ev = await client.get(f"/api/evidence/{rid}")
    assert ev.status_code == 200
    ev_body = ev.json()
    raw_leak = json.dumps(ev_body).lower()
    assert "opposite ganesh temple" not in raw_leak


@pytest.mark.asyncio
@respx.mock
async def test_resolve_low_confidence_ambiguous(api_client):
    client, _ = api_client
    respx.post(url__regex=r"https://overpass-api\.de/api/interpreter").respond(
        200,
        json={
            "elements": [
                {"type": "node", "id": 1, "lat": 28.6712, "lon": 77.1812,
                 "tags": {"name": "Hanuman Mandir"}},
                {"type": "node", "id": 2, "lat": 26.2989, "lon": 73.0166,
                 "tags": {"name": "Hanuman Mandir"}},
                {"type": "node", "id": 3, "lat": 25.3176, "lon": 82.9739,
                 "tags": {"name": "Hanuman Mandir"}},
            ]
        },
    )
    resp = await client.post("/api/resolve", json={"address": "Near Hanuman Mandir, Station Road"})
    body = resp.json()
    assert body["confidence_level"] == "LOW"
    assert body["needs_verification"] is True
    assert body["verification_note"]
    assert "verify" in (body["verification_note"] or "").lower()


@pytest.mark.asyncio
@respx.mock
async def test_resolve_degrades_when_osm_down(api_client):
    client, _ = api_client
    respx.post(url__regex=r"https://overpass-api\.de/api/interpreter").respond(503, text="down")
    resp = await client.post(
        "/api/resolve",
        json={"address": "Opposite Big Temple, Madhurawada, Visakhapatnam 530048"},
    )
    body = resp.json()
    assert resp.status_code == 200
    assert body["degraded_mode"] is True
    assert any("OSM" in w or "landmark" in w.lower() for w in body["warnings"])
    assert body["pincode_evidence"]["valid"] is True


@pytest.mark.asyncio
async def test_evidence_not_found(api_client):
    client, _ = api_client
    resp = await client.get("/api/evidence/does-not-exist")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_no_raw_address_in_audit(api_client):
    client, app_state_holder = api_client
    with respx.mock:
        respx.post(url__regex=r"https://overpass-api\.de/api/interpreter").respond(200, json=overpass_ok())
        secret_marker = "XYZZY-SECRET-LANE-42"
        resp = await client.post(
            "/api/resolve",
            json={"address": f"Near {secret_marker}, Madhapur, Hyderabad 500081"},
        )
        rid = resp.json()["request_id"]
    ev = await client.get(f"/api/evidence/{rid}")
    dumped = json.dumps(ev.json()).lower()
    assert secret_marker.lower() not in dumped


@pytest.mark.asyncio
@pytest.mark.parametrize("name,address,expectations", DEMO_ADDRESSES)
@respx.mock
async def test_demo_address_matrix(api_client, name, address, expectations):
    client, _ = api_client
    respx.post(url__regex=r"https://overpass-api\.de/api/interpreter").respond(200, json=overpass_ok())
    resp = await client.post("/api/resolve", json={"address": address})
    assert resp.status_code == 200, f"{name} failed: {resp.text}"
    body = resp.json()

    if expectations.get("script"):
        assert body["parsed"]["script"] == expectations["script"], name
    if expectations.get("relation"):
        assert body["parsed"]["relation"] == expectations["relation"], name
    if expectations.get("pincode"):
        assert body["parsed"]["pincode"] == expectations["pincode"], name
    if expectations.get("expect_pincode_warning"):
        assert body["pincode_evidence"]["suggested_pincode"] is not None, name
    if expectations.get("expect_low_confidence"):
        assert body["confidence_level"] == "LOW" or body["needs_verification"], name

    assert isinstance(body["estimated_cost"]["usd"], float)
    if body["coordinates"]:
        lat = body["coordinates"]["latitude"]
        lon = body["coordinates"]["longitude"]
        assert 6.0 < lat < 37.5
        assert 68.0 < lon < 97.5
