# miniflux-refresh

Refresh [Miniflux](https://miniflux.app/) feeds as soon as each feed is due. Once a day, flush read history and mark old unread entries as read. Starred entries are not archived.

The job runs on macOS with launchd and on Linux with a systemd user timer.

## Install

You need [uv](https://docs.astral.sh/uv/), [agent-secrets](https://github.com/mbestavros/agent-secrets), and a Miniflux API key.

1. Install agent-secrets. Follow the steps in its README. On a Linux server, select its `file` backend.
2. Store the API key. Run this command in your own terminal, not through an AI agent:

   ```sh
   agent-secrets set MINIFLUX_API_TOKEN
   ```

   On macOS, run it in Terminal on the Mac. Over SSH, the Keychain is usually not available.

3. Clone this repository. Do not put it in `~/Documents`, `~/Desktop`, or `~/Downloads` on macOS, because launchd jobs need extra permission to read those folders.
4. Create the configuration file:

   ```sh
   cp config.example.toml config.toml
   ```

5. Edit `config.toml`. Set `base_url` and your category names.
6. Install the dependencies and preview the archive step. This command does not change anything in Miniflux:

   ```sh
   uv sync
   agent-secrets run MINIFLUX_API_TOKEN -- uv run miniflux_refresh.py --dry-run
   ```

7. Install the scheduled job:

   ```sh
   ./install.sh
   ```

   On macOS, the script uses `sudo` to install log rotation. Enter your password when it asks.

8. On a Linux server with no login session, let user timers run after you log out:

   ```sh
   sudo loginctl enable-linger "$USER"
   ```

If you move the repository or agent-secrets, run `./install.sh` again. The job files contain absolute paths.

## Configuration

| Key | Description |
|---|---|
| `base_url` | The URL of your Miniflux instance. |
| `nightly_hour` | The local hour (0-23) when the daily work becomes due. |
| `[[archive]]` | A group of `categories` and the `max_age_days` to keep their unread entries. |

`config.toml` is ignored by git.

The API key is not in `config.toml`. The script reads it from the `MINIFLUX_API_TOKEN` environment variable, and the job gets it from agent-secrets. The script stops with an error if `config.toml` contains `api_token`.

To change the API key, run `agent-secrets set MINIFLUX_API_TOKEN` again. You do not need to install the job again.

On Linux with the `secret-service` backend, the job can read the key only while your keyring is unlocked. This is usually while you are logged in to the desktop.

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

On macOS, newsyslog rotates the log when it is larger than 1 MB. It keeps 5 old logs, compressed with bzip2, as `miniflux-refresh.log.0.bz2` to `miniflux-refresh.log.4.bz2`. The rotation configuration is in `/etc/newsyslog.d/miniflux-refresh.conf`. On Linux, journald rotates the logs.

If the logs show an error from agent-secrets, such as a locked Keychain or a missing value, the message gives the command that fixes it.

## Uninstall

On macOS:

```sh
launchctl bootout gui/$(id -u)/local.miniflux-refresh
rm ~/Library/LaunchAgents/local.miniflux-refresh.plist
sudo rm /etc/newsyslog.d/miniflux-refresh.conf
```

On Linux:

```sh
systemctl --user disable --now miniflux-refresh.timer
rm ~/.config/systemd/user/miniflux-refresh.{service,timer}
systemctl --user daemon-reload
```

## Development

The tests do not need an API key.

```sh
uv run pytest
uv run ruff check .
uv run ruff format --check .
```
