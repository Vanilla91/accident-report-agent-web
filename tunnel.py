"""Start a public tunnel for the local Streamlit app.

This module uses Cloudflare Quick Tunnel through the ``cloudflared`` command.
It does not change the FastAPI or Streamlit application; it only exposes the
local Streamlit port through a temporary public URL.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import Callable


CLOUDFLARE_URL_PATTERN = re.compile(r"https://[a-zA-Z0-9.-]+\.trycloudflare\.com")


@dataclass
class TunnelProcess:
    process: subprocess.Popen
    public_url: str = ""


def find_cloudflared(explicit_path: str = "") -> str:
    """Return a cloudflared executable path, or an empty string when missing."""
    if explicit_path:
        return explicit_path
    return shutil.which("cloudflared") or shutil.which("cloudflared.exe") or ""


def extract_public_url(line: str) -> str:
    match = CLOUDFLARE_URL_PATTERN.search(line)
    if not match:
        return ""
    url = match.group(0)
    if url == "https://api.trycloudflare.com":
        return ""
    return url


def start_cloudflare_tunnel(
    target_url: str = "http://127.0.0.1:8501",
    cloudflared_path: str = "",
    on_output: Callable[[str], None] | None = None,
) -> TunnelProcess:
    """Start Cloudflare Quick Tunnel and stream its output in the background."""
    executable = find_cloudflared(cloudflared_path)
    if not executable:
        raise FileNotFoundError(
            "未找到 cloudflared。请先安装 cloudflared.exe，或使用 --cloudflared 指定完整路径。"
        )

    proc = subprocess.Popen(
        [executable, "tunnel", "--url", target_url],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    tunnel = TunnelProcess(process=proc)

    def read_output() -> None:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip()
            public_url = extract_public_url(line)
            if public_url and not tunnel.public_url:
                tunnel.public_url = public_url
                print(f"\n[Tunnel] 公网访问地址: {public_url}\n", flush=True)
            if on_output:
                on_output(line)

    threading.Thread(target=read_output, daemon=True).start()
    return tunnel


def main() -> int:
    try:
        tunnel = start_cloudflare_tunnel()
    except FileNotFoundError as exc:
        print(exc)
        print("下载地址: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/")
        return 1

    print("[Tunnel] 正在创建 Cloudflare Quick Tunnel，等待公网地址...")
    try:
        return tunnel.process.wait()
    except KeyboardInterrupt:
        tunnel.process.terminate()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
