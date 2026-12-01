from hashlib import sha256
from pathlib import Path
from urllib.request import urlopen

SCHEMAS = {
    "pain.001.001.09": "de038b373e47b0077b1832ddd81f4b2f1eb25d35721f62da1e38b7f5a09fda24",
    "pacs.008.001.08": "cf048155f70cacd03f1f1dfadf66cba8752be93c249c267351782fd6adb023f7",
    "pacs.002.001.10": "d14da6304db5178b1afc7d8ed6cc6073e6e1a143fc79d9ba66d3246d4a654e90",
    "pacs.004.001.09": "e2b13023bed19429bd8347ed9e13d31e6dec33fa4a8ef07dd03138d5442826b9",
}

if __name__ == "__main__":
    directory = Path(__file__).resolve().parents[1] / ".mx-schemas"
    directory.mkdir(exist_ok=True)
    for version, checksum in SCHEMAS.items():
        name = f"{version}.xsd"
        target = directory / name
        if target.is_file() and sha256(target.read_bytes()).hexdigest() == checksum:
            continue
        group = version.split(".")[0]
        with urlopen(
            f"https://www.iso20022.org/sites/default/files/documents/messages/{group}/schemas/{name}",
            timeout=30,
        ) as response:
            data = response.read(100_001)
        if sha256(data).hexdigest() != checksum:
            raise SystemExit(f"Unexpected ISO 20022 schema checksum for {name}")
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(data)
        temporary.replace(target)
