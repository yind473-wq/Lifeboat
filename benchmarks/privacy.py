"""Labelled *synthetic* exclusion cases, never network credentials.

These risk labels describe intended retention on this small challenge set.
Rates are not estimates for arbitrary real projects. --checkout runs only
with another trusted Lifeboat checkout (e.g. the stated baseline revision).
"""

import argparse
import base64
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = r"""
const fs = require("node:fs"), vm = require("node:vm");
const html=fs.readFileSync("index.html","utf8");
const ctx={TextEncoder,TextDecoder,Uint8Array,Uint32Array,DataView,Blob,File,DecompressionStream,
  crypto:require("node:crypto").webcrypto,URL,console};
vm.createContext(ctx);
vm.runInContext(html.split("<script>")[1].split("// Bind browser controls")[0],ctx);
ctx.samples=JSON.parse(fs.readFileSync(0,"utf8")).map(([p,v])=>[p,new Uint8Array(Buffer.from(v,"base64"))]);
const omitted=vm.runInContext("const input=samples.map(([p,v])=>entry(p,v));planPack(input,scan(input,'synthetic'),false).omit.map(f=>f.path)",ctx);
console.log(JSON.stringify(omitted));
"""


def samples():
    # Keep the examples synthetic even for the positive classes. Some values
    # are intentionally outside the scope of a pattern-based classifier.
    value = "exampleXYZ" + "t" * 16
    literal = "api_key=" + value
    private = [
        ("env", ".env", "synthetic"),
        ("production_env", "ops/.env.production", "synthetic"),
        ("deployment_key", "deploy/signing.p8", "fixture"),
        ("ssh_rsa", "keys/id_rsa", "fixture"),
        ("ssh_ecdsa", "keys/id_ecdsa", "fixture"),
        ("ssh_ed25519", "keys/id_ed25519", "fixture"),
        ("pem", "key.pem", "fixture"),
        ("credentials", "profile/credentials", "fixture"),
        ("git_credentials", ".git-credentials", "fixture"),
        ("npmrc", "lib/.npmrc", "fixture"),
        ("package_auth", ".pypirc", "fixture"),
        (
            "docker_config",
            "config/.docker/config.json",
            '{"auths":{"example.invalid":{"auth":"' + value + '"}}}',
        ),
        ("swift", "private.swift", literal),
        ("java", "private.java", literal),
        ("kotlin", "Private.kt", literal),
        ("rust", "private.rs", literal),
        ("shell", "deploy.sh", literal),
        ("extensionless", "Dockerfile", literal),
        ("json", "config.json", '{"client_secret":"' + value + '"}'),
        ("yaml", "ci.yml", "password: " + value),
        ("binary_with_ascii", "data.bin", b"\x00\xff" + literal.encode()),
        ("key_header", "private-note.md", "-----BEGIN " + "PRIVATE KEY-----"),
        ("provider_example", "client.ts", "sk-" + "x" * 30),
        ("basic_url", "db.conf", "postgres://test:" + value + "@example.invalid/db"),
        ("bearer", "auth.txt", "Authorization: Bearer " + value),
        ("short_password", "account.txt", "password=" + "x" * 7),
        ("encoded", "setting.txt", base64.b64encode(literal.encode())),
        ("split_across_tokens", "script.py", "api_key = 'test' + 'only' + 'sample'"),
        ("utf16", "win.ini", literal.encode("utf-16le")),
    ]
    benign = [
        ("documentation", "README.md", "How to configure your API key"),
        ("sample_env", ".env.sample", "API_KEY="),
        ("example_env", ".env.example", "API_KEY="),
        ("template_env", ".env.template", "API_KEY="),
        ("dist_env", ".env.dist", "API_KEY="),
        ("public_key", "keys/id_rsa.pub", "public fixture"),
        ("source", "main.go", "func main(){}"),
        ("image", "icon.png", bytes(range(256))),
        ("template_expression", "deploy.yaml", "password: " + "$" + "{DB_PASS}"),
        ("node_reference", "env.js", "apiKey = " + "process.env.API_KEY"),
        ("python_reference", "app.py", "secret = " + "os.environ.get('KEY')"),
        ("ruby_reference", "config.rb", "password = " + "ENV.fetch('KEY')"),
        ("password_policy", "policy.js", "passwordPolicy = enforceLongValues"),
        ("words", "book.md", "a chapter about secret management"),
        ("test_placeholder", "docs.md", "password: " + "placeholder-example"),
        ("test_placeholders", "setup.txt", "api_key=" + "YOUR_API_KEY_HERE"),
        ("pseudocode", "pseudo.txt", "const secret = " + "generateSecret()"),
        ("property", "auth.json", json.dumps({"secretLength": 32, "id": "a" * 56})),
        ("file_named_secret", "docs/secrets.md", "# Guide to secret management"),
        ("npm_lock", "package-lock.json", '{"packages":{}}'),
        ("public_config", "config.ts", "const site = 'https://example.invalid'"),
        ("empty", "empty.file", ""),
    ]
    cases = {}
    for label, items in [(True, private), (False, benign)]:
        for kind, path, data in items:
            assert path not in cases
            cases[path] = (kind, label, data if isinstance(data, bytes) else data.encode())
    return cases


def score(cases, omitted):
    counts = {"tp": 0, "tn": 0, "fp": 0, "fn": 0}
    errors = {"fp": [], "fn": []}
    assert set(omitted) <= cases.keys()
    for path, (kind, label, _) in cases.items():
        positive = path in omitted
        code = ("t" if positive == label else "f") + ("p" if positive else "n")
        counts[code] += 1
        if code in errors:
            errors[code].append(kind)
    return {
        "confusion": counts,
        "exceptions": errors,
        "recall": round(counts["tp"] / (counts["tp"] + counts["fn"]), 4),
        "false_positive_rate": round(counts["fp"] / (counts["fp"] + counts["tn"]), 4),
    }


def benchmark(checkout):
    sys.path.insert(0, str(checkout))
    from tools import inventory_repository

    cases = samples()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        def git(*args):
            subprocess.run(
                ["git", "-C", str(root), "-c", "core.autocrlf=false", *args], check=True, timeout=20
            )

        git("init", "-q")
        for path, (_, _, raw) in cases.items():
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(raw)
        git("add", "-f", ".")
        git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "-c",
            "commit.gpgSign=false",
            "commit",
            "-qm",
            "synthetic",
        )
        result = inventory_repository(root, details=True)
        assert result["status"] == "read"
    exclusions = [item["path"] for item in result["omissions"]]
    rows = [[path, base64.b64encode(data).decode()] for path, (_, _, data) in cases.items()]
    browser = json.loads(
        subprocess.check_output(
            ["node", "-e", PAGE], input=json.dumps(rows).encode(), cwd=checkout, timeout=25
        )
    )
    return {
        "synthetic": True,
        "cases": len(cases),
        "github_or_other_live_secrets": False,
        "git_snapshot": score(cases, exclusions),
        "offline_page": score(cases, browser),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path, default=ROOT)
    args = parser.parse_args()
    report = benchmark(args.checkout.resolve())
    print(json.dumps(report, indent=2))
    if args.checkout.resolve() == ROOT:
        # A regression gate on the disclosed synthetic set, not a detection warranty.
        assert report["git_snapshot"] == report["offline_page"]
        assert report["git_snapshot"]["confusion"]["fp"] <= 3
        assert report["git_snapshot"]["confusion"]["fn"] <= 4
