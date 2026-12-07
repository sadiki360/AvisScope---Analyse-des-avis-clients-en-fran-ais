from collections import Counter
from contextlib import redirect_stdout
from dataclasses import asdict
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import numpy as np

from ml import adapt_sentiment, train_themes
from ml.allocine import ROOT
from ml.artifact_io import checksum, load_verified
from ml.audit_pseudo_labels import stratified_sample
from ml.commercial_annotations import FIELDS, THEMES, annotated_splits, corpus, interactive, provenance
from ml.inference import Inference
from ml.prepare_commercial import write_csv


def sample(directory):
    reviews, assignments, annotations = [], [], []
    texts = ["livraison reçue rapidement, achat excellent", "service lent et produit décevant"]
    for split in ("train", "validation", "test"):
        for i in range(20):
            key = f"{split}-{i}"
            reviews.append({"review_id": key, "text": texts[i % 2], "group_id": key})
            assignments.append({"review_id": key, "partition": split})
            annotations.append({
                "review_id": key, "sentiment": ("positive", "negative")[i % 2],
                "livraison": str(int(i % 2 == 0)), "prix": "0", "service": str(i % 2),
                "qualite": "0",
            })
    write_csv(directory / "corpus.csv", ("review_id", "text", "group_id"), reviews)
    write_csv(directory / "partitions.csv", ("review_id", "partition"), assignments)
    write_csv(directory / "annotations_a.csv", FIELDS, annotations)
    return directory / "annotations_a.csv"


