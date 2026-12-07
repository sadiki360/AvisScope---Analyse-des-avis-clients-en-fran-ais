"""Validated commercial corpus and independent annotation workflow."""

import argparse
import csv
from hashlib import file_digest, sha256
import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from ml.annotation_agreement import ALLOWED, read_annotations
from ml.prepare_commercial import OUTPUT

THEMES = ("livraison", "prix", "qualite", "service")
FIELDS = ("review_id", "sentiment", *THEMES, "notes")
SENTIMENTS = {"p": "positive", "n": "negative", "z": "neutral", "m": "mixed"}
PARTITIONS = {"train", "validation", "test"}


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def corpus(directory: Path):
    rows = read_rows(directory / "corpus.csv")
    index = {row["review_id"]: row for row in rows}
    if not rows or len(index) != len(rows) or any(
        not row.get("review_id") or not (row.get("text") or "").strip() or not row.get("group_id")
        for row in rows
    ):
        raise ValueError("Corpus vide, incomplet ou avec des identifiants répétés.")
    assignment = read_rows(directory / "partitions.csv")
    partitions = {row["review_id"]: row["partition"] for row in assignment}
    if len(partitions) != len(assignment) or partitions.keys() != index.keys() or set(partitions.values()) != PARTITIONS:
        raise ValueError("Les partitions ne correspondent pas exactement au corpus.")
    groups = {}
    for key, partition in partitions.items():
        group = index[key]["group_id"]
        if groups.setdefault(group, partition) != partition:
            raise ValueError("Un groupe figure dans plusieurs partitions.")
    return index, partitions


def annotated_splits(directory, annotation, fields):
    rows, partitions = corpus(directory)
    labels = read_annotations(annotation, set(rows))
    data = {name: [] for name in sorted(PARTITIONS)}
    for key, row in rows.items():
        values = labels.get(key, {})
        if all(values.get(field) for field in fields):
            data[partitions[key]].append((row, {field: values[field] for field in fields}))
    return data


def provenance(directory, annotation, fields, *, evaluation=False):
    result = {}
    for name, path in (("corpus", directory / "corpus.csv"), ("partitions", directory / "partitions.csv")):
        with path.open("rb") as file:
            result[name] = file_digest(file, "sha256").hexdigest()
    _, partitions = corpus(directory)
    labels = read_annotations(annotation, set(partitions))
    selected = [
        [key, *[labels.get(key, {}).get(field, "") for field in fields]]
        for key in sorted(partitions) if (partitions[key] == "test") == evaluation
    ]
    result["test_labels" if evaluation else "train_validation_labels"] = sha256(
        json.dumps(selected, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return result


def complete(row):
    return all(row.get(field) in allowed for field, allowed in ALLOWED.items())


def save(path, index, annotations):
    with NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=path.parent,
                            prefix=".annotations-", delete=False) as temp:
        temporary = Path(temp.name)
        try:
            writer = csv.DictWriter(temp, FIELDS)
            writer.writeheader()
            for key in index:
                writer.writerow({"review_id": key, **annotations.get(key, {})})
        except Exception:
            temp.close()
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def interactive(directory, annotator, review_id=None, status_only=False):
    index, _ = corpus(directory)
    path = directory / f"annotations_{annotator}.csv"
    annotations = read_annotations(path, set(index)) if path.exists() else {}
    if path.exists():
        for row in read_rows(path):
            annotations[row["review_id"]]["notes"] = row.get("notes") or ""
    if review_id and review_id not in index:
        raise ValueError("Identifiant inconnu.")
    done = sum(complete(row) for row in annotations.values())
    print(f"{done} annotés / {len(index)} | {len(index) - done} restants")
    if status_only:
        return
    todo = [review_id] if review_id else [key for key in index if not complete(annotations.get(key, {}))]
    for key in todo:
        print(f"\n{key} · {index[key]['text']}")
        previous = annotations.get(key, {})
        if previous:
            print("Saisie existante :", ", ".join(f"{k}={v}" for k, v in previous.items() if v and k != "notes"))
        while True:
            sentiment = input("Sentiment (p positif, n négatif, z neutre, m mixte, vide passer, exit) > ").strip().lower()
            if sentiment == "exit":
                return
            if not sentiment or sentiment in SENTIMENTS:
                break
        if not sentiment:
            continue
        while True:
            raw = input("Thèmes (1 livraison, 2 prix, 3 qualité, 4 service, 0 aucun, exit) > ").strip().lower()
            if raw == "exit":
                return
            choices = set(raw.replace(",", " ").split())
            if choices == {"0"} or choices and choices <= {"1", "2", "3", "4"}:
                break
        notes = input("Notes (facultatif, Entrée conserve la note précédente) > ").strip()
        if not complete(previous):
            done += 1
        annotations[key] = {
            "sentiment": SENTIMENTS[sentiment], "notes": notes or previous.get("notes", ""),
            **{theme: str(int(str(i) in choices)) for i, theme in enumerate(THEMES, 1)},
        }
        save(path, index, annotations)
        print(f"Enregistré · {done} annotés / {len(index)} | {len(index) - done} restants")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=OUTPUT)
    parser.add_argument("--annotator", choices=("a", "b"), required=True)
    parser.add_argument("--id")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    try:
        interactive(args.directory, args.annotator, args.id, args.status)
    except (EOFError, KeyboardInterrupt):
        print("\nFin de la saisie. Les fiches déjà enregistrées sont conservées.")
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
