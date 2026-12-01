from argparse import ArgumentParser

from fastapi import HTTPException

from app.database import get_session_factory
from app.services.plans import PLANS, set_plan


def main() -> None:
    parser = ArgumentParser(description="Changer le plan depuis le poste de l’opérateur.")
    parser.add_argument("organization_id", type=int)
    parser.add_argument("plan", choices=PLANS)
    args = parser.parse_args()
    if not 0 < args.organization_id < 2**63:
        parser.error("L’identifiant d’organisation doit être un entier positif valide.")
    try:
        with get_session_factory().begin() as db:
            set_plan(db, args.organization_id, args.plan)
    except HTTPException as error:
        parser.exit(1, f"{error.detail}\n")
    print(f"Organisation {args.organization_id} · {PLANS[args.plan].label}")


if __name__ == "__main__":
    main()
