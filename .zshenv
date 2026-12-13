#[++ CUSTOM ZSH FUNCTIONS ++]

export USE_HARD_LINKS=false

# Make sealed commands available to scripts as well as interactive shells.
typeset -U path PATH
if [[ -d $HOME/.local/share/vworkbench/current/bin ]]; then
    path=("$HOME/.local/share/vworkbench/current/bin" $path)
fi
# Use a standalone Pi installation when no sealed Pi is available.
if [[ -x $HOME/.pi/agent/bin/pi ]]; then
    path+=("$HOME/.pi/agent/bin")
fi

syncnotes() {
    ~/bin/joplin sync
}
autoload -Uz syncnotes

notes() {
    ~/bin/joplin
}
autoload -Uz notes

updatedotfiles() {
    #cd ~/.dotfiles >/dev/null 2>/dev/null
    #git pull >/dev/null 2>/dev/null | echo ''
    #cd - >/dev/null 2>/dev/null
}
autoload -Uz updatedotfiles

fortuneprint() {
    local tool="$HOME/.local/share/vworkbench/current/bin/fortune" message
    [[ -x $tool ]] || return 0
    message=$("$tool") || return 0
    printf '\n[-- \033[0;36m%s\033[0m --]\n\n' "$message"
}
autoload -Uz fortuneprint

ttyprint() {
    echo "[-- Current TTY: \e[0;35m${GPG_TTY}\e[0m --]"
}
autoload -Uz ttyprint

gissueview() {
    gh issue view "$@"
}
autoload -Uz gissueview

extipprint() {
    echo "[-- External IP location:"
    curl -fsS --connect-timeout 2 --max-time 4 https://ifconfig.co/json 2>/dev/null |
        grep -E 'country_iso|asn_org'
    echo " --]"
}
autoload -Uz extipprint

tmuxsessionsprint() {
    (( $+commands[tmux] )) || return 0
    local sessions
    sessions=$(tmux ls 2>/dev/null) || return 0
    echo "[-- Tmux sessions: \e[0;35m${sessions}\e[0m --]"
}
autoload -Uz tmuxsessionsprint

screensessionsprint() {
    (( $+commands[screen] )) || return 0
    screen -ls 2>/dev/null || true
}
autoload -Uz screensessionsprint

ai() {
    printf '%s\n' "$*" | "$HOME/.dotfiles/bin/ai.sh"
}

gg() {
    gg.sh "$@" 
}
autoload -Uz gg

so() {
    echo "$@" | so.sh
}
autoload -Uz so

re() {
    echo "$@" | re.sh
}
autoload -Uz re

aisesh() {
    local sgpt="$HOME/.local/share/vworkbench/current/bin/sgpt"
    [[ -x "$sgpt" ]] || sgpt="$HOME/.local/share/vworkbench/bin/sgpt"
    "$HOME/.dotfiles/bin/with-vworkbench-secret.sh" openai "$sgpt" --repl ' '
}
autoload -Uz aisesh

gg() {
    gg.sh "$@" 
}
autoload -Uz gg

hack() {
    (cd -- "${1:-$PWD}" && tmuxinator start development)
}
autoload -Uz hack

so() {
    echo "$@" | so.sh
}
autoload -Uz so

re() {
    echo "$@" | re.sh
}
autoload -Uz re

checkdiskspace() {
    if [ "$(hostname)" = "hq" ]; then
        df -h | grep '.*/$' 2>/dev/null || true
        df -h | grep '/mnt' 2>/dev/null | grep -v docker | sort -h || true
    fi
    echo "\n"
}
autoload -Uz checkdiskspace

checkruns() {
    if [ "$(hostname)" = "hq" ]; then
        cat /home/david/.hqconfig/backup/.last_successful_backup_dump 2>/dev/null || true
        cat /home/david/.hqconfig/backup/.last_successful_backup_transfer 2>/dev/null || true
        cat /home/david/.hqconfig/thor/.last_successful_thor_scan 2>/dev/null || true
        cat /home/david/.hqconfig/.last_successful_update_run 2>/dev/null || true
    fi
    echo "\n"
}
autoload -Uz checkbackup

getweather() {
    # weather too slow for now
   # ~/.dotfiles/bin/get-weather.sh
}
autoload -Uz getweather

## [-- CUSTOM ZSH FUNCTIONS --]

if [[ -r $HOME/.cargo/env ]]; then
    . "$HOME/.cargo/env"
fi
