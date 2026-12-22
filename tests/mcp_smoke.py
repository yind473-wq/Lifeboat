"""Real stdio protocol smoke test using the optional v1 Python MCP SDK."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

from lifeboat_recovery import inventory_bundle, rescue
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
    with tempfile.TemporaryDirectory(dir=root) as work:
        target = Path(work) / "trusted.json"
        bundle = root / "project.lifeboat"
        pin = inventory_bundle(bundle, output=target)["inventory_id"]
        requirements = Path(work) / "contract.json"
        requirements.write_text(
            json.dumps(
                {
                    "schema": "lifeboat.contract.v1",
                    "entrypoints": [json.loads(target.read_bytes())["files"][0]["path"]],
                    "edges": [
                        [
                            json.loads(target.read_bytes())["files"][0]["path"],
                            "private-do-not-return",
                        ]
                    ],
                }
            )
        )
        expected = rescue(target, [bundle], expect=pin)
        await session_test(root, target.relative_to(root).as_posix(), pin, expected)


async def session_test(root, name, pin, expected):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-m", "lifeboat_recovery.mcp_server", "--workspace", str(root)],
    )
    async with (
        stdio_client(params) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        listed = await session.list_tools()
        assert {t.name for t in listed.tools} == {
            "verify_project_bundle",
            "verify_project_handoff",
            "plan_project_recovery",
            "assess_project_components",
        }
        v = payload(
            await session.call_tool("verify_project_bundle", {"bundle": "project.lifeboat"})
        )
        assert v["integrity"]["status"] == "passed" and v["execution"]["status"] == "not-run", v
        h = payload(
            await session.call_tool(
                "verify_project_handoff",
                {"bundle": "project.lifeboat", "sidecar": "handoff.json"},
            )
        )
        assert h["binding"] == h["integrity"] == "passed", h
        b = payload(
            await session.call_tool("verify_project_bundle", {"bundle": "../project.lifeboat"})
        )
        assert b["status"] == "blocked", b
        args = {"inventory": name, "bundles": ["project.lifeboat"], "expect": pin}
        planned = payload(await session.call_tool("plan_project_recovery", args))
        assert planned == expected and planned["status"] == "ready", planned
        assert "mapping" not in planned
        options = {**args, "contract": str(Path(name).with_name("contract.json").as_posix())}
        coverage = payload(await session.call_tool("assess_project_components", options))
        assert coverage["project_status"] == "ready" and coverage["status"] == "incomplete"
        assert coverage["assessment"]["affected_entrypoints"] == 1
        assert "private-do-not-return" not in json.dumps(coverage)
        for extra in [
            {"expect_contract": "invalid"},
            {"bundles": []},
            {"contract": "../private.json"},
            {"save_scope": "forbidden.json"},
        ]:
            reply = await session.call_tool("assess_project_components", {**options, **extra})
            if not reply.isError and "save_scope" not in extra:
                assert payload(reply)["status"] == "blocked"
            assert not (root / "forbidden.json").exists()
        for bad in (
            {"inventory": "../reference.json"},
            {"bundles": []},
            {"expect": "0" * 64},
            {"bundles": ["../bad.lifeboat"]},
        ):
            blocked = payload(await session.call_tool("plan_project_recovery", {**args, **bad}))
            assert blocked["status"] == "blocked", blocked
    print("PASS: real MCP stdio handshake, tools, verification and path rejection")


if __name__ == "__main__":
    asyncio.run(test(Path(sys.argv[1]).resolve()))
