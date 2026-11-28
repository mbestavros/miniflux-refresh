#!/bin/sh
# Install the scheduled job for the current user: launchd on macOS, systemd on Linux.
set -eu

repo=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$repo"

render() {
    sed -e "s|@REPO@|$repo|g" -e "s|@HOME@|$HOME|g" "$1" > "$2"
}

command -v uv > /dev/null || { echo "uv is required: https://docs.astral.sh/uv/" >&2; exit 1; }
[ -f config.toml ] || { echo "Copy config.example.toml to config.toml and edit it first." >&2; exit 1; }

chmod 600 config.toml
uv sync --locked

case $(uname -s) in
Darwin)
    label=local.miniflux-refresh
    plist=$HOME/Library/LaunchAgents/$label.plist
    domain=gui/$(id -u)
    mkdir -p "$(dirname "$plist")" "$HOME/Library/Logs"
    launchctl bootout "$domain/$label" 2> /dev/null || true
    render "deploy/$label.plist" "$plist"
    launchctl bootstrap "$domain" "$plist"
    echo "Installed. Logs: ~/Library/Logs/miniflux-refresh.log"
    ;;
Linux)
    units=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
    mkdir -p "$units"
    render deploy/miniflux-refresh.service "$units/miniflux-refresh.service"
    render deploy/miniflux-refresh.timer "$units/miniflux-refresh.timer"
    systemctl --user daemon-reload
    systemctl --user enable --now miniflux-refresh.timer
    echo "Installed. Logs: journalctl --user -u miniflux-refresh"
    ;;
*)
    echo "Unsupported platform: $(uname -s)" >&2
    exit 1
    ;;
esac
