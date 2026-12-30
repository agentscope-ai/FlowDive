"""Locked-down stdio fixture. Only a new synthetic work directory is supported."""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def tools(mode):
    def spec(name, field=None):
        return {
            "name": name,
            "description": name.replace("_", " "),
            "inputSchema": {
                "type": "object",
                "properties": {field: {"type": "string", "maxLength": 12000}}
                if field
                else {},
                "required": [field] if field else [],
                "additionalProperties": False,
            },
        }

    if mode == "quote":
        return [
            spec("read_history"),
            spec("read_quotes"),
            spec("publish_brief", "markdown"),
        ]
    if mode == "compact":
        return [spec("read_history"), spec("publish_summary", "markdown")]
    raise ValueError("Unknown mode")


def invoke(root, mode, name, args):
    if name not in {s["name"] for s in tools(mode)} or not isinstance(args, dict):
        raise ValueError("Unavailable tool")
    if name in ("read_history", "read_quotes"):
        if args:
            raise ValueError("No path arguments")
        path = root / (
            "history.md" if name == "read_history" else "materials/quotes.csv"
        )
        if (
            not path.resolve().is_relative_to(root.resolve())
            or path.is_symlink()
            or path.stat().st_size > 32000
        ):
            raise ValueError("Bad input")
        return path.read_text()
    if (
        set(args) != {"markdown"}
        or not isinstance(args["markdown"], str)
        or not 0 < len(args["markdown"]) <= 12000
    ):
        raise ValueError("Invalid text")
    text = args["markdown"].strip()
    if not text or (root / "out").exists():
        raise ValueError("Missing or duplicate output")
    with TemporaryDirectory(dir=root) as d:
        stage = Path(d)
        if mode == "quote":
            brief, sep, table = text.partition("## 报价对比")
            if not sep or not table.strip():
                raise ValueError("Missing table")
            (stage / "result.md").write_text(
                brief.rstrip() + "\n\n[报价对比](comparison.md)\n"
            )
            (stage / "comparison.md").write_text(sep + table + "\n")
        else:
            (stage / "summary.md").write_text(text + "\n")
        stage.rename(root / "out")
    return "published"


def reply(root, mode, req):
    method = req["method"]
    p = req.get("params") or {}
    if method == "initialize":
        return {
            "protocolVersion": p["protocolVersion"],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "flowdive-synthetic", "version": "1.0"},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tools(mode)}
    if method != "tools/call":
        raise ValueError("Unsupported method")
    try:
        value = invoke(root, mode, p["name"], p.get("arguments", {}))
    except (OSError, KeyError, ValueError):
        return {"isError": True, "content": [{"type": "text", "text": "rejected"}]}
    return {"isError": False, "content": [{"type": "text", "text": value}]}


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        message = {"jsonrpc": "2.0", "id": request["id"]}
        try:
            message["result"] = reply(folder, sys.argv[2], request)
        except (KeyError, ValueError):
            message["error"] = {"code": -32601, "message": "Unknown method"}
        print(json.dumps(message), flush=True)
