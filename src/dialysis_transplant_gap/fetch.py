"""Download the facility table from the official CMS host, and nothing else."""
from __future__ import annotations

import json
import re
import ssl
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

HOST = "data.cms.gov"
METADATA = f"https://{HOST}/provider-data/api/1/metastore/schemas/dataset/items/23ew-n7w9"
MAX_BYTES = 20_000_000
MACOS_CA = Path("/etc/ssl/cert.pem")
FILE_PATH = re.compile(r"/provider-data/sites/default/files/resources/[0-9a-f]+_\d+/DFC_FACILITY_?\d*\.csv")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"refusing redirect to {newurl}")


def check_url(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != HOST:
        raise ValueError(f"refusing URL outside https://{HOST}: {url}")
    return url


def check_file_url(url: str) -> str:
    """The metadata names the file, so its answer is validated instead of trusted."""
    parts = urlsplit(check_url(url))
    if not FILE_PATH.fullmatch(parts.path) or parts.query or parts.fragment:
        raise ValueError(f"unexpected file location: {url}")
    return url


def read(url: str, limit: int) -> bytes:
    context = ssl.create_default_context()
    if not context.get_ca_certs() and MACOS_CA.exists():  # python.org builds ship without a CA store
        context.load_verify_locations(MACOS_CA)
    opener = urllib.request.build_opener(NoRedirect, urllib.request.HTTPSHandler(context=context))
    with opener.open(check_url(url), timeout=60) as response:
        body = response.read(limit + 1)
    if len(body) > limit:
        raise ValueError(f"{url} exceeds {limit} bytes")
    return body


def download(raw: Path) -> dict:
    """Save the current table; return where it came from and when CMS last modified it."""
    meta = json.loads(read(METADATA, 1_000_000))
    entry = meta["distribution"][0]
    url = check_file_url(entry.get("data", entry)["downloadURL"])
    body = read(url, MAX_BYTES)
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(body)
    return {"url": url, "modified": meta["modified"]}
