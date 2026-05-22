"""一键启动脚本：同时启动 FastAPI 后端和 Streamlit 前端。

Usage:
    python run.py              # 启动全部服务
    python run.py --api-only   # 仅启动 FastAPI
    python run.py --ui-only    # 仅启动 Streamlit
    python run.py --tunnel     # 启动全部服务并创建公网访问地址
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def start_api():
    print("[API] 启动 FastAPI 后端 (http://127.0.0.1:8000)")
    return subprocess.Popen([
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "127.0.0.1", "--port", "8000",
        "--reload",
    ])


def start_ui():
    print("[UI] 启动 Streamlit 前端 (http://127.0.0.1:8501)")
    return subprocess.Popen([
        sys.executable, "-m", "streamlit", "run",
        str(BASE_DIR / "frontend" / "app.py"),
        "--server.port", "8501",
        "--server.headless", "true",
    ])


def start_tunnel(cloudflared_path: str = ""):
    from tunnel import start_cloudflare_tunnel

    print("[Tunnel] 正在启动公网隧道，目标 http://127.0.0.1:8501")
    try:
        tunnel = start_cloudflare_tunnel(
            target_url="http://127.0.0.1:8501",
            cloudflared_path=cloudflared_path,
        )
    except FileNotFoundError as exc:
        print(f"[Tunnel] {exc}")
        print("[Tunnel] 下载地址: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/")
        raise
    return tunnel.process


def main():
    parser = argparse.ArgumentParser(description="事故调查报告生成系统启动脚本")
    parser.add_argument("--api-only", action="store_true", help="仅启动 FastAPI")
    parser.add_argument("--ui-only", action="store_true", help="仅启动 Streamlit")
    parser.add_argument("--tunnel", action="store_true", help="通过 Cloudflare Quick Tunnel 暴露 Streamlit 公网访问地址")
    parser.add_argument("--cloudflared", default="", help="cloudflared.exe 的完整路径；留空则从 PATH 查找")
    args = parser.parse_args()

    processes = []

    if args.ui_only:
        proc = start_ui()
        processes.append(("Streamlit", proc))
    elif args.api_only:
        proc = start_api()
        processes.append(("FastAPI", proc))
    else:
        p1 = start_api()
        processes.append(("FastAPI", p1))
        time.sleep(2)
        p2 = start_ui()
        processes.append(("Streamlit", p2))

    if args.tunnel:
        if args.api_only:
            print("[Tunnel] --api-only 模式不会启动前端，已跳过公网隧道")
        else:
            time.sleep(2)
            try:
                p3 = start_tunnel(args.cloudflared)
                processes.append(("Cloudflare Tunnel", p3))
            except FileNotFoundError:
                print("[Tunnel] 隧道未启动，本地服务仍会继续运行")

    # Open browser after a short delay
    if not args.api_only:
        time.sleep(2)
        webbrowser.open("http://127.0.0.1:8501")

    print("\n服务已启动。按 Ctrl+C 停止所有服务。\n")

    try:
        for name, proc in processes:
            proc.wait()
    except KeyboardInterrupt:
        print("\n正在停止服务...")
        for name, proc in processes:
            proc.terminate()
        print("已停止。")


if __name__ == "__main__":
    main()
