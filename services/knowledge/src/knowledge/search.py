import hashlib
import logging
import math
import re
from collections import Counter

from pgvector.sqlalchemy import Vector
from sqlalchemy import Text, case, cast, func, select, text
from sqlalchemy.orm import Session

from knowledge.config import settings
from knowledge.contracts import RuleFragment, SearchRulesRequest, SearchRulesResponse
from knowledge.models import Rule

logger = logging.getLogger("knowledge.search")
STOP_WORDS = {
    "а", "без", "быть", "в", "во", "для", "до", "если", "за", "и", "из", "или", "как", "когда",
    "на", "надо", "не", "но", "о", "об", "от", "по", "под", "при", "про", "с", "со", "так", "то",
    "у", "что", "это", "я", "вы", "мне", "могу", "можно", "почему", "правило", "сработало",
}


def tokens(value: str) -> list[str]:
    """Tokenize Russian/ASCII text and filter stop words."""
    return [
        word
        for word in re.findall(r"[a-zа-яё0-9-]+", value.casefold())
        if word not in STOP_WORDS
    ]


def text_hash(value: str) -> str:
    """Return deterministic SHA-256 hex digest of rule search text."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _version_candidates(version: str) -> list[str]:
    cleaned = version.strip()
    candidates = [cleaned]
    if cleaned.lower().startswith("v") and cleaned[1:].isdigit():
        candidates.append(f"{int(cleaned[1:])}.0")
    elif re.fullmatch(r"\d+\.0", cleaned):
        candidates.append(f"v{cleaned.split('.', 1)[0]}")
    return candidates


def _fragment(rule: Rule, relevance: float | None) -> RuleFragment:
    return RuleFragment(
        rule_id=rule.rule_id,
        version=rule.version,
        title=rule.title,
        severity=rule.severity,
        explanation=rule.explanation,
        source_ref=rule.source_ref,
        source_version=rule.source_version,
        relevance=round(relevance, 4) if relevance is not None else None,
    )


def _rule_base():
    return select(Rule).where(Rule.approved.is_(True), Rule.status == "active")


def _cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(float(a) * float(b) for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)


def search_rules(session: Session, request: SearchRulesRequest) -> SearchRulesResponse:
    """Search approved active rules by exact ID/version, optional local embeddings, or keywords."""
    if request.rule_id:
        stmt = _rule_base().where(Rule.rule_id == request.rule_id.strip().upper())
        requested_version = request.requested_version
        if requested_version:
            stmt = stmt.where(Rule.version.in_(_version_candidates(requested_version)))
            rule = session.scalar(stmt.order_by(Rule.version_seq.desc()).limit(1))
        else:
            rule = session.scalar(stmt.order_by(Rule.version_seq.desc()).limit(1))
        rules = [_fragment(rule, 1.0)] if rule else []
        reason = (
            None
            if rules
            else "RULE_VERSION_NOT_FOUND"
            if requested_version
            else "RULE_NOT_FOUND"
        )
        return SearchRulesResponse(
            command_id=request.command_id,
            correlation_id=request.correlation_id,
            run_id=request.run_id,
            trace_id=request.trace_id,
            rules=rules,
            reason=reason,
        )

    query = request.query.strip()
    if not query:
        return SearchRulesResponse(
            command_id=request.command_id,
            correlation_id=request.correlation_id,
            run_id=request.run_id,
            trace_id=request.trace_id,
            rules=[],
            reason="EMPTY_QUERY",
        )

    query_vector = None
    try:
        from knowledge.embeddings import embed_text

        query_vector = embed_text(query)
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        logger.info("embedding_unavailable", extra={"reason_type": type(exc).__name__})

    if query_vector is not None:
        vector_extension_enabled = session.scalar(
            text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector')")
        )
        if vector_extension_enabled:
            is_valid_vector = (
                (Rule.embedding.is_not(None))
                & (func.jsonb_typeof(Rule.embedding) == "array")
                & (func.jsonb_array_length(Rule.embedding) == 384)
            )
            vector_value = case(
                (is_valid_vector, cast(cast(Rule.embedding, Text), Vector(384))),
                else_=None,
            )
            distance = vector_value.cosine_distance(query_vector)
            rows = session.execute(
                select(Rule, distance.label("distance"))
                .where(
                    Rule.approved.is_(True),
                    Rule.status == "active",
                    is_valid_vector,
                )
                .order_by(distance)
                .limit(request.limit)
            ).all()
            scored = [
                (rule, 1.0 - float(distance_value))
                for rule, distance_value in rows
                if distance_value is not None and not math.isnan(float(distance_value))
            ]
        else:
            # The catalogue is intentionally small; keep semantic retrieval usable on plain PG.
            candidates = session.scalars(_rule_base().where(Rule.embedding.is_not(None))).all()
            scored = [
                (rule, _cosine_similarity(query_vector, rule.embedding))
                for rule in candidates
                if rule.embedding
            ]
            scored.sort(key=lambda pair: -pair[1])
            scored = scored[: request.limit]
        if scored and scored[0][1] >= settings.embedding_min_similarity:
            return SearchRulesResponse(
                command_id=request.command_id,
                correlation_id=request.correlation_id,
                run_id=request.run_id,
                trace_id=request.trace_id,
                rules=[
                    _fragment(rule, score)
                    for rule, score in scored
                    if score >= settings.embedding_min_similarity
                ],
            )

    query_terms = Counter(tokens(query))
    if not query_terms:
        return SearchRulesResponse(
            command_id=request.command_id,
            correlation_id=request.correlation_id,
            run_id=request.run_id,
            trace_id=request.trace_id,
            rules=[],
            reason="NO_CONFIRMED_SOURCE",
        )
    candidates = session.scalars(_rule_base()).all()
    scored_rules: list[tuple[Rule, float]] = []
    total_query_terms = sum(query_terms.values())
    for rule in candidates:
        rule_terms = Counter(tokens(f"{rule.search_text} {rule.title} {rule.explanation}"))
        overlap = sum(min(count, rule_terms[term]) for term, count in query_terms.items())
        score = overlap / total_query_terms
        if score >= 0.20:
            scored_rules.append((rule, score))
    scored_rules.sort(key=lambda pair: (-pair[1], pair[0].rule_id, -pair[0].version_seq))
    selected = scored_rules[: request.limit]
    return SearchRulesResponse(
        command_id=request.command_id,
        correlation_id=request.correlation_id,
        run_id=request.run_id,
        trace_id=request.trace_id,
        rules=[_fragment(rule, score) for rule, score in selected],
        reason=None if selected else "NO_CONFIRMED_SOURCE",
    )
