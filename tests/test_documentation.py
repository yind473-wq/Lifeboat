"""Public recipes are data. Check references and protocol examples without running Markdown."""

import json
import re
import statistics
import unittest
from pathlib import Path

from tools import __version__
from tools.archive import validate_members
from tools.contract import Contract
from tools.inventory import Inventory, Omission

ROOT = Path(__file__).resolve().parents[1]


def document(name):
    return (ROOT / name).read_text(encoding="utf-8")


def json_example(name):
    matches = re.findall(r"```json\n(.*?)\n```", document(name), re.S)
    (snippet,) = matches
    return json.loads(snippet)


class DocumentationTests(unittest.TestCase):
    def test_storage_claims_use_the_same_transport_for_both_sizes(self):
        pins = json.loads(document("benchmarks/revisions/cases.json"))
        report = json.loads(document("benchmarks/results/revisions.json"))
        page = document("docs/STORAGE.md")
        self.assertEqual(report["strict_gates"], {"incomplete": 8, "passed": 7})
        self.assertEqual(set(pins), set(report["projects"]))
        self.assertEqual(len(pins), 5)
        for distance in ("near", "far"):
            ratios = {"stored": [], "compact": []}
            for repo, data in report["projects"].items():
                target = data["revisions"]["target"]
                for name, item in data["revisions"].items():
                    self.assertEqual(item["commit"], pins[repo][name]["commit"])
                    self.assertEqual(item["retained"] + item["omitted"], item["tracked"])
                    self.assertEqual(
                        item["strict_gate"], "incomplete" if item["omitted"] else "passed"
                    )
                pair = data["measures"][distance]
                trials = pair["single_loss_trials"]
                self.assertCountEqual([r["lost"] for r in trials], ["new", "old", "reserve"])
                self.assertTrue(
                    all(
                        r["compact_sources_same_output"]
                        and r["bytes_equal"]
                        and r["replay"] == "passed"
                        for r in trials
                    )
                )
                self.assertFalse(pair["old_only_output_written"])
                for kind in ratios:
                    value = 100 * pair[f"reserve_{kind}_bytes"] / target[f"full_{kind}_bytes"]
                    ratios[kind].append(value)
                    self.assertIn(f"{value:.3f}%", page)
            for values in ratios.values():
                self.assertIn(f"**{statistics.median(values):.3f}%**", page)

    def test_local_markdown_links_exist(self):
        for folder in (ROOT, ROOT / "docs"):
            for src in folder.glob("*.md"):
                content = src.read_text(encoding="utf-8")
                for dest in re.findall(r"\]\(([^)\s]+)\)", content):
                    if dest.startswith(("http://", "https://", "#")):
                        continue
                    path = (src.parent / dest.split("#")[0]).resolve()
                    with self.subTest(src=src.name, link=dest):
                        self.assertTrue(path.is_relative_to(ROOT) and path.exists())

    def test_documented_objects_and_dependency_policy(self):
        bundle = json_example("FORMAT.md")
        self.assertEqual(bundle["schema"], "lifeboat.bundle.v1")
        inv = Inventory.create(
            validate_members(bundle["files"]),
            [Omission.parse(item) for item in bundle["omitted"]],
            bundle["sensitiveFilesIncluded"],
        )
        self.assertEqual(inv.summary()["omitted"], 1)
        graph = Contract.parse(json_example("AUDIT.md"))
        self.assertEqual(graph.evaluate({"index.html", "src/main.js"})["status"], "incomplete")
        self.assertEqual(graph.evaluate(graph.required)["status"], "passed")
        self.assertIn(f"lifeboat_recovery-{__version__}-py3-none-any.whl", document("SDK.md"))
        example = Contract.read(ROOT / "examples" / "lifeboat.contract.json")
        self.assertIn(example.pin, document(".github/workflows/recovery-audit.yml"))
        self.assertTrue(all((ROOT / path).is_file() for path in example.required))

    def test_published_experiment_has_matching_independent_builds(self):
        first, second = (
            json.loads(document(f"benchmarks/results/{name}.json")) for name in ("self", "self-ci")
        )
        for key in ("commit", "inventory_id", "plan_id", "page_sha256"):
            self.assertEqual(first[key], second[key])
        self.assertEqual(first["rebuilt"]["sha256"], second["rebuilt"]["sha256"])
        self.assertEqual(first["files"], first["recovered_from_moved_paths"])
        for report in (first, second):
            self.assertTrue(report["wheel_rebuild_equal"])
            self.assertTrue(report["git_archive_equal"])
            self.assertEqual(report["reversed_input_replay"], "passed")
