"""Check that file-backed F1 training and evaluation exclude truncated labels."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "experiments/f1"))

from samples import HEADER, labeled_rows, read_samples, row_dtype
import train

SCHEMA = 1
WIDTH = 24


def write_fixture(path, source):
    rows = np.zeros(13, dtype=row_dtype(WIDTH))
    rows["family"] = np.repeat([1, 2, 3, 4], [4, 4, 4, 1])
    rows["score"] = [0, 0.5, 1, 0.5] * 3 + [0.5]
    rows["remaining"] = [1, 2, 3, -1] * 3 + [-1]
    rows["source"] = source
    path.write_bytes(HEADER.pack(b"JQVS0001", WIDTH, SCHEMA, len(rows)) + rows.tobytes())


class TruncationLabelsTest(unittest.TestCase):
    def test_file_backed_training_and_evaluation(self):
        with TemporaryDirectory(dir=HERE, prefix="tr-labels-") as temp:
            folder = Path(temp)
            human, selfplay = folder / "source0.jqvs", folder / "source1.jqvs"
            write_fixture(human, 0)
            write_fixture(selfplay, 1)
            raw, _ = read_samples(human, SCHEMA, 0)
            np.testing.assert_array_equal(raw["score"][raw["remaining"] == -1], [0.5] * 4)

            args = SimpleNamespace(human=[human], selfplay=[selfplay], schema=SCHEMA,
                                   material_starts=(0, 12), out=folder / "run")
            with (patch.multiple(train, PRIVATE=folder, BUILD=folder),
                  patch.object(train, "fit", return_value=(None, None)) as fit,
                  patch.object(train, "assess", return_value={"gate": True}) as assess,
                  patch.object(train, "encode_model", return_value=b"fixture")):
                result = train.run(args)

            self.assertEqual(assess.call_count, 2)
            human_eval, selfplay_eval = (call.args[2] for call in assess.call_args_list)
            for rows, families in ((fit.call_args.args[0], 1), (human_eval, 2), (selfplay_eval, 2)):
                np.testing.assert_array_equal(rows["score"], [0, 0.5, 1] * families)
                self.assertTrue(np.all(rows["remaining"] >= 0))
            self.assertEqual(result["human_truncated_rows"], 4)
            self.assertEqual(result["selfplay_truncated_rows"], 4)

            completed = raw[raw["remaining"] >= 0]
            labels, dropped = labeled_rows(completed)
            self.assertEqual(dropped, 0)
            self.assertEqual(labels["score"].tobytes(), completed["score"].tobytes())


if __name__ == "__main__":
    unittest.main()
