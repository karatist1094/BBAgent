from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from .models import AuditEvent
from .schemas import scrub_secrets, utcnow_iso

audit_logger = logging.getLogger("bbagent.coordinator.audit")

_IBAN_RE = re.compile(r"\b[A-Z]{2}\d{2}[A-Z0-9]{10,30}\b")
_UNP_RE = re.compile(r"(?i)(унп|unp)([\s:=№#-]*)(\d{9})\b")
_PHONE_RE = re.compile(r"(?<!\w)(?:\+|375|80)[\d\s\-()]{7,15}\d(?!\w)")
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PII_FIELD_KEYS = frozenset({"unp", "iban", "phone", "email", "mobile", "pan", "card_number"})


def _mask_text(text: str) -> str:
    masked = _IBAN_RE.sub(lambda m: f"{m.group(0)[:4]}****{m.group(0)[-4:]}", text)
    masked = _UNP_RE.sub(r"\1\2***", masked)
    masked = _PHONE_RE.sub("<PHONE_MASKED>", masked)
    masked = _EMAIL_RE.sub("<EMAIL_MASKED>", masked)
    return masked


def mask_pii(value: Any) -> Any:
    """Recursively scrub secrets and mask IBANs, UNP, phones, and emails for safe logging."""
    cleaned = scrub_secrets(value)
    if isinstance(cleaned, dict):
        out: dict[str, Any] = {}
        for key, item in cleaned.items():
            key_lower = str(key).lower()
            if key_lower in _PII_FIELD_KEYS and item is not None:
                out[key] = "***"
            else:
                out[key] = mask_pii(item)
        return out
    if isinstance(cleaned, list):
        return [mask_pii(item) for item in cleaned]
    if isinstance(cleaned, str):
        return _mask_text(cleaned)
    return cleaned


def extract_rule_ids(payload: Any) -> list[str]:
    """Extract rule_id values from a BankResult or RulesFound payload."""
    if not isinstance(payload, dict):
        return []
    found: list[str] = []
    for item in payload.get("rules") or []:
        if isinstance(item, dict) and item.get("rule_id"):
            found.append(str(item["rule_id"]))
    for item in payload.get("rejection_reasons") or []:
        if isinstance(item, dict) and item.get("rule_id"):
            found.append(str(item["rule_id"]))
    for item in payload.get("policy_checks") or []:
        if isinstance(item, dict) and item.get("rule_id"):
            found.append(str(item["rule_id"]))
    if payload.get("rule_id"):
        found.append(str(payload["rule_id"]))
    return list(dict.fromkeys(found))


def emit_audit_log(
    *,
    run_id: str,
    actor: str,
    action: str,
    trace_id: str,
    rule_ids: list[str] | None = None,
    duration_ms: int | None = None,
    details: dict[str, Any] | None = None,
    session: Session | None = None,
) -> dict[str, Any]:
    """Emit a PII-masked append-only structured audit record."""
    entry: dict[str, Any] = {
        "timestamp": utcnow_iso(),
        "run_id": run_id,
        "actor": actor if actor in {"user", "agent", "bank", "knowledge", "coordinator"} else
        "subject:" + hashlib.sha256(actor.encode()).hexdigest()[:32],
        "action": action,
        "rule_ids": list(rule_ids or []),
        "duration_ms": duration_ms,
        "trace_id": trace_id,
    }
    if details:
        entry["details"] = mask_pii(details)
    record = json.dumps(entry, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if session is not None:
        session.add(AuditEvent(run_id=run_id, entry_json=record))
    audit_logger.info(record)
    return entry
