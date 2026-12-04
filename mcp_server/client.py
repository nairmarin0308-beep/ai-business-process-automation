"""Cliente de prueba con el SDK oficial. Usa MCP local sobre stdio."""

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]


@asynccontextmanager
async def session(token, base_url):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "mcp_server.server"], cwd=ROOT,
        env={"MCP_API_TOKEN": token, "MCP_API_BASE_URL": base_url, "PYTHONIOENCODING": "utf-8"},
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=8) as active:
            initialized = await active.initialize()
            yield active, initialized


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--herramienta", help="Nombre exacto de herramienta; sin este parámetro se descubren capacidades.")
    parser.add_argument("--argumentos", default="{}", help="Objeto JSON que contiene los argumentos tipados.")
    args = parser.parse_args()
    async with session(os.getenv("MCP_API_TOKEN", ""), os.getenv("MCP_API_BASE_URL", "http://127.0.0.1:8000/api/v1")) as (client, init):
        if args.herramienta:
            result = await client.call_tool(args.herramienta, json.loads(args.argumentos))
            print(result.model_dump_json(by_alias=True, exclude_none=True, indent=2))
            return 1 if result.is_error else 0
        print(f"Protocolo {init.protocol_version} | {init.server_info.name} {init.server_info.version}")
        for tool in (await client.list_tools()).tools:
            print(tool.name)
        for resource in (await client.list_resources()).resources:
            print(resource.uri)
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
