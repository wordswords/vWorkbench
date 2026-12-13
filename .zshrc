## [++ OMZ Config ++]
# Enable Powerlevel10k instant prompt. Should stay close to the top of ~/.zshrc.
# Initialization code that may require console input (password prompts, [y/n]
# confirmations, etc.) must go above this block; everything else may go below.
if [[ -r ~/.p10k.zsh ]]; then
    . ~/.p10k.zsh
fi
if [[ -t 0 ]]; then
    export GPG_TTY=$(tty)
fi
# Path to your Oh My Zsh installation and the theme to load.
ZSH_THEME="powerlevel10k/powerlevel10k"
export ZSH=~/.oh-my-zsh
if [[ -f "$HOME/.local/share/vworkbench/current/oh-my-zsh/oh-my-zsh.sh" ]]; then
    export ZSH="$HOME/.local/share/vworkbench/current/oh-my-zsh"
    # Shell startup must not change files in a sealed release.
    ZSH_CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/vworkbench/oh-my-zsh"
    (umask 077; mkdir -p -- "$ZSH_CACHE_DIR/completions")
    # Powerlevel10k compiles sources next to its installation. Give it a
    # per-release cache copy so that interactive startup cannot change the seal.
    () {
        local theme="$ZSH/custom/themes/powerlevel10k" stage target
        local version_dir=${ZSH:A:h}
        target="$ZSH_CACHE_DIR/powerlevel10k-${version_dir:t}"
        if [[ ! -r $target/powerlevel10k.zsh-theme && -r $theme/powerlevel10k.zsh-theme ]]; then
            if stage=$(mktemp -d -- "$ZSH_CACHE_DIR/.powerlevel10k.XXXXXXXX"); then
                if cp -R -- "$theme/." "$stage/"; then
                    # Rename the complete tree. Another login may have already won.
                    mv -T -- "$stage" "$target" 2>/dev/null
                fi
                [[ ! -d $stage ]] || rm -rf -- "$stage"
            fi
        fi
        if [[ -r $target/powerlevel10k.zsh-theme ]]; then
            typeset -g POWERLEVEL9K_INSTALLATION_DIR="$target"
            # Don't download an unsealed gitstatus binary at first login.
            typeset -g GITSTATUS_AUTO_INSTALL=0
        else
            ZSH_THEME=''
        fi
    }
fi
# Uncomment the following line to use case-sensitive completion.
# CASE_SENSITIVE="true"
# Uncomment the following line to use hyphen-insensitive completion. Case
# sensitive completion must be off. _ and - will be interchangeable.
# HYPHEN_INSENSITIVE="true"
# Uncomment the following line to disable bi-weekly auto-update checks.
# DISABLE_AUTO_UPDATE="true"
# Uncomment the following line to change how often to auto-update (in days).
export UPDATE_ZSH_DAYS=7
# Uncomment the following line to disable colors in ls.
# DISABLE_LS_COLORS="true"
# Uncomment the following line to disable auto-setting terminal title.
# DISABLE_AUTO_TITLE="true"
# Uncomment the following line to enable command auto-correction.
# ENABLE_CORRECTION="true"
# Uncomment the following line to display red dots whilst waiting for completion.
# COMPLETION_WAITING_DOTS="true"
# Uncomment the following line if you want to disable marking untracked files
# under VCS as dirty. This makes repository status check for large repositories
# much, much faster.
# DISABLE_UNTRACKED_FILES_DIRTY="true"
# Uncomment the following line if you want to change the command execution time
# stamp shown in the history command output.
# The optional three formats: "mm/dd/yyyy"|"dd.mm.yyyy"|"yyyy-mm-dd"
HIST_STAMPS="dd.mm.yyyy"
# Would you like to use another custom folder than $ZSH/custom?
# ZSH_CUSTOM=/path/to/new-custom-folder
# Which plugins would you like to load? (plugins can be found in ~/.oh-my-zsh/plugins/*)
# Custom plugins may be added to ~/.oh-my-zsh/custom/plugins/
# Example format: plugins=(rails git textmate ruby lighthouse)
# Add wisely, as too many plugins slow down shell startup.
# User configuration
# export PATH="/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
# export MANPATH="/usr/local/man:$MANPATH"
plugins=(bundler docker git npm python z zsh-autosuggestions zsh-syntax-highlighting)
zstyle ':omz:update' mode disabled
if [[ -r $ZSH/oh-my-zsh.sh ]]; then
    source "$ZSH/oh-my-zsh.sh"
fi
# Respect the caller's locale; minimal AlmaLinux provides C.UTF-8.
export LANG=${LANG:-C.UTF-8}
# Preferred editor for local and remote sessions
export EDITOR=vim
export GIT_EDITOR=vim
# Compilation flags
# export ARCHFLAGS="-arch x86_64"
# ssh
export SSH_KEY_PATH="~/.ssh/id_rsa.pub"
# Set personal aliases, overriding those provided by oh-my-zsh libs,
# plugins, and themes. Aliases can be placed here, though oh-my-zsh
# users are encouraged to define aliases within the ZSH_CUSTOM folder.
# For a full list of active aliases, run `alias`.
#
# Example aliases
# alias zshconfig="mate ~/.zshrc"
# alias ohmyzsh="mate ~/.oh-my-zsh"
export LSCOLORS=gxfxbEaEBxxEhEhBaDaCaD
bindkey '≠' autosuggest-accept
zstyle ':completion:*' menu select
## [-- OMZ Config --]
## [++ PATHS ++]
typeset -U path PATH
path=("$HOME/.local/share/vworkbench/current/bin" "$HOME/.local/share/vworkbench/bin" "$HOME/bin" "$HOME/.local/bin" $path "$HOME/go/bin" /usr/games "$HOME/.cargo/bin" /snap/bin)
_vwb_desktop_target=almalinux
_vwb_kernel=$(uname -r)
if [[ ${(L)_vwb_kernel} == *microsoft* ]]; then
    _vwb_desktop_target=wsl2
