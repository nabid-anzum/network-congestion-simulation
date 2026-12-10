import json
import sys
from pathlib import Path

def packages(prefix):
    result = []

    for path in sorted((Path(prefix) / "conda-meta").glob("*.json")):
        p = json.loads(path.read_text())

        result.append({
            "name": p["name"],
            "version": p["version"],
            "build": p["build"],
            "md5": p.get("md5") or "",
            "sha256": p.get("sha256") or "",
        })

    assert result

    return sorted(result, key=lambda p: p["name"])

action = sys.argv[1]

if action == "write":
    data = packages(sys.argv[2])
    Path(sys.argv[3]).write_text(json.dumps(data, indent=2) + "\n")
    print("Pinned package identities:", len(data))

elif action == "verify":
    expected = json.loads(Path(sys.argv[2]).read_text())
    actual = packages(sys.argv[3])

    assert len(expected) == len(actual)

    for a, b in zip(expected, actual):
        for field in ("name", "version", "build"):
            assert a[field] == b[field], (a, b)

        for field in ("md5", "sha256"):
            if a[field]:
                assert a[field] == b[field], (a["name"], field)

    print(json.dumps({
        "packages_verified": len(actual),
        "package_versions_and_builds": "PASSED",
        "recorded_package_hashes": "PASSED",
        "status": "PASSED"
    }, indent=2))

else:
    raise SystemExit("Unknown action")
