#!/usr/bin/env python3
"""Read, capture and apply vWorkbench's dependency lock (JSON-compatible YAML)."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCK = ROOT / "deploy.versions.yaml"
SHA = re.compile(r"[0-9a-f]{40}")
VERSION = re.compile(r"v?[0-9]+(?:\.[0-9]+)+(?:[-+][A-Za-z0-9.]+)?")


def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key: {key}")
        result[key] = value
    return result


def read_lock():
    with LOCK.open() as stream:
        data = json.load(stream, object_pairs_hook=unique)
    if data["schema"] != 1:
        raise ValueError("unsupported lock schema")
    return data


def atomic_write(path, content):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(content)
            stream.close()
            os.chmod(tmp, 0o644)
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def output(*command):
    return subprocess.check_output(command, text=True, stderr=subprocess.DEVNULL, timeout=30).strip()


def git_identity(url):
    return re.sub(r"^(?:git@([^:]+):|ssh://git@|https://)", lambda m: (m[1] + "/") if m[1] else "", url).removesuffix(".git").lower()


def expand(path):
    if path.startswith("./"):
        return ROOT / path[2:]
    return Path(path).expanduser()


def local_commit(path, url):
    try:
        if Path(output("git", "-C", str(path), "rev-parse", "--show-toplevel")).resolve() != path.resolve():
            return None
        if git_identity(output("git", "-C", str(path), "remote", "get-url", "origin")) != git_identity(url):
            return None
        return output("git", "-C", str(path), "rev-parse", "HEAD^{commit}")
    except subprocess.CalledProcessError:
        return None


def gitlinks(path):
    links = {}
    for line in output("git", "-C", str(path), "ls-tree", "-r", "HEAD").splitlines():
        metadata, _, name = line.partition("\t")
        mode, kind, obj = metadata.split()
        if mode == "160000" and kind == "commit":
            links[name] = {"commit": obj}
            child = path / name
            try:
                if Path(output("git", "-C", str(child), "rev-parse", "--show-toplevel")).resolve() == child.resolve() and output("git", "-C", str(child), "rev-parse", "HEAD") == obj:
                    links[name]["submodules"] = gitlinks(child)
            except (OSError, subprocess.SubprocessError):
                pass
    return links


def capture(data, remote, host):
    for entry in data["git"].values():
        for path in entry.get("observed_paths", []):
            sha = local_commit(expand(path), entry["url"])
            if sha:
                entry.update(commit=sha, source="local checkout", submodules=gitlinks(expand(path)))
                break
        else:
            if remote and not SHA.fullmatch(entry.get("commit") or ""):
                try:
                    sha = output("git", "ls-remote", "--exit-code", entry["url"], "HEAD").split()[0]
                except (subprocess.SubprocessError, IndexError):
                    continue
                if SHA.fullmatch(sha):
                    entry.update(commit=sha, source="remote HEAD (not installed)")
    # Observations are diagnostic, never an implicit override of the lock.
    if not host:
        return
    observed = {}
    queries = {
        "rpm": ["rpm", "-qa", "--qf", "%{NAME} %{EPOCHNUM}:%{VERSION}-%{RELEASE}.%{ARCH}\n"],
        "npm": ["npm", "list", "--global", "--depth=0", "--json"],
        "gem": ["gem", "list", "--local"],
        "snap": ["snap", "list"],
        "flatpak": ["flatpak", "list", "--columns=application,version,branch,arch"],
        "docker": ["docker", "image", "ls", "--digests", "--format", "{{.Repository}}:{{.Tag}} {{.Digest}}"],
    }
    for name, command in queries.items():
        try:
            observed[name] = sorted(output(*command).splitlines()) if name != "npm" else {
                package: item.get("version") for package, item in json.loads(output(*command)).get("dependencies", {}).items()
            }
        except (OSError, subprocess.SubprocessError, ValueError):
            continue
    binaries = {}
    for name in ("vim", "python3", "node", "go", "ffmpeg", "delta", "hugo", "uv", "tmuxinator", "aws", "fabric", "mcfly", "fzf", "shfmt", "elixir", "gh", "joplin"):
        try:
            flag = {"go": "version", "ffmpeg": "-version"}.get(name, "--version")
            binaries[name] = output(name, flag).splitlines()[0]
        except (OSError, subprocess.SubprocessError, IndexError):
            continue
    observed["executables"] = binaries
    profiles = {}
    for name in data["python"]:
        code = 'import importlib.metadata as m, json; print(json.dumps({d.metadata["Name"]: d.version for d in m.distributions()}))'
        base = Path.home() / ".local/share/vworkbench"
        version = data["versions"]["cpython"]
        candidates = (base / "locked-tools" / f"{name}-{version}",
                      base / "venvs" / f"{name}-{version}", base / "venvs" / name)
        for candidate in candidates:
            try:
                profiles[name] = json.loads(output(str(candidate / "bin/python"), "-I", "-c", code))
                break
            except (OSError, subprocess.SubprocessError, ValueError):
                continue
    observed["python"] = profiles
    data["observed_host"] = observed


def resolve_python(data, name, interpreter):
    """Resolve a candidate lock without installing any application packages."""
    profile = data["python"][name]
    uv = Path.home() / ".local/share/vworkbench/uv" / pinned_version(data, "uv") / "uv"
    actual = output(interpreter, "-I", "-c", "import sys; print(sys.implementation.cache_tag)")
    if actual != profile["abi"] or sys.platform != "linux" or os.uname().machine != "x86_64":
        raise ValueError(f"{name} must be resolved for {profile['abi']} on Linux x86_64")
    with tempfile.TemporaryDirectory(prefix="vworkbench-resolve-") as temp:
        requirements = Path(temp) / "roots.in"
        requirements.write_text("\n".join(profile["roots"]) + "\n")
        dest = Path(temp) / "locked.txt"
        subprocess.run([str(uv), "--no-config", "pip", "compile", str(requirements),
                        "--python", interpreter, "--no-python-downloads", "--only-binary", ":all:",
                        "--generate-hashes", "--no-header", "--no-annotate", "-o", str(dest)],
                       check=True, stdout=sys.stderr)
        profile["requirements"] = dest.read_text().splitlines()


def pinned_version(data, key):
    version = data["versions"].get(key)
    if isinstance(version, str) and key == "playwright-ffmpeg" and re.fullmatch(r"[1-9][0-9]*", version):
        if data.get("artifacts", {}).get(key, {}).get("revision") == version:
            return version
    if key == "ffmpeg":
        base = data.get("ffmpeg_build", {}).get("source_release", "")
        commit = data.get("git", {}).get(key, {}).get("commit", "")
        if (re.fullmatch(r"[0-9]+(?:\.[0-9]+)+\.git", base) and SHA.fullmatch(commit)
                and version == f"{base}-{commit[:12]}"):
            return version
        raise ValueError(f"no exact commit-backed version locked for {key}")
    if not isinstance(version, str) or not VERSION.fullmatch(version) or version.lower().endswith(("latest", "master", "main")):
        raise ValueError(f"no exact release locked for {key}")
    return version


def checkout(entry, dest):
    sha = entry.get("commit") or ""
    url = entry["url"]
    if not SHA.fullmatch(sha):
        raise ValueError(f"no full commit locked for {url}")
    dest = dest.expanduser()
    if dest.exists() or dest.is_symlink():
        if not dest.is_symlink() and local_commit(dest, url) == sha and not output("git", "-C", str(dest), "status", "--porcelain"):
            return
        raise ValueError(f"won't replace existing checkout {dest}; move it aside before installing {sha}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".locked-git-", dir=dest.parent) as temp:
        repo = Path(temp) / "repo"
        for command in (
            ["git", "init", "-q", str(repo)],
            ["git", "-C", str(repo), "remote", "add", "origin", url],
            ["git", "-C", str(repo), "fetch", "-q", "--depth=1", "--no-tags", "--no-recurse-submodules", "origin", sha],
            ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", "-c", "submodule.recurse=false", "checkout", "-q", "--detach", sha],
        ):
            subprocess.run(command, check=True)
        if local_commit(repo, url) != sha:
            raise ValueError(f"checkout did not match locked commit {sha}")
        # No upstream install hooks or recursive submodule fetches are run.
        subprocess.run(["mv", "-nT", "--", str(repo), str(dest)], check=True)
        if local_commit(dest, url) != sha:
            raise ValueError(f"checkout destination changed during install: {dest}")


def fetch_artifact(data, name, destination):
    version = pinned_version(data, name)
    entry = data["artifacts"][name]
    url, expected = entry["url"], entry["sha256"]
    if entry["version"] != version or not url.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError(f"invalid artifact lock for {name} {version}")
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as stream:
        temp = Path(stream.name)
    try:
        subprocess.run(["curl", "-fsSL", "--proto", "=https", "--proto-redir", "=https", "-o", str(temp), url], check=True)
        digest = hashlib.sha256()
        with temp.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError(f"SHA-256 mismatch for {name} {version}")
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)


def blockers(data, argument=None):
    if argument is not None:
        reason = data["blocked"].get(argument, "not an approved installer in the lock")
        raise ValueError(f"{argument}: {reason}; no install was attempted")
    for script, reason in data["blocked"].items():
        print(f"{script}: {reason}", file=sys.stderr)
    for key, entry in data["git"].items():
        if not SHA.fullmatch(entry.get("commit") or ""):
            print(f"git/{key}: missing commit", file=sys.stderr)
    # The legacy full deployment is never allowed to fall through to its old
    # installers. Workflows are enabled individually once they enforce locks.
    raise ValueError("full deployment is not locked; use a supported locked workflow")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    ver = commands.add_parser("version")
    ver.add_argument("name")
    snap = commands.add_parser("capture", help="report installed sources and versions without installing anything")
    snap.add_argument("--remote", action="store_true", help="also resolve missing local checkouts from remote HEAD")
    snap.add_argument("--write", action="store_true", help="replace deploy.versions.yaml instead of printing the candidate")
    snap.add_argument("--host", action="store_true", help="also record installed RPM, npm, Gem, Snap and Flatpak versions")
    resolve = commands.add_parser("resolve-python", help="resolve candidate hashes for a Python profile")
    resolve.add_argument("profile")
    resolve.add_argument("interpreter", help="absolute path to the target Python")
    resolve.add_argument("--write", action="store_true")
    requirements = commands.add_parser("python-requirements")
    requirements.add_argument("profile")
    requirements.add_argument("--abi", action="store_true", help="print the required CPython ABI instead")
    artifact = commands.add_parser("fetch-artifact")
    artifact.add_argument("name")
    artifact.add_argument("destination", type=Path)
    clone = commands.add_parser("checkout")
    clone.add_argument("name")
    clone.add_argument("destination", type=Path)
    clone.add_argument("--submodule", action="append", default=[], help="follow an exact locked submodule path")
    group = commands.add_parser("git-group")
    group.add_argument("name")
    gate = commands.add_parser("block")
    gate.add_argument("installer")
    commands.add_parser("check", help="preflight the full deployment and report incomplete locks")
    args = parser.parse_args()
    data = read_lock()
    if args.action == "version":
        print(pinned_version(data, args.name))
    elif args.action == "capture":
        capture(data, args.remote, args.host)
        result = json.dumps(data, indent=2, sort_keys=True) + "\n"
        if args.write:
            atomic_write(LOCK, result)
        else:
            print(result, end="")
    elif args.action == "resolve-python":
        resolve_python(data, args.profile, args.interpreter)
        result = json.dumps(data, indent=2, sort_keys=True) + "\n"
        if args.write:
            atomic_write(LOCK, result)
        else:
            print(result, end="")
    elif args.action == "python-requirements":
        if sys.platform != "linux" or os.uname().machine != "x86_64":
            raise ValueError("Python locks were resolved for Linux x86_64 only")
        profile = data["python"][args.profile]
        if args.abi:
            print(profile["abi"])
            return
        lines = profile["requirements"]
        for line in lines:
            clean = line.removesuffix(" \\")
            if not re.fullmatch(r"[a-zA-Z0-9_.-]+==[A-Za-z0-9.+_-]+|    --hash=sha256:[a-f0-9]{64}", clean):
                raise ValueError(f"invalid or unlocked Python requirement: {line}")
        if not lines:
            raise ValueError(f"invalid or unlocked Python requirements: {args.profile}")
        print("\n".join(lines))
    elif args.action == "fetch-artifact":
        fetch_artifact(data, args.name, args.destination)
    elif args.action == "checkout":
        entry = data["git"][args.name]
        for path in args.submodule:
            entry = entry["submodules"][path]
        checkout(entry, args.destination)
    elif args.action == "git-group":
        names = data["git_groups"][args.name]
        for name in names:
            if not SHA.fullmatch(data["git"][name].get("commit") or ""):
                raise ValueError(f"no commit locked for {name}")
        for name in names:
            entry = data["git"][name]
            checkout(entry, expand(entry["destination"]))
    elif args.action == "block":
        blockers(data, args.installer)
    else:
        blockers(data)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"dependency lock: {exc}")
