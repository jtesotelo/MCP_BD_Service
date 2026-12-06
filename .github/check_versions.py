"""Fail if package, server.json and (optionally) the git tag disagree on the version."""

import json
import os
import re
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
init = (root / "src" / "mcp_bd_service" / "__init__.py").read_text()
package = re.search(r'__version__ = "([^"]+)"', init).group(1)
server = json.loads((root / "server.json").read_text())
versions = {
    "package": package,
    "server.json": server["version"],
    "server.json package": server["packages"][0]["version"],
}
tag = os.environ.get("GITHUB_REF_NAME", "")
if tag.startswith("v"):
    versions["git tag"] = tag[1:]

if len(set(versions.values())) != 1:
    sys.exit(f"Version mismatch: {versions}")
if len(server["description"]) > 100:
    sys.exit("server.json description must be at most 100 characters.")
print(f"Version {package} OK")
