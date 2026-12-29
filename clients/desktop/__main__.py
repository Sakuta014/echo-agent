"""Launch a dedicated Echo window with an isolated, persistent device profile."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.request import ProxyHandler, build_opener

URL = "http://127.0.0.1:8000"


def browser():
    names = ("msedge", "chrome", "google-chrome", "chromium", "chromium-browser")
    for name in names:
        if exe := shutil.which(name):
            return exe
    candidates = []
    for env in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if base := os.getenv(env):
            candidates += [Path(base) / suffix for suffix in (
                "Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe")]
    for app in ("Google Chrome", "Microsoft Edge", "Chromium"):
        candidates.append(Path(f"/Applications/{app}.app/Contents/MacOS/{app}"))
    for path in candidates:
        if path.is_file():
            return str(path)
    sys.exit("找不到 Edge、Chrome 或 Chromium。请先安装其中一个。")


def main():
    try:
        with build_opener(ProxyHandler({})).open(URL + "/api/config", timeout=3) as response:
            if json.load(response).get("strategy") != "think_first":
                sys.exit("8000 端口没有运行 Echo。")
    except (OSError, ValueError):
        sys.exit("无法连接 Echo，请先在仓库根目录运行 docker compose up -d --build --wait")
    profile = Path.home() / ".echo-agent" / "desktop"
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    subprocess.Popen([browser(), "--app=" + URL + "/?desktop=1", "--window-size=980,840",
                      "--user-data-dir=" + str(profile), "--no-first-run", "--no-default-browser-check"])


if __name__ == "__main__":
    main()