class WorkflowChecks(TestCase):
    def test_human_sample_is_reproducible_and_covers_every_stratum(self):
        strata = {("A", "negative"): ["1", "2", "3"], ("B", "mixed"): ["4"],
                  ("A", "positive"): ["5", "6", "7"]}
        sample = stratified_sample(strata, 5)
        self.assertEqual(sample, stratified_sample(dict(reversed(list(strata.items()))), 5))
        self.assertEqual(len(set(sample)), 5)
        self.assertIn("4", sample)
        with self.assertRaises(ValueError):
            stratified_sample(strata, 2)

    def test_annotation_save_no_theme_and_resume(self):
        with TemporaryDirectory(dir=ROOT / "artifacts") as temp:
            directory = Path(temp)
            sample(directory)
            with patch("builtins.input", side_effect=["z", "0", "vérifié"]), redirect_stdout(io.StringIO()):
                interactive(directory, "b", review_id="train-0")
            data = annotated_splits(directory, directory / "annotations_b.csv", ("sentiment", *THEMES))
            self.assertEqual(len(data["train"]), 1)
            self.assertEqual(data["train"][0][1], {"sentiment": "neutral", **dict.fromkeys(THEMES, "0")})
            with patch("builtins.input", return_value="exit"), redirect_stdout(io.StringIO()) as out:
                interactive(directory, "b")
            self.assertIn("1 annotés / 60", out.getvalue())
            self.assertIn("vérifié", (directory / "annotations_b.csv").read_text(encoding="utf-8"))

    def test_corpus_rejects_group_crossing(self):
        with TemporaryDirectory(dir=ROOT / "artifacts") as temp:
            directory = Path(temp)
            sample(directory)
            path = directory / "corpus.csv"
            text = path.read_text(encoding="utf-8").replace(",test-0\n", ",train-0\n")
            path.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "groupe"):
                corpus(directory)

    def test_adaptation_technical_roundtrip_freezes_before_test(self):
        with TemporaryDirectory(dir=ROOT / "artifacts") as temp:
            directory = Path(temp)
            annotation = sample(directory)
            sizes = Counter(corpus(directory)[1].values())
            splits = annotated_splits(directory, annotation, ("sentiment",))
            output = directory / "adapt"
            demo_text = ["excellent", "décevant"]
            reference = adapt_sentiment.pipeline(1).fit(demo_text, [1, 0])
            (directory / "pipeline.joblib").write_bytes(b"placeholder for checksum")
            with patch.object(adapt_sentiment, "source_sample", return_value=(
                demo_text, np.array([1, 0]), "technical-fixture",
            )), patch.object(adapt_sentiment, "load_pipeline", return_value=reference):
                adapt_sentiment.choose(directory, annotation, directory, output, splits, sizes)
                self.assertFalse((output / "test.json").exists())
                adapt_sentiment.evaluate(directory, annotation, directory, output, splits, sizes)
            test = json.loads((output / "test.json").read_text(encoding="utf-8"))
            self.assertEqual(set(test["strategies"]), {"allocine", "commercial", "combined"})
            self.assertEqual(len(test["review_ids"]), sizes["test"])

    def test_missing_labels_block_training(self):
        with self.assertRaisesRegex(ValueError, "Complétez"):
            adapt_sentiment.ready([], 100, "train", 10)
        with self.assertRaisesRegex(ValueError, "thèmes renseignés"):
            train_themes.require_complete([], 100, "train")

    def test_themes_technical_roundtrip_and_multiple_tags(self):
        with TemporaryDirectory(dir=ROOT / "artifacts") as temp:
            directory = Path(temp)
            annotation = sample(directory)
            sizes = Counter(corpus(directory)[1].values())
            splits = annotated_splits(directory, annotation, THEMES)
            output = directory / "themes"
            train_themes.train(directory, annotation, output, splits, sizes)
            self.assertFalse((output / "test.json").exists())
            train_themes.evaluate(directory, annotation, output, splits, sizes)
            report = json.loads((output / "test.json").read_text(encoding="utf-8"))
            self.assertEqual(set(report["unsupported_themes"]), {"prix", "qualite"})
            engine = Inference(themes=output, load_sentiment=False)
            self.assertIn("livraison", engine.predict("livraison reçue rapidement").themes)
            self.assertEqual(set(train_themes.keywords("Bonne qualité, mais la livraison est lente.")),
                             {"qualite", "livraison"})
            y = np.array([[0], [1]])
            metrics = train_themes.metrics(y, y, ["service"])
            self.assertEqual(metrics["per_theme"]["service"]["confusion_matrix"], [[1, 0], [0, 1]])

    def test_missing_or_corrupt_artifact_rejected_before_deserialization(self):
        with TemporaryDirectory(dir=ROOT / "artifacts") as temp:
            path = Path(temp) / "pipeline.joblib"
            with self.assertRaises(FileNotFoundError):
                load_verified(path, "invalid")
            path.write_bytes(b"once valid")
            fingerprint = checksum(path)
            path.write_bytes(b"damaged")
            with patch("ml.artifact_io.joblib.load") as loader:
                with self.assertRaisesRegex(ValueError, "SHA-256"):
                    load_verified(path, fingerprint)
                loader.assert_not_called()

    def test_short_long_neutral_mixed_and_negated_messages(self):
        engine = Inference(load_sentiment=False)
        for text in ("Bien.", "Le colis est au dépôt.", "Bon produit mais cher.",
                     "Je ne recommande pas.", "Le service est utile. " * 500):
            self.assertIsNone(asdict(engine.predict(text))["themes"])
        with self.assertRaises(ValueError):
            engine.predict("   ")

    def test_test_annotations_can_arrive_after_freezing(self):
        with TemporaryDirectory(dir=ROOT / "artifacts") as temp:
            directory = Path(temp)
            annotation = sample(directory)
            fit = provenance(directory, annotation, ("sentiment",))
            test = provenance(directory, annotation, ("sentiment",), evaluation=True)
            content = annotation.read_text(encoding="utf-8")
            annotation.write_text(content.replace("test-0,positive", "test-0,neutral"), encoding="utf-8")
            self.assertEqual(provenance(directory, annotation, ("sentiment",)), fit)
            self.assertNotEqual(provenance(directory, annotation, ("sentiment",), evaluation=True), test)
