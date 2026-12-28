#!/bin/sh
# Install the scheduled job for the current user: launchd on macOS, systemd on Linux.
set -eu

repo=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$repo"

render() {
    sed -e "s|@REPO@|$repo|g" -e "s|@HOME@|$HOME|g" -e "s|@AGENT_SECRETS@|$agent_secrets|g" \
        -e "s|@USER@|$(id -un)|g" -e "s|@GROUP@|$(id -gn)|g" "$1" > "$2"
}

die() {
    echo "$*" >&2
    exit 1
}

command -v uv > /dev/null || die "uv is required: https://docs.astral.sh/uv/"
agent_secrets=$(command -v agent-secrets) ||
    die "agent-secrets is required: https://github.com/mbestavros/agent-secrets"
[ -f config.toml ] || die "Copy config.example.toml to config.toml and edit it first."
if grep -q '^[[:space:]]*api_token[[:space:]]*=' config.toml; then
    die "config.toml contains api_token. Store the token with" \
        "'agent-secrets set MINIFLUX_API_TOKEN', then remove api_token from config.toml."
fi
# The Keychain is often not available over SSH, so a failed check is only a warning.
if names=$("$agent_secrets" list 2> /dev/null); then
    printf '%s\n' "$names" | grep -qx MINIFLUX_API_TOKEN ||
        die "Store the token first. In a terminal, run: agent-secrets set MINIFLUX_API_TOKEN"
else
    echo "Warning: could not check for MINIFLUX_API_TOKEN. Run 'agent-secrets list' to see why." >&2
fi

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
    rotation=$(mktemp)
    render deploy/miniflux-refresh.newsyslog.conf "$rotation"
    echo "Installing log rotation. sudo asks for your password."
    sudo install -m 644 -o root -g wheel "$rotation" /etc/newsyslog.d/miniflux-refresh.conf
    rm -f "$rotation"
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
