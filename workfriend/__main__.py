from __future__ import annotations

import argparse


def main() -> None:
    ap = argparse.ArgumentParser(prog="workfriend", description="WorkFriend Process Mapper")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--data", default=None, help="folder for saved projects (default ./workfriend-data)")
    args = ap.parse_args()
    import uvicorn

    from .api import create_app
    print(f"WorkFriend Process Mapper: http://127.0.0.1:{args.port}")
    uvicorn.run(create_app(args.data), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
