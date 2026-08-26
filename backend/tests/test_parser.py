import pytest

from app.agents.parser import ParserAgent
from app.services.llm import LLMAdapter


@pytest.fixture
def parser():
    return ParserAgent(LLMAdapter(base_url=None, api_key=None, model="x", timeout_s=1))


@pytest.mark.asyncio
async def test_basic_parse(parser):
    outcome = await parser.parse("Flat 302, Sri Sai Residency, Kukatpally, Hyderabad 500072")
    p = outcome.parsed
    assert p.house == "Flat 302"
    assert p.locality and "Sai Residency" in p.locality
    assert p.city == "Hyderabad"
    assert p.pincode == "500072"
    assert p.script == "latin"


def _find_correction(outcome, field):
    return [c for c in outcome.corrections if c.field == field]


@pytest.mark.asyncio
async def test_pincode_extraction(parser):
    outcome = await parser.parse("12 MG Road, Bengaluru, Karnataka - 560001")
    assert outcome.parsed.pincode == "560001"
    assert outcome.parsed.state == "Karnataka"


@pytest.mark.asyncio
async def test_landmark_relation_english(parser):
    outcome = await parser.parse(
        "Opposite Ganesh Temple, near Ramesh Colony, Madhurawada, Visakhapatnam 530048"
    )
    p = outcome.parsed
    assert p.relation == "opposite"
    assert "Ganesh" in (p.landmark or "")
    assert p.landmark_category == "temple"


@pytest.mark.asyncio
async def test_landmark_relation_hinglish_postposition(parser):
    outcome = await parser.parse("Mandir ke samne wali gali, Sector 22, Chandigarh 160022")
    p = outcome.parsed
    assert p.relation == "opposite"
    assert p.pincode == "160022"


@pytest.mark.asyncio
async def test_hinglish_near(parser):
    outcome = await parser.parse("Ganesh mandir ke paas, Gomti Nagar, Lucknow")
    p = outcome.parsed
    assert p.relation == "near"
    assert "mandir" in (p.landmark or "").lower()


@pytest.mark.asyncio
async def test_regional_script_detected_and_digits(parser):
    outcome = await parser.parse("गणेश मंदिर के पास, गोमती नगर, लखनऊ २२६०१०")
    p = outcome.parsed
    assert p.script in ("devanagari", "mixed")
    assert p.pincode == "226010"
    assert any(c.field == "digits" for c in outcome.corrections)


@pytest.mark.asyncio
async def test_city_alias_recorded_as_correction(parser):
    outcome = await parser.parse("Near Rly Station, Madhurawada, Vizag 530048")
    city_corr = _find_correction(outcome, "city")
    assert outcome.parsed.city is not None
    assert any(c.corrected == "Visakhapatnam" for c in city_corr) or outcome.parsed.city == "Vizag"


@pytest.mark.asyncio
async def test_malformed_input_does_not_crash(parser):
    outcome = await parser.parse("!!!!")
    assert outcome.parsed.pincode is None


@pytest.mark.asyncio
async def test_corrections_are_reversible_records(parser):
    outcome = await parser.parse("opp. Hanuman Mandir, Sector 18 Noida 201301")
    for c in outcome.corrections:
        assert hasattr(c, "original") and hasattr(c, "corrected") and hasattr(c, "reason")


@pytest.mark.asyncio
async def test_normalized_address_contains_parts(parser):
    outcome = await parser.parse("Flat 402, Green Park, Banjara Hills, Hyd 500034")
    norm = outcome.normalized_address.lower()
    assert "green park" in norm or "banjara" in norm
