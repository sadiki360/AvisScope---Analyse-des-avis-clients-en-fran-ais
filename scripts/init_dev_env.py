from pathlib import Path
from secrets import token_hex

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    target = ROOT / ".env"
    if target.exists():
        print(".env existe déjà.")
        return

    postgres_password = token_hex(32)
    redis_password = token_hex(32)
    values = {
        "APP_ENV": "development",
        "JWT_SECRET": token_hex(32),
        "POSTGRES_PASSWORD": postgres_password,
        "REDIS_PASSWORD": redis_password,
        "DATABASE_URL": (
            f"postgresql+psycopg://avisscope:{postgres_password}@127.0.0.1:5432/avisscope"
        ),
        "REDIS_URL": f"redis://:{redis_password}@127.0.0.1:6379/0",
    }
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    try:
        with target.open("x", encoding="utf-8") as output:
            for line in lines:
                key = line.partition("=")[0]
                output.write((f"{key}={values[key]}" if key in values else line) + "\n")
    except FileExistsError:
        print(".env existe déjà.")
    else:
        print(".env local créé.")


if __name__ == "__main__":
    main()
