"""Offline packaging regression tests for build.py.

These tests never import the plugin or the SakuraMedia host API, so they run
without SAKURA_BACKEND:

    python3 -m pytest -q tests_javranking/test_build.py
"""
import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
PACKAGE = 'sakuramedia_javranking'
BUILD_SCRIPT = REPO / 'build.py'
REQUIRED = ('manifest.json', '__init__.py', 'plugin.py', 'source.py')
FORBIDDEN = (
    'V2_PLAN_20261213.md',
    'BOARD_CANDIDATES_20261213.md',
    'UPDATE_NOTES_20261213.md',
)


def expected_members(package):
    """Mirror of the release-file rule, written independently of build.py."""
    members = []
    for path in sorted(package.rglob('*')):
        if not path.is_file():
            continue
        relative = path.relative_to(package)
        if any(part == '__pycache__' or part.startswith('.') for part in relative.parts):
            continue
        if path.suffix.lower() in {'.pyc', '.pyo', '.pyd'}:
            continue
        members.append(f'{PACKAGE}/{relative.as_posix()}')
    return members


def run_build(cwd, *args):
    return subprocess.run(
        [sys.executable, 'build.py', *(str(arg) for arg in args)],
        cwd=str(cwd), capture_output=True, text=True, check=False,
    )


def read_version(root):
    manifest = json.loads((root / PACKAGE / 'manifest.json').read_text('utf-8'))
    return manifest['version']


def default_archive(root):
    return root / 'dist' / f'{PACKAGE}-{read_version(root)}.zip'


def archive_names(archive):
    with zipfile.ZipFile(archive) as handle:
        return handle.namelist()


@pytest.fixture
def repo(tmp_path):
    """A throwaway repository root with build.py and the package directory."""
    root = tmp_path / 'repo'
    root.mkdir()
    shutil.copy2(BUILD_SCRIPT, root / 'build.py')
    shutil.copytree(
        REPO / PACKAGE,
        root / PACKAGE,
        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo'),
    )
    return root


def test_build_runs_from_repo_root_and_reports_sha256(repo):
    result = run_build(repo)
    assert result.returncode == 0, result.stderr

    archive = default_archive(repo)
    assert archive.is_file()
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert result.stdout.splitlines()[0] == f'{digest}  {archive.name}'
    assert (repo / 'dist' / f'{archive.name}.sha256').read_text('utf-8') == (
        f'{digest}  {archive.name}\n')


def test_zip_root_layout_and_member_contents(repo):
    result = run_build(repo)
    assert result.returncode == 0, result.stderr

    expected = expected_members(repo / PACKAGE)
    with zipfile.ZipFile(default_archive(repo)) as handle:
        assert handle.namelist() == expected
        for arcname in expected:
            relative = arcname.split('/', 1)[1]
            assert handle.read(arcname) == (repo / PACKAGE / relative).read_bytes()

    assert all(name.startswith(f'{PACKAGE}/') for name in expected)
    for name in REQUIRED:
        assert f'{PACKAGE}/{name}' in expected


def test_new_package_files_are_packaged_automatically(repo):
    (repo / PACKAGE / 'boards_v2.py').write_text('BOARDS = {}\n', encoding='utf-8')
    resources = repo / PACKAGE / 'resources'
    resources.mkdir()
    (resources / 'tables.json').write_text('{"boards": []}\n', encoding='utf-8')

    result = run_build(repo)
    assert result.returncode == 0, result.stderr
    names = archive_names(default_archive(repo))
    assert f'{PACKAGE}/boards_v2.py' in names
    assert f'{PACKAGE}/resources/tables.json' in names


def test_planning_notes_at_repo_root_are_not_packaged(repo):
    for name in FORBIDDEN:
        (repo / name).write_text('# planning notes\n', encoding='utf-8')
    (repo / 'README.md').write_text('# readme\n', encoding='utf-8')

    result = run_build(repo)
    assert result.returncode == 0, result.stderr
    names = archive_names(default_archive(repo))
    packaged = {Path(name).name for name in names}
    assert packaged.isdisjoint(FORBIDDEN)
    assert 'README.md' not in packaged


def test_planning_note_inside_package_is_rejected(repo):
    (repo / PACKAGE / FORBIDDEN[0]).write_text('# planning notes\n', encoding='utf-8')

    result = run_build(repo)
    assert result.returncode == 1
    assert 'refusing to package planning notes' in result.stderr
    assert not (repo / 'dist').exists()


def test_missing_required_member_fails_before_writing(repo):
    (repo / PACKAGE / 'source.py').unlink()

    result = run_build(repo)
    assert result.returncode == 1
    assert 'missing required release file' in result.stderr
    assert 'sakuramedia_javranking/source.py' in result.stderr
    assert not (repo / 'dist').exists()


def test_refuses_to_overwrite_existing_archive(repo):
    first = run_build(repo)
    assert first.returncode == 0, first.stderr
    archive = default_archive(repo)
    before = hashlib.sha256(archive.read_bytes()).hexdigest()

    second = run_build(repo)
    assert second.returncode == 1
    assert 'refusing to overwrite' in second.stderr
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == before


def test_manifest_remains_the_version_source(repo):
    manifest_path = repo / PACKAGE / 'manifest.json'
    manifest = json.loads(manifest_path.read_text('utf-8'))
    manifest['version'] = '9.9.9'
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    result = run_build(repo)
    assert result.returncode == 0, result.stderr
    assert (repo / 'dist' / f'{PACKAGE}-9.9.9.zip').is_file()


def test_local_build_artifacts_are_not_packaged(repo):
    cache = repo / PACKAGE / '__pycache__'
    cache.mkdir()
    (cache / 'source.cpython-311.pyc').write_bytes(b'\x00')
    (repo / PACKAGE / 'stray.pyc').write_bytes(b'\x00')

    result = run_build(repo)
    assert result.returncode == 0, result.stderr
    names = archive_names(default_archive(repo))
    assert not any('__pycache__' in name or name.endswith('.pyc') for name in names)


def test_this_checkout_builds_from_its_repo_root(tmp_path):
    target = tmp_path / 'release.zip'
    result = run_build(REPO, target)
    assert result.returncode == 0, result.stderr
    with zipfile.ZipFile(target) as handle:
        assert handle.namelist() == expected_members(REPO / PACKAGE)
