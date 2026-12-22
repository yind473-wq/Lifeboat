import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from test_archive import write_bundle

from tools import (
    drill_repository,
    inventory_bundle,
    protocol_schema,
    rescue,
    reserve,
    salvage,
    triage,
)
from tools.cli import main
from tools.contract import Contract
from tools.protocol import SCHEMAS

try:
    from jsonschema import Draft202012Validator
except ImportError:
    Draft202012Validator = None


class ProtocolTests(unittest.TestCase):
    def test_sdk_functions_do_not_shadow_modules(self):
        import tools

        modules = {file.stem for file in Path(tools.__file__).parent.glob("*.py")}
        self.assertFalse(modules.intersection(tools.__all__))

    def test_schema_resources_and_cli(self):
        for name in SCHEMAS:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(main(["schema", name]), 0)
            schema = protocol_schema(name)
            self.assertEqual(json.loads(out.getvalue()), schema)
            self.assertEqual(schema["$id"], f"urn:lifeboat:{name}:v1")
        with self.assertRaises(ValueError):
            protocol_schema("../../unrelated")

    @unittest.skipIf(
        Draft202012Validator is None, "install development jsonschema to check all documents"
    )
    def test_real_receipts_validate_and_impossible_claims_do_not(self):
        assert Draft202012Validator
        validators = {}
        for name in SCHEMAS:
            schema = protocol_schema(name)
            Draft202012Validator.check_schema(schema)
            validators[name] = Draft202012Validator(schema)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            bundle = write_bundle(root / "sample", {"a": b"1", "b": b"2"})
            one = write_bundle(root / "subset", {"a": b"1"})
            inv = root / "reference.json"
            pin = inventory_bundle(bundle, output=inv)["inventory_id"]
            data = json.loads(inv.read_bytes())
            validators["inventory"].validate(data)
            for path in ("../a", "dir/../f", "a\\b", "/root", "a/./b"):
                bad = {**data, "files": [dict(data["files"][0], path=path)]}
                self.assertFalse(validators["inventory"].is_valid(bad))
            for method in (rescue, salvage):
                for inputs in ([bundle], [one], [root / "absent"]):
                    r = method(inv, inputs, expect=pin, details=True)
                    validators["recovery"].validate(r)
                r = method(inv, [bundle], expect=pin, output=root / method.__name__)
                validators["recovery"].validate(r)
                for invalid in (
                    dict(r, pin_checked=False),
                    dict(r, execution="passed"),
                    dict(r, status="incomplete"),
                    dict(r, readback="not-run"),
                ):
                    self.assertFalse(validators["recovery"].is_valid(invalid))
            alternate = write_bundle(root / "second", {"one": b"1", "two": b"2"})
            for inputs in ([bundle, alternate], [bundle], [one], [root / "absent"]):
                validators["reserve"].validate(reserve(inv, inputs, expect=pin, details=True))
            saved = reserve(inv, [one, bundle], expect=pin, output=root / "spare")
            validators["reserve"].validate(saved)
            self.assertFalse(validators["reserve"].is_valid(dict(saved, loss_plans_verified=0)))
            graph = root / "requirements.json"
            graph.write_text(
                json.dumps(
                    {"schema": "lifeboat.contract.v1", "entrypoints": ["a", "b"], "edges": []}
                )
            )
            for b in [one, bundle, root / "absent"]:
                for mode in (True, False):
                    validators["triage"].validate(
                        triage(
                            inv, [b], expect=pin, contract=graph, allow_salvage=mode, details=True
                        )
                    )
            scoped = triage(
                inv,
                [one],
                contract=graph,
                expect=pin,
                expect_contract=Contract.read(graph).pin,
                entries=["a"],
                save_scope=root / "component.json",
            )
            validators["triage"].validate(scoped)
            self.assertFalse(
                validators["triage"].is_valid(dict(scoped, contract_pin_checked=False))
            )
            validators["drill"].validate(drill_repository(root / "absent"))
        repository = Path(__file__).resolve().parents[1]
        for example in (repository / "examples").glob("*.contract.json"):
            validators["contract"].validate(json.loads(example.read_bytes()))
        if (repository / ".git").exists():
            validators["drill"].validate(drill_repository(repository))
