"""Validate and inspect sealed payload archives and software inventories."""

import os
from pathlib import PurePosixPath
import re
import shutil
import tarfile

from .files import read_json, sha

PAYLOAD_LINKS = {'.oh-my-zsh': 'oh-my-zsh'}


def relative(value):
    path = PurePosixPath(value)
    if not path.parts or path.is_absolute() or '..' in path.parts or '\\' in value:
        raise ValueError(f'unsafe relative path: {value!r}')
    return path


def regular(root, value):
    path = root / relative(value)
    if path.resolve() != path or not path.is_file():
        raise ValueError(f'missing regular bundle file or symlink in path: {path}')
    return path


def tar_members(archive):
    members = {}
    for entry in archive:
        if entry.isdir() and entry.name in ('.', './'):
            continue
        name = relative(entry.name)
        if name in members or not (entry.isfile() or entry.isdir() or entry.issym()):
            raise ValueError(f'unsupported or duplicate tar member: {entry.name}')
        if entry.issym():
            target = PurePosixPath(entry.linkname)
            depth = len(name.parent.parts)
            if target.is_absolute() or not target.parts:
                raise ValueError(f'unsafe tar symlink: {entry.name}')
            for part in target.parts:
                depth += -1 if part == '..' else 1
                if depth < 0:
                    raise ValueError(f'tar link escapes release: {entry.name}')
        members[name] = entry
    for name in members:
        if any(p in members and not members[p].isdir() for p in name.parents):
            raise ValueError(f'tar member beneath a file or symlink: {name}')
    return members


def validate_payload(archive, record, policy, dest=None, links=None):
    links = PAYLOAD_LINKS if links is None else links
    with tarfile.open(archive, 'r:*') as reader:
        members = tar_members(reader)
        if 'fortune-mod' in policy.get('components', ()):
            databases = PurePosixPath('share/fortune')
            expected = {databases / 'moore', databases / 'moore.dat'}
            if ({name for name in members if databases in name.parents} != expected
                    or not all(members[name].isfile() for name in expected)):
                raise ValueError('fortune payload must contain only the Alan Moore quote database and index')
            excluded = {PurePosixPath('source/fortune-mod'), PurePosixPath('source/codelesscode')}
            if any(name in excluded or excluded.intersection(name.parents) for name in members):
                raise ValueError('fortune payload contains excluded upstream quote sources')
        for dirname in set(links.values()).union(policy.get('payload_dirs', ())):
            directory = PurePosixPath(dirname)
            if directory not in members or not members[directory].isdir():
                raise ValueError(f'payload needs directory {dirname}')
        for tool, receipt in record['components'].items():
            path = relative(receipt['path'])
            if path not in members:
                raise ValueError(f'{tool}: receipt path not in archive: {path}')
        for command in policy['commands']:
            path = PurePosixPath('bin', command)
            if path not in members or not (members[path].isreg() and members[path].mode & 0o111 or members[path].issym()):
                raise ValueError(f'payload lacks executable {path}')
        if dest is None:
            return
        dest.mkdir(mode=0o700)
        dest.chmod(0o700)
        directories = {parent for path in members for parent in path.parents if parent != PurePosixPath('.')}
        directories.update(path for path, entry in members.items() if entry.isdir())
        for directory in sorted(directories, key=lambda p: (len(p.parts), p)):
            target = dest / directory
            target.mkdir(mode=0o755)
            # Directory permissions must not depend on Docker's or the caller's umask.
            target.chmod(0o755)
        for path, entry in members.items():
            target = dest / path
            if entry.isreg():
                with target.open('xb') as output, reader.extractfile(entry) as source:
                    shutil.copyfileobj(source, output)
                target.chmod(entry.mode & 0o755)
        for path, entry in members.items():
            if entry.issym():
                (dest / path).symlink_to(entry.linkname)
        for path, entry in members.items():
            if entry.issym() and not (dest / path).resolve().is_relative_to(dest.resolve()):
                raise ValueError(f'tar link chain escapes release: {path}')
        for command in policy['commands']:
            if not (dest / 'bin' / command).is_file() or not os.access(dest / 'bin' / command, os.X_OK):
                raise ValueError(f'invalid or broken executable after extraction: {command}')


def software_inventory(path):
    bom = read_json(path)
    if bom.get('bomFormat') != 'CycloneDX' or not bom.get('components'):
        raise ValueError('supply a nonempty CycloneDX SBOM for the staged payload')
    if any(item.get('name') == 'vworkbench:coverage' and item.get('value') == 'partial'
           for item in bom.get('metadata', {}).get('properties', [])):
        raise ValueError('cannot seal an SBOM marked as partial')
    rows = []
    pending = list(bom['components'])
    while pending:
        item = pending.pop()
        pending.extend(item.get('components', []))
        version = item.get('version')
        if (not isinstance(version, str) or not re.fullmatch(r'[0-9A-Za-z][0-9A-Za-z._+:-]*', version)
                or version.lower() in ('latest', 'stable', 'head', 'main', 'master', 'unknown', 'none', 'unversioned')):
            raise ValueError(f'SBOM component has no exact version: {item.get("name")}')
        rows.append({'name': item['name'], 'version': version, 'purl': item.get('purl', '')})
    return sorted(rows, key=lambda row: (row['name'], row['version'], row['purl']))


def tree_state(root):
    result = {}
    for path in root.rglob('*'):
        rel = path.relative_to(root)
        if path.is_symlink():
            result[rel] = ('link', os.readlink(path))
        elif path.is_file():
            result[rel] = ('file', sha(path), path.stat().st_mode & 0o777)
        elif path.is_dir():
            result[rel] = ('directory',)
        else:
            raise ValueError(f'unexpected installed file type: {path}')
    return result
