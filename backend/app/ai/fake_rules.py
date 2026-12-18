"""Keyword rules that answer the chatbot prompts when no API key is set (offline demo only).

The fake provider uses this so Swagger demos work without OpenAI. It is deliberately simple
and is NOT the product behaviour: tests script exact outputs instead, and the real model is
measured with the eval datasets (python -m app.ai.evals --real).
"""

import json
import re
from collections.abc import Callable
from datetime import date

from app.ai.guardrails import USER_CLOSE, USER_OPEN
from app.ai.providers import ProviderRequest

_INTENT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("food_question", re.compile(r"먹어도\s*(돼|되|괜찮)|먹여도|줘도\s*(돼|되)")),
    ("food_intake", re.compile(r"(주워\s*)?먹었|삼켰|먹어\s*버렸")),
    ("document", re.compile(r"진단서|검사\s*결과|처방전")),
    ("schedule", re.compile(r"예약|일정|알림|알려\s*줘|할\s*거야|갈\s*거야|예정")),
    ("diary", re.compile(r"일기|다이어리|일지")),
    ("photo_search", re.compile(r"사진.*(찾|보여|줘)|(찾|보여).*사진|그중|태그\s*빼")),
    ("disease_question", re.compile(r"(증상|질병|병)(이|은|는)?\s*(뭐|무엇|어떤)|걸리면")),
]
_RECORD = re.compile(
    r"산책|병원|진료|접종|미용|털\s*깎|놀았|다녀왔|갔다\s*왔|했어|했다|했음|기침|토했|몸무게|kg"
)
_TYPES = [
    ("walk", re.compile(r"산책|걸었")),
    ("vet", re.compile(r"병원|진료|접종|검진")),
    ("grooming", re.compile(r"미용|털\s*깎")),
    ("other", re.compile(r"놀았|카페|여행|외출|수영")),
]
_DATE = re.compile(
    r"그끄저께|그저께|그제|어제|오늘|아까|방금|엊그제|며칠\s*전|주말|\d+\s*일\s*전|"
    r"(?:지난\s*주\s*|지난\s*|이번\s*주\s*)?[월화수목금토일]요일|\d{1,2}\s*월\s*\d{1,2}\s*일|"
    r"내일|모레"
)
_TIME = re.compile(r"새벽|아침|오전|점심|오후|저녁|밤")
_CLOCK = re.compile(r"(오전|오후)\s*(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?")
_TAGS = re.compile(r"(공원|한강|애견\s*카페|카페|바다|해변|운동장|첫눈|등산)")
_HEALTH = re.compile(r"기침|토했|설사|약을?\s*먹|투약|몸무게|kg|킬로|열이")


def _user_text(request: ProviderRequest) -> str:
    text = request.input_text
    start, end = text.find(USER_OPEN), text.rfind(USER_CLOSE)
    if start != -1 and end != -1:
        return text[start + len(USER_OPEN) : end].strip()
    return text


def intent_classify(text: str) -> dict[str, object]:
    intents = [name for name, pattern in _INTENT_RULES if pattern.search(text)]
    if "food_question" in intents and "food_intake" in intents:
        intents.remove("food_intake")
    if _RECORD.search(text) and not {
        "schedule",
        "food_question",
        "disease_question",
        "photo_search",
        "diary",
    } & set(intents):
        intents.insert(0, "record")
    return {"intents": intents or ["other"]}


def record_extract(text: str) -> dict[str, object]:
    items = []
    clauses = [c for c in re.split(r"(?:하고|그리고|고\s|,|\.)\s*", text) if c.strip()] or [text]
    shared_date = _DATE.search(text)
    for clause in clauses:
        found = [name for name, pattern in _TYPES if pattern.search(clause)]
        if not found and not re.search(r"다녀왔|갔다\s*왔", clause):
            continue
        date = _DATE.search(clause) or shared_date
        time = _TIME.search(clause) or _TIME.search(text)
        clock = _CLOCK.search(clause)
        clock_time = None
        if clock:
            hour = int(clock[2]) % 12 + (12 if clock[1] == "오후" else 0)
            clock_time = f"{hour:02d}:{int(clock[3] or 0):02d}"
        kind = found[0] if found else "unclear"
        items.append(
            {
                "type": kind,
                "title": clause.strip()[:15],
                "description": clause.strip()[:100],
                "date_expression": date[0] if date else None,
                "time_expression": time[0] if time else None,
                "clock_time": clock_time,
                "tags": list(dict.fromkeys(m.replace(" ", "") for m in _TAGS.findall(clause)))[:5],
            }
        )
    return {"items": items, "health_mentioned": bool(_HEALTH.search(text))}


