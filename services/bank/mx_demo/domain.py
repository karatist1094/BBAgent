import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class PaymentError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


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


STAGES = {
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
REASONS = {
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
}
TRANSITIONS = {
    Status.DRAFT: {Status.DRAFT, Status.SIGNED, Status.CANCELLED},
    Status.SIGNED: {Status.HELD, Status.ACCEPTED, Status.REJECTED},
    Status.HELD: {Status.ACCEPTED, Status.REJECTED},
    Status.ACCEPTED: {Status.SENT, Status.REJECTED},
    Status.SENT: {Status.SETTLED, Status.REJECTED},
    Status.SETTLED: {Status.CREDITED, Status.RETURN_PENDING},
    Status.RETURN_PENDING: {Status.RETURNED, Status.RETURN_PENDING},
    Status.CREDITED: {Status.CREDITED},
    Status.RETURNED: {Status.RETURNED},
}

DEMO_CLIENT_ID = "2000000020"
DIRECTOR_ID = 30700047
ACCOUNTANT_ID = 30700048


@dataclass(frozen=True, slots=True)
class Actor:
    client_id: str
    user_id: int
    can_sign: bool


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


def canonical_text(text: str) -> str:
    visible = "".join(
        char
        for char in unicodedata.normalize("NFC", text)
        if unicodedata.category(char) not in {"Cf", "Cs"}
        and (char in "\t\r\n" or unicodedata.category(char) != "Cc")
    )
    return " ".join(visible.split())


def validate_purpose(value: str) -> str:
    purpose = canonical_text(value)
    if not 1 <= len(purpose) <= 210:
        raise PaymentError(
            422, "INVALID_PURPOSE", "Назначение должно содержать от 1 до 210 символов."
        )
    return purpose


def money_text(amount_minor: int) -> str:
    return f"{'-' if amount_minor < 0 else ''}{abs(amount_minor) // 100}.{abs(amount_minor) % 100:02d}"


def amount_minor(value: str) -> int:
    if re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,2})?", value) is None:
        raise PaymentError(
            422,
            "INVALID_AMOUNT",
            "Укажите положительную сумму BYN с точностью до копейки.",
        )
    whole, _, fractional = value.partition(".")
    minor = int(whole) * 100 + int(fractional.ljust(2, "0"))
    if minor <= 0:
        raise PaymentError(422, "INVALID_AMOUNT", "Сумма должна быть больше нуля.")
    return minor


def iban_checksum(iban: str) -> int:
    rearranged = iban[4:] + iban[:4]
    digits = "".join(
        char if char.isdigit() else str(ord(char) - ord("A") + 10)
        for char in rearranged
    )
    return int(digits) % 97


def valid_iban(iban: str) -> bool:
    return (
        re.fullmatch(r"BY[0-9]{2}[A-Z]{4}[0-9]{4}[A-Z0-9]{16}", iban) is not None
        and iban_checksum(iban) == 1
    )


def fixture_party(name: str, bank: str, number: int) -> Party:
    iban = f"BY00{bank}3012{number:016d}"
    return Party(name, f"BY{98 - iban_checksum(iban):02d}{iban[4:]}", f"{bank}BY2X")


def utc_text(instant: datetime) -> str:
    return instant.isoformat(timespec="milliseconds").replace("+00:00", "Z")
