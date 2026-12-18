"""Mask personal identifiers before any text leaves for an external AI service (NFR-008).

Masking is best-effort, not guaranteed de-identification. `uncertain` flags text that may still
hold identifiers (long digit runs, leftover contact labels) so callers such as the medical
document flow (step 9) can hold the request and ask the user (NFR-007).
"""

import re
from dataclasses import dataclass, field

_SIDO = (
    "서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주|"
    "충청북도|충청남도|전라북도|전라남도|경상북도|경상남도|제주특별자치도|강원특별자치도|"
    "전북특별자치도"
)

# Order matters: resident numbers before phones (both are digit runs).
_RULES: list[tuple[str, re.Pattern[str], str]] = [
    (
        "resident_number",
        re.compile(r"(?<!\d)\d{6}\s?-\s?[1-8]\d{6}(?!\d)"),
        "[주민등록번호]",
    ),
    (
        "email",
        re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
        "[이메일]",
    ),
    (
        "phone",
        re.compile(
            r"(?<!\d)(?:\+82[-\s]?|0)(?:1[016789]|2|[3-6][1-5]|70|50\d)"
            r"[-\s.)]?\d{3,4}[-\s.]?\d{4}(?!\d)"
        ),
        "[전화번호]",
    ),
    (
        "address",
        re.compile(
            rf"(?:{_SIDO})(?:특별시|광역시|특별자치시|도)?\s*"
            r"(?:\S+(?:시|군|구)\s*)+"
            r"(?:\S+(?:로|길|동|읍|면|리)\s*)+"
            r"(?:\d+(?:-\d+)?(?:번지|번길)?)?"
            r"(?:\s*\d+동)?(?:\s*\d+호)?"
        ),
        "[주소]",
    ),
    (
        "road_address",
        # "테헤란로 123", "보라매로5길 15-3" without a city prefix
        re.compile(r"\S+(?:로|길)\s?\d+(?:번?길)?\s?\d+(?:-\d+)?(?:\s*\d+동)?(?:\s*\d+호)?"),
        "[주소]",
    ),
]

_DIGIT_RUN = re.compile(r"\d[\d\s.-]{7,}\d")
_DATE = re.compile(r"^\d{4}[-.]\d{1,2}[-.]\d{1,2}$")
_CONTACT_LABEL = re.compile(
    r"(연락처|전화|휴대폰|핸드폰|주소|주민번호|주민등록)\s*[:\uff1a]?[^\n]{0,15}?\d"
)


def _has_long_number(text: str) -> bool:
    """9+ digits in one run (ignoring spaces, dots, dashes), except plain dates."""
    for match in _DIGIT_RUN.finditer(text):
        run = match.group().strip()
        if _DATE.match(run):
            continue
        if sum(ch.isdigit() for ch in run) >= 9:
            return True
    return False


@dataclass(frozen=True)
class MaskResult:
    text: str
    counts: dict[str, int] = field(default_factory=dict)
    uncertain: bool = False

    @property
    def masked(self) -> int:
        return sum(self.counts.values())


def mask(text: str) -> MaskResult:
    counts: dict[str, int] = {}
    for name, pattern, replacement in _RULES:
        text, n = pattern.subn(replacement, text)
        if n:
            key = "address" if name == "road_address" else name
            counts[key] = counts.get(key, 0) + n
    uncertain = _has_long_number(text) or bool(_CONTACT_LABEL.search(text))
    return MaskResult(text=text, counts=counts, uncertain=uncertain)
