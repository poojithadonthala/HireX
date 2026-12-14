from __future__ import annotations

import argparse

from sqlalchemy import inspect

from .database import SessionLocal, engine
from .migrations.runner import LATEST_VERSION, current_version, run_migrations


def _seed_catalog() -> None:
    from .services.assessment_service import seed_assessment_catalog
    with SessionLocal() as db:
        seed_assessment_catalog(db)


def main() -> int:
    parser = argparse.ArgumentParser(description='HireX SQLite schema maintenance')
    commands = parser.add_subparsers(dest='command', required=True)
    upgrade = commands.add_parser('upgrade', help='apply pending additive database migrations')
    upgrade.add_argument('--seed-catalog', action='store_true', help='idempotently ensure the assessment catalog exists')
    commands.add_parser('current', help='show the recorded schema migration version')
    commands.add_parser('seed-catalog', help='idempotently ensure the assessment catalog exists')
    args = parser.parse_args()

    if args.command == 'current':
        print(f'{current_version(engine)}/{LATEST_VERSION}')
        return 0
    if args.command == 'seed-catalog':
        if current_version(engine) != LATEST_VERSION:
            parser.error('Run `python -m app.migrate upgrade` before seeding the catalog.')
        _seed_catalog()
        print('Assessment catalog ensured.')
        return 0

    is_fresh = not inspect(engine).get_table_names()
    version = run_migrations(engine)
    if is_fresh or args.seed_catalog:
        _seed_catalog()
    print(f'Database schema upgraded to version {version}.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
