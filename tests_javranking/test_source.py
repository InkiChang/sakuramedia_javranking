"""Offline tests for the JavRanking source layer."""
import importlib
import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def source():
    path = Path(__file__).parents[1] / 'sakuramedia_javranking' / 'source.py'
    spec = importlib.util.spec_from_file_location('javranking_source_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def directory(*links, canonical='https://javranking.cc/zh-hans/rankings/'):
    return '\n'.join([
        f'Canonical HTML: {canonical}',
        '',
        *[f'- [{link.rsplit("/", 1)[-1]}]({link})' for link in links],
    ])


def table(source, slug, count):
    rows = '\n'.join(f'| {rank} | AAA-{rank:03} | Title |' for rank in range(1, count + 1))
    return (f'Canonical HTML: {source.BASE}{slug}/\n\n'
            '| Rank | Code | Title |\n| ---: | --- | --- |\n' + rows + '\n')


@pytest.mark.parametrize('board_key,prefix', [
    ('javlibrary_monthly', 'javlibrary-monthly'),
    ('fanza_monthly', 'dmm-monthly'),
    ('javdb_censored_monthly', 'javdb-censored-monthly'),
])
def test_resolve_latest_month_and_filter_future(source, board_key, prefix):
    doc = directory(
        f'{prefix}-2026-09.md', f'{prefix}-2026-11.md',
        f'{prefix}-2026-12.md', f'{prefix}-2027-01.md',
        f'{prefix}-2026-13.md', f'{prefix}-bad.md',
    )
    slug, period = source.resolve_monthly_slug(board_key, doc, today=source.date(2026, 12, 13))
    assert slug == f'{prefix}-2026-12'
    assert period == '2026-12'


def test_fanza_maps_to_dmm_slug(source):
    doc = directory('dmm-monthly-2026-10.md', 'dmm-monthly-2026-11.md')
    assert source.resolve_monthly_slug('fanza_monthly', doc, today=source.date(2026, 12, 13)) == (
        'dmm-monthly-2026-11', '2026-11')


def test_monthly_selection_can_request_published_period(source):
    doc = directory('javlibrary-monthly-2026-10.md', 'javlibrary-monthly-2026-11.md')
    assert source.resolve_monthly_slug('javlibrary_monthly', doc, period='2026-10') == (
        'javlibrary-monthly-2026-10', '2026-10')


@pytest.mark.parametrize('doc', [
    directory('javlibrary-monthly-2027-01.md'),
    directory('javlibrary-monthly-2026-13.md'),
    directory('javlibrary-monthly-bad.md'),
    'Canonical HTML: https://example.invalid/rankings/\n- [x](javlibrary-monthly-2026-11.md)',
])
def test_monthly_selection_rejects_no_valid_candidate(source, doc):
    with pytest.raises(ValueError):
        source.resolve_monthly_slug('javlibrary_monthly', doc, today=source.date(2026, 12, 13))


def test_monthly_selection_rejects_directory_format_change(source):
    with pytest.raises(ValueError, match='canonical'):
        source.resolve_monthly_slug(
            'javlibrary_monthly',
            '- [javlibrary-monthly-2026-11.md](javlibrary-monthly-2026-11.md)',
        )


def test_fetch_dynamic_reads_directory_and_reports_selection(source, monkeypatch):
    calls = []
    doc = directory('dmm-monthly-2026-11.md', 'dmm-monthly-2026-12.md')

    def download(url, accept):
        calls.append((url, accept))
        if url == source.DIRECTORY_URL:
            return doc
        return table(source, 'dmm-monthly-2026-12', source.MIN_ITEMS['fanza_monthly'])

    monkeypatch.setattr(source, 'download', download)
    numbers, selection = source.fetch_with_selection('fanza_monthly', period='all')
    assert len(numbers) == source.MIN_ITEMS['fanza_monthly']
    assert selection.slug == 'dmm-monthly-2026-12'
    assert selection.period == '2026-12'
    assert calls == [
        (source.DIRECTORY_URL, 'text/markdown'),
        (source.BASE + 'dmm-monthly-2026-12.md', 'text/markdown'),
    ]


def test_each_board_has_independent_minimum(source):
    assert list(source.BOARDS) == [
        'weekly_hot', 'javlibrary_monthly', 'fanza_monthly',
        'javdb_censored_monthly', 'awarded', 'javlibrary', 'javdb_top250',
    ]
    assert source.MIN_ITEMS == {
        'weekly_hot': 200,
        'javlibrary_monthly': 80,
        'fanza_monthly': 70,
        'javdb_censored_monthly': 50,
        'awarded': 100,
        'javlibrary': 200,
        'javdb_top250': 200,
    }


def test_static_boards_use_fixed_slugs_and_safety_floor(source, monkeypatch):
    calls = []

    def download(url, accept):
        calls.append(url)
        slug = url.removeprefix(source.BASE).removesuffix('.md')
        return table(source, slug, source.MIN_ITEMS['javdb_top250'])

    monkeypatch.setattr(source, 'download', download)
    numbers = source.fetch('javdb_top250')
    assert numbers == [f'AAA-{rank:03}' for rank in range(1, 201)]
    assert calls == [source.BASE + 'javdb-top250.md']


def test_static_short_page_fails_closed(source, monkeypatch):
    monkeypatch.setattr(source, 'download', lambda url, accept: table(source, 'javlibrary-top250', 199))
    with pytest.raises(ValueError, match='至少 200'):
        source.fetch('javlibrary')
