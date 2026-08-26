import logging
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from app.models.schemas import Correction, ParsedAddress
from app.services.llm import LLMAdapter
from app.utils.text import (
    ENGLISH_RELATION_WORDS,
    HINGLISH_RELATION_PHRASES,
    canonical_city,
    canonical_state,
    detect_script,
    expand_abbreviations,
    infer_landmark_category,
    language_label,
    unicode_digits_to_ascii,
)

logger = logging.getLogger("pata.parser")

HOUSE_RE = re.compile(
    r"(?:(?:h\.?\s*no\.?|house\s*(?:no\.?)?|door\s*no\.?|d\.?no\.?|flat|plot|room|unit|shop|block|wing|tower|floor)\s*[:\-]?\s*[A-Za-z0-9/\-]+)",
    re.IGNORECASE,
)

STREET_SUFFIX_RE = re.compile(
    r"\b(road|rd|street|st\b|lane|marg|gali|gally|path|veedhi|salai|cross|main road|byway|nagar)\b",
    re.IGNORECASE,
)

LOCALITY_HINT_RE = re.compile(
    r"\b(colony|coloney|layout|extension|nagar|vihar|puram|pura|palli|sector|phase|enclave|apartment|apartments|"
    r"society|soc|housing|board|complex|estate|hills|hill|park|township|ward|division|area|bagicha|"
    r"residency|residency|heights|towers|villa|villas|homes|mohalla|locality)\b",
    re.IGNORECASE,
)

DESCRIPTOR_WORDS = {
    "wali", "wala", "wale", "gali", "gally", "lane", "road", "marg",
    "street", "veedhi", "salai", "path", "cross",
}


@dataclass
class ParseOutcome:
    parsed: ParsedAddress
    corrections: List[Correction] = field(default_factory=list)
    normalized_address: str = ""
    notes: List[str] = field(default_factory=list)
    llm_used: bool = False


