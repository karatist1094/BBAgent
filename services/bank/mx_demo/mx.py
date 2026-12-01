from pathlib import Path
from typing import Final

from lxml import etree

from .domain import Party, PaymentData, money_text

PAIN: Final = "pain.001.001.09"
TRANSFER: Final = "pacs.008.001.08"
REPORT: Final = "pacs.002.001.10"
RETURN: Final = "pacs.004.001.09"
SCHEMA_NAMES: Final = (PAIN, TRANSFER, REPORT, RETURN)


class InvalidMx(ValueError):
    pass


def parser() -> etree.XMLParser:
    return etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)


def namespace(version: str) -> str:
    return f"urn:iso:std:iso:20022:tech:xsd:{version}"


def child(
    parent: etree._Element, name: str, value: str | None = None, **attributes: str
) -> etree._Element:
    node = etree.SubElement(
        parent, f"{{{etree.QName(parent).namespace}}}{name}", **attributes
    )
    node.text = value
    return node


def account(parent: etree._Element, name: str, iban: str) -> None:
    child(child(child(parent, name), "Id"), "IBAN", iban)


def agent(parent: etree._Element, name: str, bic: str) -> None:
    child(child(child(parent, name), "FinInstnId"), "BICFI", bic)


def party(parent: etree._Element, name: str, value: Party) -> None:
    child(child(parent, name), "Nm", value.name)


def remittance(parent: etree._Element, purpose: str) -> None:
    info = child(parent, "RmtInf")
    for start in range(0, len(purpose), 140):
        child(info, "Ustrd", purpose[start : start + 140])


def document(
    version: str, kind: str, msg_id: str, created_at: str
) -> tuple[etree._Element, etree._Element, etree._Element]:
    ns = namespace(version)
    root = etree.Element(f"{{{ns}}}Document", nsmap={None: ns})
    body = child(root, kind)
    header = child(body, "GrpHdr")
    child(header, "MsgId", msg_id)
    child(header, "CreDtTm", created_at)
    return root, body, header


