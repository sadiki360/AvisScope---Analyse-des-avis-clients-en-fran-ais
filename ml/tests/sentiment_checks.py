from unittest import TestCase

import numpy as np
from sklearn.pipeline import Pipeline

from ml.annotation_agreement import paired_agreement
from ml.models_sentiment import estimator, vectorizer
from ml.prepare_commercial import group_partitions, similar
from ml.preprocessing import normalize_text
from ml.sentiment_metrics import measure
from ml.train_sentiment import train_conflicts


class SentimentTests(TestCase):
    def test_preserves_negation_and_accents(self):
        raw = " <b>ÇA</b>&nbsp;n’est pas cassé ! https://exemple.fr/a?b=2.  "
        self.assertEqual(normalize_text(raw), "ça n'est pas cassé ! url .")
        self.assertEqual(normalize_text("Cafe\u0301\u200b"), "café")

    def test_pipeline_never_adds_vocabulary_during_prediction(self):
        texts = ["Ce produit est bon", "Cet appareil est mauvais", "Pas satisfait"]
        for variant in ("word", "char"):
            with self.subTest(variant=variant):
                pipeline = Pipeline([
                    ("tfidf", vectorizer(variant, min_df=1)),
                    ("classifier", estimator("nb", .1, 42)),
                ])
                pipeline.fit(texts, [1, 0, 0])
                features = pipeline.named_steps["tfidf"]
                vocabulary = features.vocabulary_.copy()
                self.assertEqual(len(pipeline.predict(["zèbre mystère"])), 1)
                self.assertEqual(features.vocabulary_, vocabulary)
        self.assertIn("pas satisfait", vectorizer("word", min_df=1).fit(texts).vocabulary_)

    def test_metrics_distinguish_probabilities_and_scores(self):
        y = np.asarray([0, 1, 1])
        predicted = np.asarray([0, 1, 0])
        raw = measure(y, predicted)
        self.assertEqual(raw["confusion_matrix"], [[1, 0], [1, 1]])
        self.assertIsNone(raw["calibration"])
        calibrated = measure(y, predicted, np.asarray([.1, .8, .4]))
        self.assertAlmostEqual(calibrated["calibration"]["positive_brier"], .41 / 3)

    def test_conflicting_labels_report_indices_without_raw_review(self):
        conflicts = train_conflicts(["Test", "Test", "Autre"], [1, 0, 0])
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["indices_by_label"], {1: [0], 0: [1]})
        self.assertNotIn("Test", str(conflicts))


class AnnotationTests(TestCase):
    def test_agreement_counts_only_provided_pairs_and_handles_degenerate_case(self):
        self.assertEqual(paired_agreement([]), {"pairs": 0, "agreement": None, "kappa": None})
        self.assertIsNone(paired_agreement([("1", "1")])["kappa"])
        self.assertEqual(paired_agreement([("1", "0"), ("0", "1")])["kappa"], -1)

    def test_group_partitions_repeat_and_keep_related_rows_together(self):
        rows = [
            {"review_id": str(i), "group_id": str(i // 2), "source": str(i // 10)}
            for i in range(20)
        ]
        result = group_partitions(rows)
        self.assertEqual(result, group_partitions(list(reversed(rows))))
        self.assertEqual(result["2"], result["3"])
        self.assertEqual(set(result.values()), {"train", "validation", "test"})
        for source in ("0", "1"):
            self.assertEqual({result[row["review_id"]] for row in rows if row["source"] == source},
                             {"train", "validation", "test"})
        self.assertTrue(similar({"abc", "bcd"}, {"abc", "bcd"}))
