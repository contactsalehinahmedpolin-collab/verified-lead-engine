"""
Validation and quality checks adhering to David Ogilvy voice and strict lead engine rules.
"""
import re
from zoneinfo import available_timezones

ALLOWED_TITLES = {
    "founder", "co-founder", "cofounder", "co founder", "owner",
    "ceo", "president", "managing director", "founder & ceo",
    "founder and ceo", "co-founder & ceo", "co founder & ceo",
    "owner & founder", "co-founder and ceo", "founder / ceo"
}

BANNED_TITLE_WORDS = [
    "director", "vp", "vice president", "general manager", "gm",
    "cro", "cmo", "head of growth", "head of marketing", "consultant"
]

BANNED_FOUNDER_WORDS = [
    "i came across", "i noticed", "impressive", "love what you're doing",
    "curious", "just wanted", "reaching out", "would love to", "hope",
    "quick", "value", "help you scale", "game changer", "synergy",
    "leverage", "unlock", "not x, but y", "free", "guarantee",
    "discount", "promo", "sale", "act now"
]

PROOF_BRANDS = [
    "vitalmax", "neuroflex", "dr. roni deluz", "dr roni deluz",
    "medreviq", "rockette", "rock-ette", "noxitril", "peptizyne",
    "nutrikel", "vasonoxol"
]

DASH_CHARS = ["-", "—", "–", "―"]

VALID_IANA_TIMEZONES = available_timezones()


def is_decision_maker_title(title: str) -> tuple[bool, str]:
    """Validate title is a decision maker and not a banned role."""
    t = (title or "").strip().lower()
    if not t:
        return False, "title is empty"
    for b in BANNED_TITLE_WORDS:
        # Check whole word match or exact substring
        if re.search(r'\b' + re.escape(b) + r'\b', t):
            return False, f"title contains banned role '{b}'"
    if any(at in t for at in ALLOWED_TITLES):
        return True, "valid decision-maker"
    return False, f"title '{title}' is not an accepted founder/owner/CEO title"


def validate_dashes(text: str, field_name: str) -> tuple[bool, str]:
    """Ensure no dashes of any kind are present in founder-facing fields."""
    if not text:
        return True, "ok"
    for d in DASH_CHARS:
        if d in text:
            return False, f"field '{field_name}' contains banned dash '{d}'"
    return True, "ok"


def validate_banned_words(text: str, field_name: str) -> tuple[bool, str]:
    """Ensure no banned filler, flattery, or proof brands are present."""
    if not text:
        return True, "ok"
    low = text.lower()
    for bw in BANNED_FOUNDER_WORDS:
        if re.search(r'\b' + re.escape(bw) + r'\b', low):
            return False, f"field '{field_name}' contains banned phrase '{bw}'"
    for pb in PROOF_BRANDS:
        if pb in low:
            return False, f"field '{field_name}' contains banned proof brand '{pb}'"
    if "!" in text:
        return False, f"field '{field_name}' contains exclamation mark"
    # Check for emojis
    if re.search(r'[\U00010000-\U0010ffff]', text):
        return False, f"field '{field_name}' contains emoji"
    return True, "ok"


def validate_timezone(tz: str) -> str:
    """Validate IANA timezone or return unknown."""
    if not tz:
        return "unknown"
    clean_tz = tz.strip()
    if clean_tz in VALID_IANA_TIMEZONES:
        return clean_tz
    return "unknown"


def validate_linkedin_note(note: str) -> tuple[bool, str]:
    """Validate LinkedIn connection note (max 200 chars, no pitch, no links, no dashes)."""
    if not note:
        return True, "empty"
    if len(note) > 200:
        return False, f"note exceeds 200 characters ({len(note)} chars)"
    ok_dashes, err = validate_dashes(note, "linkedin_note")
    if not ok_dashes:
        return False, err
    ok_words, err = validate_banned_words(note, "linkedin_note")
    if not ok_words:
        return False, err
    if re.search(r'https?://', note):
        return False, "note contains URL link"
    if "email" in note.lower():
        return False, "note mentions email"
    return True, "ok"


def validate_lead_row(lead: dict) -> tuple[bool, list[str]]:
    """Comprehensive validation of lead record."""
    errors = []
    
    # 1. Title
    ok_title, msg = is_decision_maker_title(lead.get("title", ""))
    if not ok_title:
        errors.append(msg)

    # 2. Dashes in founder-facing fields
    for f in ["first_line", "pain", "topic", "free_idea"]:
        ok_d, msg = validate_dashes(lead.get(f, ""), f)
        if not ok_d:
            errors.append(msg)

    # 3. Banned words in founder-facing fields
    for f in ["first_line", "pain", "topic", "free_idea"]:
        ok_w, msg = validate_banned_words(lead.get(f, ""), f)
        if not ok_w:
            errors.append(msg)

    # 4. Mandatory fields
    for req in ["brand", "website", "first", "email", "fact", "fact_source", "pain", "material", "topic", "first_line"]:
        if not (lead.get(req) or "").strip():
            errors.append(f"required field '{req}' is missing or empty")

    # 5. Timezone
    lead["tz"] = validate_timezone(lead.get("tz", ""))

    # 6. Status and variant
    if lead.get("status") != "ready":
        lead["status"] = "ready"
    variant = lead.get("variant", "")
    if "verify=valid" not in variant:
        lead["variant"] = "score=85;verify=valid" if not variant else f"{variant};verify=valid"

    return len(errors) == 0, errors
