from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Numeric,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class Client(Base):
    __tablename__ = "source_clients"
    __table_args__ = {"schema": "knowledge"}

    client_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    unp: Mapped[str | None] = mapped_column(String(16))
    client_type: Mapped[str | None] = mapped_column(String(32))
    branch: Mapped[dict | None] = mapped_column(JSONB)
    legal_address: Mapped[dict | None] = mapped_column(JSONB)
    chief_name: Mapped[str | None] = mapped_column(Text)
    chief_phone: Mapped[str | None] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    source_file: Mapped[str] = mapped_column(Text, nullable=False)


class Account(Base):
    __tablename__ = "source_accounts"
    __table_args__ = {"schema": "knowledge"}

    client_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge.source_clients.client_id"), primary_key=True
    )
    account_number: Mapped[str] = mapped_column(String(34), primary_key=True)
    balance: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    currency_alpha_code: Mapped[str | None] = mapped_column(String(3))
    balance_as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_declared: Mapped[bool] = mapped_column(Boolean, nullable=False)
    appears_in_documents: Mapped[bool] = mapped_column(Boolean, nullable=False)
    currency_candidates: Mapped[list] = mapped_column(JSONB, nullable=False)
    source_file: Mapped[str | None] = mapped_column(Text)


class Counterparty(Base):
    __tablename__ = "source_counterparties"
    __table_args__ = {"schema": "knowledge"}

    source_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    counterparty_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    unp: Mapped[str | None] = mapped_column(String(16))
    account_number: Mapped[str | None] = mapped_column(String(34))
    bank: Mapped[str | None] = mapped_column(Text)
    bic: Mapped[str | None] = mapped_column(String(16))
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    source_file: Mapped[str] = mapped_column(Text, nullable=False)


class ClientCounterparty(Base):
    __tablename__ = "source_client_counterparties"
    __table_args__ = {"schema": "knowledge"}

    client_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge.source_clients.client_id"), primary_key=True
    )
    counterparty_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    source_file: Mapped[str] = mapped_column(Text, nullable=False)


class BankDocument(Base):
    __tablename__ = "source_documents"
    __table_args__ = (
        ForeignKeyConstraint(
            ["client_id", "account_number"],
            ["knowledge.source_accounts.client_id", "knowledge.source_accounts.account_number"],
            name="fk_source_documents_account",
        ),
        {"schema": "knowledge"},
    )

    client_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge.source_clients.client_id"), primary_key=True
    )
    document_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    doc_type: Mapped[str | None] = mapped_column(String(64))
    status_id: Mapped[int | None] = mapped_column(Integer)
    status_name: Mapped[str | None] = mapped_column(Text)
    document_date: Mapped[date | None] = mapped_column(Date)
    document_number: Mapped[str | None] = mapped_column(String(64))
    account_number: Mapped[str | None] = mapped_column(String(34))
    currency_code: Mapped[str | None] = mapped_column(String(3))
    counterparty_name: Mapped[str | None] = mapped_column(Text)
    counterparty_unp: Mapped[str | None] = mapped_column(String(16))
    counterparty_account: Mapped[str | None] = mapped_column(String(34))
    amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    purpose: Mapped[str | None] = mapped_column(Text)
    received_at_raw: Mapped[str | None] = mapped_column(Text)
    execution_at_raw: Mapped[str | None] = mapped_column(Text)
    reference: Mapped[str | None] = mapped_column(String(64))
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    source_file: Mapped[str] = mapped_column(Text, nullable=False)


class Rule(Base):
    __tablename__ = "rules"
    __table_args__ = {"schema": "knowledge"}

    rule_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    version_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    search_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[str] = mapped_column(Text, nullable=False)
    source_version: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    embedding: Mapped[list[float] | None] = mapped_column(JSONB(none_as_null=True))
    embedding_model: Mapped[str | None] = mapped_column(Text)
    text_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
