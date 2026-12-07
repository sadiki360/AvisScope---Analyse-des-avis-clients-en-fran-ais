"""Interactive theme inference or explicit keyword baseline."""

import argparse
from pathlib import Path

from ml.inference import Inference
from ml.train_themes import DEFAULT_OUTPUT, keywords

LABELS = {"livraison": "livraison", "prix": "prix", "qualite": "qualité", "service": "service"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--keywords", action="store_true", help="Essayer la référence lexicale, sans modèle.")
    args = parser.parse_args()
    if args.keywords:
        print("Référence lexicale non évaluée sur le corpus commercial.")
        predict = keywords
    else:
        try:
            engine = Inference(themes=args.run, load_sentiment=False)
        except Exception as error:
            parser.exit(1, f"Impossible de charger le modèle de thèmes : {error}\n")
        def predict(text):
            return engine.predict(text).themes

    print("Saisissez un avis ou tapez exit.")
    while True:
        try:
            text = input("Avis > ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if text.casefold() == "exit":
            return
        if not text:
            print("Saisissez un avis non vide.")
            continue
        print("Thèmes :", ", ".join(LABELS[name] for name in predict(text)) or "aucun détecté")


if __name__ == "__main__":
    main()
