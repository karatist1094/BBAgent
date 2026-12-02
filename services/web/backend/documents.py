from __future__ import annotations

import io
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from .mx_documents import InvalidMxDocument, recognize_mx

MAX_DOCUMENT_BYTES = 8 * 1024 * 1024
MAX_TEXT = 12_000
WORD_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
LABELS = {
    "recipient": r"получатель(?: средств)?|бенефициар|поставщик|исполнитель|beneficiary|supplier|payee",
    "purpose": r"назначение(?: платежа)?|payment purpose|описание",
    "currency": r"валюта(?: платежа)?|currency",
    "amount": r"сумма(?: платежа)?|итого|total",
    "total_due": r"всего к оплате|итого к оплате|сумма к оплате|total due|amount due",
}
AMOUNT = r"[0-9]+(?:[ .  ][0-9]{3})*(?:[.,][0-9]{1,2})?"
CURRENCY = r"BYN|USD|EUR|RUB|бел(?:орусских)?\.?\s*руб\.?|рос(?:сийских)?\.?\s*руб\.?"


class DocumentError(ValueError):
    pass


def _run(*command: str) -> str:
    restrict = shutil.which("prlimit")
    if restrict:
        command = (restrict, "--as=805306368", "--fsize=33554432", "--", *command)
    with TemporaryFile() as output:
        subprocess.run(command, stdout=output, stderr=subprocess.DEVNULL, check=True, timeout=14)
        output.seek(0)
        return output.read(MAX_TEXT * 4).decode("utf-8", errors="replace")


def _docx(payload: bytes) -> str:
    with ZipFile(io.BytesIO(payload)) as archive:
        info = archive.getinfo("word/document.xml")
        if info.file_size > 2 * 1024 * 1024:
            raise DocumentError("Документ слишком сложный. Сохраните нужную страницу отдельно.")
        root = ElementTree.fromstring(archive.read(info))
    return "\n".join("".join(n.text or "" for n in p.iter(WORD_NS + "t")) for p in root.iter(WORD_NS + "p"))


def _image_size(data: bytes, suffix: str) -> tuple[int, int]:
    if suffix == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if suffix in (".jpg", ".jpeg") and data.startswith(b"\xff\xd8"):
        offset = 2
        while offset + 8 < len(data) and data[offset] == 255:
            marker = data[offset + 1]
            if marker == 255:
                offset += 1
                continue
            length = int.from_bytes(data[offset + 2:offset + 4], "big")
            if marker in {192, 193, 194} and length >= 8:
                return int.from_bytes(data[offset + 7:offset + 9], "big"), int.from_bytes(data[offset + 5:offset + 7], "big")
            if marker in (217, 218) or length < 2:
                break
            offset += 2 + length
    return 0, 0


def _ocr(path: Path) -> str:
    text = _run("tesseract", str(path), "stdout", "-l", "rus+eng", "--psm", "6")
    fields = _fields(text)
    if fields.get("amount") and not fields.get("currency"):
        try:
            latin = _run("tesseract", str(path), "stdout", "-l", "eng", "--psm", "6")
        except subprocess.SubprocessError:
            return text
        found = {
            match[2].upper()
            for match in re.finditer(rf"(?<![\d.,])({AMOUNT})[   ]*(BYN|USD|EUR|RUB)\b", latin, re.IGNORECASE)
            if _format_amount(match[1]) == fields["amount"]
        }
        if len(found) == 1:
            return text + "\nВалюта: " + found.pop()
    return text


def _extract(payload: bytes, suffix: str) -> tuple[str, str]:
    if suffix == ".txt":
        return payload.decode("utf-8-sig"), "text"
    if suffix == ".docx":
        return _docx(payload), "text"
    if suffix == ".pdf" and not payload.startswith(b"%PDF-"):
        raise DocumentError("Файл не является PDF.")
    if suffix != ".pdf":
        width, height = _image_size(payload, suffix)
        if not width or not height or width * height > 20_000_000:
            raise DocumentError("Не удалось прочитать изображение. Используйте PNG или JPEG размером до 20 мегапикселей.")
    with TemporaryDirectory(prefix="bbagent-document-") as directory:
        path = Path(directory) / ("upload" + suffix)
        path.write_bytes(payload)
        if suffix != ".pdf":
            return _ocr(path), "ocr"
        text = _run("pdftotext", "-f", "1", "-l", "3", "-layout", str(path), "-")
        if re.search(r"\w{3}", text):
            return text, "text"
        page = Path(directory) / "page"
        _run("pdftoppm", "-f", "1", "-l", "1", "-singlefile", "-scale-to", "1800", "-png", str(path), str(page))
        return _ocr(page.with_suffix(".png")), "ocr"


def _format_amount(value: str) -> str:
    compact = re.sub(r"\s", "", value)
    return re.sub(r"\.(?=\d{3}(?:[.,]|$))", "", compact).replace(",", ".")


def _fields(text: str) -> dict[str, str]:
    fields = {}
    for key, names in LABELS.items():
        match = re.search(rf"(?im)^\s*(?:{names})\s*[:=]\s*(\S[^\n]*?)(?=\s{2,}|\n|$)", text)
        if match:
            fields[key] = match[1].strip()
    amount = re.fullmatch(
        rf"\s*({AMOUNT})\s*({CURRENCY}|[A-ZА-ЯЁ]{{3}})?\s*",
        fields.get("total_due") or fields.get("amount") or "",
        re.IGNORECASE,
    )
    fields.pop("total_due", None)
    fields.pop("amount", None)
    currency = fields.pop("currency", "") or (amount[2] if amount else "") or ""
    if amount:
        fields["amount"] = _format_amount(amount[1])
    if re.fullmatch(r"BYN|USD|EUR|RUB", currency, re.IGNORECASE):
        fields["currency"] = currency.upper()
    elif currency.lower().startswith("бел"):
        fields["currency"] = "BYN"
    elif currency.lower().startswith("рос"):
        fields["currency"] = "RUB"
    return {key: value[:210] for key, value in fields.items()}


def recognize_document(filename: str, payload: bytes) -> dict:
    suffix = Path(filename).suffix.lower()
    if suffix in {".xml", ".mx"}:
        try:
            return recognize_mx(payload)
        except InvalidMxDocument as exc:
            raise DocumentError(str(exc)) from exc
    if suffix not in {".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg"}:
        raise DocumentError("Поддерживаются MX/XML, PDF, DOCX, TXT, PNG и JPEG.")
    try:
        raw, method = _extract(payload, suffix)
    except FileNotFoundError as exc:
        raise DocumentError("Распознавание этого формата временно недоступно.") from exc
    except (BadZipFile, KeyError, ElementTree.ParseError, UnicodeDecodeError, subprocess.SubprocessError) as exc:
        raise DocumentError("Не удалось прочитать файл. Проверьте формат или загрузите более чёткий скан.") from exc
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", " ", raw).strip()[:MAX_TEXT]
    if not text:
        raise DocumentError("Текст не найден. Попробуйте загрузить более чёткий скан.")
    return {"text": text, "fields": _fields(text), "method": method}
