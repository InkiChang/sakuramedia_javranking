"""Run with SAKURA_BACKEND=/path/to/sakuramediabe python -m pytest tests_javranking."""
import importlib
import os
import sys
import types
from pathlib import Path

import pytest


@pytest.fixture
def plugin(monkeypatch):
    backend = os.environ.get('SAKURA_BACKEND')
    if not backend:
        pytest.skip('Set SAKURA_BACKEND to test against Sakura Host API 18')
    monkeypatch.syspath_prepend(str(Path(backend).resolve()))
    # Load the real contracts without initializing the scheduler's runtime logging.
    if 'src.scheduler' not in sys.modules:
        scheduler = types.ModuleType('src.scheduler')
        scheduler.__path__ = [str(Path(backend).resolve() / 'src' / 'scheduler')]
        monkeypatch.setitem(sys.modules, 'src.scheduler', scheduler)
    return importlib.import_module('sakuramedia_javranking.plugin')


class Host:
    def __init__(self, plugin):
        self.data_dir = Path('/unused')
        self.movies = self
        self.imports = []
        self.calls = []
        self.registration = plugin.register(self)
        self.boards = {b.key: b for b in self.registration.extensions[0].data.boards}

    def find_by_numbers(self, numbers):
        return [numbers[0]]

    def import_movie_by_number(self, number):
        self.imports.append(number)
        raise RuntimeError('metadata unavailable')

    def sync_ranking_board(self, source, key, period):
        assert source == 'javranking_cc'
        numbers = self.boards[key].fetch_numbers(period)
        assert self.boards[key].fetch_numbers(period) == numbers
        self.calls.append((key, period, numbers))
        return {'stored_items': len(numbers)}

    def emit(self, **kwargs):
        pass


def test_scheduled_and_manual_full_sync(plugin, monkeypatch):
    downloads = []
    selections = []

    def fetch(key, period):
        downloads.append((key, period))
        return [f'AAA-{i:03}' for i in range(plugin.MIN_ITEMS[key])]

    def fetch_with_selection(key, period, directory_doc=None):
        selections.append((key, period))
        return fetch(key, period), (key, f'{key}-2026-01', '2026-01')

    monkeypatch.setattr(plugin, 'fetch', fetch)
    monkeypatch.setattr(plugin, 'fetch_awarded', lambda path: fetch('awarded', 'all'))
    monkeypatch.setattr(plugin, 'fetch_with_selection', fetch_with_selection)
    directory_reads = []
    monkeypatch.setattr(plugin, 'read_directory', lambda: directory_reads.append('read') or 'directory')
    host = Host(plugin)
    keys = list(plugin.BOARDS)
    assert list(host.boards) == keys
    assert list(plugin.MIN_ITEMS) == keys
    assert not downloads
    assert all(b.supported_periods == ('all',) and b.default_period == 'all'
               for b in host.boards.values())
    full, single = host.registration.jobs
    assert full.default_cron == '20 4 * * *' and full.manual_trigger_allowed
    assert '七个榜单' in full.cli_help
    assert [job.task_key for job in host.registration.jobs] == [
        'javranking_weekly', 'javranking_board']
    assert single.manual_only
    assert list(full.build_executor({})(host)) == keys
    assert downloads == [(key, 'all') for key in keys]
    assert selections == [(key, 'all') for key in keys
                          if key in ('javlibrary_monthly', 'fanza_monthly',
                                     'javdb_censored_monthly')]
    assert directory_reads == ['read']
    assert [(key, period) for key, period, _ in host.calls] == downloads
    assert not host.imports
    assert [len(numbers) for _, _, numbers in host.calls] == [plugin.MIN_ITEMS[key] for key in keys]
    full.build_executor({})(host)
    assert len(downloads) == 2 * len(keys)
    assert len(selections) == 2 * 3
    assert directory_reads == ['read', 'read']
    host.boards[keys[0]].fetch_numbers('all')
    assert len(downloads) == 2 * len(keys) + 1  # snapshots are not shared across runs


def test_short_board_does_not_block_remaining_boards(plugin, monkeypatch):
    monkeypatch.setattr(plugin, 'fetch', lambda key, period: ['AAA-001'] if key == 'weekly_hot'
                        else [f'AAA-{i:03}' for i in range(plugin.MIN_ITEMS[key])])
    monkeypatch.setattr(plugin, 'fetch_awarded', lambda path: plugin.fetch('awarded', 'all'))
    monkeypatch.setattr(plugin, 'fetch_with_selection',
                        lambda key, period, directory_doc=None: (plugin.fetch(key, period), object()))
    monkeypatch.setattr(plugin, 'read_directory', lambda: 'directory')
    host = Host(plugin)
    with pytest.raises(RuntimeError, match='至少 200 个'):
        host.registration.jobs[0].build_executor({})(host)
    assert [key for key, _, _ in host.calls] == list(plugin.BOARDS)[1:]


