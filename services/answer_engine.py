"""Deterministic, API-free answer engine for Telegram Business chats."""
from __future__ import annotations
import re
import unicodedata
from difflib import SequenceMatcher
from typing import Iterable

def normalize_text(value: str) -> str:
    value = unicodedata.normalize("NFKC", value or "").casefold().strip()
    value = value.replace("’", "'").replace("ʻ", "'").replace("`", "'")
    value = re.sub(r"[^\\w\\s'-]", " ", value, flags=re.UNICODE)
    return re.sub(r"\\s+", " ", value).strip()

def personalize(template: str, first_name: str | None) -> str:
    name = (first_name or "").strip()
    if not name:
        return re.sub(r"\\s{2,}", " ", template.replace("{name}", "")).strip()
    return template.replace("{name}", name)

def _contains_any(text: str, phrases: Iterable[str]) -> bool:
    return any(phrase in text for phrase in phrases)

def match_faq(question: str, faq_items: list[dict], threshold: float = 0.78) -> str | None:
    """Return a configured FAQ answer; never invent an answer."""
    normalized = normalize_text(question)
    best_score, best_answer = 0.0, None
    for item in faq_items:
        if not item.get("is_active", True):
            continue
        candidate = normalize_text(str(item.get("question", "")))
        answer = str(item.get("answer", "")).strip()
        if not candidate or not answer:
            continue
        score = SequenceMatcher(None, normalized, candidate).ratio()
        if candidate in normalized or normalized in candidate:
            score = max(score, 0.9)
        if score > best_score:
            best_score, best_answer = score, answer
    return best_answer if best_score >= threshold else None

def generate_local_reply(text: str, first_name: str | None = None,
                         first_reply_text: str = "Assalomu alaykum, {name}! Xabaringiz uchun rahmat. Sizga qanday yordam bera olaman?",
                         is_first_message: bool = False, faq_items: list[dict] | None = None) -> dict:
    """Create a safe reply without an external model or API key."""
    if is_first_message and first_reply_text.strip():
        return {"reply": personalize(first_reply_text, first_name), "needs_approval": False,
                "reason": "Foydalanuvchi sozlagan birinchi javob", "source": "first_reply"}
    faq_answer = match_faq(text, faq_items or [])
    if faq_answer:
        return {"reply": personalize(faq_answer, first_name), "needs_approval": False,
                "reason": "Foydalanuvchi bilimlar bazasidagi FAQ mos keldi", "source": "faq"}
    normalized = normalize_text(text)
    greetings = ("salom", "assalomu alaykum", "assalom", "hello", "hi", "hey", "привет", "здравствуйте", "добрый день")
    thanks = ("rahmat", "raxmat", "katta rahmat", "thanks", "thank you", "спасибо")
    farewells = ("xayr", "hayr", "ko'rishguncha", "bye", "goodbye", "пока")
    if normalized in greetings or _contains_any(normalized, greetings):
        greeting = "Va alaykum assalom" if "alaykum" in normalized or "assalom" in normalized else "Salom"
        suffix = f", {first_name.strip()}" if first_name and first_name.strip() else ""
        return {"reply": f"{greeting}{suffix}! Sizga qanday yordam bera olaman?", "needs_approval": False,
                "reason": "Oddiy salomlashuv", "source": "rule"}
    if _contains_any(normalized, thanks):
        return {"reply": "Arzimaydi! Yana savolingiz bo'lsa, bemalol yozing.", "needs_approval": False,
                "reason": "Minnatdorchilik", "source": "rule"}
    if _contains_any(normalized, farewells):
        return {"reply": "Xayr, yaxshi qoling! Kerak bo'lsa, yana yozavering.", "needs_approval": False,
                "reason": "Xayrlashuv", "source": "rule"}
    return {"reply": "Xabaringiz uchun rahmat. Savolingizga aniq javob berishim uchun akkaunt egasi bilan tekshirib, sizga javob qaytaramiz.",
            "needs_approval": True, "reason": "Mos FAQ yoki xavfsiz tayyor javob topilmadi", "source": "fallback"}