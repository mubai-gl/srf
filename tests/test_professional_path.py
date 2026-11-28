"""SRF development-only synthetic P01–P04 task-cancellation specimen.
Run with unittest; no external services, repository writes or business data.
"""
import itertools
import unittest


def cancel_queued(states, selected):
    if not isinstance(selected, list) or any(
        not isinstance(key, str) or not key for key in selected
    ):
        raise ValueError("expected a list of nonempty task IDs")
    updated = states.copy()
    results = []
    seen = set()
    for key in selected:
        if key in seen:
            continue
        seen.add(key)
        results.append((key, _cancel_one(updated, key)))
    return updated, results



def _cancel_one(updated, key):
    if key not in updated:
        return "missing"
    if updated[key] == "queued":
        updated[key] = "cancelled"
        return "cancelled"
    if updated[key] == "cancelled":
        return "already_cancelled"
    return "not_cancellable"

def oracle(states, selected):
    statuses = {"queued": "cancelled", "cancelled": "already_cancelled",
                "running": "not_cancellable", "completed": "not_cancellable"}
    unique = list(dict.fromkeys(selected))
    return ({key: "cancelled" if key in unique and value == "queued" else value
             for key, value in states.items()},
            [(key, statuses[states[key]] if key in states else "missing")
             for key in unique])


class ProfessionalPath(unittest.TestCase):
    def test_representative(self):
        states = {"a": "queued", "b": "running", "c": "completed", "d": "cancelled"}
        self.assertEqual(cancel_queued(states, ["a", "b", "a", "c", "d", "unknown"]),
                         ({"a": "cancelled", "b": "running", "c": "completed", "d": "cancelled"},
                          [("a", "cancelled"), ("b", "not_cancellable"),
                           ("c", "not_cancellable"), ("d", "already_cancelled"),
                           ("unknown", "missing")]))
        self.assertEqual(states, {"a": "queued", "b": "running", "c": "completed", "d": "cancelled"})

    def test_historical_running_defect(self):
        self.assertEqual(cancel_queued({"b": "running"}, ["b"]),
                         ({"b": "running"}, [("b", "not_cancellable")]))

    def test_empty(self):
        states = {"a": "queued"}
        updated, results = cancel_queued(states, [])
        self.assertEqual((updated, results), (states, []))
        self.assertIsNot(updated, states)

    def test_invalid(self):
        for selected in (None, ["a", None], [""], ["a", 1], "a", ("a",)):
            with self.subTest(selected=selected):
                states = {"a": "queued"}
                with self.assertRaises(ValueError):
                    cancel_queued(states, selected)
                self.assertEqual(states, {"a": "queued"})

    def test_exhaustive(self):
        values = ("queued", "running", "completed", "cancelled")
        for pair in itertools.product(values, repeat=2):
            for size in range(4):
                for seq in itertools.product(("a", "b", "unknown"), repeat=size):
                    with self.subTest(pair=pair, seq=seq):
                        states = dict(zip(("a", "b"), pair))
                        before = states.copy()
                        selected = list(seq)
                        updated, results = cancel_queued(states, selected)
                        self.assertEqual((updated, results), oracle(before, selected))
                        self.assertEqual(states, before)
                        self.assertEqual(set(updated), set(before))
                        self.assertEqual(cancel_queued(updated, selected)[0], updated)


if __name__ == "__main__":
    unittest.main()