class ParserAgent:
    def __init__(self, llm: LLMAdapter):
        self.llm = llm

    async def parse(self, raw: str) -> ParseOutcome:
        corrections: List[Correction] = []
        notes: List[str] = []

        text, digits_changed = unicode_digits_to_ascii(raw)
        if digits_changed:
            corrections.append(
                Correction(
                    field="digits",
                    original=raw[:80],
                    corrected=text[:80],
                    reason="Regional numerals converted to ASCII for parsing",
                    evidence="unicode digit mapping (reversible; originals preserved here and in UI)",
                )
            )

        script = detect_script(raw)
        language = language_label(script)
        if script != "latin":
            notes.append(f"Detected {script} script ({language}); transliteration-aware matching enabled.")

        expanded, abbr_corrections = expand_abbreviations(text)
        for orig, repl in abbr_corrections:
            corrections.append(
                Correction(
                    field="abbreviation",
                    original=orig,
                    corrected=repl,
                    reason="Expanded common Indian address abbreviation",
                    evidence="PATA abbreviation table",
                )
            )
        text = expanded

        pincode = self._extract_pincode(text)
        if pincode:
            text = re.sub(r"(?<!\d)[1-9][0-9]{5}(?!\d)", " ", text)
            text = re.sub(r"\s*[-–]\s*$", "", text)
        segments = [seg.strip(" ,.-") for seg in text.split(",") if seg.strip(" ,.-")]

        relation, landmark, landmark_span, street_tail = self._extract_relation_landmark(segments)

        house, street, locality, remaining = self._split_components(
            segments, landmark_span, fallback_locality=True
        )
        if street_tail and not street:
            street = street_tail

        city, state, city_correction = self._extract_city_state(remaining)
        if city_correction:
            corrections.append(city_correction)

        parsed = ParsedAddress(
            house=house,
            street=street or None,
            locality=locality or None,
            city=city,
            state=state,
            district=None,
            pincode=pincode,
            landmark=landmark or None,
            landmark_category=infer_landmark_category(landmark) if landmark else None,
            relation=relation,
            script=script,
            language=language,
            raw_tokens=segments,
        )

        structured_enough = bool(pincode) or bool(city and locality) or bool(locality and len(segments) >= 3)
        if not structured_enough and self.llm.available:
            await self._llm_assist(parsed, raw, corrections)
            notes.append("LLM assist used for difficult/transliterated parsing.")

        normalized = self._normalize_output(parsed)
        return ParseOutcome(
            parsed=parsed,
            corrections=corrections,
            normalized_address=normalized,
            notes=notes,
            llm_used=self.llm.available and any(c.reason.startswith("LLM") for c in corrections),
        )

    @staticmethod
    def _extract_pincode(text: str) -> Optional[str]:
        matches = re.findall(r"(?<!\d)([1-9][0-9]{5})(?!\d)", text)
        return matches[-1] if matches else None

    @staticmethod
    def _extract_relation_landmark(segments: List[str]) -> Tuple[Optional[str], Optional[str], Optional[int], Optional[str]]:
        for idx, seg in enumerate(segments):
            low = seg.lower().strip()
            if not low:
                continue
            for phrase, canon in sorted(HINGLISH_RELATION_PHRASES.items(), key=lambda kv: -len(kv[0])):
                esc = re.escape(phrase)
                m_post = re.search(rf"^(.{{2,60}}?)\s+{esc}\b(?:\s+(\S.*?))?\s*\.?$", low)
                if m_post and m_post.group(1).strip():
                    lm_start, lm_end = m_post.span(1)
                    lm_text = seg.strip()[lm_start:lm_end]
                    street_tail = None
                    tail = (m_post.group(2) or "").strip()
                    tail_tokens = [t for t in tail.split() if t]
                    if tail and all(t.rstrip(".") in DESCRIPTOR_WORDS for t in tail_tokens):
                        street_tail = tail if "gali" not in tail else f"gali {tail}"
                    return canon, _clean_landmark(lm_text), idx, street_tail or None
                m_pre = re.search(rf"\b{esc}\s+(.{{2,60}})$", low)
                if m_pre:
                    start, end = m_pre.span(1)
                    lm_text = seg.strip()[start:end]
                    return canon, _clean_landmark(lm_text), idx, None
            tokens = re.split(r"[\s\-]+", low)
            stripped_tokens = [t.strip(".") for t in tokens]
            for i, tok_clean in enumerate(stripped_tokens):
                canon = ENGLISH_RELATION_WORDS.get(tok_clean)
                if not canon:
                    continue
                rest_idx = [
                    j for j, t in enumerate(stripped_tokens[i + 1:], start=i + 1)
                    if t and t not in ("to", "of", "the", "my", "our")
                ]
                if rest_idx:
                    char_positions = _token_char_spans(seg, tokens)
                    start = char_positions[rest_idx[0]][0]
                    end = char_positions[rest_idx[-1]][1]
                    lm_text = seg.strip()[start:end]
                    return canon, _clean_landmark(lm_text), idx, None
        return None, None, None, None

    def _extract_city_state(self, segments: List[str]) -> Tuple[Optional[str], Optional[str], Optional[Correction]]:
        state = None
        correction = None
        for seg in segments:
            maybe_state = canonical_state(seg)
            if maybe_state:
                state = maybe_state
                break

        city = None
        for seg in reversed(segments):
            alias = canonical_city(seg)
            if alias:
                city = alias
                if seg.strip().lower() != alias.lower():
                    correction = Correction(
                        field="city",
                        original=seg.strip(),
                        corrected=alias,
                        reason="Canonicalized city name from common alias/older name",
                        evidence="PATA city alias table",
                    )
                break

        if city is None:
            for seg in reversed(segments):
                low_seg = seg.lower()
                if 2 <= len(low_seg) <= 30 and STREET_SUFFIX_RE.search(low_seg) is None:
                    if LOCALITY_HINT_RE.search(low_seg):
                        continue
                    guess = canonical_state(low_seg)
                    if guess:
                        continue
                    city = seg.title() if low_seg.islower() or low_seg.isupper() else seg
                    break

        return city, state, correction

    @staticmethod
    def _split_components(
        segments: List[str],
        landmark_span: Optional[int],
        fallback_locality: bool = False,
    ) -> Tuple[Optional[str], Optional[str], Optional[str], List[str]]:
        house = None
        street = None
        locality_candidates: List[str] = []
        consumed: set = set()

        for idx, seg in enumerate(segments):
            if HOUSE_RE.fullmatch(seg) or (idx == 0 and re.search(r"\d", seg) and HOUSE_RE.search(seg)):
                house = seg
                consumed.add(idx)
                break

        for idx, seg in enumerate(segments):
            if idx in consumed or (landmark_span is not None and idx == landmark_span):
                continue
            if STREET_SUFFIX_RE.search(seg.lower()):
                street = seg
                consumed.add(idx)
                break

        for idx, seg in enumerate(segments):
            if idx in consumed or (landmark_span is not None and idx == landmark_span):
                continue
            low = seg.lower()
            if canonical_state(low) or canonical_city(low):
                continue
            if LOCALITY_HINT_RE.search(low):
                locality_candidates.append((len(seg), idx, seg))

        locality = None
        if locality_candidates:
            best = sorted(locality_candidates, key=lambda t: (-t[0], t[1]))[0]
            locality = best[2]
            consumed.add(best[1])
        elif fallback_locality:
            leftovers = [
                (len(seg), i, seg)
                for i, seg in enumerate(segments)
                if i not in consumed
                and (landmark_span is None or i != landmark_span)
                and len(seg) >= 4
                and not canonical_state(seg.lower())
            ]
            if leftovers:
                best = sorted(leftovers, key=lambda t: (-t[0], t[1]))[0]
                locality = best[2]
                consumed.add(best[1])

        remaining = [
            seg for i, seg in enumerate(segments)
            if i not in consumed and (landmark_span is None or i != landmark_span) and seg
        ]
        return house, street, locality, remaining

    async def _llm_assist(self, parsed: ParsedAddress, raw: str, corrections: List[Correction]) -> None:
        system = (
            "You are an expert at parsing Indian postal addresses, including Hinglish, transliterated "
            "and regional-script addresses. Reply ONLY with a JSON object with keys: house, street, "
            "locality, city, district, state, pincode, landmark, relation. Use null when unknown. "
            "relation must be one of: opposite, near, behind, beside, inside, in_front or null. "
            "Never invent values."
        )
        result = await self.llm.chat_json(system, raw)
        if not result or not isinstance(result, dict):
            return
        mapping = {
            "house": "house",
            "street": "street",
            "locality": "locality",
            "city": "city",
            "district": "district",
            "state": "state",
            "pincode": "pincode",
            "landmark": "landmark",
        }
        for key, attr in mapping.items():
            value = result.get(key)
            if isinstance(value, str) and value.strip() and not getattr(parsed, attr):
                setattr(parsed, attr, value.strip())
                corrections.append(
                    Correction(
                        field=key,
                        original="(unparsed)",
                        corrected=value.strip(),
                        reason=f"LLM assist extracted {key} from difficult input",
                        evidence=f"model:{parsed.script} deterministic parse was insufficient",
                    )
                )
        relation = result.get("relation")
        if relation in ("opposite", "near", "behind", "beside", "inside", "in_front") and not parsed.relation:
            parsed.relation = relation
        category = result.get("landmark_category")
        if isinstance(category, str) and category.strip() and not parsed.landmark_category:
            parsed.landmark_category = category.strip()

    @staticmethod
    def _normalize_output(parsed: ParsedAddress) -> str:
        parts: List[str] = []
        if parsed.house:
            parts.append(parsed.house)
        if parsed.street:
            parts.append(parsed.street)
        if parsed.locality:
            parts.append(parsed.locality)
        if parsed.city:
            parts.append(parsed.city)
        tail_bits = [b for b in (parsed.district, parsed.state) if b and b not in parts]
        if tail_bits:
            parts.append(", ".join(tail_bits))
        out = ", ".join(parts)
        if parsed.pincode:
            out = f"{out} - {parsed.pincode}" if out else parsed.pincode
        return out


def _clean_landmark(text: str) -> str:
    cleaned = text.strip(" .-")
    cleaned = re.sub(r"^(the|a|an|shri|shree|sri|smt|mr|mrs)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s+(wala|wali|wale)$", "", cleaned, flags=re.IGNORECASE)
    return cleaned.strip()


def _token_char_spans(text: str, tokens: List[str]) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    low_text = text.lower()
    pos = 0
    for tok in tokens:
        idx = low_text.find(tok, pos)
        if idx == -1:
            spans.append((0, 0))
        else:
            spans.append((idx, idx + len(tok)))
            pos = idx + len(tok)
    return spans