def test_metadata_probe_failure_preserves_board(plugin, monkeypatch):
    monkeypatch.setattr(plugin, 'fetch', lambda key, period: [f'AAA-{i:03}' for i in range(70)])
    monkeypatch.setattr(plugin, 'fetch_with_selection',
                        lambda key, period, directory_doc=None: (plugin.fetch(key, period), object()))
    host = Host(plugin)
    monkeypatch.setattr(host, 'find_by_numbers', lambda numbers: [])
    with pytest.raises(RuntimeError, match='保留旧榜单'):
        host.registration.jobs[1].build_executor({'board_key': 'fanza_monthly'})(host)
    assert host.imports == ['AAA-000', 'AAA-001', 'AAA-017', 'AAA-035', 'AAA-069']
    assert not host.calls


def test_removed_board_cannot_be_synced_manually(plugin):
    host = Host(plugin)
    for key in ('javranking_top250', 'dmm_weekly'):
        with pytest.raises(ValueError, match='有效 board_key'):
            host.registration.jobs[1].build_executor({'board_key': key})(host)
    assert not host.calls


def test_awarded_cache(plugin, monkeypatch, tmp_path):
    src = importlib.import_module('sakuramedia_javranking.source')
    cache = tmp_path / 'awarded.json'
    ids = list(range(1, 101))
    calls = []
    def download(url, accept):
        calls.append(url)
        if accept == 'text/markdown':
            return f'Canonical HTML: {src.SITE}{src.AWARDED}/\n' + '\n'.join(
                f'- [Name]({src.SITE}videos/{i}/)' for i in ids)
        return f'<p class="video-code">AAA-{int(url.rstrip("/").split("/")[-1]):03}</p>'
    monkeypatch.setattr(src, 'download', download)
    monkeypatch.setattr(src.time, 'sleep', lambda _: None)
    assert src.fetch_awarded(cache) == [f'AAA-{i:03}' for i in ids]
    assert len(calls) == 101
    ids[:] = [100, *range(1, 100)]
    assert src.fetch_awarded(cache)[0] == 'AAA-100'
    assert len(calls) == 102
    ids.pop()
    with pytest.raises(ValueError, match='链接数量异常'):
        src.fetch_awarded(cache)


def test_later_probe_succeeds(plugin, monkeypatch):
    host = Host(plugin)
    monkeypatch.setattr(host, 'find_by_numbers', lambda ns: [])
    numbers = [f'AAA-{i:03}' for i in range(plugin.MIN_ITEMS['weekly_hot'])]
    monkeypatch.setattr(plugin, 'fetch', lambda k, p: numbers)
    def probe(n):
        host.imports.append(n)
        if n.endswith('000'):
            raise RuntimeError('first title missing')
        return object()
    monkeypatch.setattr(host, 'import_movie_by_number', probe)
    result = host.registration.jobs[1].build_executor({'board_key':'weekly_hot'})(host)
    assert result['stored_items'] == len(numbers) and host.imports == ['AAA-000','AAA-001']
    assert host.calls == [('weekly_hot', 'all', numbers)]


def test_unwritable_cache(plugin, monkeypatch, tmp_path, caplog):
    src = importlib.import_module('sakuramedia_javranking.source')
    def download(url, accept):
        if accept == 'text/markdown':
            return f'Canonical HTML: {src.SITE}{src.AWARDED}/\n' + '\n'.join(
                f'- [T]({src.SITE}videos/{i}/)' for i in range(100))
        return f'<p class="video-code">AAA-{url.split("/")[-2]}</p>'
    monkeypatch.setattr(src, 'download', download)
    monkeypatch.setattr(src.time, 'sleep', lambda _: None)
    def denied(**kwargs):
        raise PermissionError('read only')
    monkeypatch.setattr(src.tempfile, 'TemporaryDirectory', denied)
    assert len(src.fetch_awarded(tmp_path / 'cache')) == 100
    assert caplog.text.count('无法写入番号缓存') == 1


@pytest.mark.parametrize('kind,expected', [('eof',3), ('403',1), ('cert',1), ('oversize',1)])
def test_retry_policy(plugin, monkeypatch, kind, expected):
    src = importlib.import_module('sakuramedia_javranking.source')
    exc = {'eof': src.URLError(src.ssl.SSLEOFError('eof')),
           '403': src.HTTPError(src.BASE,403,'forbidden',{},None),
           'cert': src.URLError(src.ssl.SSLCertVerificationError('cert')),
           'oversize': ValueError('oversize')}[kind]
    calls, delays = [], []
    def once(*args):
        calls.append(args)
        if kind == 'eof' and len(calls) == 3:
            return 'OK'
        raise exc
    monkeypatch.setattr(src, '_download_once', once)
    monkeypatch.setattr(src.time, 'sleep', delays.append)
    if kind == 'eof':
        assert src.download(src.BASE, 'text/markdown') == 'OK'
    else:
        with pytest.raises(RuntimeError):
            src.download(src.BASE, 'text/markdown')
    assert len(calls) == expected
    assert delays == ([1, 2] if kind == 'eof' else [])
