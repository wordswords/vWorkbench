# vWorkbench

My personal Linux development environment: a terminal workbench of editors, shells, runtimes and command-line tools, built once from pinned inputs and deployed as a sealed, offline-verifiable release.

![Workbench](workbench.jpg "Picture of a woodworker's workbench")

## Contents

<!-- toc -->

- [Overview](#overview)
- [Quick start](#quick-start)
  * [Prerequisites](#prerequisites)
  * [Install](#install)
  * [Optional credentials](#optional-credentials)
- [What's in the release](#whats-in-the-release)
  * [Python tools](#python-tools)
  * [Erlang and Elixir](#erlang-and-elixir)
  * [FFmpeg, OCR and completion](#ffmpeg-ocr-and-completion)
- [How releases work](#how-releases-work)
  * [Updating pins](#updating-pins)
  * [Local install](#local-install)
  * [Sealed release for another target](#sealed-release-for-another-target)
  * [What is verified](#what-is-verified)
  * [Latest verified build](#latest-verified-build)
- [Docker build and replay](#docker-build-and-replay)
  * [Build with Compose](#build-with-compose)
  * [Input snapshots](#input-snapshots)
  * [Build without Compose](#build-without-compose)
  * [Run output, timings and storage](#run-output-timings-and-storage)
  * [Run the release](#run-the-release)
- [Desktop extras](#desktop-extras)
- [Repository layout](#repository-layout)
- [Daily use](#daily-use)
  * [Shell shortcuts](#shell-shortcuts)
  * [Vim shortcuts](#vim-shortcuts)
  * [Clipboard](#clipboard)
  * [tmux](#tmux)
  * [Git](#git)
  * [AI tools](#ai-tools)
  * [Fabric and video](#fabric-and-video)
  * [Pi](#pi)
  * [Converting and grepping files](#converting-and-grepping-files)
  * [Remote machines](#remote-machines)
- [Reference](#reference)
  * [Troubleshooting](#troubleshooting)
  * [Docker and Compose](#docker-and-compose)
  * [Diff and patch](#diff-and-patch)
  * [Python 3 tips](#python-3-tips)
  * [strace](#strace)
  * [Regular expressions](#regular-expressions)
  * [Package management (dnf)](#package-management-dnf)
  * [Profiling Vim](#profiling-vim)
  * [Further reading](#further-reading)
  * [Helper scripts](#helper-scripts)
- [Modifying](#modifying)

<!-- tocstop -->

## Overview

vWorkbench is my daily driver for terminal-based software development. It is not a generic distribution or a framework you adopt wholesale; it is the set of tools I use, kept reproducible.

The environment gives you:

- **Vim 9** with a large plugin set, YouCompleteMe completion, and proofreading and grammar tools.
- **Zsh** with oh-my-zsh and Powerlevel10k, plus tmux and its project layout.
- **A sealed toolbox**: `git delta`, `bat`, `ripgrep`, `fzf`, `mcfly`, `hugo`, `pandoc`, `shfmt`, `aws`, `tmuxinator`, `massren`, and more.
- **Language tooling**: a private CPython 3.12, Node.js for Pi and language servers, and a trimmed Erlang/OTP 29 with Elixir 1.20.
- **Media tools**: FFmpeg with software codecs plus optional NVIDIA NVENC/NVDEC, `ffprobe`, `yt-dlp`, and OCR.
- **AI helpers**: Pi, Shell-GPT and Fabric. These need your own provider credentials and network access.

Everything user-local ships in one relocatable release tree. System packages are handled separately as an exact, signed RPM transaction. The build is locked, the deploy is offline, and reruns are idempotent.

vWorkbench is tested on **AlmaLinux 9.9 x86-64**, on bare metal, in a VM, or under WSL2. Other distributions and architectures are not supported.

```mermaid
flowchart TB
    U["Your shell"] --> R["Activated release<br/>~/.local/share/vworkbench/current"]
    U --> C["Trusted checkout<br/>~/.dotfiles"]
    R --> B["bin/ launchers"]
    R --> P["Private runtimes<br/>Python, Node, Erlang/Elixir"]
    R --> A["Vim packages, Zsh and tmux assets"]
    C -. "managed links" .-> L[".vimrc, .zshrc, .zshenv, ..."]
    S["Exact signed RPMs<br/>installed once with sudo"] --> R
```

The release, the dotfile checkout, and the system RPMs stay separate:

- `~/.dotfiles` is the trusted checkout you clone.
- `~/.local/share/vworkbench/current` is the activated release.
- After a full deploy, `~/.vimrc`, `~/.zshrc` and `~/.zshenv` link to the checkout, along with the other managed dotfiles in `~/.*`. A deploy does not replace or link your personal `~/bin`.
- The sealed RPMs are installed once, through `sudo`, to provide native libraries and system tools such as `bat` and `ripgrep`.

**Why not Neovim?** I intend to move eventually. Bram's death and Neovim's steady progress make it likely, but the migration is real work, and this setup is not the bottleneck right now.

## Quick start

### Prerequisites

- **AlmaLinux 9.9 x86-64** — the only supported target.
- **Git** to clone the checkout. Configure GitHub SSH only if you clone over SSH.
- **A UTF-8 locale.** `C.UTF-8` is enough on a minimal system; `en_GB.UTF-8` is what I use.
- **Your own account**, with write access to your home directory and authorized `sudo`, `unshare` and RPM tooling for the system package step. Never run a full deployment as root.
- **Network access for the build** and **several GiB of free disk** for the bundle. Deployment itself runs without a network.

### Install

```bash
git clone https://github.com/wordswords/vWorkbench.git ~/.dotfiles
cd ~/.dotfiles
./deploy.sh
```

`./deploy.sh` (or `./deploy.sh auto`) builds and deploys on the first run, then reuses the saved bundle on later runs. The first run:

1. checks the OS, architecture and installed build tools;
2. verifies the host's RPM inventory against the lock, and reports mismatches without changing anything;
3. builds the user-local release from pinned inputs, then smoke-tests it from its final location with no network;
4. writes the bundle to `~/.local/share/vworkbench/bundle` and the local seal to `~/.local/share/vworkbench/local-deployment.json`;
5. deploys that bundle to your home directory.

Later runs verify and redeploy the same bundle without fetching anything. A changed host, an invalid seal or a partial build is an error, not a reason to rebuild. To deliberately rebuild, move the bundle and its local seal aside first.

For a release prepared on another machine, or one with a separate RPM transaction, use the [explicit workflow](#sealed-release-for-another-target).

Common commands:

| Command | What it does |
| --- | --- |
| `./deploy.sh` | Build and deploy locally; reuse the saved bundle afterwards. |
| `./deploy.sh --check` | Report which lock entries are still blocked. |
| `./deploy.sh --check PROFILE BUNDLE` | Verify a bundle without installing it. |
| `./deploy.sh full PROFILE BUNDLE` | Deploy a verified, sealed bundle. |
| `./deploy.sh build-payload` | Build a bundle only; print its output directory. |
| `./deploy.sh python-tools` | Install the locked Python CLI tools on the current host. |

Then set your Git identity, if you have not already:

```bash
git config --global user.name 'Your Name'
git config --global user.email 'you@example.com'
```

### Optional credentials

Deployment never asks for credentials, and opening a shell does not load them. Store a credential for Shell-GPT with:

```bash
~/.dotfiles/bin/setup-secrets-dir.sh openai
```

Input is hidden. Each credential is a plain-text file readable only by your account (mode `0600` inside a `0700` directory). A key already present in the environment takes precedence; without one, the application can use its own login or configuration. Pi manages its own provider login with `/login`.

To pass a credential to one command for one run:

```bash
~/.dotfiles/bin/with-vworkbench-secret.sh openai vim
```

The same helper supports `openai` (`OPENAI_API_KEY`), `borg` (`BORG_PASSPHRASE`) and `mozilla-vpn` (`MOZ_TOKEN`). Configure Joplin sync and Fabric credentials in those applications; deployment does not import or overwrite them.

If you are upgrading, old `SECRETS/*.sh` files and `openaiapirc` are left in place but no longer loaded. Re-enter only the credentials you still need. Review any old `SECRETS_TEMPLATE_PROC` or `.SECRETS_BACKUP` directories, and rotate anything that was exposed in terminal logs or committed.

## What's in the release

The exact contents are defined by the lock and its sealed profile. In broad strokes, the headless release includes:

- Vim 9 with the pinned plugin set and the Alan Moore quote database.
- Oh-my-zsh, Powerlevel10k and tmux configuration. The container entrypoint starts a login Zsh; a host deploy does not change your account's login shell.
- The locked CLI tools, including `aws`, `delta`, `hugo`, `pandoc`, `shfmt`, `fnm`, `mcfly`, `fzf`, `massren`, `tmuxinator`, `fabric`, `pi` and `yt-dlp`.
- Private Python profiles for asciinema, Shell-GPT, Vint, epy, yt-dlp and OCR.
- Erlang/OTP with Elixir, built for Elixir development (see below).
- FFmpeg and ffprobe, OCR with Tesseract, and YouCompleteMe's native completion core.
- Joplin CLI is **not** included; an existing `~/bin/joplin` is left alone, and desktop extras are separate.
- Shell integration for the Go JIRA CLI appears only if you install `jira` yourself.

Selected versions from the current lock:

| Component | Locked version |
| --- | --- |
| CPython | 3.12.0 |
| uv | 0.9.30 |
| Erlang/OTP | 29.0.5 |
| Elixir | 1.20.4 |
| FFmpeg | 9.1 snapshot, commit `e31778ac9ca1` |
| Pi | 1.10.0 |
| YouCompleteMe build | 48 |
| fortune-mod | 3.24.0 |

`deploy.versions.yaml` is authoritative for versions, commits and hashes; this table is a convenience.

### Python tools

The release ships private Python runtimes and isolated dependencies, so it does not replace the system `python` or `pip`. The linked Zsh configuration puts `~/.local/share/vworkbench/current/bin` on `PATH`, even for non-interactive Zsh. In other shells, add it yourself:

```bash
export PATH="$HOME/.local/share/vworkbench/current/bin:$PATH"
```

No activation step is needed.

To install the locked Python CLI tools outside a full release, run `./deploy.sh python-tools` on Linux x86-64. It requires the exact CPython version in the lock; build that interpreter with `bin/compile-python-almalinux.sh` after provisioning the native build prerequisites. This command does not install Pi.

YouCompleteMe's identifier completion and Jedi-based Python completion are bundled. The native `ycm_core` is built against the private CPython 3.12 runtime, and `ycm-python` launches ycmd relocatably without touching system Python, `/usr/local`, or linker configuration. The optional clangd, C#, TypeScript, Rust and Java backends are not bundled.

### Erlang and Elixir

Erlang is included only to support Elixir development. The OTP build keeps the compiler, shell and tooling, crypto/TLS and HTTP, and the applications that Mix releases need. It omits optional applications: Common Test, Debugger, Dialyzer, Diameter, EDoc, Eldap, `et`, EUnit, FTP, Jinterface, Megaco, Observer, ODBC, OS monitoring, RelTool, SNMP, SSH, TFTP, wx and xmerl. OTP's own `--without-*` options sometimes leave a stub application behind, so the builder removes any excluded application tree before packaging.

Projects that need those applications, or Dialyxir, should use a full OTP installation. Release smoke tests exercise Mix, ExUnit, IEx startup and an assembled Mix release.

### FFmpeg, OCR and completion

The FFmpeg build has software codecs, native AAC, libx264, and NVIDIA NVENC/NVDEC support. It has no hard dependency on NVIDIA drivers: builds and offline replays need no GPU or NVIDIA libraries. It does not bundle `ffplay`, FDK AAC, CUDA Toolkit filters, or a CUDA compiler.

Use `ffmpeg-h264 INPUT [OUTPUT.mp4]` for H.264/AAC. It runs a short NVENC test encode and, if that works, enables automatic hardware decoding and NVENC encoding. Otherwise it falls back to CPU encoding with libx264.

- `VWORKBENCH_FFMPEG_HWACCEL=off` forces software encoding.
- `VWORKBENCH_FFMPEG_HWACCEL=on` requires NVENC and fails if the test encode does not work.

Raw `ffmpeg` commands still do exactly what you ask, for example:

```bash
ffmpeg -hwaccel auto -i input.mkv -c:v h264_nvenc -c:a aac output.mp4
```

The pinned NVIDIA headers require driver **570 or newer**. In Docker, pass the GPU through and grant the `video,compute,utility` driver capabilities. On a host with the NVIDIA Container Toolkit:

```bash
docker run --rm --gpus all -e NVIDIA_DRIVER_CAPABILITIES=video,compute,utility ...
```

The headless release includes the `imageocr` launcher, its Python dependencies and a locked Tesseract RPM in the Docker result. A separate OCR install outside the release still needs native Tesseract.

## How releases work

Four ideas explain most of the design:

| Term | Meaning |
| --- | --- |
| **Base / result** | Exact target inventories before and after the RPM transaction: OS, version, architecture; RPM NEVRA; Snap versions and revisions; system Flatpak refs and commits. Build-only dependencies belong on the builder, not in the target result. |
| **Staging tree** | The user-local install output before activation. It is not a server or a copy of the build container; it can live entirely inside it. Launchers, private runtimes, Vim packages, oh-my-zsh and tmux assets must keep working after relocation. |
| **Payload** | `payload.tar`: the relocatable staging tree. It is not a Docker image, a root-filesystem snapshot, or the full set of changes a deploy makes. RPMs and repository dotfile links are handled separately. |
| **Seal** | A reviewed record in `deploy.versions.yaml` under `full_deployments.PROFILE`. It binds the base and result, component receipts, SBOM inventory, payload and SBOM hashes, and each RPM's NEVRA and SHA-256. The target reads this record, not the build-time specification. |

The bundle also contains:

- `sbom.cdx.json` — a CycloneDX software bill of materials covering shipped Python, npm, Ruby and Go packages and native components. It is an inventory, not a vulnerability scan.
- `deployment.json` — the build-time specification: base and result, each component's relative path and version or commit (its *receipt*), and the payload, SBOM and signed RPM paths.
- `build-report.json` — what was built, what was checked, per-step timings, and any failures.

```mermaid
flowchart LR
    L["Lock and full policy"] --> B["Build from<br/>pinned inputs"]
    B --> T["Relocate and<br/>smoke-test offline"]
    T -->|pass| O["payload.tar,<br/>SBOM, specification"]
    T -->|fail| X["Partial output;<br/>never seal"]
    I["Base and result inventories"] --> S["Seal review"]
    O --> S
    S --> P["Sealed profile in<br/>deploy.versions.yaml"]
    O --> D["Deploy to a<br/>matching target"]
    P --> D
    D --> C["Verified release,<br/>current symlink,<br/>dotfile links"]
```

### Updating pins

`deploy.versions.yaml` is the source of truth: Git commits, release versions, hash-locked Python trees and an inventory of blocked installers. Deployment never refreshes it or pulls the project checkout. Use the explicit commands below and review the candidate before writing.

- `./deploy.sh git-group vim`, `git-group zsh`, `git-group tmux`, `git-group utilities`: Fetch detached checkouts at the recorded commits. They do not run upstream bootstrap scripts or replace mismatched existing checkouts. Vim loads its locked plugins as native packages; Vundle and TPM no longer install plugins on demand.
- `./deploy.sh capture > /tmp/vworkbench-versions.yaml`: Record commits from matching local checkouts. `--remote` resolves still-missing commits from remote HEAD and labels them as such; `--host` adds installed-package observations for review, not permission to install. Add `--write` only to replace the lock deliberately.
- `./deploy.sh resolve-python PROFILE /absolute/path/to/python`: After editing a Python profile's `roots`, produce a candidate lock. Review it, then rerun with `--write`.
- `./deploy.sh version NAME`: Print the locked version for one component.

The legacy installers are blocked because their package-manager and bootstrap calls could resolve unpinned versions. `./deploy.sh --check` lists anything still blocked.

### Local install

```bash
./deploy.sh
```

The first run uses the current host inventory as both base and result, so it installs no system packages. It fails fast if the OS, architecture or installed RPMs do not match the lock. It then builds and smoke-tests the release, saves the bundle and local seal, and deploys.

Later runs verify and deploy the saved bundle. If you change the host, break the seal or leave a partial build behind, deployment stops. Move the bundle and `local-deployment.json` aside to rebuild from scratch.

### Sealed release for another target

Use this workflow when the builder differs from the target, or when you need an explicit RPM transaction.

**1. Capture the target inventories.** Start from a pinned AlmaLinux image. Provision the deployment prerequisites and trusted signing keys in the base before capturing it. Use a disposable copy to plan and test the runtime RPM transaction, then capture the result. Capture each inventory on its own target, not on the build image with its compilers installed.

```bash
# Run in the prepared base and in the disposable expected-result target.
./deploy.sh capture-base --name "$BASE" --write
./deploy.sh capture-base --name "$RESULT" --write
```

Without `--write`, `capture-base` prints the candidate inventory. Snap and Flatpak state must match between base and result; deployment neither installs nor refreshes them, and the headless Docker profile locks both as empty.

RPM acquisition is release work:

```bash
./deploy.sh stage-rpms "$BASE" "$RESULT" "$BUNDLE"
```

This asks DNF for only the exact recorded additions, verifies identities and signatures, and prints the RPM path list. It does not resolve dependencies for you. If an exact RPM is gone from the enabled repositories, recover it from a trusted snapshot or archive; never substitute a newer build.

**2. Build the bundle.** On a disposable, unprivileged builder on the matching platform, with the locked build tools and runtime libraries installed:

```bash
./deploy.sh build-payload "$BUNDLE" "$BASE" "$RESULT"
```

The [payload builder](vworkbench/build_payload.py) uses pinned inputs, an isolated build home and hash-checked dependencies. Before packaging, it moves the tree and runs offline smoke tests from the new location. It writes `payload.tar`, `sbom.cdx.json`, `deployment.json` and `build-report.json`.

A successful build exits 0, prints the pinned base image and bare-metal DVD ISO URL, and records both under `target_media`. If anything is missing or a check fails, it exits 2 and writes `.partial` artifacts instead. Read `build-report.json`; never rename partial output to force a seal. `./deploy.sh full-spec "$BASE" "$RESULT"` prints a specification template for manual assembly.

**3. Seal and review.** Preview first, review, then persist the same bundle bytes:

```bash
./deploy.sh seal-full "$PROFILE" "$BUNDLE" > seal-review.json
./deploy.sh seal-full "$PROFILE" "$BUNDLE" --write
```

The [release deployer](vworkbench/deploy_full.py) checks receipts against `full_policy` and the declared versions and commits, validates archive paths, links, executables and directories, verifies RPM identities and trusted signatures, rejects an SBOM marked partial, records the software inventory, and hashes the artifacts.

The seal is a hash-bound manifest, **not a digital signature on the whole release**. It detects modified bytes relative to a trusted lock. It does not authenticate a replaced lock, prove a builder's version claims, or make upstream artifacts safe. Any artifact change needs review, resealing and retesting.

**4. Preflight and deploy.** On the matching target, use the trusted checkout (normally `~/.dotfiles`). Ensure the user can write to their home and has authorized `sudo`, `unshare` and RPM tooling. Leave room for the bundle, a temporary copy and the extracted tree. Do not run `full` as root.

```bash
./deploy.sh --check "$PROFILE" "$BUNDLE"
./deploy.sh full "$PROFILE" "$BUNDLE"
```

```mermaid
flowchart TD
    A["Read sealed profile<br/>and capture target state"] --> V["Check hashes, signatures,<br/>SBOM, archive and destinations"]
    V --> Q{"Preflight only?"}
    Q -->|yes| Z["Report result;<br/>change nothing"]
    Q -->|no| M{"Target matches"}
    M -->|base| R["Test, then install sealed<br/>RPMs in a network namespace"]
    M -->|result| K["Skip the RPM transaction"]
    M -->|neither| F["Refuse;<br/>change nothing"]
    R --> K
    K --> T["Place or verify the release tree<br/>and check for drift"]
    T --> C["Switch current atomically<br/>and link dotfiles"]
```

Preflight validates the release in temporary files. It installs no packages and creates no managed links. If the same release already exists, it also checks the installed tree for drift before any RPM transaction. `full` repeats those checks.

If the target matches the base, deployment runs `rpm --upgrade --replacepkgs` with `--test`, then for real, using only the sealed files through `sudo unshare --net`. There is no DNF or language-registry resolution during deploy. A target matching neither inventory, a changed bundle, or an unmanaged destination causes a refusal.

Activation is user-local and atomic: the release is placed in `~/.local/share/vworkbench/releases/<record-hash>`, and the `current` symlink is replaced in one step. Repository dotfiles are linked separately. A rerun on the result skips the RPM transaction and reuses the identical release tree.

Deployment is **not** one atomic system transaction. RPM changes are not rolled back if a later check or activation fails.

### What is verified

A passing fixture test or a successful payload build does not replace a full target replay. There are three layers:

| Layer | How to run it | What it proves |
| --- | --- | --- |
| **Repository regression tests** | `python3 -B -m unittest discover -s tests -v` | Locked acquisition, payload and archive rules, fixture replay, RPM command construction, drift and tampering rejection, desktop separation, and clean-home Zsh, Pi resolution and tmux behavior. Docker-only tests skip outside Docker; shell-specific tests skip when tools are missing. |
| **Build and seal checks** | `./deploy.sh build-payload` and `seal-full` | The complete build gate runs with network access to acquire pinned inputs, then smoke-tests a relocated tree with a temporary home inside an isolated network namespace. Require `complete: true` and no failures. Reconcile the persisted seal with the review output, rehash the artifacts, verify RPM signatures, and match the RPM paths, identities and hashes against the result-minus-base delta and the SBOM. |
| **Real Docker replay** | `docker compose run --rm --build -T release` | The end-to-end test of the real artifacts and RPM transaction: fresh prepared base, sealed bundle, non-root deploy, offline replay, installed workflows, and idempotent redeploy. |

[GitHub Actions](.github/workflows/unittests.yml) runs the regression suite on pull requests and on demand, with Zsh and tmux installed, on Ubuntu 24.04. It does not build or install a release; use the Docker replay for that.

### Latest verified build

The latest full Docker run, profile `almalinux-9.9-x86_64-docker`, finished with `complete: true` and no failures. The sealed bundle holds 75 component receipts, 155 signed RPMs and 601 unique SBOM entries; `payload.tar` is 2.0 GiB. The payload build took 554s, the offline replay 183s, and publication 72s — about 15 minutes end to end on this host. FFmpeg (139s) and Erlang/OTP (113s) dominate the build.

The target stayed networkless throughout. Preflight, the RPM transaction, the installed smoke suite (Zsh startup, Vim config, tmux/tmuxinator, FFmpeg, Erlang, Elixir, Fortune, YCM and OCR) and an idempotent redeploy all passed.

The Docker replay validates headless AlmaLinux 9.9 x86-64 with empty Snap and Flatpak inventories. It does not test nonempty Snap or Flatpak setups, Joplin, other distributions, or graphical behavior.

The checked-in Docker runner automates the build and the offline replay. The earlier manual two-target run also exercised an online replay and an SBOM tamper test; those steps are not part of the automated runner.

## Docker build and replay

The Docker path builds the release in a network-enabled builder and deploys the same sealed bundle, as a non-root user, to a fresh networkless target. Both use the AlmaLinux **9.9 `linux/amd64`** image pinned by registry index digest, platform manifest digest and config ID under `docker.almalinux-9.9-x86_64` in [`deploy.versions.yaml`](deploy.versions.yaml). Builder and target have different RPM inventories; [`locks/docker/almalinux-9.9-x86_64.json`](locks/docker/almalinux-9.9-x86_64.json) records the stock, builder, base and result inventories, signing-key hashes, and bootstrap and runtime RPM hashes. The runner does not modify the host checkout's lock.

### Build with Compose

From the checkout, run the `release` service. With a default local Docker socket, no extra arguments or environment are needed:

```bash
docker compose run --rm --build -T release
```

The service assembles a temporary input snapshot: it downloads the exact RPMs listed in the [source manifest](locks/docker/almalinux-9.9-x86_64-sources.json) and copies the checked-in public signing keys. It verifies recorded hashes before the runner verifies RPM identities and signatures. Logs and sealed artifacts stay under `./.docker-release/run-*/build`; set `VWORKBENCH_RELEASE_DIR` to put them elsewhere.

To check inputs and provision base and builder without building the payload:

```bash
docker compose run --rm --build -T release --prepare-only
```

### Input snapshots

If an upstream removes an exact RPM, the service stops rather than substituting a newer one. Point it at a trusted HTTPS snapshot, or a mounted local directory, that serves the same layout:

- `keys/{epel,nodesource,gh-current}`
- `rpms/<name>-<version>-<release>.<arch>.rpm` (no epoch)

The snapshot must contain the exact signed additions for **stock → builder**, **stock → base** and **base → result**.

```bash
docker compose run --rm --build -T \
  -v /absolute/path/to/input-archive:/snapshot:ro \
  -e VWORKBENCH_INPUT_SOURCE=/snapshot release
```

Use an HTTPS URL for `VWORKBENCH_INPUT_SOURCE` if you host the snapshot instead.

Compose needs a local Unix-socket Docker daemon that can run `linux/amd64`, and the builder needs network access to the pinned upstream sources. For rootless Docker or a non-default socket, set `VWORKBENCH_DOCKER_SOCKET` to match your Docker context. Run this service only from a trusted checkout: access to the Docker socket gives it control of the daemon. The runtime and test services do not mount the socket.

### Build without Compose

With Python 3 on the host and a local input archive, invoke the runner directly. The output directory must not already exist.

```bash
# List the exact RPMs and keys to collect; Docker is not required.
bin/build-deploy-docker.sh --list-inputs

bin/build-deploy-docker.sh /path/to/input-archive /path/to/new-output-dir

# Check inputs and provisioning only:
bin/build-deploy-docker.sh --prepare-only /path/to/input-archive /path/to/new-check-dir
```

### Run output, timings and storage

A full run saves in the output directory:

- `run.log`
- the distributable `bundle/`
- `seal-review.json` and the sealed `deploy.versions.yaml`
- `container-id`, `image-id` and `image-name`

It verifies preflight, installed workflows and idempotent redeployment before tagging the local runtime image `vworkbench:almalinux-9.9`. Set `VWORKBENCH_IMAGE` for a different local tag; use the same value with Compose. The builder defaults to Docker's bridge network; set `VWORKBENCH_DOCKER_BUILD_NETWORK` for another network. The target stays networkless during testing.

The build and deploy containers need extra privileges for `unshare`. Use a trusted checkout and disposable test containers only. The runtime image omits the installer bundle and the test-only sudo rule. The script removes the builder and any failed target by default; set `VWORKBENCH_KEEP_FAILED=1` to save their IDs in `failed-containers` for inspection, and remove them when you finish debugging. A successful target remains available by the saved `container-id` until you remove it.

**Find the slowest steps.** The Compose run directory records RPM collection in `input-timing.json`. Under `build/`, `timings.tsv` records Docker phases from base-image verification through publication. `bundle/build-report.json` records per-step wall time and status for tool builds, Git fetches, smoke tests and packaging; failed payload builds leave their report directly under `build/`. `run.log` records the timed preflight, install, installed smoke suite and redeploy. To rank payload steps:

```bash
jq -r '.timings | to_entries | sort_by(.value.seconds) | reverse[] | [.value.seconds, .value.status, .key] | @tsv' bundle/build-report.json
```

Some timings overlap: Git fetches run in parallel, and parent steps include their children. Do not add the rows to estimate total runtime.

**Check storage before a full run.** The bundle is several GiB. The output directory and Docker's storage both need room: the target copies the bundle, stages and extracts it during replay, and Docker creates a runtime image afterwards. Peak usage depends on the storage driver; `vfs` makes full copies. Under WSL2, check free space on the Windows drive that holds the distro or Docker VHDX as well as what Linux reports. A full Windows drive can detach that virtual disk and stop the session even when `df -h /` looks fine. If a run is interrupted, keep the exported bundle and sealed lock. Without `image-id`, do not assume the local tag points at this run's release. Check `run.log` and the `builder-cid` / `target-cid` files; they record in-progress container IDs even if shutdown prevented the cleanup trap. Use the same Docker context or `DOCKER_HOST` as the original run to inspect them.

### Run the release

After a successful build, use the local image with the same Docker daemon. [`compose.yaml`](compose.yaml) runs it without the build/deploy privileges. The `workbench` service stays up for interactive use with ordinary Docker networking and no published ports. The `test` service runs the installed smoke suite with no network and exits with the test status. The entrypoint also accepts `shell` for a login Zsh, or a command to run directly.

```bash
# Start the workbench and open an interactive login shell.
docker compose up -d workbench
docker compose exec workbench zsh -il

# Or use a one-off shell and remove the container when it exits.
docker compose run --rm workbench shell

# Verify the baked release without a network, including Zsh startup and
# editing a file with the deployed Vim configuration.
docker compose run --rm test

# Stop and remove the Compose service. Changes inside are not retained.
docker compose down
```

Compose uses the local image rather than pulling a tag. It does not mount your home directory or import credentials. To keep personal files across recreations, mount a dedicated workspace that the container user (UID 1000) can write to. With rootless Docker or user-namespace remapping, that UID may map to a different host UID; check write access inside the container. Do not mount over `/home/workbench`, which contains the installed release. In scripts that consume command output, prefer `zsh -c` to interactive `zsh -ilc`.

If a deploy refuses an unmanaged dotfile, move that file aside before retrying; do not delete your existing home. If it reports an altered release tree, close programs using the release and move that **specific** release directory aside before replaying the trusted bundle. After an abrupt shutdown, a full deploy can leave a `.vworkbench-full-*` staging directory under `$HOME` or `$HOME/.local/share/vworkbench`. Once you have confirmed no deployment is running, remove only that interrupted run's staging directory if you need the space. Do not remove `current` or `releases`.

For a sealed install, oh-my-zsh completions and Powerlevel10k's compiled theme sources are cached under `${XDG_CACHE_HOME:-$HOME/.cache}/vworkbench`, not inside the release. Powerlevel10k does not auto-download a `gitstatus` binary at first login.

## Desktop extras

The core is headless. Terminal Vim/YCM, Pi, OCR and FFmpeg stay in core; no display server or desktop session is needed. Joplin CLI is optional and not installed by vWorkbench pending a sandboxed launcher. Joplin Desktop, interactive browsers, Calibre, Alacritty, graphical clipboard helpers and similar apps are separate optional extras.

Run only the step for the machine you use interactively:

| Target | Step after core | What you need |
| --- | --- | --- |
| Windows WSL2 | `./deploy.sh desktop-wsl2 PROFILE BUNDLE` | WSLg for Linux GUI apps, or Windows interop for native portable tools such as Win32yank |
| Native AlmaLinux | `./deploy.sh desktop-almalinux PROFILE BUNDLE` | A logged-in X11 or Wayland session, for example GNOME; X11 clipboard tools need X11 or XWayland |

Run either command without arguments to list its apps and sealed profiles. Add `--check` to verify a bundle without installing it. Desktop bundles are user-local and activate under `~/.local/share/vworkbench/desktop/{wsl2,almalinux}/current`, separately from core. They do not install a windowing system, enable Snap or Flatpak services, configure a system kiosk, modify Windows startup, or copy profiles. The Docker suite tests the separation and bundle validation, not visual behavior or a real desktop install.

Joplin CLI remains unmanaged until there is a sandboxed launcher with a dedicated profile and networking disabled by default. Existing installations, notes and sync settings are left untouched.

There are no sealed desktop profiles yet. To create one, build the chosen apps and their runtime dependencies from pinned inputs; put one executable launcher per app in `bin/` using the names in `desktop_extras.<target>.apps`; and produce `payload.tar` and `sbom.cdx.json`. Record a reviewed profile under `desktop_extras.<target>.releases` in `deploy.versions.yaml` with `components` (app name to exact version), `payload_sha256` and `sbom_sha256`. The SBOM must include the same app names and versions. Legacy network installers remain disabled; the desktop steps do not fall back to them.

## Repository layout

```mermaid
flowchart LR
    SHELL["deploy.sh"] --> SHIMS["bin/*.py<br/>thin launchers"]
    SHIMS --> PKG["vworkbench/<br/>Python package"]
    PKG --> BP["build_payload<br/>build, stage, smoke"]
    PKG --> DF["deploy_full<br/>spec, seal, deploy"]
    PKG --> DL["deploy_lock<br/>lock, checkout, capture"]
    PKG --> DD["deploy_desktop"]
    PKG --> CR["compose_docker_release"]
    PKG --> DR["docker_release_steps"]
    BP --> SHARED["files, bundle,<br/>target, timing"]
    DF --> SHARED
    DL --> SHARED
```

| Path | Purpose |
| --- | --- |
| [`deploy.sh`](deploy.sh) | Single entry point for building, sealing, deploying and maintenance commands. |
| [`deploy.versions.yaml`](deploy.versions.yaml) | The lock: pinned versions, commits, hashes, policies and sealed profiles. YAML, in JSON-compatible syntax, so system Python can read it without a YAML module. |
| [`bin/`](bin) | Shell helpers, and thin Python launchers that import the package. |
| [`vworkbench/`](vworkbench) | Implementation: `build_payload.py` (build and smoke tests), `deploy_full.py` (spec, seal, preflight, deploy), `deploy_lock.py` (lock, checkout, capture), `deploy_desktop.py`, `compose_docker_release.py`, `docker_release_steps.py`, plus `bundle.py`, `files.py`, `target.py` and `timing.py`. |
| [`tests/`](tests) | Regression suite, run by `python3 -B -m unittest discover -s tests -v`. |
| [`compose.yaml`](compose.yaml), [`docker/release/`](docker/release) | Compose services and the release build image. |
| [`locks/`](locks) | Docker input pins and the npm lockfiles used by `npm ci --ignore-scripts`. |
| [`notes/`](notes) | Reference notes and PDFs. |

The `bin/*.py` scripts are kept so existing commands and documentation keep working. They add the checkout to `sys.path` and call the package's `cli()`, which is where the error handling and exit codes live. New code belongs in `vworkbench/`.

## Daily use

### Shell shortcuts

- `<CTRL>-<R>`: Search previous commands with McFly.
- `z <directory>`: Jump to a frequently used directory.
- `l`: List files with type indicators (`ls -CF`).
- `delta <file1> <file2>`: Two-way diff.
- `<tab>`: Activate oh-my-zsh completion.
- `repos.sh`: Show branch names for all Git repositories.
- `vi`: Minimal Vim (`vim -u NONE`).
- `notes`: Launch an existing Joplin CLI at `~/bin/joplin`, if you installed it separately.
- `please`: Repeat the last command with `sudo`.
- `ports`: List listening sockets when `ss` or `netstat` is available; neither is required by the headless bundle.
- `tree`: Display a directory tree.
- `massren`: Rename many files through Vim.
- `board`, `issues`: List JIRA sprint issues or issues assigned to you.
- `bat <file>`: Syntax-highlighted `cat`.
- `gg <query>`, `so <query>`: Search Google or Stack Overflow in Firefox.
- `pstree`: Display the process tree.
- `<CTRL-X> <CTRL-E>`: Open the current command in an editor.
- `ai <query>`: Query the configured GenAI model and print the result. Needs credentials and network access.
- `todo`: List Important Todoist tasks.
- `colours`: Print the 256-colour palette.
- `externalip`: Show the external IP as JSON.
- `path`: Print `PATH`, one entry per line.
- `hq` / `backerupper`: SSH to my home server or backup host.

### Vim shortcuts

- `<TAB>`: Trigger completion.
- `,`: Leader key.
- `<LEFT>`: Toggle NERDTree.
- `<RIGHT>`: Toggle Tagbar.
- `<DOWN>`: Open the quickfix list.
- `<UP>`: Open the location list.
- `>>` / `<<`: Indent or outdent.
- `set mouse=a`: Enable mouse support.
- `K`: Show documentation for the word under the cursor.
- `gd`: Go to definition.
- `:G <git command>`: Run Git commands through vim-fugitive.
- `/`: Search across buffers.
- `u`: Move up a directory in NERDTree.
- `<F12>`: Toggle distraction-free mode.
- `:Format`: Format the buffer with the language server.
- `:Wordy<space><tab>`: Proofread with Wordy.
- `:LanguageToolCheck`: Grammar and spelling check.
- `gx`: Open the URL under the cursor.
- `%`: Jump to the matching bracket.
- `>i{`: Indent a block.
- `:map`: Show key mappings.
- `:term`: Open Vim's built-in terminal. For interactive work, prefer tmux.
- Modelines in a file set buffer-local options; see `:help modeline`.

Useful ex commands:

- `:'<,'>s/git clone/git submodule add/`: Replace `git clone` in a visual selection.
- `:'<,'>!sort`: Sort the selected lines.
- `:'<,'> norm i##`: Comment selected lines with `##`.
- `!ctags -R *`: Build a ctags index.
- `:%s/\s\+$//e`: Strip trailing whitespace.
- `:Prettier`: Run the Prettier formatter.

Spelling and grammar:

- `zg` / `zw`: Mark a word correct or incorrect.
- `zug` / `zuw`: Undo those marks.
- `z=` / `1z=`: Suggest a correction, or take the first suggestion.
- `.` / `:spellr`: Repeat the last replacement, or repeat it for every match.
- `<F12>`: Toggle Goyo.

Leader searches:

- `<leader> h`: Help.
- `<leader> w`: Wikipedia lookup.
- `<leader> b`: Git blame.
- `<leader> j`: JIRA issue lookup.
- `<leader> p`: Save the file as a Reddit post.
- `<leader> y`: Yank the whole buffer (Vim's register in the headless build).
- `<leader> l`: Run LanguageToolCheck.
- In visual mode, `<leader> g` and `<leader> s` search the selection on Google or Stack Overflow.

Folds, regex and file arguments:

- `zc`, `zm`, `zn`: Close a fold, close all folds, open all folds.
- In regex, `\v` enables "very magic" mode, `\1`–`\9` are capture groups, and `.\{-}` is a non-greedy match. See `:help ordinary-atom`.
- `:vimgrep /cat/ **/*.py`: Search a tree.
- `:e **/bla.py`, `:arg **/bla.py`: Open one file, or add many to the arglist.
- `:args`, `:argdo`: Show the arglist, or run a command on every entry.

See the [Vim cheatsheet](notes/VIMCHEATSHEET.md) for more.

### Clipboard

- `<Control-c>` / `<Control-v>`: Copy and paste in GNOME applications.
- `<Control-Shift-v>`: Paste in a GNOME terminal.
- **Headless tmux:** `Ctrl-a [` enters copy mode. Select with `v` and copy with `y`; `Ctrl-a v` pastes from tmux's own buffer. This works without a display.
- **Vim:** `y` yanks into a Vim register. `Ctrl-v` keeps block selection in a headless session; it pastes from the system clipboard only when a clipboard helper is available.
- `pbcopy` and `pbpaste` exist only when a supported clipboard command is installed.

### tmux

- `hack [directory]` opens the tmuxinator layout with Vim, an assistant pane and a development log pane. It defaults to the current directory and does not start a remote AI session or require a log file.
- Scroll in a pane with `Ctrl-a [` and then the arrow keys or Page Up/Page Down.
- Move between panes with the Vim movement keys.
- `<Control-a> r`: Reload the configuration.
- `<Control-a> -`: Split horizontally.
- `<Control-a> |`: Split vertically.
- `<Control-a> c`: New window.
- `<Control-a> <Control-LEFT/RIGHT/UP/DOWN>`: Resize a pane.
- `<Control-a> <SPACE>`: Cycle pane layouts.
- The stock `%` and `"` split bindings are disabled; use `Ctrl-a -` or `Ctrl-a |`.

### Git

- `git status`: Branch and pending changes.
- `git commit --amend`: Amend the last commit.
- `git rebase -i HEAD~2`: Interactive rebase.
- `git branch`: List branches.
- `git stash push` / `git stash pop`: Stash and restore changes.
- `git checkout -b <branch>`: Create and switch to a branch.
- `git pull origin main`: Pull and merge `main`.
- `git difftool` / `git mergetool`: Resolve differences and conflicts.
- `git checkout -- <file>`: Discard changes to a file.
- `git checkout <hash> -- <file>`: Restore a file from a commit.
- `blameline`: Line-by-line blame (a shell alias for `bin/git-better-blame.sh`).
- `git logline`: Compact commit summary (a Git alias in `.gitconfig`).

Fugitive:

- `:Git`: Interactive status. `a` stages, `d` unstages.
- `:Git commit`, `:Git push`, `:Git diff`: Commit, push, diff.
- `g?`: Help.
- `:q`: Close the status window.
- `:Git blame`: Blame view. `Enter` opens the commit diff; `C`, `A`, `D` resize.
- In conflict markers, `]c` and `[c` navigate, `d2o` and `d3o` resolve, and `:wq` saves.

See the [Git book](https://git-scm.com/book/en/v2) and my [Git workflow notes](notes/GITWORKFLOW.md).

### AI tools

- `aisesh`: Interactive Shell-GPT prompt with the default model.
- `ai '<prompt>'`: Ask the configured model a question.
- `pi`: Agentic coding in the terminal. Run `/login` to connect a provider and `/model` to select a model.
- `fabric`: Preset prompts for summarising and transforming text.

### Fabric and video

Set up Fabric once with `fabric -S`, providing provider keys and any API keys you need, such as YouTube.

Video summaries use `ffmpeg` and `yt-dlp`:

- The locked FFmpeg build has software codecs, native AAC, and NVIDIA NVENC/NVDEC. It has no hard dependency on NVIDIA drivers and does not bundle `ffplay`, FDK AAC or CUDA Toolkit filters.
- `ffmpeg-h264 INPUT [OUTPUT.mp4]` handles H.264/AAC with an NVENC probe and a CPU fallback, as described [above](#ffmpeg-ocr-and-completion).
- NVIDIA headers require driver 570 or newer. In Docker, pass the GPU through with the `video,compute,utility` driver capabilities. Normal builds and offline replays need neither a GPU nor NVIDIA libraries.

Example:

```bash
fabric-summarise-youtube-video.sh 'https://www.youtube.com/watch?v=...'
```

### Pi

- Run `pi` in a project, or run `hack [dir]` and type `pi` in the assistant pane. The pane does not start an agent automatically.
- In Pi, use `/login` and `/model` to connect a provider and choose a model.
- The full release includes a pinned Pi. Without the full release, follow the [Pi quickstart](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/quickstart.md) or use the standalone launcher at `~/.pi/agent/bin/pi`.
- To migrate an existing deployment, build and activate a new full release. Older sealed releases and existing user-installed tools, histories and credentials are not modified.

### Converting and grepping files

These helpers live in [`bin/`](bin) and do what their names suggest:

- `imageocr.sh` — OCR text from an image, on stdout.
- `convert-epub-to-pdf.sh`, `convert-mobi-to-pdf.sh`, `convert-pdf-to-text.sh`, `convert-text-to-markdown.sh` — format conversion.
- `fabric-clip-url-to-markdown.sh` — turn a clipped URL into Markdown.
- `fabric-summarise-youtube-video.sh`, `fabric-summarise-youtube-video-with-no-subtitles.sh` — video summaries.

Content searches:

- `grep-for-emailadds-in-file.sh <file>`
- `grep-for-ipadds-in-file.sh <file>`
- `grep-for-urls-in-file.sh <file>`

### Remote machines

- `hq`: SSH to my home server from the local network.
- `rhq`: SSH to the home server from a remote network.
- `deploy-remote.sh -i ~/.ssh/id_ed25519.pub <host> <alias>`: Install one public key on another host and create a login alias. It does not copy private keys or shell configuration. Without `-i`, it uses `~/.ssh/id_rsa.pub`.

## Reference

### Troubleshooting

- Disk I/O: `iostat`, `fio`, `dd`, `bonnie++`.
- CPU and memory: `htop`.
- Network throughput: `iperf3`.
- Listening sockets: `ports`, when `ss` or `netstat` is available.
- Firewall: `sudo ufw status`.

### Docker and Compose

- `docker ps` / `docker ps -a`: Running or all containers.
- `docker compose ps`, `docker compose up -d`, `docker compose down`: Service state.
- `docker compose logs -f <service>`: Follow logs.
- `docker compose run --rm <service> <command>`: One-off command in a service.
- `docker build .`: Build an image.
- `bin/delete-all-docker-content.sh`: Clean Docker content.

See the [Docker notes](notes/DOCKERNOTES.md) for more.

### Diff and patch

- Create: `diff -u <file1> <file2> > patch.diff`
- Apply: `patch -p1 < patch.diff`

### Python 3 tips

- Use `ipython` for a REPL.
- Drop into a debugger with `import ipdb; ipdb.set_trace()`.
- Embed IPython with `import IPython; IPython.embed()`.

### strace

- `strace <command>`: Trace system calls.
- `-f`: Follow child processes.

### Regular expressions

- For complex rewrites, Perl is often the shortest route:

  ```bash
  find . -name '*.html' -exec perl -i -pe 's/jpg\?/jpg/g' {} \;
  ```

- Test patterns at [regexr.com](https://regexr.com/).

### Package management (dnf)

- `sudo dnf install <package>` / `sudo dnf remove <package>`
- `sudo dnf search <package>`
- `sudo dnf install <rpm-file>`
- `rpm -ql <package>`: List a package's files.

### Profiling Vim

- `:profile start vim-profile.log`
- `:profile file *`
- `:profile func *`
- `:e <file>` to reproduce the problem.
- `:qa`, then read `vim-profile.log`.

### Further reading

- [Docker notes](notes/DOCKERNOTES.md)
- [Git workflow](notes/GITWORKFLOW.md)
- [Testing notes](notes/TESTING.md)
- [Writing tips](notes/WRITINGTIPS.md)
- Networking and debugging books:
  - [Let's Learn Tcpdump](notes/Lets%20Learn%20Tcpdump%20-%20Unknown.pdf)
  - [Linux Debugging Tools](notes/Linux%20Debugging%20Tools%20-%20Unknown.pdf)
  - [Networking ACK](notes/Networking%20Ack%20-%20Unknown.pdf)
  - [Spying Programs: Strace](notes/Spying%20Programs%20Strace%20-%20Unknown.pdf)
  - [Profiling, Tracing and Perf](notes/Profiling%20Tracing%20Perf%20-%20Unknown.pdf)
  - [So You Want To Be a Wizard](notes/So%20You%20Want%20To%20Be%20A%20Wizard%20-%20Unknown.pdf)
  - [Bite Size Linux](notes/Bite%20Size%20Linux%20-%20Unknown.pdf)
- [24-bit colour setup](https://gist.github.com/andersevenrud/015e61af2fd264371032763d4ed965b6)
- [fzf guide](https://andrew-quinn.me/fzf/)
- [JIRA CLI](https://github.com/ankitpokhrel/jira-cli)

Small utilities:

- Print a file: `lp <file>`; print from a pipe: `echo <text> | lp --`.
- System load: `htop`, `sudo iotop -ao`.
- Parallel commands: `echo <stream> | run-command-in-parellel.sh <command>`.
- 256-colour test: `bin/24-bit-color.sh`.

### Helper scripts

The checkout's [`bin/`](bin) directory also contains:

- `gg.sh`, `so.sh`, `re.sh`, `ai.sh`: Search Google, Stack Overflow, Reddit, or GenAI.
- `search-ebooks.sh`: Search EPUB books.
- `clean-git-checkout.sh`: Remove `.git` directories.
- `fix-whitespace-problems.sh`: Fix whitespace.
- `get-weather.sh`: Show the weather.
- `secure-home-dir-perms.sh`: Tighten home-directory permissions.
- `hq-read-epub.sh`: Read an EPUB.
- `delete-all-docker-content.sh`: Clean Docker content.
- `ai-files-purpose.sh`, `ai-dir-purpose.sh`: Guess the purpose of files or a directory.
- `repos.sh`: Show Git branches for all repositories.
- `git-better-blame.sh`: Line-by-line blame (`blameline`).

They are not installed into `~/bin`, and a deploy never replaces or links your personal `~/bin`. Call them from `~/.dotfiles/bin/`, or add that directory to your `PATH`.

## Modifying

Fork the repo and make it yours. The safest way to change the environment is to edit the lock and the package code, rebuild a bundle, and let the smoke tests and Docker replay tell you whether it still works.

- Build steps and smoke tests: [`vworkbench/build_payload.py`](vworkbench/build_payload.py).
- Sealing, preflight and deployment: [`vworkbench/deploy_full.py`](vworkbench/deploy_full.py).
- Lock handling and pinned checkouts: [`vworkbench/deploy_lock.py`](vworkbench/deploy_lock.py).
- Version and hash pins: [`deploy.versions.yaml`](deploy.versions.yaml).

Two rules keep the design honest: never seal partial artifacts, and never fetch unpinned versions during a deploy.
