# My Development Environment (Dotfiles)

Welcome to my customized development environment setup, crafted to enhance productivity and streamline workflows for software development. This setup is primarily tested on AlmaLinux (RHEL family). Compatibility with other platforms may require significant modifications.

![Workbench](workbench.jpg "Picture of a woodworker's workbench")

## Asciicinema Latest Demo

[![asciicast](https://asciinema.org/a/699666.svg)](https://asciinema.org/a/699666)

## Table of Contents

<!-- toc -->

  * [Overview](#overview)
  * [Maintenance](#maintenance)
  * [Why not Neovim?](#why-not-neovim)
  * [Configuration](#configuration)
  * [Features](#features)
    + [VIM Setup](#vim-setup)
    + [ZSH Configuration](#zsh-configuration)
  * [Installation and Updates](#installation-and-updates)
    + [Prerequisites](#prerequisites)
    + [Installation Steps](#installation-steps)
    + [Optional credentials](#optional-credentials)
    + [Python tools](#python-tools)
    + [Dependency lock](#dependency-lock)
      - [Sealing and replaying a full release](#sealing-and-replaying-a-full-release)
      - [Testing the full release](#testing-the-full-release)
      - [Build and run vWorkbench in Docker](#build-and-run-vworkbench-in-docker)
      - [Optional desktop extras (after the core deployment)](#optional-desktop-extras-after-the-core-deployment)
    + [What It Installs](#what-it-installs)
  * [Usage](#usage)
    + [Shell Shortcuts](#shell-shortcuts)
    + [VIM9 Shortcuts](#vim9-shortcuts)
  * [Clipboard Management](#clipboard-management)
  * [Command line GenAI Stuff](#command-line-genai-stuff)
  * [Fabric](#fabric)
  * [Aider](#aider)
  * [Productivity Shortcuts](#productivity-shortcuts)
    + [Tmux](#tmux)
      - [Preconfigured Tmuxinator 'Hack' session](#preconfigured-tmuxinator-hack-session)
      - [Tmux Shortcuts](#tmux-shortcuts)
    + [Tmux Pane Resize](#tmux-pane-resize)
  * [VIM Spellchecking and Grammar Checking](#vim-spellchecking-and-grammar-checking)
  * [VIM9 Leader Search Functions](#vim9-leader-search-functions)
    + [Visual Mode](#visual-mode)
  * [Git Fugitive Workflow](#git-fugitive-workflow)
  * [Git Fugitive Blame Window](#git-fugitive-blame-window)
  * [Git Fugitive Mergetool](#git-fugitive-mergetool)
  * [Massren - Mass rename](#massren---mass-rename)
  * [VIM's Inbuilt Terminal](#vims-inbuilt-terminal)
  * [VIM Modelines and Folds](#vim-modelines-and-folds)
  * [VIM Regex](#vim-regex)
  * [Wildcards for Searching and Editing](#wildcards-for-searching-and-editing)
  * [Processing Files with `:argdo`](#processing-files-with-argdo)
  * [Zai](#zai)
  * [Tagbar Plugin](#tagbar-plugin)
- [Additional Notes](#additional-notes)
  * [Tmux](#tmux-1)
  * [Git Tips](#git-tips)
  * [GNU Diff/Patch](#gnu-diffpatch)
  * [Python 3 Tips](#python-3-tips)
  * [Using Strace](#using-strace)
  * [Regular Expressions](#regular-expressions)
  * [Docker/Docker Compose](#dockerdocker-compose)
  * [Troubleshooting](#troubleshooting)
  * [Package Management (dnf)](#package-management-dnf)
  * [Profiling VIM for speed problems](#profiling-vim-for-speed-problems)
  * [Joplin CLI](#joplin-cli)
  * [JIRA Go Client](#jira-go-client)
  * [NIX Internals Books](#nix-internals-books)
  * [Printing](#printing)
  * [System load](#system-load)
  * [fzf](#fzf)
  * [GNU Parallel](#gnu-parallel)
  * [Format Conversion](#format-conversion)
  * [Common Grep Scripts](#common-grep-scripts)
  * [Remote Connection](#remote-connection)
  * [24-bit Colour](#24-bit-colour)
  * [External Scripts](#external-scripts)
  * [Modifying](#modifying)

<!-- tocstop -->

## Overview

This setup includes a variety of tools and configurations tailored for efficient development, such as a customized VIM setup, ZSH with Powerlevel10k, tmux, and the Alacritty terminal emulator. It integrates various productivity tools and shortcuts to optimize your workflow.

## Maintenance

At the moment, I'm using a 'rolling' release schedule, which means the many incompatibilities between different components of this setup are identified whenever I attempt to run the deploy script which updates the setup, and fixed and committed to trunk.

This means that when you check out this repository, there may be inconsistencies and bugs between the different components that are a result of the current versions of the components being separate to the ones I am currently using.

Development still rolls forward, but the full headless deployment now has a separate [build, seal, and replay workflow](#sealing-and-replaying-a-full-release). A checkout is not itself a release: reproducible deployment requires a reviewed sealed profile, its exact bundle, and a matching target baseline.

If you do end up using this setup, or basing your setup in any way on this setup, I would appreciate any pull-requests you can make in an effort to make the repository more stable and less buggy.

## Why not Neovim?

Although I previously had decided to stick with Vim, with Bram's death, and the continued impressive evolution of Neovim, some time in the future I intend to move everything across to Neovim. But not right now, as it is a lot of work.

## Configuration

- `~/.dotfiles` - is where the repo lives on your system
- `~/.dotfiles/SECRETS/` holds optional, gitignored credentials. Deployment does not ask for credentials, and opening a shell does not load them. See [Optional credentials](#optional-credentials).
- `~/.vimrc`, `~/.zshrc`, and `~/.zshenv` link to the corresponding configuration in the checkout after a full deploy.
- `~/.local/share/vworkbench/current` points to the sealed release, including its `bin/` launchers and Vim packages. Avoid modifying this tree in place.
- `~/.dotfiles/bin` contains checkout helper scripts. A full deploy does not replace or link your personal `~/bin` directory.
- `~/.dotfiles/README.md` - this is this file you are currently reading - the docs for this project.

There are many other dotfiles that are located in `~/.*` which you will find installed as part of the deploy, but the above are the main ones to be aware of.

## Features

### VIM Setup

![VIM Setup](https://i.imgur.com/K6fBzSH.png "VIM setup")

- **vim-airline**: Displays file issues, warnings, and errors.
- **NERDTree**: Visualizes git status with symbols for modified, staged, untracked, and more.

### ZSH Configuration

![ZSH Setup](https://i.imgur.com/oZmTLND.png "My zsh setup")

- **oh-my-zsh with Powerlevel10k**: Provides fast auto-completion and displays Git repo status. More details at [Powerlevel10k](https://github.com/romkatv/powerlevel10k).

## Installation and Updates

### Prerequisites

- **Git** to obtain the checkout. Configure GitHub SSH authentication only if you use the SSH clone URL.
- **A UTF-8 locale** for terminal work. The supplied shell respects your existing locale; `C.UTF-8` works on the minimal AlmaLinux container. `en_GB.UTF-8` is optional.

### Installation Steps

1. Clone the repository: `git clone https://github.com/wordswords/vWorkbench.git ~/.dotfiles`
2. On a prepared AlmaLinux x86-64 host, run `./deploy.sh` as your normal user to build and deploy on the first run and reuse the saved payload on later runs. For a separately sealed release, use `./deploy.sh --check PROFILE BUNDLE` and `./deploy.sh full PROFILE BUNDLE`. If you don't have a prepared AlmaLinux host, see the [Docker build](#build-and-run-vworkbench-in-docker) or the individual locked installers below. `./deploy.sh --check` without a profile reports the legacy installers that are still disabled.
3. Set your Git identity with `git config --global user.name 'Your Name'` and `git config --global user.email 'you@example.com'` if you haven't already. Configure credentials only for the features you use.

### Optional credentials

Run `~/.dotfiles/bin/setup-secrets-dir.sh openai` for Shell-GPT (`ai`, `aisesh`), or use `deepseek` for the Aider shell alias. Input is hidden; each credential is stored as a plain-text file readable only by your account (mode `0600` in a `0700` directory). An API key already set in the command's environment takes precedence. Without a stored credential, the application can use its own login or configuration.

For commands that need explicit access, run `~/.dotfiles/bin/with-vworkbench-secret.sh FEATURE COMMAND [ARG ...]`, for example `~/.dotfiles/bin/with-vworkbench-secret.sh openai vim` if you want Vim and its plugins to receive `OPENAI_API_KEY`. The same helper supports `borg` (`BORG_PASSPHRASE`) and `mozilla-vpn` (`MOZ_TOKEN`). Set up Joplin sync and Fabric credentials in those applications; deployment does not import a Joplin account or overwrite its sync settings.

If upgrading, old `SECRETS/*.sh` files and `openaiapirc` are left in place but no longer loaded. Re-enter only the credentials you still need. Review any old `SECRETS_TEMPLATE_PROC` or `.SECRETS_BACKUP` directories, and rotate any credentials that were exposed in terminal logs or committed.

### Python tools

The sealed release ships private Python runtimes and isolated dependencies for asciinema, Shell-GPT, Vint, epy, yt-dlp and Aider. The linked Zsh configuration puts `~/.local/share/vworkbench/current/bin` on `PATH` even for non-interactive Zsh. In other shells add it explicitly, for example `export PATH="$HOME/.local/share/vworkbench/current/bin:$PATH"`. No activation is needed, and vWorkbench does not replace the shell's `python` or `pip` commands.

The full headless release includes the `imageocr` launcher, its Python dependencies, and a locked Tesseract RPM in the Docker result. A separate OCR install outside the full release still needs native Tesseract. Zai uses packages matching Vim's embedded Python. The headless bundle includes Playwright alongside Aider and its pinned Chromium artifacts; that is separate from an interactive browser or an optional Zai browser setup.

The headless release bundles YouCompleteMe's identifier completion and Jedi-based Python completion. It builds the native `ycm_core` against the pinned private CPython 3.12 runtime and launches ycmd through the relocatable `ycm-python` command. It does not modify system Python, `/usr/local`, or linker configuration. The optional clangd, C#, TypeScript, Rust, and Java backends are not bundled or fetched by core deployment. To build just the private interpreter once its native prerequisites are present, run `bin/compile-python-almalinux.sh`.

Run `./deploy.sh python-tools` to install the locked Python CLI tools on Linux x86-64. It requires the exact Python version listed under `cpython` in the lock. Install that interpreter separately or build it using `bin/compile-python-almalinux.sh` after provisioning the native build prerequisites. The Python Playwright package is locked, but automatic browser provisioning is blocked until the browser builds and OS packages are locked. Old tool environments, including `~/aider-venv`, are left untouched.

### Dependency lock

[`deploy.versions.yaml`](deploy.versions.yaml) is YAML written in JSON-compatible syntax so it can be read by the system Python without first installing a YAML module. It contains Git commit IDs, release versions, hash-locked Python dependency trees, and an inventory of blocked installers. Full releases use the offline bundle workflow below. The legacy installers are still disabled: their package manager and bootstrap calls can resolve unpinned versions. A version observed on one machine is not a lock for an install transaction on another.

- `./deploy.sh git-group vim`, `git-group zsh`, `git-group tmux`, and `git-group utilities` fetch detached checkouts at the recorded commits. They do not run upstream bootstrap scripts or replace mismatched existing checkouts. Vim loads its locked plugins as native packages; Vundle and TPM no longer install plugins on demand.
- `./deploy.sh python-tools` installs only the versions and wheel hashes recorded in the lock. The uv bootstrap, CPython source, and the standalone AWS CLI, Delta, Hugo, and shfmt installers also verify the locked release artifact’s SHA-256. `bin/install-zai.sh` selects the profile matching Vim’s embedded Python (CPython 3.9 or 3.12); OCR has a separate locked profile.
- `./deploy.sh capture > /tmp/vworkbench-versions.yaml` records commits from matching local checkouts. `--remote` resolves still-missing commits from remote HEAD and labels them as such. `--host` adds installed-package observations for review, not permission to install. Add `--write` only to deliberately replace the lock after reviewing the candidate.
- To update a Python profile, edit its `roots` in the lock, then run `./deploy.sh resolve-python PROFILE /absolute/path/to/python` to produce a candidate YAML. Review it before rerunning with `--write`. Deployment itself never refreshes the lock or pulls the project checkout.

#### Sealing and replaying a full release

The full-release runner targets AlmaLinux x86-64. **Build** assembles and tests the user-local software. **Seal** records exactly which bundle bytes and target states were reviewed. **Deploy** verifies and replays that record without resolving new dependency versions. A full headless rollout has been tested in Docker, but this checkout does not ship the tested bundle or a prepopulated full profile. The historical `almalinux-9.9-x86_64-observed` workstation inventory is not a Docker base or an installable release.

**Local default (`./deploy.sh` or `./deploy.sh auto`).** The first run uses the current host inventory as both base and result, so it does not install or update system packages. Before starting a build, it checks the OS and architecture, verifies that build tools are on the system path, and checks the installed build and runtime RPMs against the lock, including exact versions and architectures where pinned. It reports missing or mismatched prerequisites without creating a bundle or installing anything. The build needs network access for pinned inputs and must pass offline smoke tests. The command writes the bundle to `~/.local/share/vworkbench/bundle` and saves its seal separately as `~/.local/share/vworkbench/local-deployment.json`, without changing `deploy.versions.yaml`. Later runs verify and deploy that bundle without building or fetching anything. A changed host, invalid seal, or partial build is an error, not a trigger to rebuild. To deliberately rebuild, move the bundle and its local seal (if present) aside before retrying. For a release with a separate target inventory or RPM transaction, use the explicit workflow below.

| Term | Meaning |
| --- | --- |
| **Base / result** | Exact target inventories before and after the RPM transaction: OS ID, version and architecture; RPM name, epoch, version, release and architecture (NEVRA); Snap versions and revisions; and system Flatpak app/runtime refs and commits. Build-only dependencies belong on the builder, not automatically in the target result. |
| **Staging tree** | The directory of user-local install outputs before activation, not a separate server or a copy of the build container. It can live entirely inside the builder container. Launchers in `bin/`, private runtimes, Vim packages, Oh My Zsh and tmux assets must work after relocation. |
| **`payload.tar`** | The relocatable staging tree packaged as an archive. It is not a Docker image, a root-filesystem snapshot, or the entire list of changes a deploy makes. System RPMs and links to repository dotfiles are handled separately. |
| **`sbom.cdx.json`** | A CycloneDX software bill of materials: a machine-readable inventory of the shipped output, including applicable transitive Python, npm, Ruby and Go packages, native components and browser artifacts. The tested bundle also inventoried the shipped RPMs. An SBOM is not a vulnerability scan. |
| **`deployment.json`** | Build-time specification naming the base and result, each component's actual relative path and version or commit (its *receipt*), and the relative paths of the payload, SBOM and signed RPMs. |
| **Sealed profile** | Record in `deploy.versions.yaml` under `full_deployments.PROFILE`. It binds the base and result, receipts, SBOM inventory, SHA-256 of the payload and SBOM, and each RPM's NEVRA and SHA-256. The target reads this record, not the build-time specification. |

```mermaid
flowchart LR
    Pins["Dependency lock and full policy"] --> Build["Build and stage user-local output"]
    Build --> Smoke["Relocate and smoke-test without network"]
    Smoke -->|Pass| Output["Payload, SBOM and specification"]
    Smoke -->|Fail| Partial["Partial output and build report; do not seal"]
    Base["Captured base and expected result"] --> RPMs["Exact signed RPM additions"]
    Base --> Seal["Review and seal"]
    RPMs --> Seal
    Output --> Seal
    Seal --> Lock["Sealed profile in deploy.versions.yaml"]
    Lock --> Target["Matching target: preflight, then deploy"]
    Output --> Target
    RPMs --> Target
```

**1. Prepare and capture the target states.** Start with a pinned AlmaLinux image. Provision the deployment prerequisites and trusted RPM signing keys in the target base before capturing it. Use a disposable copy to plan and test the exact runtime RPM transaction and capture the result. Keep both named inventories in the release checkout; capture them from the corresponding target images, not from the build image with its compilers installed.

```bash
# Run in the prepared base and in the disposable expected-result target, respectively.
./deploy.sh capture-base --name "$BASE" --write
./deploy.sh capture-base --name "$RESULT" --write
```

Use `./deploy.sh capture-base` with no arguments to print an inventory without updating the lock. Snap and Flatpak state must be identical in base and result: deployment neither installs nor refreshes them. The headless Docker profile locks both inventories as empty. RPM acquisition is build/release work: `./deploy.sh stage-rpms "$BASE" "$RESULT" "$BUNDLE"` asks DNF for only the exact recorded additions, verifies identities and signatures, and prints the RPM path list. It does not resolve dependencies on your behalf. If an exact RPM is no longer in the enabled repositories, recover it from a trusted snapshot or archive; do not substitute a newer build.

**2. Build and assemble the bundle.** In a disposable, unprivileged builder on the matching platform, provision the locked build tools and runtime libraries, then use a fresh bundle directory. `BASE`, `RESULT` and `PROFILE` in these examples are lock-entry names; `BUNDLE` should be an absolute path available inside the container.

```bash
./deploy.sh build-payload "$BUNDLE" "$BASE" "$RESULT"
```

[`bin/build-payload.py`](bin/build-payload.py) uses pinned inputs, an isolated build home and hash-checked dependencies. Before packaging it moves the tree and runs smoke checks from the new location. The builder produces `payload.tar`, `sbom.cdx.json`, `deployment.json` and `build-report.json`. If it finishes with missing requirements or failed checks, it exits with status 2 and emits `.partial` artifacts instead. Read `build-report.json` for missing components, commands and directories, failures and successful offline checks. Do not rename partial output to force a seal. A manual assembler can use `./deploy.sh full-spec "$BASE" "$RESULT"` as a template, but must replace the placeholder receipts with actual paths and supply an equivalent payload and SBOM.

On success, the builder prints the digest-pinned Docker base image and the versioned bare-metal DVD ISO URL and SHA-256. The bundle's `deployment.json` records both under `target_media`, including the Docker platform, platform manifest digest and image config ID. The seal preserves that record, whether it is saved in `local-deployment.json` or under a named release profile. New builds require pins for the target's exact OS version and architecture. The image and ISO are starting points: neither a stock container nor a fresh bare-metal install is enough on its own. Provision the exact sealed base or result inventory before deployment.

The builder does not plan the target RPM transaction. Put the reviewed RPMs under `BUNDLE/rpms/`, add their relative paths to `deployment.json`'s `rpms` array, and inventory them in the SBOM. In the tested assembly, every RPM entry had its own `bom-ref`, bundle path, NEVRA and SHA-256. Keep `.build-work/`, `staged/`, caches and credentials out of the distributed bundle. Preserve the build report separately as release evidence.

**3. Seal and review.** Preview the candidate without modifying the lock, review it, then persist it using the same bundle bytes:

```bash
./deploy.sh seal-full "$PROFILE" "$BUNDLE" > seal-review.json
./deploy.sh seal-full "$PROFILE" "$BUNDLE" --write
```

[`bin/deploy-full.py`](bin/deploy-full.py) checks receipts against `full_policy` and the declared versions/commits, validates archive paths, links, required executables and directories, and verifies RPM identities and trusted signatures. It rejects an SBOM marked partial, records the software inventory, and hashes the artifacts. Compare the persisted profile with the preview. Deliver the bundle with the corresponding trusted checkout, including the updated `deploy.versions.yaml`. The seal is a hash-bound manifest, **not a digital signature on the whole release**. It detects modified bytes relative to a trusted lock; it does not authenticate a replaced lock, prove a builder's version claims, or make the upstream artifacts safe by itself. Any artifact change requires review, resealing and retesting.

**4. Preflight and deploy as the user who will run vWorkbench.** On the matching target, use the trusted checkout (normally `~/.dotfiles`). Ensure the user can write to their home and has authorized `sudo`, `unshare` and RPM tooling for the system package transaction. Allow disk space for the bundle, a temporary copy and the extracted tree. Do not run `full` as root.

```bash
./deploy.sh --check "$PROFILE" "$BUNDLE"
./deploy.sh full "$PROFILE" "$BUNDLE"
```

```mermaid
flowchart TD
    Start["Read sealed profile and capture target state"] --> Verify["Require locked base or result; check destinations, hashes, RPM signatures, SBOM and archive"]
    Verify --> Mode{"Preflight only?"}
    Mode -->|Yes| Done["Report verification; no installation or activation"]
    Mode -->|No| Which{"Target already matches result?"}
    Which -->|No| RPM["Test, then install local RPMs in a network namespace"]
    Which -->|Yes| Inventory["Verify exact result inventory"]
    RPM --> Inventory
    Inventory --> Release["Place or verify versioned release directory"]
    Release --> Activate["Atomically switch current and create managed links"]
```

Preflight uses temporary files to validate the release; it does not install packages or create managed links. If the same release already exists, it also checks the installed tree for drift before any RPM transaction. `full` repeats those checks. If the target is at the base, it runs `rpm --upgrade --replacepkgs` first with `--test`, then for real, using only the sealed files through `sudo unshare --net`. There is no DNF or language registry resolution during deploy. A target matching neither inventory, a changed bundle, or an unmanaged destination causes a refusal. Activation uses `~/.local/share/vworkbench/releases/<record-hash>` and an atomic replacement of the `current` symlink. Repository dotfiles are linked separately. A rerun on the result skips the RPM transaction and verifies and reuses the identical release tree. The deployment is **not** a single atomic system transaction: RPM changes are not rolled back if a later check or activation fails.

#### Testing the full release

There are three different kinds of checks. A passing fixture test or a successful payload build does not replace a full target replay.

| Layer | How to run it and what it proves |
| --- | --- |
| **Repository regression tests** | Run `python3 -B -m unittest discover -s tests -v` from the checkout. [`tests/`](tests/) covers locked acquisition, payload and archive rules, fixture replay, RPM command construction, drift and tampering rejection, desktop separation, and clean-home Zsh, Aider and tmux behavior. The Docker-only test is skipped outside Docker; shell-specific tests skip if their tools are missing. These tests do not install a real release. |
| **Build and seal checks** | Run the complete `build-payload` gate in a network-enabled builder to acquire pinned inputs. Its smoke tests use a relocated tree, a temporary home and an isolated network namespace (or an already networkless Docker container). Require `complete: true` and no failures. Separately reconcile the persisted seal with the review output, rehash the payload and SBOM, verify the RPM signatures, and match the RPM paths, identities and hashes against the result-minus-base delta and the SBOM. |
| **Real Docker replay** | Start two fresh containers from the same prepared base, copy in the same sealed checkout and bundle, and run the checks below as a non-root deployment user. This is the end-to-end test of the real artifacts and RPM transaction, not a fixture. |

```mermaid
flowchart LR
    Reviewed["Reviewed seal and identical bundle"] --> Online["Fresh prepared base with working HTTPS"]
    Reviewed --> Offline["Fresh prepared base with --network none"]
    Online --> Gate["On each target: preflight, deploy, smoke-test, redeploy"]
    Offline --> Gate
    Gate --> Compare["Same release and unchanged inventory after redeploy"]
    Compare --> Tamper["Offline target: modify SBOM, require rejection and no state change"]
```

To repeat the Docker gate:

1. Prepare the target image and record its stock image digest and bootstrap inputs. The completed run started from `docker.io/library/almalinux@sha256:02df05719ef287ebd0df0a1eedb9172a00bd70703aed7b25660e426b8e0d6047` (AlmaLinux 9.9 x86-64). The actual replay base was that image **plus** the reviewed bootstrap prerequisites, trusted signing keys and the non-root `workbench` test account. The raw stock image does not match the prepared-base inventory. Use disposable containers, not a workstation, and ensure the test environment permits the required `unshare` calls.
2. Verify HTTPS from the online container and verify that only loopback is present in the offline container. On both, capture the inventory before and after `./deploy.sh --check`; require identical inventories and no release pointer or managed Vim config link. Deploy with `./deploy.sh full` and compare the resulting inventory with the sealed result.
3. Run workflows against **the activated release**, not the builder's `PATH`: FFmpeg media processing, Erlang and Elixir, the Alan Moore Fortune database, Vim/YCM Python completion, OCR of a generated image, and Playwright with both Chromium and the headless shell. The browser workflow uses a local test page and writes a PNG; it does not depend on a live site. Check that Joplin and the desktop release are absent.
4. Run `full` again on each target. Require the same `current` symlink, exactly one release directory, and the same package inventory. Verify that the online target still has working HTTPS.
5. On the offline target, back up the SBOM, append a byte without changing the lock, then attempt another deploy. Require a SHA-256 mismatch, the same `current` target and the same package inventory. Restore the original SBOM even if the test fails.

**Recorded result:** profile `almalinux-9.9-x86_64-docker` passed on both network modes. The seal covered 78 payload component receipts, 155 signed RPMs and 661 unique SBOM entries. Both targets passed all installed workflow checks and idempotent redeployment; the offline target rejected the modified SBOM without changing its active release or inventory. This validates headless AlmaLinux 9.9 x86-64 with empty Snap and Flatpak inventories, not nonempty Snap/Flatpak configurations, Joplin, other distributions or graphical behavior.

That two-target run used session-local scripts. The checked-in [Docker runner](#build-and-run-vworkbench-in-docker) now automates a fresh build and the offline replay; it does not repeat the historical online replay or SBOM tamper test. If the original test host still has the workspace, the four logs below show the independent seal check, online and offline replays, and tamper test:

```bash
tail -n 20 /tmp/vworkbench-net.kmC5KJS3/{full-seal-verify,full-deploy-online,full-deploy-offline,full-tamper}.log
```

#### Build and run vWorkbench in Docker

[`bin/build-deploy-docker.sh`](bin/build-deploy-docker.sh) runs the headless build on a network-enabled builder and deploys the same sealed bundle as a non-root user to a fresh, networkless target. Both start from the AlmaLinux **9.9 `linux/amd64`** image pinned by registry index digest, platform manifest digest, and config ID under `docker.almalinux-9.9-x86_64` in [`deploy.versions.yaml`](deploy.versions.yaml). The builder and target have distinct RPM inventories; the [Docker input lock](locks/docker/almalinux-9.9-x86_64.json) records the stock, builder, base and result inventories, the signing-key hashes, and the bootstrap and runtime RPM hashes. The script does not modify the host checkout's lock.

**Build with Compose.** From this checkout, run the `release` service. No RPM archive, arguments to the service, or environment setup are needed with the default local Docker socket:

```bash
docker compose run --rm --build -T release
```

The service assembles a complete input snapshot in a temporary directory by downloading the exact RPMs listed in the [source manifest](locks/docker/almalinux-9.9-x86_64-sources.json) and copying the checked-in public signing keys. It checks the recorded hashes before invoking the release runner, which verifies RPM identities and signatures. Temporary inputs are removed; logs and sealed artifacts stay under `./.docker-release/run-*/build` (override the parent with `VWORKBENCH_RELEASE_DIR`). The image is tagged on the same Docker daemon. Add `--prepare-only` after `release` to check the inputs and provision the base and builder without building the payload.

If an upstream moves an exact RPM, the service stops rather than substituting a newer one. You can set `VWORKBENCH_INPUT_SOURCE` to a trusted HTTPS snapshot serving `keys/{epel,nodesource,gh-current}` and `rpms/<name>-<version>-<release>.<arch>.rpm` (no epoch), or use a saved local archive:

```bash
docker compose run --rm --build -T \
  -v /absolute/path/to/input-archive:/snapshot:ro \
  -e VWORKBENCH_INPUT_SOURCE=/snapshot release
```

The snapshot must contain the exact signed RPM additions for **stock → builder**, **stock → base**, and **base → result**. Compose needs a local Unix-socket Docker daemon that can run `linux/amd64`, and the builder needs network access to the pinned upstream sources. If the daemon uses a different socket (e.g. rootless Docker), set `VWORKBENCH_DOCKER_SOCKET` to match the Docker context you're using. Only run this build service from a trusted checkout: access to the Docker socket gives it control over that daemon. The runtime and test services do not mount the socket.

**Build without Compose.** If you have Python 3 on the host and a local archive, invoke the runner directly. The output directory must not already exist.

```bash
# List the exact RPMs and keys to collect; this does not require Docker.
bin/build-deploy-docker.sh --list-inputs
bin/build-deploy-docker.sh /path/to/input-archive /path/to/new-output-dir
# For an input/provisioning check only:
bin/build-deploy-docker.sh --prepare-only /path/to/input-archive /path/to/new-check-dir
```

**Check storage before a full run.** The bundle is several GiB. The output directory and Docker’s storage both need room: the target copies the bundle, stages and extracts it during replay, and Docker creates a runtime image afterward. The peak varies by storage driver; `vfs` makes full copies. On WSL 2, check the free space on the Windows drive that holds the distro or Docker VHDX as well as the space Linux reports. A full Windows drive can detach that virtual disk and stop the entire session even if `df -h /` reports ample free space. Free space or move Docker/WSL storage to a larger drive before retrying. If a run was interrupted, keep the exported bundle and sealed lock; without `image-id`, don't assume the local tag points to this run's release. Check `run.log` and the `builder-cid` / `target-cid` files in the output directory. These record the in-progress container IDs even if shutdown prevented the cleanup trap from running. Use the same Docker context or `DOCKER_HOST` as the original run to inspect them. To reclaim space, remove only containers you've confirmed belong to the interrupted run and no longer need.

The full run saves `run.log`, the distributable `bundle/`, `seal-review.json`, the sealed `deploy.versions.yaml`, `container-id`, `image-id` and `image-name` in the output directory. It verifies preflight, installed workflows and idempotent redeployment before tagging the local runtime image `vworkbench:almalinux-9.9`. Set `VWORKBENCH_IMAGE` for a different local tag (use the same value with Compose). The builder defaults to Docker's bridge network; set `VWORKBENCH_DOCKER_BUILD_NETWORK` to a different Docker network if needed. The target remains networkless during testing. The build/deploy containers use extra privileges for `unshare`; use a trusted checkout and disposable test containers only. The runtime image omits the installer bundle and the test-only sudo rule. The script removes the builder and any failed target by default; set `VWORKBENCH_KEEP_FAILED=1` to save their IDs in `failed-containers` for inspection. These retained containers should be removed when you finish debugging. A successful target remains available by the saved `container-id` until you remove it.

Once the local image exists, run the Compose commands below from the checkout, using the same Docker daemon that built the image. [`compose.yaml`](compose.yaml) runs it without the build/deploy privileges. The `workbench` service stays up for interactive use, with ordinary Docker networking and no published ports. The `test` service runs the installed smoke suite with no network and exits with the test status. The runtime entrypoint also accepts `shell` for a login Zsh or a command to run directly.

```bash
# Start the workbench and open an interactive login shell.
docker compose up -d workbench
docker compose exec workbench zsh -il

# Or open a one-off workbench shell and remove the container when it exits.
docker compose run --rm workbench shell

# Verify the baked release and run installed workflows without a network.
# This includes normal Zsh startup and editing a file with the deployed Vim config.
docker compose run --rm test

# Stop and remove the Compose service (changes inside its container are not retained).
docker compose down
```

Compose uses the local image rather than pulling a tag. It does not mount your home or import credentials. To keep personal files across recreations, explicitly mount a dedicated workspace the container user (UID 1000) can write to. With rootless Docker or user-namespace remapping, that UID may map to a different host UID; check write access inside the container. Don't mount over `/home/workbench`, which contains the installed release. Use `zsh -c` rather than interactive `zsh -ilc` for scripts consuming command output.

If a deploy refuses an unmanaged dotfile, save or move that file explicitly before retrying; do not delete your existing home. If it reports an altered release tree, close programs using that release and move that **specific** release directory aside before replaying the trusted bundle. After an abrupt shutdown, a full deploy can also leave a `.vworkbench-full-*` staging directory directly under `$HOME` or `$HOME/.local/share/vworkbench`. Once you've verified that no deployment is running, remove only the staging directory left by the interrupted run before retrying if you need the space. Do not remove `current` or `releases` for this cleanup. For a sealed install, Oh My Zsh completions and Powerlevel10k's compiled theme sources are cached under `${XDG_CACHE_HOME:-$HOME/.cache}/vworkbench`, not inside the release. Powerlevel10k does not auto-download a `gitstatus` binary on first login.

#### Optional desktop extras (after the core deployment)

The core is headless. Terminal Vim/YCM, Aider's headless Playwright browser, OCR, and FFmpeg stay in core. Headless Chromium still links to RPM libraries such as NSPR, NSS, X11 client libraries, and GBM. The locked result must include those libraries and their dependencies; it does not need a display server or desktop session. Joplin CLI is optional and not installed by vWorkbench pending a sandboxed launcher. Joplin Desktop, interactive browsers, Calibre, Alacritty, graphical clipboard helpers, and other desktop apps are separate optional extras. Run only the step for the machine you will use interactively:

| Target | Step after core | Visual test environment |
| --- | --- | --- |
| Windows WSL2 | `./deploy.sh desktop-wsl2 PROFILE BUNDLE` | WSLg for Linux GUI apps, or Windows interop for native portable tools such as Win32yank |
| Native AlmaLinux | `./deploy.sh desktop-almalinux PROFILE BUNDLE` | A logged-in X11 or Wayland session (for example GNOME); X11 clipboard tools need X11 or XWayland |

Run either command without arguments to list its apps and locked profiles. Add `--check` to verify a bundle without installing it. Desktop bundles are user-local: they activate under `~/.local/share/vworkbench/desktop/{wsl2,almalinux}/current`, separately from core. They do not install a windowing system, enable Snap/Flatpak services, configure a system kiosk, modify Windows startup, or copy profiles. The Docker suite tests the separation and bundle validation, not visual behavior or a real desktop install.

There are no sealed desktop profiles yet. To create one, build the chosen apps and their runtime dependencies from pinned inputs; put one executable launcher per app in `bin/` using the names in `desktop_extras.<target>.apps`, and produce `payload.tar` and `sbom.cdx.json`. Record a reviewed profile under `desktop_extras.<target>.releases` in `deploy.versions.yaml` with `components` (app name to exact version), `payload_sha256`, and `sbom_sha256`. The SBOM must include the same app names and versions. Legacy network installers remain disabled; the desktop steps do not fall back to them.

### What It Installs

The following describes the full workbench; the exact release contents are defined by the sealed profile.

- Customized VIM9 with numerous plugins, including Zai.
- Oh My Zsh with Powerlevel10k. Compose opens a login Zsh; deploying to a host does not change the account's login shell.
- Joplin CLI is optional and not bundled; existing installations and profiles are left alone.
- Optional applications like the Golang JIRA CLI.
- Elixir development environment. The headless payload builds Erlang/OTP from locked source and pairs it with the hash-locked upstream Elixir release for that OTP ABI. The relocatable `elixir`, `elixirc`, `iex`, and `mix` commands use the bundled Erlang, not a system installation. Hex packages are not installed by the payload.
- Aider with DeepSeek for AI assistance.
- Fortune with only the Alan Moore quotes from the checked-in `moore.txt.tgz`. The headless payload does not ship the upstream standard fortunes or Codeless Code collection.

Note: Customization may be required for full functionality. Consider using a Docker container or VM for testing.

## Usage

### Shell Shortcuts

- `<CTRL>-<R>`: Search previous commands with McFly.
- `z <directory>`: Change to a directory without typing `cd`.
- `l`: List files with type indicators (`ls -CF`).
- `delta <file1> <file2>`: Two-way diff interface.
- `<tab>`: Activate oh-my-zsh autocomplete.
- `repos.sh`: Check branch names of all git repositories.
- `vi`: Load minimal VIM config (`vim -u NONE`).
- `notes`: Launch an existing Joplin CLI at `~/bin/joplin`, if you installed it separately.
- `please`: Repeat last command with `sudo`.
- `ports`: List listening sockets if `ss` or `netstat` is installed; neither is required by the headless bundle.
- `tree`: Display directory tree.
- `board`: List active JIRA sprint issues.
- `issues`: List JIRA issues assigned to you.
- `bat <file>`: Syntax-highlighted `cat`.
- `gg <query>`: Google search in Firefox.
- `so <query>`: Stack Overflow search in Firefox.
- `pstree`: Display process tree.
- `<CTRL-X> <CTRL-E>`: Open text editor in shell.
- `ai <query>`: Query the configured GenAI model and print the result. Requires configured credentials and network access.
- `todo`: List your "Important" Todoist tasks (`tod list view --project Important`).

### VIM9 Shortcuts

- `<TAB>`: Activate autocomplete plugins.
- `,`: Leader key for shortcuts.
- `<LEFT>`: Toggle NERDTree.
- `<RIGHT>`: Toggle Tagbar.
- `<DOWN>`: Open Quickfix list.
- `<UP>`: Open Location list.
- `>>`/`<<`: Adjust indentation.
- `set mouse=a`: Enable mouse support.
- `K`: View documentation for current term.
- `gd`: Go to definition.
- `:G <git command>`: Run git commands via vim-fugitive.
- `/`: Search across buffers.
- `u`: Move up a directory in NERDTree.
- `<F12>`: Toggle distraction-free mode.
- `:Format`: Format buffer with coc language server.
- `:Wordy<space><tab>`: Use Wordy proofreading tool.
- `:LanguageToolCheck`: Grammar and spelling check.
- `:<','>s/git clone/git submodule add/`: Replace `git clone` with `git submodule add`.
- `:'<,'>!sort`: Sort visual block lines.
- `:'<,'> norm i##`: Comment lines with `##`.
- `!ctags -R *`: Generate ctags index.
- `gx`: Open URL under cursor.
- `:%s/\s\+$//e`: Remove trailing whitespace.
- `:Prettier`: Run Prettier formatter.
- `%`: Skip to next code bracket.
- `>i{`: Indent code block.
- `:map`: Show key mappings.

For more details, see the [VIM Cheatsheet](https://github.com/wordswords/vWorkbench/blob/master/notes/VIMCHEATSHEET.md).

## Clipboard Management

- `<Control-c>`: Copy in Gnome applications.
- `<Control-v>`: Paste in Gnome applications.
- `<Control-Shift-v>`: Paste in Gnome terminal.
- **Headless tmux:** `Ctrl-a [` enters copy mode. Use `v` to select and `y` to copy; `Ctrl-a v` pastes from tmux's own buffer. This works without a display.
- **Vim:** `y` yanks into a Vim register. `Ctrl-v` retains block selection in a headless session; it pastes from the system clipboard only when the configured clipboard helper is available.
- `pbcopy` and `pbpaste` are available only when a supported clipboard command is installed.

## Command line GenAI Stuff

- `aisesh` - this opens an interactive prompt with the default model (Shell-GPT)
- `ai '<prompt>'` - asks the configured GenAI model a question
- `fabric` - an advanced way of interacting with preset prompts

## Fabric

- You must setup Fabric completely in addition to the normal automated setup process. The command to do this is `fabric -S`. You need to input GenAI keys and other keys such as Youtube API keys.
- Video summaries use `ffmpeg` and `yt-dlp`; both are installed by deployment. The locked headless FFmpeg build includes `ffprobe`, software codecs, and native AAC, but not `ffplay`, nonfree FDK AAC, or hardware-specific GPU acceleration. Playwright's bundled FFmpeg is separate.
- Once setup, you can use the scripts such as `fabric-summarise-youtube-video.sh <complete youtube url>` to summarise video content, for example

## Aider

1.
- `aider`: Start interactive DeepSeek AI code assistant.
- `hack [dir]` opens the project workspace. Run `aider` in its assistant pane when you want to connect to the configured provider.

2.
- While Aider is watching the project directory:
- Writing a comment with `AI` at the end is an instruction for aider.
- Writing a comment with `AI!` at the end triggers aider to read all AI comments and make changes to your code.
- Writing a comment with `AI?` triggers aider to answer your question.

## Productivity Shortcuts
### Tmux

#### Preconfigured Tmuxinator 'Hack' session

- `hack [project directory]` opens the tmuxinator layout with Vim, an assistant pane, and a development log pane. It defaults to the current directory and does not start a remote AI session or require a log file.

#### Tmux Shortcuts

- To scroll within a pane, enter copy mode with `Ctrl-a [` and then use the arrow keys or Page Up/Page Down.
- To move up/down/left/right between panes, just use VIM9 shortcuts, they will just 'work'.
- `<Control-a> r`: Reload config file.
- `<Control-a> -`: Create a new horizontal pane.
- `<Control-a> |`: Create a new vertical pane.
- `<Control-a> c`: Create a new window.
- The stock `%` and `"` split bindings are disabled in this configuration; use `Ctrl-a -` or `Ctrl-a |`.

### Tmux Pane Resize

- `<Control-a> <Control-RIGHT>`: Extend pane to the right.
- `<Control-a> <Control-DOWN>`: Extend pane down.
- `<Control-a> <Control-UP>`: Extend pane up.
- `<Control-a> <Control-LEFT>`: Extend pane to the left.
- `<Control-a> <SPACE>`: Switch pane arrangements.

## VIM Spellchecking and Grammar Checking

- `zg`: Mark word as correct.
- `zw`: Mark word as incorrect.
- `zug`: Unmark correct word.
- `zuw`: Unmark incorrect word.
- `z=`: Suggest correct spelling.
- `1z=`: Use first suggestion.
- `.`: Redo last replacement.
- `:spellr`: Repeat replacement for all matches.
- `<F12>`: Toggle 'Goyo' mode.

## VIM9 Leader Search Functions

- `<leader> h`: Access help file.
- `<leader> w`: Wikipedia lookup.
- `<leader> b`: Git blame lookup.
- `<leader> j`: JIRA issue lookup.
- `<leader> p`: Save file as Reddit post.
- `<leader> y`: Yank the entire buffer. Uses Vim's register in the headless build.
- `<leader> l`: Run LanguageToolCheck.
- `<leader> z`: Toggle the Zai AI assistant.

### Visual Mode

- `<leader> g`: Google search selection.
- `<leader> s`: Stack Overflow search selection.

## Git Fugitive Workflow

- `:Git`: Interactive git status.
- `a`: Stage file.
- `d`: Unstage file.
- `:Git commit`: Commit staged files.
- `:Git push`: Push commit.
- `:Git diff`: Open diff.
- `g?`: Display help.
- `:q`: Close status window.

## Git Fugitive Blame Window

- `:Git blame`: Line-by-line blame.
- `Enter`: Open commit diff.
- `C`, `A`, `D`: Resize blame window.
- `g?`: Display help.

## Git Fugitive Mergetool

- Use `git mergetool` for conflicts.
- Navigate conflicts with `]c` and `[c`.
- Use `d2o` or `d3o` to resolve conflicts.
- Use `:wq` to save and exit.

## Massren - Mass rename

- Use `massren` to rename large numbers of files easily using VIM

## VIM's Inbuilt Terminal

- Run commands with `:term`.
- Use tmux for interactive terminals.

## VIM Modelines and Folds

- `zc`: Close fold.
- `zm`: Close all folds.
- `zn`: Open all folds.

## VIM Regex

- Use `\v` for "very magic mode" for when you need less escaping.
- `:help ordinary-atom` for regex syntax.
- Use `\1`, `\2` for capture groups.
- `.\{-}` for non-greedy match.

## Wildcards for Searching and Editing

- `:vimgrep /cat/ **/*.py`: Search files.
- `:e **/bla.py`: Open file.
- `:arg **/bla.py`: Edit multiple files.
- `:args`: Display arglist.

## Processing Files with `:argdo`

- `:arg`: Define arglist.
- `:argdo`: Execute command on arglist.
- `:args`: Describe arglist.

## Zai

- `<leader> z`: Toggle the Zai AI assistant (opens/closes the interface).
- `<TAB>`: Accept autocomplete.

## Tagbar Plugin

- `<RIGHT>`: Load Tagbar.
- Navigate tags to jump to features.

# Additional Notes

## Tmux

## Git Tips

- `git status`: Check branch and changes.
- `git commit --amend`: Amend last commit.
- `git rebase -i HEAD~2`: Interactive rebase.
- `git branch`: List branches.
- `git stash push`: Stash changes.
- `git stash pop`: Apply stashed changes.
- `git checkout -b <branch>`: Create and switch branch.
- `git pull origin main`: Pull and merge main.
- `git difftool`: Use instead of `git diff`.
- `git mergetool`: Resolve merge conflicts.
- `blameline`: Line-by-line blame script.
- `git logline`: Custom log alias.
- `git checkout -- <file>`: Discard changes.
- `git checkout <hash> -- <file>`: Restore file from commit.

For more, see the [Git Book](https://git-scm.com/book/en/v2) and [Git Workflow](https://github.com/wordswords/vWorkbench/blob/master/notes/GITWORKFLOW.md).

## GNU Diff/Patch

- Create patch: `diff -u <file1> <file2> > patch.diff`
- Apply patch: `patch -p1 < patch.diff`

## Python 3 Tips

- Use `ipython` for REPL.
- Debug with `import ipdb; ipdb.set_trace()`.
- Embed IPython with `import IPython; IPython.embed()`.

## Using Strace

- `strace <command>`: Trace system calls.
- `-f`: Follow child processes.

## Regular Expressions

- Use Perl for complex regex: `find . -name '*.html' -exec perl -i -pe "s/jpg\?/jpg/g" {} \;`
- Test regex online: [regexr.com](https://regexr.com/)

## Docker/Docker Compose

- `~/bin/delete-all-docker-content.sh`: Clean Docker content.
- `docker-compose --rm <service>`: Execute service defined in compose file.
- `docker ps`: List running containers.
- `docker-compose ps`: List services.
- `docker-compose run <service> <command>`: Run command in service.
- `docker logs <service>`: View logs.
- `docker build .`: Build container.
- `docker-compose up -d`: Start containers in background.
- `docker-compose logs -f <container>`: Tail logs.

For more, see [Docker Notes](https://github.com/wordswords/vWorkbench/blob/master/notes/DOCKERNOTES.md).

## Troubleshooting

- Disk I/O: Use `iostat`, `fio`, `dd`, `bonnie++`.
- CPU: Use `htop`.
- Network: Use `iperf3`.
- `ports`: List listening sockets when `ss` or `netstat` is available.
- `sudo ufw status`- Check firewall status.

## Package Management (dnf)

- `sudo dnf install <package>`: Install package.
- `sudo dnf remove <package>`: Remove package.
- `sudo dnf search <package>`: Search packages.
- `sudo dnf install <rpm>`: Install an rpm file.
- `rpm -ql <package>`: List package files.

## Profiling VIM for speed problems

- Start profiling: `:profile start vim-profile.log`
- Profile files: `:profile file *`
- Profile functions: `:profile func *`
- Edit file: `:e <file>`
- Quit and view log: `:qa`

## Joplin CLI

vWorkbench does not install or update Joplin CLI. A managed installation is deferred until there is a sandboxed launcher with a dedicated profile and networking disabled by default. Existing installations, notes, and sync settings are left untouched. If you already have Joplin CLI at `~/bin/joplin`, `notes` still launches it; that legacy helper does not provide a sandbox.

## JIRA Go Client

- Setup with API key: [JIRA CLI](https://github.com/ankitpokhrel/jira-cli)
- Show issues: `issues`.
- Show board: `board`.

## NIX Internals Books

- [Lets Learn Tcpdump](https://github.com/wordswords/vWorkbench/blob/master/notes/Lets%20Learn%20Tcpdump%20-%20Unknown.pdf)
- [Linux Debugging Tools](https://github.com/wordswords/vWorkbench/blob/master/notes/Linux%20Debugging%20Tools%20-%20Unknown.pdf)
- [Networking ACK](https://github.com/wordswords/vWorkbench/blob/master/notes/Networking%20Ack%20-%20Unknown.pdf)
- [Strace Book](https://github.com/wordswords/vWorkbench/blob/master/notes/Spying%20Programs%20Strace%20-%20Unknown.pdf)
- [Profiling Tracing Perf](https://github.com/wordswords/vWorkbench/blob/master/notes/Profiling%20Tracing%20Perf%20-%20Unknown.pdf)
- [So You Want To Be A Wizard](https://github.com/wordswords/vWorkbench/blob/master/notes/So%20You%20Want%20To%20Be%20A%20Wizard%20-%20Unknown.pdf)
- [Bite Size Linux](https://github.com/wordswords/vWorkbench/blob/master/notes/Bite%20Size%20Linux%20-%20Unknown.pdf)

## Printing

- Print file: `lp <file>`.
- Print from pipe: `echo <text> | lp --`.

## System load

- `htop` - run as default for a good overview of resources)
- `sudo iotop -ao` - for a good overview of the heaviest io users

## fzf

- Installed for fuzzy finding. See [fzf guide](https://andrew-quinn.me/fzf/).

## GNU Parallel

- `echo <stream> | run-command-in-parellel <command>` can be used to parellelise jobs, eg:
- `echo Bla bla bla | run-command-in-parellel echo`

## Format Conversion

There are a bunch of scripts that take the hard work out of converting documents from one format to another, and also can be used to summarise youtube videos. They use 'Fabric' which is a set of maintained prompts that use GenAI models to summarise and convert data.

In the `~/.dotfiles/bin/` directory:

- `imageocr.sh` - OCRs text in an image file and outputs the text on the pipe
- `convert-epub-to-pdf.sh`
- `convert-mobi-to-pdf.sh`
- `convert-pdf-to-text.sh`
- `convert-text-to-markdown.sh`
- `fabric-clip-url-to-markdown.sh`
- `fabric-summarise-youtube-video-with-no-subtitles.sh`
- `fabric-summarise-youtube-video.sh`

All do roughly what you might expect.

## Common Grep Scripts

Scripts for common content you will want to grep from files:

- `grep-for-emailadds-in-file.sh <file>`
- `grep-for-ipadds-in-file.sh <file>`
- `grep-for-urls-in-file.sh <file>`


## Remote Connection

- SSH to home server from local network: `hq`.
- SSH to home server from remote network: `rhq`.
- To set up a local login alias for another host, run `deploy-remote.sh -i ~/.ssh/id_ed25519.pub <host> <alias>`. It installs only the selected public key; it does not copy private keys or shell configuration. Without `-i`, it uses `~/.ssh/id_rsa.pub`.

## 24-bit Colour

- Guide: [24-bit Colour Setup](https://gist.github.com/andersevenrud/015e61af2fd264371032763d4ed965b6)
- Test script: `~/.dotfiles/bin/24-bit-color.sh`

## External Scripts

These are installed in `~/bin`:

- `gg.sh`, `so.sh`, `re.sh`, `ai.sh`: Search scripts for Google, Stack Overflow, Reddit, and GenAI (Shell-GPT).
- `search-ebooks.sh`: Search EPUB books.
- `clean-git-checkout.sh`: Remove `.git` directories.
- `install-node.sh`: Install Node.js.
- `make-and-install-vim.sh`: Compile VIM.
- `update-joplin-cli.sh`: Disabled legacy updater; Joplin CLI is not managed by deployment.
- `fix-whitespace-problems.sh`: Fix whitespace issues.
- `get-weather.sh`: Display weather.
- `secure-home-dir-perms.sh`: Secure home directory permissions.
- `hq-read-epub.sh`: Read EPUB books.
- `delete-all-docker-content.sh`: Clean Docker content.
- `ai-files-purpose.sh`: Guess file purposes.
- `ai-dir-purpose.sh`: Guess directory purpose.
- `osx.sh`: Setup virtualized OSX.
- `repos.sh`: Show Git branches.
- `blameline`: Line-by-line git blame.
- `git logline`: Compact commit summary.

## Modifying

Feel free to fork this repo and customize it. If you encounter any issues, please reach out for assistance.
