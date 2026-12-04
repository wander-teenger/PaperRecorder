"""Install the optional Argos English-to-Chinese model from verified archives."""
import hashlib
import os
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

PACKAGE = "translate-en_zh-1_9.argosmodel"
SOURCES = (
    f"https://data.argosopentech.com/argospm/v1/{PACKAGE}",
    f"https://argos-net.com/v1/{PACKAGE}",
)
SHA256 = "433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab"
FILES = (
    "metadata.json",
    "README.md",
    "sentencepiece.model",
    "model/config.json",
    "model/shared_vocabulary.json",
    "model/model.bin",
)
TARGET = Path(__file__).resolve().parent / "translation" / "en-zh"


def install():
    if all((TARGET / name).is_file() for name in FILES):
        print("English-to-Chinese model is installed.")
        return
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=TARGET.parent) as temporary:
        staging = Path(temporary)
        archive = staging / PACKAGE
        for source in SOURCES:
            print(f"Downloading {PACKAGE} from {source}", flush=True)
            try:
                with urllib.request.urlopen(source, timeout=90) as response, archive.open("wb") as output:
                    shutil.copyfileobj(response, output)
                with archive.open("rb") as data:
                    if hashlib.file_digest(data, "sha256").hexdigest() != SHA256:
                        raise ValueError("SHA-256 mismatch")
                break
            except (OSError, ValueError) as error:
                print(f"Download failed: {error}", flush=True)
        else:
            raise RuntimeError("Could not download a verified Argos model.")

        with zipfile.ZipFile(archive) as package:
            for name in FILES:
                entries = [entry for entry in package.namelist() if entry.partition("/")[2] == name]
                if len(entries) != 1:
                    raise ValueError(f"Missing or ambiguous file in the model package: {name}")
                output = staging / name
                output.parent.mkdir(parents=True, exist_ok=True)
                with package.open(entries[0]) as source, output.open("wb") as destination:
                    shutil.copyfileobj(source, destination)
        for name in FILES:
            output = TARGET / name
            output.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staging / name, output)
    print("English-to-Chinese model installed.")


if __name__ == "__main__":
    install()
