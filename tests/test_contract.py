import random
import unittest
from collections import defaultdict

from tools.contract import SCHEMA, Contract


def graph(roots, edges):
    return {"schema": SCHEMA, "entrypoints": roots, "edges": edges}


class ContractTests(unittest.TestCase):
    def test_cycles_diamond_shortest_witness(self):
        edges = [["a", "b"], ["b", "c"], ["c", "d"], ["a", "c"], ["b", "a"]]
        contract = Contract.parse(graph(["a", "b", "z"], edges))
        self.assertEqual(contract.pin, Contract.parse(graph(["z", "b", "a"], edges[::-1])).pin)
        self.assertEqual(contract.evaluate("abcdz")["status"], "passed")
        r = contract.evaluate("abcz", details=True)
        self.assertEqual(r["affected_entrypoints"], 2)
        self.assertEqual(r["witnesses"][0], {"chain": ["a", "c", "d"], "truncated": False})
        self.assertEqual(r["witnesses"][1]["chain"], ["b", "c", "d"])

    def test_reject_invalid_or_ambiguous_contracts(self):
        examples = [
            None,
            dict(graph(["a"], []), command="do not execute"),
            graph([], []),
            graph(["a", "a"], []),
            graph(["a"], [["b", "c"]]),
            graph(["../bad"], []),
            graph(["a"], [["a", "b"], ["a", "b"]]),
            graph(["a"], [["a", "A"]]),
            graph(["a"], [["a"]]),
            graph(["a"], ["ab"]),
            graph(["a"], [["a", "a/file"]]),
            graph(["a"], [["a", None]]),
            graph([str(i) for i in range(257)], []),
            graph(["a"], [["a", "a"]] * 10001),
        ]
        for data in examples:
            with self.assertRaises(ValueError):
                Contract.parse(data)

    def test_bound_chain_and_diagnostic_output(self):
        edges = [[str(i), str(i + 1)] for i in range(256)]
        c = Contract.parse(graph([str(i) for i in range(20)], edges))
        r = c.evaluate({str(i) for i in range(256)}, details=True)
        self.assertEqual((r["affected_entrypoints"], len(r["witnesses"])), (20, 16))
        self.assertTrue(all(w["truncated"] and len(w["chain"]) == 64 for w in r["witnesses"]))

    def test_random_graphs_against_independent_forward_search(self):
        rand = random.Random(119)
        roots = ["0", "1", "2", "3"]
        for _ in range(100):
            n = rand.randrange(6, 70)
            links = defaultdict(set)
            for i in range(4, n):
                links[str(rand.randrange(i))].add(str(i))
            for _ in range(n):
                links[str(rand.randrange(n))].add(str(rand.randrange(n)))
            available = set(rand.sample([str(i) for i in range(n)], n - 2))
            contract = Contract.parse(graph(roots, [[p, q] for p in links for q in links[p]]))
            report = contract.evaluate(available, details=True)
            impacted = 0
            for name in roots:
                seen = set()
                stack = [name]
                while stack:
                    node = stack.pop()
                    if node not in seen:
                        seen.add(node)
                        stack.extend(links[node])
                impacted += bool(seen - available)
            self.assertEqual(report["affected_entrypoints"], impacted)
            for w in report["witnesses"]:
                self.assertNotIn(w["chain"][-1], available)
                for a, b in zip(w["chain"][:-1], w["chain"][1:], strict=True):
                    self.assertIn(b, links[a])
