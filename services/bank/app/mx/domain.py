from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Status(StrEnum):
    DRAFT = "AWAITING_CONFIRMATION"
    SIGNED = "SIGNED"
    HELD = "ON_HOLD"
    ACCEPTED = "ACCEPTED_BY_BANK"
    SENT = "SENT_TO_BISS"
    SETTLED = "SETTLED"
    CREDITED = "CREDITED"
    RETURN_PENDING = "RETURN_PENDING"
    RETURNED = "RETURNED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


STAGES: dict[Status, tuple[str, str, str]] = {
    Status.DRAFT: ("СДБО", "Черновик", "Проверьте реквизиты и подпишите документ."),
    Status.SIGNED: ("СДБО", "Подписан", "Документ ожидает проверки в АБС."),
    Status.HELD: (
        "АБС",
        "Приостановлен",
        "Предоставьте договор, счёт-фактуру или подтверждение основания платежа.",
    ),
    Status.ACCEPTED: ("АБС", "Принят банком", "АБС готовит отправку в BISS."),
    Status.SENT: (
        "BISS",
        "Отправлен в BISS",
        "Ожидается результат межбанковского расчёта.",
    ),
    Status.SETTLED: (
        "BISS",
        "Межбанковский расчёт завершён",
        "Банк получателя проверяет счёт перед зачислением.",
    ),
    Status.CREDITED: (
        "Банк получателя",
        "Зачислен",
        "Сумма зачислена на счёт получателя.",
    ),
    Status.RETURN_PENDING: (
        "Банк получателя",
        "Возврат в обработке",
        "Ожидается обратный расчёт через BISS.",
    ),
    Status.RETURNED: ("АБС", "Возвращён", "Сумма возвращена на счёт плательщика."),
    Status.REJECTED: (
        "Банк",
        "Отклонён",
        "Проверьте причину перед подготовкой нового документа.",
    ),
    Status.CANCELLED: (
        "СДБО",
        "Отменён",
        "При необходимости подготовьте новый черновик.",
    ),
}

REASONS: dict[str, str] = {
    "DOCUMENT_REVIEW": "Требуется документ, подтверждающий основание платежа.",
    "DOCUMENTS_REJECTED": "Основание платежа отклонено при проверке документов.",
    "ACCOUNT_CLOSED": "Счёт получателя закрыт.",
    "PURPOSE_NOT_ALLOWED": "Назначение отклонено на этапе контроля BISS.",
    "INSUFFICIENT_FUNDS": "Доступного остатка с учётом резерва недостаточно.",
    "ACCOUNT_INACTIVE": "Счёт плательщика недоступен для списания.",
    "PAYMENT_LIMIT": "Превышен лимит плательщика на одну операцию.",
    "DOCUMENT_CHANGED": "Содержимое подписанного документа не прошло проверку.",
    "INVALID_MX": "XML не соответствует согласованному формату или реквизитам документа.",
    "RECONCILIATION_DIFFERENCE": "Проводки и квитанции BISS требуют сверки.",
    "BANK_REJECTED": "Платеж отклонен банком.",
    "CANCELLED_BY_USER": "Черновик отменен пользователем.",
}

TRANSITIONS: dict[Status, set[Status]] = {
    Status.DRAFT: {Status.DRAFT, Status.SIGNED, Status.ACCEPTED, Status.HELD, Status.CANCELLED, Status.REJECTED},
    Status.SIGNED: {Status.HELD, Status.ACCEPTED, Status.REJECTED},
    Status.HELD: {Status.ACCEPTED, Status.REJECTED},
    Status.ACCEPTED: {Status.SENT, Status.CREDITED, Status.REJECTED},
    Status.SENT: {Status.SETTLED, Status.CREDITED, Status.REJECTED},
    Status.SETTLED: {Status.CREDITED, Status.RETURN_PENDING},
    Status.RETURN_PENDING: {Status.RETURNED, Status.RETURN_PENDING},
    Status.CREDITED: {Status.CREDITED},
    Status.RETURNED: {Status.RETURNED},
    Status.REJECTED: {Status.REJECTED},
    Status.CANCELLED: {Status.CANCELLED},
}


@dataclass(frozen=True, slots=True)
class Party:
    name: str
    iban: str
    bic: str


@dataclass(frozen=True, slots=True)
class PaymentData:
    payer: Party
    recipient: Party
    amount_minor: int
    purpose: str
    execution_date: str
    currency: str = "BYN"


def canonical_text(text: str) -> str:
    visible = "".join(
        char
        for char in unicodedata.normalize("NFC", text)
        if unicodedata.category(char) not in {"Cf", "Cs"}
        and (char in "\t\r\n" or unicodedata.category(char) != "Cc")
    )
    return " ".join(visible.split())


def money_text(amount_minor: int) -> str:
    sign = "-" if amount_minor < 0 else ""
    abs_val = abs(amount_minor)
    return f"{sign}{abs_val // 100}.{abs_val % 100:02d}"


def utc_text(instant: datetime) -> str:
    return instant.isoformat(timespec="milliseconds").replace("+00:00", "Z")
