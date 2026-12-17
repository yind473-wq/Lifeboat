"""Real stdio protocol smoke test using the optional v1 Python MCP SDK."""
import asyncio
import json
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

def payload(result):
    if result.isError:
        raise AssertionError("MCP tool returned protocol error")
    structured = getattr(result, "structuredContent", None)
    if structured:
        return structured
    return json.loads(result.content[0].text)

async def test(root):
    params = StdioServerParameters(command=sys.executable,
        args=["-I","-m","lifeboat_recovery.mcp_server","--workspace",str(root)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            assert {t.name for t in listed.tools} == {"verify_project_bundle","verify_project_handoff"}
            v = payload(await session.call_tool("verify_project_bundle",
                        {"bundle":"project.lifeboat"}))
            assert v["integrity"]["status"] == "passed" and v["execution"]["status"] == "not-run", v
            h = payload(await session.call_tool("verify_project_handoff",
                        {"bundle":"project.lifeboat","sidecar":"handoff.json"}))
            assert h["binding"] == h["integrity"] == "passed", h
            b = payload(await session.call_tool("verify_project_bundle",
                        {"bundle":"../project.lifeboat"}))
            assert b["status"] == "blocked", b
    print("PASS: real MCP stdio handshake, tools, verification and path rejection")

if __name__ == "__main__":
    asyncio.run(test(Path(sys.argv[1]).resolve()))
