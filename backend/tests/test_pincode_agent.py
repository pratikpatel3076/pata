import pytest

from app.agents.pincode import PincodeAgent
from app.models.schemas import ParsedAddress
from app.services.pincode_data import PincodeDataset


def make_parsed(**kwargs):
    defaults = dict(
        house=None,
        street=None,
        locality=None,
        city=None,
        district=None,
        state=None,
        pincode=None,
        landmark=None,
    )
    defaults.update(kwargs)
    return ParsedAddress(**defaults)


@pytest.fixture
def agent(dataset):
    return PincodeAgent(dataset)


def test_dataset_loaded(dataset):
    assert dataset.loaded
    assert len(dataset.rows) > 100


def test_exact_pincode_match(agent):
    outcome = agent.verify(make_parsed(pincode="530048", locality="Madhurawada"))
    assert outcome.evidence.valid is True
    assert any(m.pincode == "530048" for m in outcome.evidence.matches)
    assert outcome.centroid is not None


def test_pincode_normalization(agent, dataset):
    rows = dataset.by_pin("530048")
    assert rows
    from app.services.pincode_data import normalize_pincode

    assert normalize_pincode("530048") == "530048"
    assert normalize_pincode(" 530 048 ") == "530048"
    assert normalize_pincode("5300") is None
    assert normalize_pincode(None) is None


def test_invalid_pincode_flagged(agent):
    outcome = agent.verify(make_parsed(pincode="999999"))
    assert outcome.evidence.valid is False
    assert any("does not exist" in w for w in outcome.warnings)


def test_wrong_pincode_suggested(agent):
    parsed = make_parsed(
        pincode="500034",
        locality="Madhurawada",
        city="Visakhapatnam",
    )
    outcome = agent.verify(parsed)
    assert outcome.evidence.suggested_pincode == "530048"
    assert any(c.field == "pincode" for c in outcome.corrections)
    assert any(c.original == "500034" and c.corrected == "530048" for c in outcome.corrections)


def test_missing_pincode_filled_from_locality(agent):
    parsed = make_parsed(locality="Vaishali Nagar", state="Rajasthan")
    outcome = agent.verify(parsed)
    assert outcome.evidence.suggested_pincode == "302021"
    filled = [c for c in outcome.corrections if c.field == "pincode" and c.original == "(missing)"]
    assert filled


def test_real_world_gpo_office_name_matches_dataset(agent):
    parsed = make_parsed(locality="Visakhapatnam G.P.O.", city="Visakhapatnam")
    outcome = agent.verify(parsed)
    assert outcome.evidence.suggested_pincode == "530001"
    assert outcome.best_row is not None and outcome.best_row.office == "Visakhapatnam G.P.O."


def test_fuzzy_transliterated_locality(agent):
    results = agent.dataset.fuzzy_search("Gomti Nagar", restrict_state="Uttar Pradesh")
    assert results
    row, score = results[0]
    assert row.pincode == "226010"


def test_fuzzy_search_regional_script_no_crash(agent):
    results = agent.dataset.fuzzy_search("गोमती नगर")
    assert isinstance(results, list)


def test_centroid_is_area_not_house_point(agent):
    outcome = agent.verify(make_parsed(pincode="110001"))
    assert outcome.centroid is not None
    assert outcome.evidence.note != "exact"


def test_same_name_localities_multiple_states(agent):
    results = agent.dataset.fuzzy_search("Shastri Nagar")
    pincodes = {row.pincode for row, _ in results}
    assert len(pincodes) >= 2


def test_missing_dataset_graceful(tmp_path):
    ds = PincodeDataset()
    agent = PincodeAgent(ds)
    outcome = agent.verify(make_parsed(pincode="530048"))
    assert outcome.evidence.dataset_loaded is False
    assert any("dataset missing" in w.lower() for w in outcome.warnings)
