"""Fetch and verify the pinned ULB/Worldline benchmark from OpenML."""
import argparse
import hashlib
from pathlib import Path
import tempfile
from urllib.error import URLError
from urllib.request import Request, urlopen

DATASET_NAME = "creditcard"
OPENML_ID = 1597
OPENML_VERSION = 1
SOURCE = "https://www.openml.org/data/v1/download/1673544/creditcard.arff"
EXPECTED_MD5 = "178bcf9bb1f31a3dfe12d0e577884add"
EXPECTED_ROWS = 284807
EXPECTED_FRAUD = 492
FEATURES = tuple(f"V{i}" for i in range(1, 29)) + ("Amount",)
DEFAULT_DATA = Path("data/creditcard.arff")


def digest(path, algorithm="sha256"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def retrieve(path: Path) -> Path:
    if path.exists():
        if digest(path, "md5") != EXPECTED_MD5:
            raise ValueError(f"Checksum mismatch for the existing file: {path}.")
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    alternatives = (SOURCE, SOURCE.replace("www.openml.org", "openml.org"))
    for url in alternatives:
        temporary = None
        try:
            request = Request(url, headers={"User-Agent": "FraudGuard OpenML benchmark"})
            with urlopen(request, timeout=120) as response, tempfile.NamedTemporaryFile(
                dir=path.parent, delete=False, suffix=".part"
            ) as output:
                temporary = Path(output.name)
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
            if digest(temporary, "md5") != EXPECTED_MD5:
                raise ValueError("Downloaded ARFF does not match OpenML's published checksum.")
            temporary.replace(path)
            return path
        except (URLError, TimeoutError) as error:
            failure = error
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    raise RuntimeError("OpenML download did not complete.") from failure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_DATA)
    path = retrieve(parser.parse_args().output)
    print(f"Verified OpenML {OPENML_ID} at {path}. SHA-256: {digest(path)}")


if __name__ == "__main__":
    main()
