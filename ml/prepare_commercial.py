"""Build and validate the untouched French commercial annotation corpus."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
import os
from pathlib import Path
import random
import re
from urllib.request import urlopen
from xml.etree import ElementTree

from ml.allocine import CACHE_DIR, ROOT, write_json
from ml.preprocessing import normalize_text

OUTPUT = ROOT / "data" / "raw" / "commercial"
SOURCES = {
    "marc": ("mgb-dx-meetup/product-reviews", "cb7f336db3519b9ce33ca2dcd11cf0e306f56dea"),
    "assurance": ("FrancophonIA/Insurance_Reviews_France", "b1f47faa2d78d5555926346336ff04d9a7e020a0"),
}
SEED = 42
RESTAURANT_URL = "https://alt.qcri.org/semeval2016/task5/data/uploads/trial-data/restaurants_trial_french.xml"
RESTAURANT_SHA256 = "76f34add05f61efd0a4f7411fa4d1131a315af49de503db994438d1db8e8c4c9"
PII = re.compile(
    r"(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|(?:\+33|0)[ .-]?[1-9](?:[ .-]?\d{2}){4}"
    r"|\b\d{8,}\b|(?:https?://|www\.)"
)
THEMES = {
    "livraison": r"livr\w*|colis|expédi\w*",
    "prix": r"prix|tarif\w*|cher\w*|factur\w*|coût\w*",
    "qualite": r"qualité|solide|fiab\w*|panne|cass\w*",
    "service": r"service|support|sav|conseill\w*|rembours\w*",
}
MIXED = re.compile(r"\b(mais|cependant|pourtant|néanmoins|malgré)\b", re.IGNORECASE)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def shingles(text: str) -> set[str]:
    simplified = " ".join(re.findall(r"\w+", normalize_text(text)))
    return {simplified[i:i+5] for i in range(len(simplified) - 4)}


def similar(x: set, y: set) -> bool:
    shared = len(x & y)
    return bool(shared) and shared / (len(x) + len(y) - shared) >= .82


def row_for(source, raw):
    if source == "marc":
        if raw.get("language", "").lower() != "fr":
            return None
        text, group, identity = raw.get("review_body"), raw.get("product_id"), raw.get("review_id")
        category, stars = raw.get("product_category"), raw.get("stars")
        if stars not in range(1, 6):
            return None
    elif source == "assurance":
        text, group, identity = raw.get("Comment"), raw.get("Name"), raw.get("Unnamed: 0")
        category, stars = "assurance", ""
    else:
        text, group, identity = raw["text"], raw["id"], raw["id"]
        category, stars = "restauration", ""
    if not isinstance(text, str) or not group or identity is None or not category:
        return None
    text = text.strip()
    if not 25 <= len(text) <= 2_000 or PII.search(text):
        return None
    return {
        "review_id": f"{source}-{digest(str(identity))[:20]}", "text": text, "source": source,
        "group_id": f"{source}-{digest(str(group))[:20]}", "category": category, "stars": stars,
    }


def select_corpus(sources: dict) -> list[dict]:
    rng = random.Random(SEED)
    selected, normalized, signatures, groups = [], set(), [], Counter()

    def choose(source, candidates, target, group_cap):
        strata = defaultdict(list)
        for row in candidates:
            text = row["text"]
            length = 0 if len(text) <= 100 else 1 if len(text) <= 350 else 2
            strata[row["category"], length, bool(MIXED.search(text))].append(row)
        order = sorted(strata)
        rng.shuffle(order)
        for rows in strata.values():
            rng.shuffle(rows)
        count = 0
        while count < target and any(strata.values()):
            for key in order:
                while strata[key]:
                    row = strata[key].pop()
                    canon = normalize_text(row["text"])
                    if canon in normalized or groups[row["group_id"]] >= group_cap:
                        continue
                    signature = shingles(row["text"])
                    if any(similar(signature, other) for other in signatures):
                        continue
                    normalized.add(canon)
                    signatures.append(signature)
                    selected.append(row)
                    groups[row["group_id"]] += 1
                    count += 1
                    break
                if count == target:
                    break
        if count < target:
            raise ValueError(f"{source}: {count} selected, {target} expected")

    products = [row for raw in sources["marc"] if (row := row_for("marc", raw))]
    for stars in range(1, 6):
        choose("marc", (row for row in products if row["stars"] == stars), 60, 1)
    insurance = [row for raw in sources["assurance"] if (row := row_for("assurance", raw))]
    choose("assurance", insurance, 120, 6)
    restaurants = [row for raw in sources["restauration"] if (row := row_for("restauration", raw))]
    choose("restauration", restaurants, 5, 1)
    rng.shuffle(selected)
    return selected


def group_partitions(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["group_id"]].append(row)
    targets = {"train": .70, "validation": .15, "test": .15}
    totals = Counter(row["source"] for row in rows)
    counts = defaultdict(Counter)
    partitions = {}
    for key, members in sorted(groups.items(), key=lambda pair: (-len(pair[1]), digest(f"{SEED}:{pair[0]}"))):
        source = members[0]["source"]
        if any(row["source"] != source for row in members):
            raise ValueError("Un groupe doit appartenir à une seule source.")
        allocated = counts[source]
        partition = max(targets, key=lambda name: targets[name] * totals[source] - allocated[name])
        allocated[partition] += len(members)
        partitions.update((row["review_id"], partition) for row in members)
    return partitions


def validate(rows, partitions) -> dict:
    identifiers = [row["review_id"] for row in rows]
    texts = [normalize_text(row["text"]) for row in rows]
    if (
        len(rows) < 300 or not all(texts) or len(set(identifiers)) != len(rows)
        or len(set(texts)) != len(rows) or set(identifiers) != set(partitions)
        or set(partitions.values()) != {"train", "validation", "test"}
        or any(not all(row[key] for key in ("review_id", "source", "group_id")) for row in rows)
    ):
        raise ValueError("Corpus incomplet, doublons exacts ou partitions invalides.")
    seen = {}
    signatures = []
    for row in rows:
        group = row["group_id"]
        partition = partitions[row["review_id"]]
        if seen.setdefault(group, partition) != partition:
            raise ValueError("Groupe partagé entre plusieurs partitions.")
        signature = shingles(row["text"])
        if any(similar(signature, other) for other in signatures):
            raise ValueError("Quasi-doublon détecté.")
        signatures.append(signature)
    return {
        "rows": len(rows), "sources": dict(Counter(row["source"] for row in rows)),
        "partitions": dict(Counter(partitions.values())), "groups": len(seen),
        "source_by_partition": {
            name: dict(Counter(row["source"] for row in rows if partitions[row["review_id"]] == name))
            for name in ("train", "validation", "test")
        },
        "missing_required": 0, "duplicates_normalized": 0, "near_duplicates": 0,
        "characters": {"min": min(map(len, texts)), "max": max(map(len, texts))},
        "contrast_cue_count": sum(bool(MIXED.search(text)) for text in texts),
        "theme_cue_counts": {
            label: sum(bool(re.search(r"\b(?:" + pattern + r")\b", text)) for text in texts)
            for label, pattern in THEMES.items()
        },
    }


def write_csv(path, fields, rows):
    with path.open("x", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def restaurant_reviews() -> list[dict]:
    path = CACHE_DIR.parent / "semeval16-restaurant-fr-trial.xml"
    if path.exists():
        raw = path.read_bytes()
    else:
        with urlopen(RESTAURANT_URL, timeout=15) as response:
            raw = response.read(64_000)
    if hashlib.sha256(raw).hexdigest() != RESTAURANT_SHA256:
        raise ValueError("L’empreinte du fichier SemEval ne correspond pas à la version attendue.")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(raw)
    return [
        {"id": review.attrib["rid"], "text": " ".join(
            sentence.text for sentence in review.findall("./sentences/sentence/text") if sentence.text
        )}
        for review in ElementTree.fromstring(raw).findall("./Review")
    ]


def build(output: Path) -> dict:
    if output.exists():
        raise FileExistsError(f"Le dossier contient peut-être des annotations : {output}")
    os.environ.setdefault("HF_HOME", str(CACHE_DIR))
    from datasets import load_dataset

    sources = {
        source: load_dataset(repo, revision=revision, split="train", token=False,
                             cache_dir=str(CACHE_DIR / "datasets"))
        for source, (repo, revision) in SOURCES.items()
    }
    sources["restauration"] = restaurant_reviews()
    rows = select_corpus(sources)
    partitions = group_partitions(rows)
    report = validate(rows, partitions)
    report.update(seed=SEED, provenance=SOURCES | {"restauration": {
                      "url": RESTAURANT_URL, "sha256": RESTAURANT_SHA256,
                  }},
                  categories=dict(Counter(row["category"] for row in rows)),
                  source_ratings=dict(Counter(row["stars"] for row in rows if row["stars"])))
    output.mkdir(parents=True)
    for name in ("corpus.csv", "annotations_a.csv", "annotations_b.csv"):
        with (ROOT / "templates" / name).open(encoding="utf-8", newline="") as file:
            fields = next(csv.reader(file))
        content = rows if name == "corpus.csv" else [{"review_id": row["review_id"]} for row in rows]
        write_csv(output / name, fields, content)
    write_csv(output / "partitions.csv", ["review_id", "partition"], (
        {"review_id": review_id, "partition": partition} for review_id, partition in partitions.items()
    ))
    write_csv(output / "sampling.csv", ["review_id", "category", "stars"], rows)
    write_json(output / "manifest.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.verify:
        with (args.output / "corpus.csv").open(encoding="utf-8", newline="") as file:
            rows = list(csv.DictReader(file))
        with (args.output / "partitions.csv").open(encoding="utf-8", newline="") as file:
            partitions = {row["review_id"]: row["partition"] for row in csv.DictReader(file)}
        report = validate(rows, partitions)
    else:
        report = build(args.output)
    print(json.dumps(report, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
