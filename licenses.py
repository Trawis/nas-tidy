import importlib.metadata
import re
from pathlib import Path

parts = ["Python 3.13, with the libraries that come with it: https://docs.python.org/3.13/license.html"]
for name in re.findall(r"^([\w-]+)==", Path("requirements.txt").read_text(), re.M):
    part = importlib.metadata.distribution(name)
    files = [
        f for f in part.files or [] if ".dist-info" in str(f) and re.search("licen[cs]e|copying|notice", f.name, re.I)
    ]
    if not files:
        raise SystemExit(f"No license found for {name}")
    parts.append("\n\n".join([f"{name} {part.version}", *(f.read_text(encoding="utf-8").strip() for f in files)]))
Path("dist").mkdir(exist_ok=True)
line = "\n\n" + "=" * 80 + "\n\n"
Path("dist/third-party-licenses.txt").write_text(line.join(parts) + "\n", encoding="utf-8")