class MxCodec:
    def __init__(self, schema_dir: Path):
        self.schemas = {
            version: etree.XMLSchema(
                etree.parse(str(schema_dir / f"{version}.xsd"), parser())
            )
            for version in SCHEMA_NAMES
        }

    def validate(self, version: str, xml: bytes) -> etree._Element:
        if len(xml) > 65_536:
            raise InvalidMx("MX exceeds the paydoc size limit")
        try:
            root = etree.fromstring(xml, parser())
        except etree.XMLSyntaxError as exc:
            raise InvalidMx("Malformed MX") from exc
        if root.getroottree().docinfo.doctype or not self.schemas[version].validate(
            root
        ):
            raise InvalidMx(f"Invalid {version}")
        return root

    def _render(self, version: str, root: etree._Element) -> bytes:
        xml = etree.tostring(
            root, encoding="UTF-8", xml_declaration=True, pretty_print=True
        )
        self.validate(version, xml)
        return xml

    def initiation(self, data: PaymentData, payment_id: str, created_at: str) -> bytes:
        root, body, header = document(
            PAIN, "CstmrCdtTrfInitn", f"P-{payment_id}", created_at
        )
        child(header, "NbOfTxs", "1")
        child(header, "CtrlSum", money_text(data.amount_minor))
        party(header, "InitgPty", data.payer)
        instruction = child(body, "PmtInf")
        child(instruction, "PmtInfId", payment_id)
        child(instruction, "PmtMtd", "TRF")
        child(child(instruction, "ReqdExctnDt"), "Dt", data.execution_date)
        party(instruction, "Dbtr", data.payer)
        account(instruction, "DbtrAcct", data.payer.iban)
        agent(instruction, "DbtrAgt", data.payer.bic)
        transfer = child(instruction, "CdtTrfTxInf")
        child(child(transfer, "PmtId"), "EndToEndId", payment_id)
        child(
            child(transfer, "Amt"), "InstdAmt", money_text(data.amount_minor), Ccy="BYN"
        )
        agent(transfer, "CdtrAgt", data.recipient.bic)
        party(transfer, "Cdtr", data.recipient)
        account(transfer, "CdtrAcct", data.recipient.iban)
        remittance(transfer, data.purpose)
        return self._render(PAIN, root)

    def transfer(self, data: PaymentData, payment_id: str, created_at: str) -> bytes:
        root, body, header = document(
            TRANSFER, "FIToFICstmrCdtTrf", f"T-{payment_id}", created_at
        )
        child(header, "NbOfTxs", "1")
        child(child(header, "SttlmInf"), "SttlmMtd", "CLRG")
        agent(header, "InstgAgt", data.payer.bic)
        agent(header, "InstdAgt", data.recipient.bic)
        transfer = child(body, "CdtTrfTxInf")
        payment = child(transfer, "PmtId")
        child(payment, "EndToEndId", payment_id)
        child(payment, "TxId", payment_id)
        child(transfer, "IntrBkSttlmAmt", money_text(data.amount_minor), Ccy="BYN")
        child(transfer, "ChrgBr", "SLEV")
        party(transfer, "Dbtr", data.payer)
        account(transfer, "DbtrAcct", data.payer.iban)
        agent(transfer, "DbtrAgt", data.payer.bic)
        agent(transfer, "CdtrAgt", data.recipient.bic)
        party(transfer, "Cdtr", data.recipient)
        account(transfer, "CdtrAcct", data.recipient.iban)
        remittance(transfer, data.purpose)
        return self._render(TRANSFER, root)

    def report(self, payment_id: str, created_at: str, accepted: bool) -> bytes:
        root, body, _ = document(
            REPORT, "FIToFIPmtStsRpt", f"S-{payment_id}", created_at
        )
        result = child(body, "TxInfAndSts")
        original = child(result, "OrgnlGrpInf")
        child(original, "OrgnlMsgId", f"T-{payment_id}")
        child(original, "OrgnlMsgNmId", TRANSFER)
        child(result, "OrgnlEndToEndId", payment_id)
        child(result, "OrgnlTxId", payment_id)
        child(result, "TxSts", "ACSC" if accepted else "RJCT")
        if not accepted:
            child(
                child(child(result, "StsRsnInf"), "Rsn"), "Prtry", "BISS_DEMO_REJECTED"
            )
        return self._render(REPORT, root)

    def payment_return(
        self, data: PaymentData, payment_id: str, created_at: str
    ) -> bytes:
        root, body, header = document(RETURN, "PmtRtr", f"R-{payment_id}", created_at)
        child(header, "NbOfTxs", "1")
        child(child(header, "SttlmInf"), "SttlmMtd", "CLRG")
        agent(header, "InstgAgt", data.recipient.bic)
        agent(header, "InstdAgt", data.payer.bic)
        transaction = child(body, "TxInf")
        child(transaction, "RtrId", f"R-{payment_id}")
        original = child(transaction, "OrgnlGrpInf")
        child(original, "OrgnlMsgId", f"T-{payment_id}")
        child(original, "OrgnlMsgNmId", TRANSFER)
        child(transaction, "OrgnlEndToEndId", payment_id)
        child(transaction, "OrgnlTxId", payment_id)
        child(
            transaction, "RtrdIntrBkSttlmAmt", money_text(data.amount_minor), Ccy="BYN"
        )
        child(child(child(transaction, "RtrRsnInf"), "Rsn"), "Cd", "AC04")
        return self._render(RETURN, root)

    def assert_matches(self, version: str, actual: bytes, expected: bytes) -> None:
        received = self.validate(version, actual)
        canonical = etree.fromstring(expected, parser())
        for tree in (received, canonical):
            etree.indent(tree, space="  ")
        if etree.tostring(
            received, method="c14n", with_comments=False
        ) != etree.tostring(canonical, method="c14n", with_comments=False):
            raise InvalidMx(f"{version} differs from the payment envelope")
