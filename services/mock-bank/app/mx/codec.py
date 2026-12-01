from __future__ import annotations

from pathlib import Path
from typing import Final

from lxml import etree

from app.mx.domain import Party, PaymentData, canonical_text, money_text

PAIN: Final = "pain.001.001.09"
TRANSFER: Final = "pacs.008.001.08"
REPORT: Final = "pacs.002.001.10"
RETURN: Final = "pacs.004.001.09"
SCHEMA_NAMES: Final = (PAIN, TRANSFER, REPORT, RETURN)
DEFAULT_SCHEMA_DIR: Final = Path(__file__).resolve().parent.parent / "mx_schemas"


class InvalidMx(ValueError):
    pass


def xml_parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)


def namespace(version: str) -> str:
    return f"urn:iso:std:iso:20022:tech:xsd:{version}"


def _child(
    parent: etree._Element, name: str, value: str | None = None, **attributes: str
) -> etree._Element:
    node = etree.SubElement(parent, f"{{{etree.QName(parent).namespace}}}{name}", **attributes)
    node.text = value
    return node


def _account(parent: etree._Element, name: str, iban: str) -> None:
    _child(_child(_child(parent, name), "Id"), "IBAN", iban)


def _agent(parent: etree._Element, name: str, bic: str) -> None:
    _child(_child(_child(parent, name), "FinInstnId"), "BICFI", bic)


def _party(parent: etree._Element, name: str, value: Party) -> None:
    _child(_child(parent, name), "Nm", canonical_text(value.name)[:140] or "Unknown")


def _remittance(parent: etree._Element, purpose: str) -> None:
    text = canonical_text(purpose) or "Payment"
    info = _child(parent, "RmtInf")
    for start in range(0, len(text), 140):
        _child(info, "Ustrd", text[start : start + 140])


def _document(
    version: str, kind: str, msg_id: str, created_at: str
) -> tuple[etree._Element, etree._Element, etree._Element]:
    ns = namespace(version)
    root = etree.Element(f"{{{ns}}}Document", nsmap={None: ns})
    body = _child(root, kind)
    header = _child(body, "GrpHdr")
    _child(header, "MsgId", msg_id[:35])
    _child(header, "CreDtTm", created_at)
    return root, body, header


