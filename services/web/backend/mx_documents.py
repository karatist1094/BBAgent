from functools import lru_cache
from pathlib import Path

from lxml import etree


NAMESPACE = "urn:iso:std:iso:20022:tech:xsd:"
FORMATS = {
    "pain.001.001.09": ("CstmrCdtTrfInitn", "./PmtInf/CdtTrfTxInf", "./Amt/InstdAmt"),
    "pacs.008.001.08": ("FIToFICstmrCdtTrf", "./CdtTrfTxInf", "./IntrBkSttlmAmt"),
    "pacs.002.001.10": ("FIToFIPmtStsRpt", "./TxInfAndSts", None),
    "pacs.004.001.09": ("PmtRtr", "./TxInf", "./RtrdIntrBkSttlmAmt"),
}
SCHEMA_LOCATIONS = (
    Path(__file__).resolve().parent.parent / "mx_schemas",
    Path(__file__).resolve().parent.parent.parent / "bank" / "app" / "mx_schemas",
)


class InvalidMxDocument(ValueError):
    pass


@lru_cache(maxsize=len(FORMATS))
def _schema(version: str) -> etree.XMLSchema:
    for location in SCHEMA_LOCATIONS:
        path = location / f"{version}.xsd"
        if path.is_file():
            return etree.XMLSchema(etree.parse(str(path), etree.XMLParser(no_network=True)))
    raise InvalidMxDocument("Проверка формата MX временно недоступна.")


def _reasons(node: etree._Element, ns: dict) -> list[str]:
    return [
        " · ".join(info.xpath("./m:Rsn/*/text() | ./m:AddtlInf/text()", namespaces={"m": ns[None]}))
        for info in node.findall("./StsRsnInf", ns) + node.findall("./RtrRsnInf", ns)
    ]


def recognize_mx(payload: bytes) -> dict:
    if len(payload) > 65_536:
        raise InvalidMxDocument("MX-файл превышает лимит 64 КБ.")
    try:
        root = etree.fromstring(payload, etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True))
    except etree.XMLSyntaxError as exc:
        raise InvalidMxDocument("Не удалось прочитать XML документа MX.") from exc
    if root.getroottree().docinfo.doctype:
        raise InvalidMxDocument("Документ MX должен быть без объявления DTD.")
    qualified = etree.QName(root)
    uri = qualified.namespace or ""
    version = uri.removeprefix(NAMESPACE)
    if qualified.localname != "Document" or uri != NAMESPACE + version or version not in FORMATS:
        raise InvalidMxDocument("Этот формат MX не поддерживается.")
    if not _schema(version).validate(root):
        raise InvalidMxDocument(f"Документ не соответствует схеме {version}.")

    ns = {None: uri}
    body_name, tx_path, amount_path = FORMATS[version]
    body = root.find(body_name, ns)
    header = body.find("./GrpHdr", ns)
    transactions = []
    for tx in body.findall(tx_path, ns):
        amount = tx.find(amount_path, ns) if amount_path else None
        fields = {
            "id": tx.findtext("./PmtId/EndToEndId", namespaces=ns)
            or tx.findtext("./OrgnlEndToEndId", namespaces=ns)
            or tx.findtext("./RtrId", namespaces=ns),
            "recipient": tx.findtext("./Cdtr/Nm", namespaces=ns),
            "account": tx.findtext("./CdtrAcct/Id/IBAN", namespaces=ns),
            "amount": amount.text.strip() if amount is not None else None,
            "currency": amount.get("Ccy") if amount is not None else None,
            "purpose": " ".join(tx.xpath("./m:RmtInf/m:Ustrd/text()", namespaces={"m": uri})),
            "status": tx.findtext("./TxSts", namespaces=ns),
            "reasons": _reasons(tx, ns),
        }
        transactions.append({key: value for key, value in fields.items() if value})

    groups = [
        {
            "id": group.findtext("./OrgnlMsgId", namespaces=ns),
            "status": group.findtext("./GrpSts", namespaces=ns),
            "reasons": _reasons(group, ns),
        }
        for group in body.findall("./OrgnlGrpInfAndSts", ns)
    ]
    return {
        "method": "mx",
        "text": etree.tostring(root, encoding="unicode"),
        "fields": {},
        "mx": {
            "format": version,
            "id": header.findtext("./MsgId", namespaces=ns),
            "created_at": header.findtext("./CreDtTm", namespaces=ns),
            "groups": groups,
            "transactions": transactions,
        },
    }
