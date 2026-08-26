import pytest

from app.models.schemas import LandmarkEvidence, ParsedAddress
from app.services.scoring import Candidate, ScoringContext, ScoringEngine


def make_ctx(**kwargs):
    parsed = ParsedAddress(
        house=None, street=None, locality="Madhurawada", city="Visakhapatnam",
        district=None, state="Andhra Pradesh", pincode="530048",
        landmark="Ganesh Temple", landmark_category="temple", relation="near",
    )
    ctx = ScoringContext(
        parsed=kwargs.pop("parsed", parsed),
        pin_centroid_lat=kwargs.pop("pin_lat", 17.8415),
        pin_centroid_lon=kwargs.pop("pin_lon", 83.3370),
        pin_district="Visakhapatnam",
        pin_state="Andhra Pradesh",
        landmarks=kwargs.pop("landmarks", []),
        weights={
            "pincode": 25, "locality": 20, "city_state": 15,
            "landmark_name": 20, "relation_distance": 15, "street_text": 5,
        },
    )
    return ctx


def lm(name="Sri Ganesh Temple", lat=17.8420, lon=83.3375, score=0.9):
    return LandmarkEvidence(
        id=f"node/{name.replace(' ', '')}",
        name=name,
        category="temple",
        latitude=lat,
        longitude=lon,
        name_match_score=score,
        matched_via="name",
    )


def test_landmark_candidate_scores_high():
    engine = ScoringEngine({"pincode": 25, "locality": 20, "city_state": 15,
                            "landmark_name": 20, "relation_distance": 15, "street_text": 5})
    ctx = make_ctx(landmarks=[lm()])
    cand = Candidate(
        id="c1", label="Sri Ganesh Temple", source="osm_landmark",
        lat=17.8420, lon=83.3375, admin_district="Visakhapatnam", matched_landmark_id="node/SriGaneshTemple",
    )
    result = engine.score(cand, ctx)
    assert result.score >= 80
    assert "landmark_name" in result.available_components
    assert result.distance_to_landmark_m is not None and result.distance_to_landmark_m < 10


def test_pincode_component_capped_for_self_sourced():
    engine = ScoringEngine({"pincode": 100})
    ctx = make_ctx()
    cand = Candidate(id="c2", label="Pincode centroid", source="pincode", lat=17.8415, lon=83.3370)
    result = engine.score(cand, ctx)
    assert result.components["pincode"] <= 0.71
    assert result.score <= 75


def test_far_candidate_gets_zero_pincode_points():
    engine = ScoringEngine({"pincode": 25})
    ctx = make_ctx()
    cand = Candidate(id="c3", label="Far away", source="nominatim", lat=19.0760, lon=72.8777)
    result = engine.score(cand, ctx)
    assert result.components["pincode"] == 0.0
    assert result.score == 0


def test_weights_normalization_without_landmark():
    parsed_no_landmark = ParsedAddress(
        house=None, street=None, locality="Madhurawada", city="Visakhapatnam",
        district=None, state=None, pincode="530048",
        landmark=None, landmark_category=None, relation=None,
    )
    engine = ScoringEngine({"pincode": 25, "locality": 20, "city_state": 15,
                            "landmark_name": 20, "relation_distance": 15, "street_text": 5})
    ctx = make_ctx(parsed=parsed_no_landmark)
    cand = Candidate(id="c4", label="Madhurawada S.O", source="dataset_locality",
                     lat=17.8415, lon=83.3370, admin_district="Visakhapatnam", admin_state="Andhra Pradesh")
    result = engine.score(cand, ctx)
    assert "landmark_name" not in result.available_components
    assert "relation_distance" not in result.available_components
    assert result.score >= 70


def test_relation_distance_band_scoring():
    engine = ScoringEngine({"relation_distance": 100})
    ctx = make_ctx(landmarks=[lm(lat=17.8430, lon=83.3380)])
    close = Candidate(id="c5a", label="near temple", source="dataset_locality", lat=17.8435, lon=83.3385,
                      matched_landmark_id=None)
    far = Candidate(id="c5b", label="far away", source="dataset_locality", lat=18.0, lon=83.6,
                    matched_landmark_id=None)
    near_score = engine.score(close, ctx).components["relation_distance"]
    far_score = engine.score(far, ctx).components["relation_distance"]
    assert near_score > far_score
    assert far_score < 0.2


def test_conflicting_candidates_different_scores():
    engine = ScoringEngine({"pincode": 25, "locality": 20})
    ctx = make_ctx()
    a = Candidate(id="c6a", label="Madhurawada", source="dataset_locality", lat=17.8415, lon=83.3370)
    b = Candidate(id="c6b", label="Kukatpally", source="dataset_locality", lat=17.4849, lon=78.4138)
    sa = engine.score(a, ctx)
    sb = engine.score(b, ctx)
    assert sa.score > sb.score + 30


def test_score_bounds_enforced():
    engine = ScoringEngine({"pincode": 50, "locality": 50})
    ctx = make_ctx()
    perfect = Candidate(id="c7", label="Madhurawada S.O Madhurawada", source="dataset_locality",
                        lat=17.8415, lon=83.3370, admin_district="Visakhapatnam")
    result = engine.score(perfect, ctx)
    assert 0 <= result.score <= 99
