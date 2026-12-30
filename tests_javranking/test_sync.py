"""Offline job tests with a minimal host and no network."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch, call

from sakuramedia_javranking import source

contracts = NS(PluginExtension=NS, PluginRankingBoard=NS, PluginRankingSource=NS,
               PluginRegistration=NS, RANKING_SOURCE_EXTENSION_KEY='ranking')
with patch.dict(sys.modules, {'src.plugins': contracts, 'src.scheduler.contracts': NS(JobDefinition=NS)}):
    from sakuramedia_javranking import plugin


def directory(month):
    return f'Canonical HTML: {source.BASE}\n- [m](dmm-monthly-{month}.md)\n- [y](javdb-top250-2024.md)'


def table(slug, count=200):
    return (f'Canonical HTML: {source.BASE}{slug}/\n| Rank | Code | Title |\n| --- | --- | --- |\n'
            + ''.join(f'| {i} | AAA-{i} | Title |\n' for i in range(1, count + 1)))


class SyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.host = NS(data_dir=Path(temp.name), movies=NS(find_by_numbers=bool),
                       i18n=NS(t=lambda key, default, **kw: default.format(**kw)),
                       sync_ranking_board=Mock(return_value={}))
        self.reporter = Mock()
        self.directory = self.enter_patch(plugin, 'read_directory', return_value=directory('2024-02'))
        self.enter_patch(source, 'download', side_effect=lambda url: table(Path(url).stem))

    def enter_patch(self, obj, name, **kwargs):
        p = patch.object(obj, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def register(self, *keys, custom=None):
        self.host.settings = dict(builtin_boards={k: k in keys for k in source.BOARDS},
                                  custom_boards_json=json.dumps(custom or []),
                                  javdb_top250_years_json='{"2024":true}')
        reg = plugin.register(self.host)
        self.boards = {b.key: b for b in reg.extensions[0].data.boards}
        self.batch, self.manual = [j.handler for j in reg.jobs]

    def test_cold_manual_then_withdrawn_month_and_offline_restart(self):
        self.register('fanza_monthly', 'javdb_top250')
        self.manual(self.reporter, dict(board_key='javdb_top250', period='2024'))
        self.manual(self.reporter, dict(board_key='fanza_monthly', period='all'))
        self.assertEqual(self.host.sync_ranking_board.call_args.kwargs['period'], '2024-02')
        self.directory.return_value = directory('2024-01')
        self.batch(self.reporter, {})
        self.assertEqual(self.boards['fanza_monthly'].default_period, '2024-01')
        self.register('fanza_monthly')
        self.directory.side_effect = RuntimeError('offline')
        self.manual(self.reporter, dict(board_key='fanza_monthly'))
        self.assertEqual(self.host.sync_ranking_board.call_args.kwargs['period'], '2024-01')

    def test_read_only_cache_still_syncs(self):
        self.register('fanza_monthly')
        with self.assertLogs(level='WARNING'), patch.object(Path, 'replace', side_effect=PermissionError('readonly')):
            self.batch(self.reporter, {})
        self.assertEqual(list(self.host.data_dir.iterdir()), [])
        self.assertEqual(self.host.sync_ranking_board.call_args.kwargs['period'], '2024-02')

    def test_future_cache_entries_do_not_hide_valid_month(self):
        cache = self.host.data_dir / 'javranking-periods.json'
        cache.write_text(json.dumps({'months': {'fanza_monthly': ['2099-01', '2024-01']}}))
        self.register('fanza_monthly')
        self.directory.side_effect = RuntimeError('offline')
        self.batch(self.reporter, {})
        self.assertEqual(self.host.sync_ranking_board.call_args.kwargs['period'], '2024-01')

    def test_invalid_directory_does_not_use_cached_month(self):
        self.register('fanza_monthly')
        self.batch(self.reporter, {})
        self.directory.side_effect = ValueError('canonical')
        with self.assertRaisesRegex(RuntimeError, 'canonical'):
            self.batch(self.reporter, {})
        self.host.sync_ranking_board.assert_called_once()

    def test_fixed_only_and_legacy_weekly(self):
        self.register('weekly_hot')
        self.directory.side_effect = RuntimeError('offline')
        self.batch(self.reporter, {})
        self.manual(self.reporter, dict(board_key='weekly_hot', period='all'))
        self.directory.assert_not_called()
        self.assertEqual(self.host.sync_ranking_board.call_args.kwargs['period'], 'weekly')

    def test_single_item_custom(self):
        self.register(custom=[dict(key='one', name='One', slug='one', min_items=1)])
        with patch.object(source, 'download', return_value=table('one', 1)):
            self.manual(self.reporter, dict(board_key='one'))
        self.host.sync_ranking_board.assert_called_once()

    def test_failed_month_does_not_block_fixed(self):
        self.register('fanza_monthly', 'javlibrary')
        self.directory.side_effect = RuntimeError('offline')
        with self.assertRaisesRegex(RuntimeError, 'fanza_monthly'):
            self.batch(self.reporter, {})
        self.assertEqual(self.host.sync_ranking_board.call_args.args[1], 'javlibrary')


class RetryTests(unittest.TestCase):
    @patch.object(source.time, 'sleep')
    def test_retry_limit_and_bad_canonical(self, sleep):
        with patch.object(source, 'download', return_value=table('one') + 'partial') as download:
            with self.assertRaises(ValueError):
                source.fetch_table('one')
            self.assertEqual(download.call_count, 3)
            with self.assertRaisesRegex(ValueError, 'canonical'):
                source.fetch_table('two')
            self.assertEqual(download.call_count, 4)

    @patch.object(source.time, 'sleep')
    def test_decode_then_success(self, sleep):
        err = UnicodeDecodeError('utf8', b'\xff', 0, 1, 'invalid')
        with patch.object(source, '_download_once', side_effect=[err, 'ok']):
            self.assertEqual(source.download(source.BASE), 'ok')
        sleep.assert_called_once_with(1)

    @patch.object(source.time, 'sleep')
    def test_table_retry_and_stable_ties(self, sleep):
        good = table('javlibrary-top250').replace('| 2 |', '| 1 |').replace('AAA-1 |', 'ZZZ-1 |')
        bad = good.replace('| 1 |', '| １ |')
        with patch.object(source, 'download', side_effect=[bad, bad, good]):
            self.assertEqual(source.fetch_builtin('javlibrary')[0][:2], ['ZZZ-1', 'AAA-2'])
        self.assertEqual(sleep.call_args_list, [call(1), call(2)])
