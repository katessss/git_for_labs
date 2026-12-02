lazy import json
import os
import sys
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
if sys.version_info[:2] != (3, 15):
    raise RuntimeError("Нужен Python 3.15")
env_file = Path(__file__).with_name(".env")
if env_file.exists():
    for line in env_file.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and name.strip().isidentifier():
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))
app = FastAPI()
ROOT = Path(os.getenv("MD_DIR", str(Path(__file__).with_name("notes")))).resolve()
ROOT.mkdir(parents=True, exist_ok=True)
VERSION = os.environ["VERSION"]
TOOLS = []
for name, description, fields in [
    ("list_files", "Список .md файлов в папке сервера", {}),
    ("read_file", "Прочитать .md файл", {"name": {"type": "string"}}),
    ("create_file", "Создать новый .md файл без перезаписи", {"name": {"type": "string"}, "content": {"type": "string"}}),
]:
    TOOLS.append({"name": name, "description": description, "inputSchema": {
        "type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}})
def call_tool(name, arguments):
    tool = next((t for t in TOOLS if t["name"] == name), None)
    if tool is None:
        raise ValueError("Неизвестный инструмент")
    fields = tool["inputSchema"]["properties"]
    if not isinstance(arguments, dict) or set(arguments) != set(fields):
        raise ValueError("Некорректные аргументы")
    if any(not isinstance(value, str) for value in arguments.values()):
        raise ValueError("Аргументы должны быть строками")
    if name == "list_files":
        return json.dumps(sorted(p.name for p in ROOT.glob("*.md") if p.is_file() and not p.is_symlink()), ensure_ascii=False)
    filename = arguments["name"]
    if not filename.endswith(".md") or any(c in filename for c in ("/", "\\", "\x00")) or len(filename) > 120:
        raise ValueError("Нужно простое имя файла с расширением .md (до 120 символов)")
    path = ROOT / filename
    if path.is_symlink() or path.resolve().parent != ROOT:
        raise ValueError("Доступ за пределы папки запрещён")
    if name == "read_file":
        with path.open("rb") as file:
            data = file.read(65537)
        if len(data) > 65536:
            raise ValueError("Файл больше 64 КиБ")
        return data.decode("utf-8")
    content = arguments["content"]
    if len(content.encode("utf-8")) > 65536:
        raise ValueError("Файл больше 64 КиБ")
    with path.open("x", encoding="utf-8") as file:
        file.write(content)
    return "Создан файл " + filename

@app.api_route("/mcp", methods=["POST", "GET", "DELETE"])
async def mcp(request: Request):
    if request.headers.get("origin"):
        return Response(status_code=403)
    token = os.getenv("MCP_TOKEN")
    if token and request.headers.get("authorization") != "Bearer " + token:
        return Response(status_code=401)
    if request.method != "POST":
        return Response(status_code=405, headers={"Allow": "POST"})
    if request.headers.get("mcp-protocol-version", VERSION) != VERSION:
        return Response(status_code=400)
    try:
        data = await request.json()
    except ValueError:
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
    if not isinstance(data, dict) or data.get("jsonrpc") != "2.0" or not isinstance(data.get("method"), str):
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
    if "id" not in data:
        return Response(status_code=202)
    reply = {"jsonrpc": "2.0", "id": data["id"]}
    method, params = data["method"], data.get("params", {})
    if not isinstance(params, dict):
        return JSONResponse({**reply, "error": {"code": -32602, "message": "Invalid params"}})
    if method == "initialize":
        reply["result"] = {"protocolVersion": VERSION, "capabilities": {"tools": {}},
                           "serverInfo": {"name": "markdown-server", "version": "1.0"}}
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            text = call_tool(params["name"], params.get("arguments", {}))
            reply["result"] = {"content": [{"type": "text", "text": text}], "isError": False}
        except (ValueError, OSError, KeyError, TypeError) as error:
            reply["result"] = {"content": [{"type": "text", "text": str(error)}], "isError": True}
    else:
        reply["error"] = {"code": -32601, "message": "Method not found"}
    return JSONResponse(reply)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
