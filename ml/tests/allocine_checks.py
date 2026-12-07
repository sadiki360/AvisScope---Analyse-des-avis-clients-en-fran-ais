"""Offline checks run with unittest in the dedicated ML environment."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from datasets import ClassLabel, Dataset, DatasetDict, Features, Value

from ml.allocine import MANIFEST, ROOT, inventory, load_local, validate, write_json
from ml.download_allocine import download
from ml.explore_allocine import explore, summarize_split

SIZES = {"train": 6, "validation": 2, "test": 2}
REVISION = "a" * 40
SETTINGS = {
    "dataset": "tblard/allocine", "revision": REVISION,
    **{f"{name}_size": count for name, count in SIZES.items()},
}


def split(texts, labels, label_names=("neg", "pos")):
    features = Features({"review": Value("string"), "label": ClassLabel(names=list(label_names))})
    return Dataset.from_dict({"review": texts, "label": labels}, features=features)


def fixture():
    return DatasetDict({
        "train": split(["Écran", "Écran", "Écran", "  ", None, "Bravo !"], [0, 0, 1, 1, None, 1]),
        "validation": split(["Écran", "écran"], [0, 1]),
        "test": split(["Écran", "Bravo !"], [0, 1]),
    })


class AllocineTests(TestCase):
    def test_download_publishes_then_reuses_verified_local_data(self):
        with (
            TemporaryDirectory(dir=ROOT / "artifacts") as temp,
            patch("ml.download_allocine.config", return_value=SETTINGS),
            patch("datasets.load_dataset", return_value=fixture()) as fetch,
        ):
            path = Path(temp) / "snapshot"
            first, downloaded = download(path)
            self.assertTrue(downloaded)
            second, downloaded = download(path)
            self.assertFalse(downloaded)
            self.assertEqual(first["files"], second["files"])
            fetch.assert_called_once()

    def test_schema_checks_partitions_counts_and_label_mapping(self):
        data = fixture()
        validate(data, SIZES)
        with self.assertRaisesRegex(ValueError, "Partitions"):
            validate(DatasetDict({"train": data["train"]}), SIZES)
        with self.assertRaisesRegex(ValueError, "au lieu de"):
            validate(data, {**SIZES, "train": 7})
        data["test"] = split(["a", "b"], [0, 1], ("pos", "neg"))
        with self.assertRaisesRegex(ValueError, "ClassLabel"):
            validate(data, SIZES)

    def test_integrity_check_rejects_changed_files(self):
        with TemporaryDirectory(dir=ROOT / "artifacts") as temp:
            path = Path(temp) / "snapshot"
            fixture().save_to_disk(str(path))
            write_json(path / MANIFEST, {
                "format": 1, "dataset": SETTINGS["dataset"], "revision": REVISION,
                "files": inventory(path),
            })
            data, metadata = load_local(path, SETTINGS)
            self.assertEqual(metadata["revision"], REVISION)
            self.assertEqual(len(data["train"]), 6)
            (path / "dataset_dict.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "empreintes"):
                load_local(path, SETTINGS)

    def test_summary_and_overlap_keep_case_and_unicode_exact(self):
        result = explore(fixture(), {"revision": REVISION})
        train = result["partitions"]["train"]
        self.assertEqual(result["total_reviews"], 10)
        self.assertEqual(train["classes"], {"negative": 2, "positive": 3})
        self.assertEqual(train["missing"], {"review": 1, "label": 1, "rows": 1})
        self.assertEqual(train["blank_reviews"], 1)
        self.assertEqual(train["exact_text_duplicates"], 2)
        self.assertEqual(train["exact_row_duplicates"], 1)
        self.assertEqual(train["text_length_chars"], {"min": 2, "max": 7, "mean": 4.8, "median": 5})
        self.assertEqual(result["cross_partition_exact_texts"]["train__validation"], {
            "distinct_shared_texts": 1, "rows_left": 3, "rows_right": 1,
        })
        self.assertEqual(result["distinct_texts_in_all_partitions"], 1)
        self.assertEqual(set(train["examples"]), {"negative", "positive"})
        self.assertNotIn("examples", result["partitions"]["test"])

    def test_all_missing_text_has_no_length_metrics(self):
        summary, _ = summarize_split(split([None], [1]))
        self.assertEqual(summary["text_length_chars"], dict.fromkeys(("min", "max", "mean", "median")))
