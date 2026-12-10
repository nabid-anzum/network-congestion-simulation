import json
import re
import sys

from pathlib import Path
from urllib.parse import urlsplit

prefix = Path(sys.argv[1])
historical = Path(sys.argv[2])
output = Path(sys.argv[3])

old_urls = {}

for line in historical.read_text().splitlines():
    value = line.strip()

    if value.startswith("https://"):
        url = value.split("#", 1)[0]
        name = urlsplit(url).path.rsplit("/", 1)[-1]
        old_urls[name] = url

records = {}

for path in sorted((prefix / "conda-meta").glob("*.json")):
    item = json.loads(path.read_text())
    name = item["name"]

    assert name not in records

    records[name] = item

assert len(records) == 21

ordered = []
visiting = set()
visited = set()

def visit(name):
    if name in visited:
        return

    if name in visiting:
        return

    visiting.add(name)

    for dep in records[name].get("depends", []):
        dep_name = re.split(r"[ <>=!]", dep, maxsplit=1)[0]

        if dep_name in records:
            visit(dep_name)

    visiting.remove(name)
    visited.add(name)
    ordered.append(name)

for name in sorted(records):
    visit(name)

lines = ["@EXPLICIT"]

for name in ordered:
    item = records[name]

    filename = item.get("fn", "")

    url = item.get("url") or old_urls.get(filename, "")

    if not url and filename:
        channel = item.get("channel", "")

        if isinstance(channel, str) and channel.startswith("https://"):
            channel = channel.rstrip("/")
            subdir = item.get("subdir", "linux-64")

            if not channel.endswith("/" + subdir):
                channel += "/" + subdir

            url = channel + "/" + filename

    assert url, name

    parsed = urlsplit(url)

    assert parsed.scheme == "https", name
    assert parsed.hostname == "conda.anaconda.org", name
    assert not parsed.username
    assert not parsed.password
    assert not parsed.query
    assert not parsed.fragment
    assert parsed.path.startswith("/conda-forge/")

    assert parsed.path.endswith((".tar.bz2", ".conda"))

    if filename:
        assert parsed.path.rsplit("/", 1)[-1] == filename

    digest = item.get("md5") or item.get("sha256") or ""

    assert re.fullmatch(r"[0-9a-f]{32}|[0-9a-f]{64}", digest), name

    lines.append(url + "#" + digest)

assert len(lines) == 22

with output.open("x") as f:
    f.write("\n".join(lines) + "\n")

print("Installed package records:", len(records))
print("Explicit lockfile entries:", len(lines) - 1)
print("Valid @EXPLICIT header: PASSED")
print("Package URL and hash validation: PASSED")
