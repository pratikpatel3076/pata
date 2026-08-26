import pytest

from app.agents.pincode import PincodeAgent
from app.agents.self_check import GateConfig, SelfCheckAgent, confidence_level
from app.models.schemas import LandmarkEvidence, ParsedAddress
from app.services.scoring import Candidate, ScoringContext, ScoringEngine


@pytest.fixture
def agent(dataset):
    return PincodeAgent(dataset)


def make_parsed(**kw):
    return ParsedAddress(
        house=None, street=None, locality=kw.get("locality"), city=kw.get("city"),
        district=None, state=kw.get("state"), pincode=kw.get("pincode"),
        landmark=kw.get("landmark"), landmark_category=None, relation=kw.get("relation"),
    )


def score_all(engine, ctx, cands):
    out = [engine.score(c, ctx) for c in cands]
    out.sort(key=lambda s: (-s.score, s.id))
    return out


def test_confidence_thresholds():
    cfg = GateConfig(high=80, medium=60)
    assert confidence_level(80, cfg) == "HIGH"
    assert confidence_level(79, cfg) == "MEDIUM"
    assert confidence_level(60, cfg) == "MEDIUM"
    assert confidence_level(59, cfg) == "LOW"
    assert confidence_level(0, cfg) == "LOW"


def test_ambiguous_candidates_force_low(dataset, agent):
    parsed = make_parsed(locality="Shastri Nagar", landmark="Hanuman Mandir", relation="near")
    pin_out = agent.verify(parsed)
    engine = ScoringEngine()
    ctx = ScoringContext(
        parsed=parsed,
        pin_centroid_lat=None,
        pin_centroid_lon=None,
        landmarks=[
            LandmarkEvidence(id="n/1", name="Hanuman Mandir", latitude=28.6712, longitude=77.1812, name_match_score=0.8),
            LandmarkEvidence(id="n/2", name="Hanuman Mandir", latitude=26.2989, longitude=73.0166, name_match_score=0.8),
        ],
    )
    cands = [
        Candidate(id="a", label="Hanuman Mandir (Delhi)", source="osm_landmark",
                  lat=28.6712, lon=77.1812, matched_landmark_id="n/1"),
        Candidate(id="b", label="Hanuman Mandir (Jodhpur)", source="osm_landmark",
                  lat=26.2989, lon=73.0166, matched_landmark_id="n/2"),
    ]
    scored = score_all(engine, ctx, cands)
    reviewer = SelfCheckAgent(GateConfig(high=80, medium=60))
    review = reviewer.review(parsed, pin_out, ctx.landmarks, cands, scored, engine, dataset_loaded=True)
    assert review.force_low is True or review.adjusted_confidence < 60


def test_claimed_landmark_missing_penalty(dataset, agent):
    parsed = make_parsed(pincode="530048", locality="Madhurawada", landmark="Nonexistent Palace")
    pin_out = agent.verify(parsed)
    engine = ScoringEngine()
    ctx = ScoringContext(
        parsed=parsed,
        pin_centroid_lat=17.8415,
        pin_centroid_lon=83.3370,
        landmarks=[],
    )
    cands = [Candidate(id="p", label="Pincode centroid", source="pincode", lat=17.8415, lon=83.3370)]
    scored = score_all(engine, ctx, cands)
    reviewer = SelfCheckAgent(GateConfig(high=80, medium=60))
    review = reviewer.review(parsed, pin_out, [], cands, scored, engine, dataset_loaded=True)
    assert any("landmark not found" in p for p in review.report.penalties)
    assert review.report.adjusted_confidence < 80


def test_invalid_pincode_downgrade(dataset, agent):
    parsed = make_parsed(pincode="999999")
    pin_out = agent.verify(parsed)
    engine = ScoringEngine()
    ctx = ScoringContext(
        parsed=parsed,
        pin_centroid_lat=None,
        pin_centroid_lon=None,
        landmarks=[],
    )
    cands = [Candidate(id="g", label="Geocoded guess", source="nominatim", lat=17.84, lon=83.34)]
    scored = score_all(engine, ctx, cands)
    reviewer = SelfCheckAgent(GateConfig(high=80, medium=60))
    review = reviewer.review(parsed, pin_out, [], cands, scored, engine, dataset_loaded=True)
    assert any(p.startswith("-20") for p in review.report.penalties)


def test_wrong_but_recoverable_pincode_gets_correction_penalty(dataset, agent):
    parsed = make_parsed(pincode="999999", locality="Madhurawada")
    pin_out = agent.verify(parsed)
    assert pin_out.evidence.suggested_pincode == "530048"
    engine = ScoringEngine()
    ctx = ScoringContext(
        parsed=parsed,
        pin_centroid_lat=17.8415,
        pin_centroid_lon=83.3370,
    )
    cands = [Candidate(id="p", label="Madhurawada S.O", source="dataset_locality",
                       lat=17.8415, lon=83.3370, admin_district="Visakhapatnam")]
    scored = score_all(engine, ctx, cands)
    reviewer = SelfCheckAgent(GateConfig(high=80, medium=60))
    review = reviewer.review(parsed, pin_out, [], cands, scored, engine, dataset_loaded=True)
    assert any("pincode correction" in p for p in review.report.penalties)


def test_dataset_missing_caps_confidence(agent):
    from app.services.pincode_data import PincodeDataset

    empty_agent = PincodeAgent(PincodeDataset())
    parsed = make_parsed(pincode="530048", locality="Madhurawada")
    pin_out = empty_agent.verify(parsed)
    engine = ScoringEngine()
    ctx = ScoringContext(parsed=parsed)
    cands = [Candidate(id="x", label="guess", source="nominatim", lat=17.84, lon=83.34)]
    scored = score_all(engine, ctx, cands)
    reviewer = SelfCheckAgent(GateConfig(high=80, medium=60))
    review = reviewer.review(parsed, pin_out, [], cands, scored, engine, dataset_loaded=False)
    assert review.report.adjusted_confidence <= 55
