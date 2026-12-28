"""Fetch pinned browser assets at build time. No runtime CDN requests."""
import base64
import hashlib
import io
from pathlib import Path
import tarfile
from urllib.request import urlopen

OUT = Path(__file__).resolve().parents[1] / "clients/web/vad"


def fetch(package, version, integrity, names):
    url = f"https://registry.npmjs.org/{package}/-/{package.split('/')[-1]}-{version}.tgz"
    with urlopen(url, timeout=90) as response:
        data = response.read()
    if hashlib.sha512(data).digest() != base64.b64decode(integrity):
        raise RuntimeError(f"Integrity mismatch for {package}")
    OUT.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for name in names:
            (OUT / name).write_bytes(archive.extractfile("package/dist/" + name).read())


if __name__ == "__main__":
    fetch("@ricky0123/vad-web", "0.0.30",
          "cJyYrh4YeeUBJcbR9Bic/bFDyB9qBkAepvpuWM3vLxnAi7bC3VHzf51UeNdT+OtY4D7MLAgV8iJMc4z41ZnaWg==",
          ["silero_vad_v5.onnx"])
    fetch("onnxruntime-web", "1.22.0",
          "Ud/+EBo6mhuaQWt/OjaOk0iNWjXqJoeeMFr6xQEERZdIZH2OWpGzuujz7lfuOBjUa6TEE/sc4nb7Da5dNL34fg==",
          ["ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"])
