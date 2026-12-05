"""Delete the UnderCover database and seed it again from data/."""

from backend.db import db_path, init_db


def main() -> None:
    """Delete the database file, then create and seed it again.

    Prints how many claims, policies, customers and handlers were loaded, and where.
    """
    db_path().unlink(missing_ok=True)
    counts = init_db()
    print(
        f"Seeded {counts['claims']} claims, {counts['policies']} policies, "
        f"{counts['customers']} customers and {counts['handlers']} handlers "
        f"into {db_path()}"
    )


if __name__ == "__main__":
    main()
