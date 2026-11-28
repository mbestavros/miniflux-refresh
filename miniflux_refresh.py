import argparse
import logging
import os
import sys
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import miniflux

logger = logging.getLogger("miniflux-refresh")

PAGE_SIZE = 1000
DEFAULT_CONFIG_PATH = Path(__file__).with_name("config.toml")
TOKEN_VARIABLE = "MINIFLUX_API_TOKEN"


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class ArchiveRule:
    categories: list[str]
    max_age_days: int


@dataclass(frozen=True)
class Config:
    base_url: str
    api_token: str
    nightly_hour: int
    archive: list[ArchiveRule]


def load_config(path):
    try:
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    except FileNotFoundError:
        raise ConfigError(f"{path} not found. Copy config.example.toml to create it.") from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path} is not valid TOML: {e}") from None

    if "api_token" in raw:
        raise ConfigError(
            f"{path} contains api_token. Store the token with "
            f"'agent-secrets set {TOKEN_VARIABLE}', then remove api_token from {path}."
        )
    api_token = os.environ.get(TOKEN_VARIABLE)
    if not api_token:
        raise ConfigError(
            f"{TOKEN_VARIABLE} is not set. Start the script with "
            f"'agent-secrets run {TOKEN_VARIABLE} -- ...'."
        )

    nightly_hour = raw.get("nightly_hour", 2)
    if not isinstance(nightly_hour, int) or not 0 <= nightly_hour <= 23:
        raise ConfigError("nightly_hour must be an integer from 0 to 23.")

    try:
        return Config(
            base_url=raw["base_url"],
            api_token=api_token,
            nightly_hour=nightly_hour,
            archive=[
                ArchiveRule(categories=r["categories"], max_age_days=r["max_age_days"])
                for r in raw.get("archive", [])
            ],
        )
    except KeyError as e:
        raise ConfigError(f"Missing required config key: {e}") from None


def state_file():
    state_home = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(state_home) / "miniflux-refresh" / "last-nightly"


def read_last_nightly(path):
    try:
        return date.fromisoformat(Path(path).read_text().strip())
    except (FileNotFoundError, ValueError):
        return None


def write_last_nightly(path, period):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(period.isoformat())


def nightly_period(now, nightly_hour):
    return (now - timedelta(hours=nightly_hour)).date()


def find_category_ids(client, category_names):
    ids_by_title = {c["title"]: c["id"] for c in client.get_categories()}
    for name in category_names:
        if name not in ids_by_title:
            logger.warning("Category not found: %s", name)
    return [ids_by_title[name] for name in category_names if name in ids_by_title]


def find_unread_entry_ids(client, category_id, before):
    entry_ids = []
    while True:
        page = client.get_entries(
            category_id=category_id,
            before=before,
            status="unread",
            starred=False,
            order="id",
            direction="asc",
            limit=PAGE_SIZE,
            offset=len(entry_ids),
        )["entries"]
        entry_ids += [entry["id"] for entry in page]
        if len(page) < PAGE_SIZE:
            return entry_ids


def archive(client, config, now, dry_run=False):
    for rule in config.archive:
        cutoff = int((now - timedelta(days=rule.max_age_days)).timestamp())
        entry_ids = []
        for category_id in find_category_ids(client, rule.categories):
            entry_ids += find_unread_entry_ids(client, category_id, cutoff)

        logger.info(
            "%s %d entries in %s",
            "Would archive" if dry_run else "Archiving",
            len(entry_ids),
            ", ".join(rule.categories),
        )
        if dry_run:
            continue
        for start in range(0, len(entry_ids), PAGE_SIZE):
            client.update_entries(entry_ids=entry_ids[start : start + PAGE_SIZE], status="read")


def run(client, config, state_path, now, dry_run=False):
    if dry_run:
        archive(client, config, now, dry_run=True)
        return

    logger.info("Refreshing feeds...")
    client.refresh_all_feeds()

    period = nightly_period(now, config.nightly_hour)
    last_nightly = read_last_nightly(state_path)
    # A new install waits for the next nightly hour, so the first run does not remove entries.
    if last_nightly is None:
        logger.info(
            "No nightly history. The first nightly run is after %02d:00.", config.nightly_hour
        )
        write_last_nightly(state_path, period)
        return
    if last_nightly >= period:
        return

    logger.info("Flushing history...")
    client.flush_history()
    logger.info("Auto-archiving...")
    archive(client, config, now)
    write_last_nightly(state_path, period)


def main():
    parser = argparse.ArgumentParser(description="Refresh Miniflux feeds and archive old entries.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH)
    parser.add_argument(
        "--dry-run", action="store_true", help="show what would be archived and change nothing"
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    try:
        config = load_config(args.config)
    except ConfigError as e:
        logger.error("%s", e)
        return 2

    client = miniflux.Client(config.base_url, api_key=config.api_token)
    try:
        run(client, config, state_file(), datetime.now(), dry_run=args.dry_run)
    except Exception:
        logger.exception("Run failed")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
