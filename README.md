# miniflux-refresh

Refresh [Miniflux](https://miniflux.app/) feeds as soon as each feed is due. Once a day, flush read history and mark old unread entries as read. Starred entries are not archived.

The job runs on macOS with launchd and on Linux with a systemd user timer.

## Install

You need [uv](https://docs.astral.sh/uv/) and a Miniflux API key.

1. Clone the repository. Do not put it in `~/Documents`, `~/Desktop`, or `~/Downloads` on macOS, because launchd jobs need extra permission to read those folders.
2. Create the configuration file:

   ```sh
   cp config.example.toml config.toml
   ```

3. Edit `config.toml`. Set `api_token`, `base_url`, and your category names.
4. Install the dependencies and preview the archive step. This command does not change anything in Miniflux:

   ```sh
   uv sync
   uv run miniflux_refresh.py --dry-run
   ```

5. Install the scheduled job:

   ```sh
   ./install.sh
   ```

6. On a Linux server with no login session, let user timers run after you log out:

   ```sh
   sudo loginctl enable-linger "$USER"
   ```

If you move the repository, run `./install.sh` again. The job files contain absolute paths.

## Configuration

| Key | Description |
|---|---|
| `base_url` | The URL of your Miniflux instance. |
| `api_token` | The API key. The `MINIFLUX_API_TOKEN` environment variable overrides this value. |
| `nightly_hour` | The local hour (0-23) when the daily work becomes due. |
| `[[archive]]` | A group of `categories` and the `max_age_days` to keep their unread entries. |

`config.toml` is ignored by git. Do not commit it.

## Schedule behavior

The job runs every 5 minutes. If the computer is asleep, launchd and systemd run the job after it wakes.

Miniflux refreshes a feed only after the feed's next check time. That time is usually 60 minutes after the last fetch ended, and a feed's TTL or cache headers can make it longer. A strict hourly job starts a few seconds too early and skips many feeds. With a 5-minute job, each feed refreshes within 5 minutes of its next check time. Calls for feeds that are not due have no effect.

The daily work runs on the first successful job at or after `nightly_hour`. If the job fails or the computer is off, a later run does the work. The date of the last daily run is in `~/.local/state/miniflux-refresh/last-nightly`, or under `$XDG_STATE_HOME` if you set it.

The first run after a new install only refreshes feeds. The daily work starts at the next `nightly_hour`.

## Operate

| Task | macOS | Linux |
|---|---|---|
| Show status | `launchctl print gui/$(id -u)/local.miniflux-refresh` | `systemctl --user list-timers miniflux-refresh.timer` |
| Run now | `launchctl kickstart gui/$(id -u)/local.miniflux-refresh` | `systemctl --user start miniflux-refresh.service` |
| Show logs | `tail ~/Library/Logs/miniflux-refresh.log` | `journalctl --user -u miniflux-refresh` |

## Uninstall

On macOS:

```sh
launchctl bootout gui/$(id -u)/local.miniflux-refresh
rm ~/Library/LaunchAgents/local.miniflux-refresh.plist
```

On Linux:

```sh
systemctl --user disable --now miniflux-refresh.timer
rm ~/.config/systemd/user/miniflux-refresh.{service,timer}
systemctl --user daemon-reload
```

## Development

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check .
```
