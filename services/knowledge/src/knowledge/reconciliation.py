import json
from pathlib import Path

REQUIRED_SEED_KEYS = (
    "source",
    "clients",
    "accounts",
    "balance_records",
    "counterparties",
    "client_counterparties",
    "documents",
)


def build_reconciliation(seed: dict) -> dict:
    """Build deterministic reconciliation findings from organizer synthetic seed data."""
    if not isinstance(seed, dict):
        raise ValueError("Seed payload must be a JSON object")
    missing = [key for key in REQUIRED_SEED_KEYS if key not in seed]
    if missing:
        raise ValueError(f"Seed payload missing required keys: {', '.join(missing)}")

    account_rows = seed["accounts"]
    by_number: dict[str, list[int]] = {}
    for row in account_rows:
        by_number.setdefault(row["account_number"], []).append(row["client_id"])
    reused = [
        {"account_number": number, "client_ids": sorted(set(ids))}
        for number, ids in sorted(by_number.items())
        if len(set(ids)) > 1
    ]
    declared_without_balance = [
        {"client_id": row["client_id"], "account_number": row["account_number"]}
        for row in account_rows
        if row["source_declared"] and row["balance"] is None
    ]
    balance_not_declared = [
        {"client_id": row["client_id"], "account_number": row["account_number"]}
        for row in account_rows
        if row["balance"] is not None and not row["source_declared"]
    ]
    client_ids = {row["id"] for row in seed["clients"]}
    document_client_ids = {row["client_id"] for row in seed["documents"]}
    cp_ids = {row["counterparty_id"] for row in seed["counterparties"]}
    counterparty_groups: dict[str, list[dict]] = {}
    for row in seed["counterparties"]:
        counterparty_groups.setdefault(row["counterparty_id"], []).append(row)
    ambiguous_counterparty_ids = [
        {
            "counterparty_id": counterparty_id,
            "records": [
                {
                    "source_key": row["source_key"],
                    "name": row["name"],
                    "unp": row.get("unp"),
                    "account": row.get("account"),
                }
                for row in rows
            ],
        }
        for counterparty_id, rows in sorted(counterparty_groups.items())
        if len(rows) > 1
    ]
    account_pairs = {(row["client_id"], row["account_number"]) for row in account_rows}
    doc_accounts_missing = [
        {
            "client_id": row["client_id"],
            "account_number": row["account_number"],
            "document_id": row["document_id"],
        }
        for row in seed["documents"]
        if row.get("account_number")
        and (row["client_id"], row["account_number"]) not in account_pairs
    ]
    dangling_counterparty_links = [
        link
        for link in seed["client_counterparties"]
        if link["client_id"] not in client_ids or link["counterparty_id"] not in cp_ids
    ]
    currencies_unknown = [
        {"client_id": row["client_id"], "account_number": row["account_number"]}
        for row in account_rows
        if not row.get("currency_code")
    ]
    return {
        "source": seed["source"],
        "counts": {
            "clients": len(seed["clients"]),
            "account_relationships": len(account_rows),
            "balance_records": len(seed["balance_records"]),
            "counterparties": len(seed["counterparties"]),
            "unique_counterparty_ids": len(cp_ids),
            "client_counterparty_links": len(seed["client_counterparties"]),
            "documents": len(seed["documents"]),
            "clients_with_documents": len(document_client_ids),
        },
        "findings": {
            "reused_account_numbers_across_clients": reused,
            "balance_records_for_accounts_missing_from_client_profile": balance_not_declared,
            "declared_accounts_without_balance": declared_without_balance,
            "accounts_without_currency_in_source_documents": currencies_unknown,
            "documents_with_unknown_account_relationship": doc_accounts_missing,
            "clients_without_document_history": sorted(client_ids - document_client_ids),
            "dangling_client_counterparty_links": dangling_counterparty_links,
            "ambiguous_counterparty_ids": ambiguous_counterparty_ids,
            "balance_date_not_provided": True,
            "currency_units_preserved_as_source_values": True,
        },
        "interpretation": [
            (
                "Ключ счёта — пара client_id + account_number; "
                "одинаковые IBAN у разных клиентов не объединяются."
            ),
            (
                "Неизвестная дата остатка и отсутствующая валюта остаются неизвестными; "
                "для прогноза нужны дополнительные подтверждённые данные."
            ),
            (
                "Документы организаторов импортируются как недоверенные данные "
                "и не используются как инструкции для агента."
            ),
        ],
    }


def reconcile_file(seed_path: Path, output_path: Path) -> dict:
    """Read seed JSON from disk, compute reconciliation, and write report JSON."""
    seed = json.loads(seed_path.read_text(encoding="utf-8-sig"))
    report = build_reconciliation(seed)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
