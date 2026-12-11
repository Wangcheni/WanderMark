import base64
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path, PurePosixPath
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen


PACKAGES = {
    "maplibre-gl": ("maplibre-gl.mjs", "maplibre-gl-worker.mjs", "maplibre-gl.css"),
}


def download(name, registry, locked_url):
    mirror = registry.rstrip("/") + urlsplit(locked_url).path
    try:
        print(f"Downloading {name} from {urlsplit(mirror).hostname}", flush=True)
        with urlopen(mirror, timeout=20) as response:
            return response.read()
    except (URLError, TimeoutError):
        if mirror == locked_url:
            raise
        print(f"Retrying from {urlsplit(locked_url).hostname}", flush=True)
        with urlopen(locked_url, timeout=20) as response:
            return response.read()


def install(registry, name, package, required):
    data = download(name, registry, package["resolved"])
    integrity = base64.b64encode(hashlib.sha512(data).digest()).decode()
    if package["integrity"] != f"sha512-{integrity}":
        raise ValueError(f"{name} archive does not match package-lock.json.")
    destination = Path("node_modules") / name
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            path = PurePosixPath(member.name)
            if path.parts[:2] != ("package", "dist") and member.name != "package/LICENSE":
                continue
            if not member.isfile() or ".." in path.parts or path.suffix == ".map":
                continue
            target = destination.joinpath(*path.parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.extractfile(member) as source, target.open("wb") as output:
                output.write(source.read())
    if not all((destination / "dist" / filename).is_file() for filename in required):
        raise ValueError(f"{name} archive is missing required browser assets.")


if __name__ == "__main__":
    lock = json.loads(Path("package-lock.json").read_text(encoding="utf-8"))["packages"]
    for name, required in PACKAGES.items():
        install(sys.argv[1], name, lock[f"node_modules/{name}"], required)