class MxCodec:
    """ISO 20022 MX builder and XSD validator."""

    def __init__(self, schema_dir: Path | None = None) -> None:
        target_dir = schema_dir or DEFAULT_SCHEMA_DIR
        self.schemas: dict[str, etree.XMLSchema] = {}
        for version in SCHEMA_NAMES:
            xsd_path = target_dir / f"{version}.xsd"
            if xsd_path.is_file():
                self.schemas[version] = etree.XMLSchema(etree.parse(str(xsd_path), xml_parser()))

    def validate(self, version: str, xml: bytes) -> etree._Element:
        if len(xml) > 65_536:
            raise InvalidMx("MX exceeds the paydoc size limit")
        try:
            root = etree.fromstring(xml, xml_parser())
        except etree.XMLSyntaxError as exc:
            raise InvalidMx("Malformed MX") from exc
        if root.getroottree().docinfo.doctype:
            raise InvalidMx(f"Invalid {version}")
        schema = self.schemas.get(version)
        if schema is not None and not schema.validate(root):
            raise InvalidMx(f"Invalid {version}")
        return root

    def _render(self, version: str, root: etree._Element) -> bytes:
        xml = etree.tostring(root, encoding="UTF-8", xml_declaration=True, pretty_print=True)
        self.validate(version, xml)
        return xml

    def initiation(self, data: PaymentData, payment_id: str, created_at: str) -> bytes:
        pid = payment_id[:33]
        root, body, header = _document(PAIN, "CstmrCdtTrfInitn", f"P-{pid}", created_at)
        _child(header, "NbOfTxs", "1")
        _child(header, "CtrlSum", money_text(data.amount_minor))
        _party(header, "InitgPty", data.payer)
        instruction = _child(body, "PmtInf")
        _child(instruction, "PmtInfId", pid)
        _child(instruction, "PmtMtd", "TRF")
        _child(_child(instruction, "ReqdExctnDt"), "Dt", data.execution_date)
        _party(instruction, "Dbtr", data.payer)
        _account(instruction, "DbtrAcct", data.payer.iban)
        _agent(instruction, "DbtrAgt", data.payer.bic)
        transfer = _child(instruction, "CdtTrfTxInf")
        _child(_child(transfer, "PmtId"), "EndToEndId", pid)
        _child(
            _child(transfer, "Amt"),
            "InstdAmt",
            money_text(data.amount_minor),
            Ccy=data.currency,
        )
        _agent(transfer, "CdtrAgt", data.recipient.bic)
        _party(transfer, "Cdtr", data.recipient)
        _account(transfer, "CdtrAcct", data.recipient.iban)
        _remittance(transfer, data.purpose)
        return self._render(PAIN, root)

    def transfer(self, data: PaymentData, payment_id: str, created_at: str) -> bytes:
        pid = payment_id[:33]
        root, body, header = _document(TRANSFER, "FIToFICstmrCdtTrf", f"T-{pid}", created_at)
        _child(header, "NbOfTxs", "1")
        _child(_child(header, "SttlmInf"), "SttlmMtd", "CLRG")
        _agent(header, "InstgAgt", data.payer.bic)
        _agent(header, "InstdAgt", data.recipient.bic)
        transfer = _child(body, "CdtTrfTxInf")
        payment = _child(transfer, "PmtId")
        _child(payment, "EndToEndId", pid)
        _child(payment, "TxId", pid)
        _child(transfer, "IntrBkSttlmAmt", money_text(data.amount_minor), Ccy=data.currency)
        _child(transfer, "ChrgBr", "SLEV")
        _party(transfer, "Dbtr", data.payer)
        _account(transfer, "DbtrAcct", data.payer.iban)
        _agent(transfer, "DbtrAgt", data.payer.bic)
        _agent(transfer, "CdtrAgt", data.recipient.bic)
        _party(transfer, "Cdtr", data.recipient)
        _account(transfer, "CdtrAcct", data.recipient.iban)
        _remittance(transfer, data.purpose)
        return self._render(TRANSFER, root)

    def report(
        self, payment_id: str, created_at: str, accepted: bool, reason_code: str = "BISS_DEMO_REJECTED"
    ) -> bytes:
        pid = payment_id[:33]
        root, body, _ = _document(REPORT, "FIToFIPmtStsRpt", f"S-{pid}", created_at)
        result = _child(body, "TxInfAndSts")
        original = _child(result, "OrgnlGrpInf")
        _child(original, "OrgnlMsgId", f"T-{pid}")
        _child(original, "OrgnlMsgNmId", TRANSFER)
        _child(result, "OrgnlEndToEndId", pid)
        _child(result, "OrgnlTxId", pid)
        _child(result, "TxSts", "ACSC" if accepted else "RJCT")
        if not accepted:
            _child(_child(_child(result, "StsRsnInf"), "Rsn"), "Prtry", reason_code[:35])
        return self._render(REPORT, root)

    def payment_return(self, data: PaymentData, payment_id: str, created_at: str) -> bytes:
        pid = payment_id[:33]
        root, body, header = _document(RETURN, "PmtRtr", f"R-{pid}", created_at)
        _child(header, "NbOfTxs", "1")
        _child(_child(header, "SttlmInf"), "SttlmMtd", "CLRG")
        _agent(header, "InstgAgt", data.recipient.bic)
        _agent(header, "InstdAgt", data.payer.bic)
        transaction = _child(body, "TxInf")
        _child(transaction, "RtrId", f"R-{pid}")
        original = _child(transaction, "OrgnlGrpInf")
        _child(original, "OrgnlMsgId", f"T-{pid}")
        _child(original, "OrgnlMsgNmId", TRANSFER)
        _child(transaction, "OrgnlEndToEndId", pid)
        _child(transaction, "OrgnlTxId", pid)
        _child(
            transaction,
            "RtrdIntrBkSttlmAmt",
            money_text(data.amount_minor),
            Ccy=data.currency,
        )
        _child(_child(_child(transaction, "RtrRsnInf"), "Rsn"), "Cd", "AC04")
        return self._render(RETURN, root)

    def assert_matches(self, version: str, actual: bytes, expected: bytes) -> None:
        received = self.validate(version, actual)
        canonical = etree.fromstring(expected, xml_parser())
        for tree in (received, canonical):
            etree.indent(tree, space="  ")
        if etree.tostring(received, method="c14n", with_comments=False) != etree.tostring(
            canonical, method="c14n", with_comments=False
        ):
            raise InvalidMx(f"{version} differs from the payment envelope")