_SEARCH_TYPES = [
    ("walk", re.compile(r"산책")),
    ("vet", re.compile(r"병원|진료")),
    ("grooming", re.compile(r"미용")),
]
_SEARCH_WORDS = re.compile(r"바다|해변|공원|한강|카페|눈|꽃|단풍")
_SEASONS = {"봄": (3, 5), "여름": (6, 8), "가을": (9, 11)}


def photo_search(text: str, today: date | None = None) -> dict[str, object]:
    """Offline demo only: a few words, one season or year. The real model does the rest."""
    today = today or date(2026, 12, 17)
    follow_up = re.compile(r"그중|거기서|그럼|아까|말고|대신|빼고|도\s|만\s*(보여|찾)|더\s|또\s")
    edit: dict[str, object] = {
        # A complete request without a follow-up cue starts a new search (photo_search@v2).
        "reset": not follow_up.search(text),
        "date_from": None,
        "date_to": None,
        "add_keywords": list(dict.fromkeys(_SEARCH_WORDS.findall(text))),
        "add_activity_types": [name for name, pattern in _SEARCH_TYPES if pattern.search(text)],
        "add_tags": [],
        "remove_keywords": [],
        "remove_activity_types": [],
        "remove_tags": [],
        "clear": ["tags"] if re.search(r"태그\s*빼", text) else [],
    }
    year = today.year - 1 if "작년" in text else today.year if "올해" in text else None
    season = next((s for s in _SEASONS if s in text), None)
    if year and season:
        first, last = _SEASONS[season]
        end_day = 30 if last in (11,) else 31
        edit["date_from"], edit["date_to"] = (
            f"{year}-{first:02d}-01",
            f"{year}-{last:02d}-{end_day}",
        )
    elif year:
        edit["date_from"], edit["date_to"] = f"{year}-01-01", f"{year}-12-31"
    return edit


_WEIGHT = re.compile(r"(\d+(?:\.\d+)?)\s*(kg|킬로|키로|g|그램)?", re.I)
_DOC_DATE = re.compile(r"(\d{4})\s*[-./]\s*(\d{1,2})\s*[-./]\s*(\d{1,2})")
_SYMPTOM = re.compile(r"기침|토했|구토|설사|열이|절뚝|가려워|긁")
_MEDICATION = re.compile(r"약을?\s*(먹|줬)|투약|영양제")


def health_extract(text: str) -> dict[str, object]:
    """Offline demo only: finds "몸무게 4.2kg" style numbers and a few symptom words."""
    weights: list[dict[str, object]] = []
    if re.search(r"몸무게|체중|kg|킬로|키로", text):
        for m in _WEIGHT.finditer(text):
            unit = (m[2] or "").lower()
            if not unit and "몸무게" not in text and "체중" not in text:
                continue
            weights.append(
                {
                    "value": float(m[1]),
                    "unit": "kg" if unit in ("kg", "킬로", "키로") else "g" if unit else "none",
                    "date_expression": (_DATE.search(text) or [None])[0],
                }
            )
            break
    notes: list[dict[str, object]] = []
    for pattern, kind in ((_SYMPTOM, "symptom"), (_MEDICATION, "medication")):
        if pattern.search(text):
            notes.append(
                {
                    "kind": kind,
                    "text": text.strip()[:100],
                    "date_expression": (_DATE.search(text) or [None])[0],
                }
            )
    return {"weights": weights, "notes": notes}


def medical_extract(text: str) -> dict[str, object]:
    """Offline demo only: reads a plain-text certificate with "항목: 값" lines."""
    found = _DOC_DATE.search(text)
    visited_on = f"{found[1]}-{int(found[2]):02d}-{int(found[3]):02d}" if found else None
    hospital = next(
        (ln.strip() for ln in text.splitlines() if re.search(r"동물병원|동물의료|병원", ln)), ""
    )
    kind = "consultation"
    for pattern, name in (
        (r"접종|백신", "vaccination"),
        (r"처방", "prescription"),
        (r"검사", "test"),
    ):
        if re.search(pattern, text):
            kind = name
            break
    weight = re.search(r"(\d+(?:\.\d+)?)\s*kg", text, re.I)
    items = []
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z가-힣0-9 ]{1,20})\s*[:\uff1a]\s*(.{1,60})$", line)
        if m and not re.search(r"병원|날짜|일자|연락|주소|보호자|성명|몸무게|체중", m[1]):
            items.append({"name": m[1].strip(), "value": m[2].strip(), "note": ""})
    return {
        "visited_on": visited_on,
        "hospital_name": hospital[:100],
        "kind": kind,
        "summary": " ".join(text.split())[:200],
        "items": items[:30],
        "weight_kg": float(weight[1]) if weight else None,
    }


