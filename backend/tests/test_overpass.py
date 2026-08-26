import json

import httpx
import pytest
import respx

from app.services.overpass import OverpassClient, OverpassUnavailable, parse_elements


def overpass_payload():
    return {
        "elements": [
            {
                "type": "node",
                "id": 123,
                "lat": 17.8420,
                "lon": 83.3375,
                "tags": {"name": "Sri Ganesh Temple", "amenity": "place_of_worship", "religion": "hindu"},
            },
            {
                "type": "way",
                "id": 456,
                "center": {"lat": 17.8430, "lon": 83.3380},
                "tags": {"name": "Madhurawada Bus Stop", "highway": "bus_stop"},
            },
        ]
    }


@pytest.mark.asyncio
@respx.mock
async def test_query_success_and_parsing():
    route = respx.post("https://overpass-api.de/api/interpreter").respond(200, json=overpass_payload())
    client = OverpassClient(["https://overpass-api.de/api/interpreter"], min_interval_s=0)
    elements = await client.query("[out:json];")
    assert route.called
    landmarks = parse_elements(elements)
    names = [l.name for l in landmarks]
    assert "Sri Ganesh Temple" in names


@pytest.mark.asyncio
@respx.mock
async def test_cache_hit_avoids_second_call():
    route = respx.post("https://overpass-api.de/api/interpreter").respond(200, json=overpass_payload())
    client = OverpassClient(["https://overpass-api.de/api/interpreter"], min_interval_s=0)
    await client.query("same query")
    await client.query("same query")
    assert route.call_count == 1
    stats = client.cache.stats()
    assert stats["hits"] >= 1


@pytest.mark.asyncio
@respx.mock
async def test_failure_raises_unavailable():
    respx.post("https://overpass-api.de/api/interpreter").respond(503, text="busy")
    client = OverpassClient(
        ["https://overpass-api.de/api/interpreter"],
        retries=1,
        min_interval_s=0,
    )
    with pytest.raises(OverpassUnavailable):
        await client.query("failing query")


@pytest.mark.asyncio
@respx.mock
async def test_timeout_handled_as_unavailable():
    def slow_handler(request):
        raise httpx.ConnectTimeout("timeout", request=request)

    respx.post("https://overpass-api.de/api/interpreter").mock(side_effect=slow_handler)
    client = OverpassClient(["https://overpass-api.de/api/interpreter"], retries=0, min_interval_s=0)
    with pytest.raises(OverpassUnavailable):
        await client.query("slow query")


@pytest.mark.asyncio
async def test_endpoint_failover():
    calls = []

    class FakeTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            calls.append(str(request.url))
            if "bad" in str(request.url):
                return httpx.Response(500, text="err")
            return httpx.Response(200, json=overpass_payload())

    import app.services.overpass as op

    client = OverpassClient(
        ["https://bad.example/api/interpreter", "https://good.example/api/interpreter"],
        retries=1,
        min_interval_s=0,
        http_client=httpx.AsyncClient(transport=FakeTransport()),
    )
    elements = await client.query("failover query")
    assert elements
    assert any("good.example" in u for u in calls)


@pytest.mark.asyncio
async def test_search_escapes_user_input():
    captured = {}

    class CaptureTransport(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            body = (await request.aread()).decode()
            form = dict(pair.split("=", 1) for pair in body.split("&") if "=" in pair)
            from urllib.parse import unquote_plus

            captured["qql"] = unquote_plus(form.get("data", ""))
            return httpx.Response(200, json={"elements": []})

    client = OverpassClient(
        ["https://overpass.example/api/interpreter"],
        min_interval_s=0,
        http_client=httpx.AsyncClient(transport=CaptureTransport()),
    )
    await client.search_named_pois(
        lat=17.84,
        lon=83.33,
        name_tokens=['Ganesh"); node["amenity"="bank'],
        phrase='Ganesh"); drop all;',
        radius_m=1000,
    )
    qql = captured["qql"]
    assert "[out:json]" in qql
    assert 'node["amenity"="bank"]' not in qql
    assert "//" not in qql
    for ch in ('");', "\x00", "\n"):
        assert ch not in qql.split('name~"')[1].split('"')[0]


def test_parse_elements_dedupes_ids():
    payload = overpass_payload()["elements"]
    doubled = payload + [payload[0]]
    parsed = parse_elements(doubled)
    ids = [p.id for p in parsed]
    assert len(ids) == len(set(ids))
