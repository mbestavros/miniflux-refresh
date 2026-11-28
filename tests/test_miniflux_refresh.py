import logging
from datetime import date, datetime

import pytest

import miniflux_refresh as mr


class FakeClient:
    def __init__(self, categories=None, entries=None):
        self.categories = categories or [{"id": 1, "title": "News"}]
        self.entries = entries or []
        self.calls = []
        self.updated = []
        self.queries = []

    def refresh_all_feeds(self):
        self.calls.append("refresh")

    def flush_history(self):
        self.calls.append("flush")

    def get_categories(self):
        return self.categories

    def get_entries(self, **kwargs):
        self.queries.append(kwargs)
        start = kwargs["offset"]
        return {"entries": self.entries[start : start + kwargs["limit"]]}

    def update_entries(self, entry_ids, status):
        self.updated.append((entry_ids, status))


def make_config(**overrides):
    values = {
        "base_url": "https://example.test/",
        "api_token": "token",
        "nightly_hour": 2,
        "archive": [mr.ArchiveRule(categories=["News"], max_age_days=1)],
    }
    return mr.Config(**(values | overrides))


def entries(count):
    return [{"id": i} for i in range(count)]


@pytest.mark.parametrize(
    "now, expected",
    [
        (datetime(2026, 11, 9, 1, 59), date(2026, 11, 8)),
        (datetime(2026, 11, 9, 2, 0), date(2026, 11, 9)),
        (datetime(2026, 11, 9, 23, 0), date(2026, 11, 9)),
    ],
)
def test_nightly_period_starts_at_nightly_hour(now, expected):
    assert mr.nightly_period(now, 2) == expected


def test_first_run_records_period_without_nightly_work(tmp_path):
    state = tmp_path / "state" / "last-nightly"
    client = FakeClient(entries=entries(1))

    mr.run(client, make_config(), state, datetime(2026, 11, 9, 12, 0))

    assert client.calls == ["refresh"]
    assert client.updated == []
    assert state.read_text() == "2026-11-09"


def test_missed_nightly_catches_up_on_later_run(tmp_path):
    state = tmp_path / "last-nightly"
    state.write_text("2026-11-08")
    client = FakeClient(entries=entries(1))

    mr.run(client, make_config(), state, datetime(2026, 11, 9, 15, 0))

    assert client.calls == ["refresh", "flush"]
    assert client.updated == [([0], "read")]
    assert state.read_text() == "2026-11-09"


def test_nightly_runs_once_per_period(tmp_path):
    state = tmp_path / "last-nightly"
    state.write_text("2026-11-09")
    client = FakeClient()

    mr.run(client, make_config(), state, datetime(2026, 11, 10, 1, 0))

    assert client.calls == ["refresh"]


def test_failed_nightly_is_retried(tmp_path):
    state = tmp_path / "last-nightly"
    state.write_text("2026-11-08")
    client = FakeClient()
    client.get_categories = lambda: (_ for _ in ()).throw(RuntimeError("boom"))

    with pytest.raises(RuntimeError):
        mr.run(client, make_config(), state, datetime(2026, 11, 9, 3, 0))

    assert state.read_text() == "2026-11-08"


def test_dry_run_changes_nothing(tmp_path):
    state = tmp_path / "last-nightly"
    client = FakeClient(entries=entries(3))

    mr.run(client, make_config(), state, datetime(2026, 11, 9, 3, 0), dry_run=True)

    assert client.calls == []
    assert client.updated == []
    assert not state.exists()


def test_archive_reads_every_page_and_updates_in_batches():
    count = mr.PAGE_SIZE * 2 + 5
    client = FakeClient(entries=entries(count))

    mr.archive(client, make_config(), datetime(2026, 11, 9, 3, 0))

    assert [q["offset"] for q in client.queries] == [0, mr.PAGE_SIZE, mr.PAGE_SIZE * 2]
    assert [len(ids) for ids, _ in client.updated] == [mr.PAGE_SIZE, mr.PAGE_SIZE, 5]
    assert [i for ids, _ in client.updated for i in ids] == list(range(count))


def test_archive_keeps_starred_entries_and_applies_cutoff():
    client = FakeClient()
    now = datetime(2026, 11, 9, 3, 0)

    mr.archive(client, make_config(), now)

    query = client.queries[0]
    assert query["category_id"] == 1
    assert query["status"] == "unread"
    assert query["starred"] is False
    assert query["before"] == int(datetime(2026, 11, 8, 3, 0).timestamp())


def test_unknown_category_logs_warning(caplog):
    config = make_config(archive=[mr.ArchiveRule(categories=["Nope"], max_age_days=1)])

    with caplog.at_level(logging.WARNING):
        mr.archive(FakeClient(), config, datetime(2026, 11, 9, 3, 0))

    assert "Nope" in caplog.text


CONFIG_TEXT = """
base_url = "https://example.test/"
nightly_hour = 2

[[archive]]
categories = ["News"]
max_age_days = 1
"""


def write_config(tmp_path, text=CONFIG_TEXT):
    path = tmp_path / "config.toml"
    path.write_text(text)
    return path


def test_load_config_reads_file_and_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("MINIFLUX_API_TOKEN", "from-env")

    config = mr.load_config(write_config(tmp_path))

    assert config.api_token == "from-env"
    assert config.archive == [mr.ArchiveRule(categories=["News"], max_age_days=1)]


def test_missing_token_is_config_error(tmp_path, monkeypatch):
    monkeypatch.delenv("MINIFLUX_API_TOKEN", raising=False)

    with pytest.raises(mr.ConfigError, match="agent-secrets run MINIFLUX_API_TOKEN"):
        mr.load_config(write_config(tmp_path))


def test_token_in_config_file_is_config_error(tmp_path, monkeypatch):
    monkeypatch.setenv("MINIFLUX_API_TOKEN", "from-env")
    path = write_config(tmp_path, 'api_token = "from-file"\n' + CONFIG_TEXT)

    with pytest.raises(mr.ConfigError, match="agent-secrets set MINIFLUX_API_TOKEN"):
        mr.load_config(path)


def test_missing_file_is_config_error(tmp_path):
    with pytest.raises(mr.ConfigError, match="config.example.toml"):
        mr.load_config(tmp_path / "config.toml")


def test_invalid_nightly_hour_is_config_error(tmp_path, monkeypatch):
    monkeypatch.setenv("MINIFLUX_API_TOKEN", "t")
    path = write_config(tmp_path, CONFIG_TEXT.replace("nightly_hour = 2", "nightly_hour = 24"))

    with pytest.raises(mr.ConfigError, match="nightly_hour"):
        mr.load_config(path)
