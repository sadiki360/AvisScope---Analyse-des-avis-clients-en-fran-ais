from argparse import ArgumentParser
from pathlib import Path
from secrets import token_hex

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    parser = ArgumentParser(description="Créer une configuration locale sans écraser un fichier existant.")
    parser.add_argument("--profile", choices=("development", "demo", "test"), default="development")
    args = parser.parse_args()
    filename, database, postgres_port, redis_port = {
        "development": (".env", "avisscope", 5432, 6379),
        "demo": (".env.demo", "avisscope_demo", 55440, 56390),
        "test": (".env.test", "avisscope_test", 55441, 56391),
    }[args.profile]
    target = ROOT / filename
    if target.exists():
        print(f"{filename} existe déjà.")
        return

    postgres_password = token_hex(32)
    redis_password = token_hex(32)
    values = {
        "APP_ENV": "development",
        "JWT_SECRET": token_hex(32),
        "POSTGRES_PASSWORD": postgres_password,
        "POSTGRES_DB": database,
        "POSTGRES_PORT": postgres_port,
        "REDIS_PASSWORD": redis_password,
        "REDIS_PORT": redis_port,
        "DATABASE_URL": (
            f"postgresql+psycopg://avisscope:{postgres_password}@127.0.0.1:{postgres_port}/{database}"
        ),
        "REDIS_URL": f"redis://:{redis_password}@127.0.0.1:{redis_port}/0",
    }
    if args.profile == "demo":
        values.update(REVIEW_ANALYZER="worker.ml_analyzer:analyze", PUBLIC_BASE_URL="http://127.0.0.1:8019")
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    try:
        with target.open("x", encoding="utf-8") as output:
            for line in lines:
                key = line.partition("=")[0]
                output.write((f"{key}={values[key]}" if key in values else line) + "\n")
    except FileExistsError:
        print(f"{filename} existe déjà.")
    else:
        print(f"{filename} local créé.")


if __name__ == "__main__":
    main()
