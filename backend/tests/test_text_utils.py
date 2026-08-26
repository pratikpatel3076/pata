import pytest

from app.utils.text import (
    canonical_city,
    canonical_state,
    detect_script,
    expand_abbreviations,
    infer_landmark_category,
    sanitize_overpass_fragment,
    significant_tokens,
    unicode_digits_to_ascii,
)


def test_script_detection_latin():
    assert detect_script("Flat 302, Kukatpally, Hyderabad 500072") == "latin"


def test_script_detection_devanagari():
    assert detect_script("गणेश मंदिर के पास, लखनऊ") == "devanagari"


def test_script_detection_telugu():
    assert detect_script("మధురవాడ దగ్గర") == "telugu"


def test_unicode_digits_conversion():
    out, changed = unicode_digits_to_ascii("पिन २२६०१०")
    assert changed is True
    assert "226010" in out


def test_abbreviation_expansion_records_originals():
    text, corrections = expand_abbreviations("opp. Ganesh mandir, nr. bus stn")
    assert "opposite" in text
    assert "near" in text
    assert any(orig.startswith("opp") for orig, _ in corrections)
    assert all(isinstance(c, tuple) and len(c) == 2 for c in corrections)


def test_significant_tokens_drop_stopwords():
    tokens = significant_tokens("Opposite the Ganesh Temple near road")
    assert "ganesh" in tokens
    assert "temple" in tokens
    assert "the" not in tokens
    assert "road" not in tokens


def test_category_inference_temple():
    assert infer_landmark_category("Ganesh Mandir") == "temple"
    assert infer_landmark_category("St Mary's Church") == "church"
    assert infer_landmark_category("KIMS Hospital") == "hospital"


def test_canonical_aliases():
    assert canonical_city("Vizag") == "Visakhapatnam"
    assert canonical_city("Bombay") == "Mumbai"
    assert canonical_state("U.P.") == "Uttar Pradesh"
    assert canonical_state("Tamil Nadu") == "Tamil Nadu"
    assert canonical_state("TN") == "Tamil Nadu"


def test_overpass_sanitizer_removes_injection_chars():
    dirty = 'Ganesh"); node["amenity"="bank"]; //'
    clean = sanitize_overpass_fragment(dirty)
    for ch in ['"', ";", "[", "]"]:
        assert ch not in clean
