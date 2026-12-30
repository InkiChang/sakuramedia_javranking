#!/usr/bin/env python3
"""Build the market-release ZIP for sakuramedia_javranking.

Usage (from the repository root, or any directory):

    python3 build.py [output.zip]

Paths are resolved from this file's own location, so the repository root is
simply the directory that contains build.py.

Behaviour:

- Reads the version from sakuramedia_javranking/manifest.json and defaults the
  output to dist/sakuramedia_javranking-<version>.zip under the repository root.
- Packages every release file found under sakuramedia_javranking/, so a newly
  added source module or data file is included automatically instead of being
  silently dropped by a hand-maintained list. Local build artifacts
  (runtime data/, __pycache__, *.pyc/*.pyo/*.pyd, hidden files, editor/OS noise) are skipped.
- REQUIRED_MEMBERS is a hard floor: if any of them is missing, the build fails
  before writing an archive.
- The ZIP root directly contains manifest.json and the other plugin files, as
  required by SakuraMedia's plugin ZIP installer.
- Refuses to package planning notes (V2_PLAN_20261213.md,
  BOARD_CANDIDATES_20261213.md, UPDATE_NOTES_20261213.md) even if one is
  accidentally placed inside the package directory.
- Verifies the finished archive (member order/layout and byte-for-byte content)
  before publishing it, prints the SHA-256, and writes <archive>.sha256.
- Refuses to overwrite an existing archive or checksum file (delete it first).
"""
import hashlib
import json
import os
import re
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent
PACKAGE_NAME = 'sakuramedia_javranking'
PACKAGE = REPO / PACKAGE_NAME

# Files the plugin cannot ship without. Everything else under PACKAGE is added
# by discovery, but these core files and assets must always be present.
REQUIRED_MEMBERS = (
    'manifest.json', '__init__.py', 'plugin.py', 'source.py', 'settings.py',
    'README.md', 'LICENSE', 'i18n/zh-CN.json', 'i18n/en.json',
)

# Runtime data, local artifacts, and editor/OS noise that must never reach the archive.
EXCLUDED_DIRS = frozenset({
    'data', '__pycache__', '.git', '.hg', '.svn', '.mypy_cache', '.pytest_cache',
    '.ruff_cache', '.tox', '.venv', 'node_modules',
})
EXCLUDED_SUFFIXES = frozenset({'.pyc', '.pyo', '.pyd', '.swp', '.swo', '.tmp'})
EXCLUDED_NAMES = frozenset({'.DS_Store', 'Thumbs.db', 'desktop.ini'})

# Repository-level planning notes that must never be shipped.
FORBIDDEN_NAMES = frozenset({
    'V2_PLAN_20261213.md',
    'BOARD_CANDIDATES_20261213.md',
    'UPDATE_NOTES_20261213.md',
})

_VERSION_RE = re.compile(r'[0-9A-Za-z][0-9A-Za-z._-]*')


def _fail(message):
    print(message, file=sys.stderr)
    return 1


def load_manifest():
    """Return the parsed package manifest, or raise OSError/ValueError."""
    return json.loads((PACKAGE / 'manifest.json').read_text('utf-8'))


def discover_members(package=PACKAGE):
    """Return sorted package-relative POSIX paths of all release files."""
    members = []
    for path in sorted(package.rglob('*')):
        if not path.is_file():
            continue
        relative = path.relative_to(package)
        if any(part in EXCLUDED_DIRS or part.startswith('.') for part in relative.parts):
            continue
        if path.name in EXCLUDED_NAMES or path.suffix.lower() in EXCLUDED_SUFFIXES:
            continue
        members.append(relative.as_posix())
    return members


def validate_members(members):
    """Return an error message when the release file list is not shippable."""
    if not members:
        return f'no release files found under {PACKAGE}'
    missing = [name for name in REQUIRED_MEMBERS if name not in members]
    if missing:
        return 'missing required release file(s): ' + ', '.join(
            f'{PACKAGE_NAME}/{name}' for name in missing)
    forbidden = [name for name in members if Path(name).name in FORBIDDEN_NAMES]
    if forbidden:
        return 'refusing to package planning notes: ' + ', '.join(forbidden)
    return None


def verify_archive(archive_path, arcnames, sources):
    """Return an error message when the archive does not match the sources."""
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        if names != arcnames:
            return f'unexpected archive layout: {names}'
        for arcname, source in zip(arcnames, sources):
            if archive.read(arcname) != source.read_bytes():
                return f'archive member does not match source: {arcname}'
    return None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    try:
        manifest = load_manifest()
    except (OSError, ValueError) as exc:
        return _fail(f'cannot read package manifest: {exc}')

    version = manifest.get('version')
    if not isinstance(version, str) or not _VERSION_RE.fullmatch(version):
        return _fail(f'manifest.json has no usable version: {version!r}')

    default_out = REPO / 'dist' / f'{PACKAGE_NAME}-{version}.zip'
    target = Path(argv[0]) if argv else default_out
    checksum_path = target.with_name(f'{target.name}.sha256')
    for existing in (target, checksum_path):
        if existing.exists():
            return _fail(f'refusing to overwrite existing artifact: {existing}')

    members = discover_members()
    problem = validate_members(members)
    if problem:
        return _fail(problem)

    sources = [PACKAGE / member for member in members]
    # SakuraMedia's ZIP installer reads manifest.json from the archive root;
    # adding a package-directory prefix makes an otherwise valid release
    # appear to have no manifest.
    arcnames = members

    target.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(
        prefix=f'.{target.name}.', suffix='.tmp', dir=str(target.parent))
    os.close(handle)
    temp_path = Path(temp_name)
    try:
        with zipfile.ZipFile(temp_path, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for source, arcname in zip(sources, arcnames):
                archive.write(source, arcname)
        problem = verify_archive(temp_path, arcnames, sources)
        if problem:
            return _fail(problem)
        if target.exists() or checksum_path.exists():
            return _fail(f'refusing to overwrite existing artifact: {target}')
        os.replace(temp_path, target)
        target.chmod(0o644)
    finally:
        if temp_path.exists():
            temp_path.unlink()

    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    checksum_path.write_text(f'{digest}  {target.name}\n', encoding='utf-8')
    print(f'{digest}  {target.name}')
    print(f'wrote {target} ({target.stat().st_size} bytes)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