fi
_vwb_desktop_bin="$HOME/.local/share/vworkbench/desktop/$_vwb_desktop_target/current/bin"
[[ -d $_vwb_desktop_bin ]] && path=("$_vwb_desktop_bin" $path)
unset _vwb_desktop_target _vwb_desktop_bin _vwb_kernel
[[ -n ${VIRTUAL_ENV:-} ]] && path=("$VIRTUAL_ENV/bin" $path)
export SECURE_DIR="${HOME}/.secure"
## [-- PATHS --]
[[ -r "$HOME/.zsh_aliases" ]] && source "$HOME/.zsh_aliases"
## [++ ALACRITTY CONFIG PATH ++]
export XDG_CONFIG_HOME="${HOME}/.config"
## [-- ALACRITTY CONFIG PATH --]
## [++ ALIASES ++]
if (( $+commands[jira] )); then
    alias board='jira sprint list -s~Done'
    issues() {
        local assignee
        assignee=$(jira me) || return
        jira issue list -a "$assignee" -s~Done
    }
fi
if [[ -x $HOME/.dotfiles/bin/aider-wrapper.sh ]]; then
    alias aider='"$HOME/.dotfiles/bin/aider-wrapper.sh"'
fi
if (( ! $+commands[bat] && $+commands[batcat] )); then
    alias bat=batcat
fi
if [[ -x $HOME/.dotfiles/bin/git-better-blame.sh ]]; then
    alias blameline='"$HOME/.dotfiles/bin/git-better-blame.sh"'
fi
alias colours='for i in {0..255}; do print -Pn "%K{$i}  %k%F{$i}${(l:3::0:)i}%f " ${${(M)$((i%6)):#3}:+$'\n'}; done;'
alias externalip="curl https://ifconfig.co/json ; echo"

alias grep="grep --color"
alias hq="ssh -p608 david@hq.davidcraddock.net"
alias backerupper="ssh -i ~/.ssh/backerupper david@192.168.1.135"
if (( $+commands[pcp] )); then
    alias iostat='pcp iostat'
fi
alias l='ls -CF'
alias la='ls -A'
alias ll='ls -alF'
alias ls="ls --color"
alias path="echo \"$PATH\" | tr \":\" \"\n\" | nl"
if (( $+commands[win32yank] )); then
    alias pbcopy='win32yank -i'
    alias pbpaste='win32yank -o'
elif [[ -n ${DISPLAY:-} ]] && (( $+commands[xclip] )); then
    alias pbcopy='xclip -selection clipboard'
    alias pbpaste='xclip -selection clipboard -o'
fi
alias please='sudo $(fc -ln -1)'
ports() {
    if (( $+commands[ss] )); then
        ss -lntu "$@"
    elif (( $+commands[netstat] )); then
        netstat -tlun "$@"
    else
        print -u2 'ports needs ss (iproute) or netstat (net-tools); neither is part of core.'
        return 127
    fi
}
alias vi='vim -u NONE'
if (( $+commands[htop] )); then
    alias top=htop
fi
alias zshconfig='vim "$HOME/.dotfiles/.zshrc"'
alias todo="tod list view --project Important | less"
alias gissues="gh issue list"
alias glogin="gh auth login"
alias quicknmap="nmap -vv --min-rate 5000 -p- "

## [-- ALIASES --]
## [++ Required for Golang install syntax ++]
export GO111MODULE=on
## [-- Required for Golang install syntax --]
## [++ McFly Initialization ++]
export MCFLY_KEY_SCHEME=vim
if [[ -t 0 && -t 1 ]] && (( $+commands[mcfly] )); then
    eval "$(mcfly init zsh)"
fi
## [-- McFly Initialization --]
fpath=(~/.zsh.d/ $fpath)
if [[ -t 0 && -t 1 ]]; then
    fortuneprint
    ttyprint
    tmuxsessionsprint
    screensessionsprint
fi
# External IP lookup is opt-in; shell startup must not need the network.
if [[ ${VWORKBENCH_SHOW_EXTERNAL_IP:-1} == 1 && -t 0 && -t 1 ]]; then
    extipprint
fi

# Generated for envman. Do not edit.
[ -s "$HOME/.config/envman/load.sh" ] && source "$HOME/.config/envman/load.sh"

_vwb_fzf="$HOME/.local/share/vworkbench/current/bin/fzf"
if [[ -t 0 && -t 1 ]]; then
    if [[ -x $_vwb_fzf ]]; then
        source <("$_vwb_fzf" --zsh)
    elif [[ -f ~/.fzf.zsh ]]; then
        source ~/.fzf.zsh
    fi
fi
unset _vwb_fzf

[[ -d /usr/lib/wsl/lib ]] && path=(/usr/lib/wsl/lib $path)
_vwb_cuda=${CUDA_HOME:-/usr/local/cuda-13.4}
if [[ -d $_vwb_cuda/bin ]]; then
    export CUDA_HOME=$_vwb_cuda
    path=("$CUDA_HOME/bin" $path)
    export LD_LIBRARY_PATH="$CUDA_HOME/lib64${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
unset _vwb_cuda
if [[ -d $HOME/.opencode/bin ]]; then
    path=("$HOME/.opencode/bin" $path)
fi
