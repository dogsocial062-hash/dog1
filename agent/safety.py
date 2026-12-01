"""Checks run on every draft before it reaches Telegram, and again before posting.

Guardrails, not legal advice. Plan v2 rules: no AI wording, no Petandim/LifeVantage,
no vet-check lines, no disease or income claims.
"""
import re

BANNED_PATTERNS = [
    # health and income claims
    r"\bcure[sd]?\b", r"\btreat(ed|ing|ment)\b", r"\bto treat\b",  # the noun "treats" (dog treats) is allowed
    r"\bprevent(s|ed|ing)?\b",
    r"\bheal(s|ed|ing)?\b", r"\bdiagnos\w*", r"\barthritis\b", r"\bcancer\b",
    r"\btumou?r\b", r"\bdiabet\w*", r"\bkidney (disease|failure)\b",
    r"\bclinically proven\b", r"\bguarantee[sd]?\b", r"\bmiracle\b", r"\bdetox\w*",
    r"\bincome\b", r"\bearn(ing|ings)?\b", r"\bpassive income\b", r"\bget paid\b",
    # plan v2 rules: never mention these
    r"petandim", r"lifevantage", r"thefacts\.lifevantage",
    r"\bvets?\b", r"veterinar\w*",
    r"artificial intelligence", r"ai-generated", r"ai generated",
]
# Case-sensitive: catches "AI", "AIdog", "#AIdog" but not words like "said" or "air".
AI_WORD = re.compile(r"AI(?![a-z])|AI[A-Za-z]*dog|#AI\w*")


def check(row, caption):
    """Return a list of problems. Empty list means the draft passed."""
    issues = []
    text = f"{row.get('hook', '')} {caption} {row.get('script', '')}"

    if re.search(r"\[[A-Z][A-Z ]+\]", caption):
        issues.append("Caption still has a [PLACEHOLDER] to fill in.")

    for pattern in BANNED_PATTERNS:
        m = re.search(pattern, text, re.IGNORECASE)
        if m:
            issues.append(f"Not allowed in this plan: '{m.group(0)}'")

    m = AI_WORD.search(text)
    if m:
        issues.append(f"Not allowed in this plan: '{m.group(0)}'")

    if not caption.strip():
        issues.append("Caption is empty.")
    if len(re.findall(r"#\w+", caption)) > 5:
        issues.append("More than 5 hashtags (Instagram's limit).")
    return issues