_SCHEDULE_DATE = re.compile(
    r"(?:이번\s*주\s*|다음\s*주\s*)?[월화수목금토일]요일|내일|모레|"
    r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일"
)
_WEEKDAY_CODE = {"월": "MO", "화": "TU", "수": "WE", "목": "TH", "금": "FR", "토": "SA", "일": "SU"}


def schedule_extract(text: str) -> dict[str, object]:
    """Offline demo only: one item per message with simple keyword rules."""
    kind = "other"
    for pattern, name in (
        (r"병원|접종|검진|백신", "vet"),
        (r"미용|털\s*깎", "grooming"),
        (r"산책", "walk"),
        (r"약|영양제|예방", "health"),
    ):
        if re.search(pattern, text):
            kind = name
            break
    freq, weekdays = "none", []
    if re.search(r"매일", text):
        freq = "daily"
    elif re.search(r"매주", text):
        freq = "weekly"
        weekdays = [_WEEKDAY_CODE[m] for m in re.findall(r"([월화수목금토일])요일", text)]
    elif re.search(r"매월|매달", text):
        freq = "monthly"
    elif re.search(r"매년", text):
        freq = "yearly"
    found = None if freq == "weekly" and weekdays else _SCHEDULE_DATE.search(text)
    clock = _CLOCK.search(text)
    clock_time = None
    if clock:
        hour = int(clock[2]) % 12 + (12 if clock[1] == "오후" else 0)
        clock_time = f"{hour:02d}:{int(clock[3] or 0):02d}"
    return {
        "items": [
            {
                "title": re.sub(r"\s+", " ", text).strip()[:20],
                "type": kind,
                "date_expression": found[0] if found else None,
                "clock_time": clock_time,
                "repeat_freq": freq,
                "repeat_interval": 1,
                "repeat_weekdays": weekdays,
            }
        ]
    }


_DIAGNOSIS = re.compile(
    r"진단|맞아\?|맞나|약\s*(뭐|뭘|추천|먹여|줘)|용량|몇\s*(mg|알|ml)|처방|치료\s*(법|방법)"
)
_FOOD_VERB = re.compile(
    r"(먹어도|먹여도|줘도|먹었|삼켰|먹어\s*버렸|먹은\s*것\s*같|먹은\s*듯|안\s*먹)"
)
_PARTICLE = re.compile(r"(을|를|이|가|은|는|도|만|랑)$")
_FILLER = re.compile(
    r"^(한|두|세|네|\d+|(한|두|세|네|\d+)?(조각|알|개|입|줌|봉지|주워|막|몰래|좀|많이|조금|또|이미|방금))$"
)


def _strip_particle(word: str) -> str:
    """Only from words of 3+ letters, so "포도" keeps its "도"."""
    return _PARTICLE.sub("", word) if len(word) >= 3 else word


def rag_extract(text: str) -> dict[str, object]:
    """Offline demo only: the word right before the eating verb, or before "증상/병"."""
    status = "mention"
    subject = None
    verb = _FOOD_VERB.search(text)
    if verb:
        tokens = [t for t in text[: verb.start()].split() if not _FILLER.match(t)]
        subject = _strip_particle(tokens[-1]) if tokens else None
        word = verb[0]
        if word in ("먹어도", "먹여도", "줘도"):
            status = "asking"
        elif re.search(r"안\s*먹", word):
            status = "not_ate"
        elif re.search(r"것\s*같|듯|혹시|모르", text):
            status = "maybe_ate"
        else:
            status = "ate"
    else:
        disease = re.search(
            r"(\S+?)(?:의|이|가|은|는)?\s*(?:증상|질병|병)|(\S+?)(?:에)?\s*걸리면", text
        )
        if disease:
            subject = (disease[1] or disease[2] or "").strip() or None
            status = "asking"
    return {
        "subject": subject or None,
        "status": status,
        "asks_diagnosis_or_prescription": bool(_DIAGNOSIS.search(text)),
    }


RULES: dict[str, Callable[[str], dict[str, object]]] = {
    "schedule_extract": schedule_extract,
    "health_extract": health_extract,
    "medical_extract": medical_extract,
    "intent_classify": intent_classify,
    "record_extract": record_extract,
    "photo_search": photo_search,
    "rag_extract": rag_extract,
}


def handle(request: ProviderRequest) -> str | None:
    """Answer known chatbot prompts; None for anything else."""
    name = request.prompt_ref.partition("@")[0]
    rule = RULES.get(name)
    if rule is None:
        return None
    return json.dumps(rule(_user_text(request)), ensure_ascii=False)
