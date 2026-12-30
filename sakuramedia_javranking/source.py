"""Read public ranking metadata, without fetching images or media."""
import json
import logging
import re
import ssl
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


SITE = 'https://javranking.cc/zh-hans/'
BASE = SITE + 'rankings/'
AWARDED = 'most-awarded-videos'
TOP_COUNT = 100
DIRECTORY_URL = BASE + 'index.md'
AWARDED_LINK = re.compile(r'^- \[.+\]\(' + re.escape(SITE) + r'videos/([0-9]{1,12})/\)\s*$')
AWARDED_CODE = re.compile(r'[A-Z0-9][A-Z0-9._+ -]{0,63}')
LIMIT = 2 * 1024 * 1024
UA = 'SakuraMedia-JavRanking/1.0'

# These bounds are deliberately per board: a short response is a failed
# update, while the public boards do not all have the same catalogue size.
MIN_ITEMS = {
    'weekly_hot': 200,
    'javlibrary_monthly': 80,
    'fanza_monthly': 70,
    'javdb_censored_monthly': 50,
    'awarded': 100,
    'javlibrary': 200,
    'javdb_top250': 200,
}

# Registration and UI discovery never depend on the network.  Dict insertion
# order is the public order of the seven boards.
BOARDS = {
    'weekly_hot': ('JavRanking 本周热播', 'javranking-hottest-top250-weekly'),
    'javlibrary_monthly': ('JavLibrary 月度 TOP100', 'javlibrary-monthly'),
    'fanza_monthly': ('FANZA 月榜', 'dmm-monthly'),
    'javdb_censored_monthly': ('JavDB 有码月榜', 'javdb-censored-monthly'),
    'awarded': ('全站神作总榜 TOP100', AWARDED),
    'javlibrary': ('JavLibrary TOP250', 'javlibrary-top250'),
    'javdb_top250': ('JavDB TOP250 总榜', 'javdb-top250'),
}

MONTHLY_BOARDS = {
    'javlibrary_monthly': 'javlibrary-monthly',
    'fanza_monthly': 'dmm-monthly',
    'javdb_censored_monthly': 'javdb-censored-monthly',
}
_MONTHLY_SLUG = re.compile(r'^(javlibrary-monthly|dmm-monthly|javdb-censored-monthly)-(\d{4})-(\d{2})$')
_MARKDOWN_LINK = re.compile(r'\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
_CANONICAL_DIRECTORY = re.compile(r'^Canonical(?: HTML)?:\s*(\S+)\s*$')


@dataclass(frozen=True)
class BoardSelection:
    board_key: str
    slug: str
    period: str = 'all'


def _canonical_directory_urls():
    """Return directory URLs accepted in a generated ranking index."""
    return {BASE, BASE + 'index.md', BASE + 'index.html'}


def _normalise_directory_link(raw):
    """Convert one safe Markdown ranking link into a site-relative path."""
    link = raw.strip().strip('<>')
    parsed = urlsplit(link)
    if parsed.scheme or parsed.netloc:
        if parsed.scheme != 'https' or parsed.netloc != urlsplit(SITE).netloc:
            return None
        path = parsed.path
    else:
        path = link.split('#', 1)[0].split('?', 1)[0]
        if path.startswith('./'):
            path = path[2:]
        if path.startswith('/'):
            expected = urlsplit(BASE).path
            if not path.startswith(expected):
                return None
            path = path[len(expected):]
    prefix = urlsplit(BASE).path
    if parsed.scheme or parsed.netloc:
        if not path.startswith(prefix):
            return None
        path = path[len(prefix):]
    path = path.strip('/')
    if path.endswith('.md'):
        path = path[:-3]
    return path if '/' not in path and path else None


def _directory_has_canonical(doc):
    for line in doc.splitlines():
        match = _CANONICAL_DIRECTORY.fullmatch(line.strip())
        if not match:
            continue
        canonical = match.group(1).rstrip('/') + '/'
        if canonical in _canonical_directory_urls():
            return True
    return False


def _today_period(today=None):
    today = today or date.today()
    return today.year, today.month


def _period_is_valid(year, month, today=None):
    if not 2000 <= year <= 9999 or not 1 <= month <= 12:
        return False
    current_year, current_month = _today_period(today)
    return (year, month) <= (current_year, current_month)


def resolve_monthly_slug(board_key, directory_doc, period=None, today=None):
    """Resolve a monthly board to the newest published ``(slug, period)``.

    ``directory_doc`` must be the canonical rankings directory.  A caller may
    pass ``period`` to request a published month explicitly; the directory is
    still authoritative, so an absent or malformed month fails closed.
    """
    if board_key not in MONTHLY_BOARDS:
        raise ValueError(f'{board_key}: 不是动态月榜')
    if not isinstance(directory_doc, str) or not _directory_has_canonical(directory_doc):
        raise ValueError('未收到排行榜目录的 canonical 页面')

    expected_prefix = MONTHLY_BOARDS[board_key]
    candidates = set()
    for match in _MARKDOWN_LINK.finditer(directory_doc):
        slug = _normalise_directory_link(match.group(1))
        if slug is None:
            continue
        parsed = _MONTHLY_SLUG.fullmatch(slug)
        if parsed and parsed.group(1) == expected_prefix:
            year, month = int(parsed.group(2)), int(parsed.group(3))
            if _period_is_valid(year, month, today):
                candidates.add((year, month, slug))

    if period is not None and period != '':
        if not re.fullmatch(r'\d{4}-\d{2}', period):
            raise ValueError(f'{board_key}: 非法月份 {period!r}')
        wanted = tuple(map(int, period.split('-')))
        selected = [candidate for candidate in candidates if candidate[:2] == wanted]
        if not selected:
            raise ValueError(f'{board_key}: 目录没有已发布月份 {period}')
    else:
        selected = list(candidates)
    if not selected:
        raise ValueError(f'{board_key}: 目录没有有效的已发布月份')
    year, month, slug = max(selected)
    return slug, f'{year:04d}-{month:02d}'


def read_directory():
    """Read and return the canonical ranking directory Markdown document."""
    directory_doc = download(DIRECTORY_URL, 'text/markdown')
    if not _directory_has_canonical(directory_doc):
        raise ValueError('未收到排行榜目录的 canonical 页面')
    return directory_doc


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class TransientDownloadError(OSError):
    pass


def download(url, accept):
    for attempt in range(3):
        try:
            return _download_once(url, accept)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            reason = exc.reason if isinstance(exc, URLError) else exc
            transient = isinstance(reason, (TimeoutError, ConnectionResetError,
                                           ssl.SSLEOFError, TransientDownloadError))
            if isinstance(exc, HTTPError):
                transient = exc.code in (502, 503, 504)
            if isinstance(exc, UnicodeDecodeError):
                transient = True
            if not transient or attempt == 2:
                raise RuntimeError(f'JavRanking 请求失败 {url}: {exc}') from exc
            time.sleep(2 ** attempt)


def _download_once(url, accept):
    curl = shutil.which('curl')
    try:
        if curl:
            # Stream stdout and enforce LIMIT while receiving. curl's
            # --max-filesize depends on Content-Length and is not a hard cap for
            # chunked/unknown-length responses.
            with tempfile.TemporaryFile() as error_output:
                proc = subprocess.Popen(
                    [curl, '-q', '--fail', '--silent', '--show-error',
                     '--max-time', '25', '--user-agent', UA,
                     '-H', f'Accept: {accept}', url],
                    stdout=subprocess.PIPE, stderr=error_output,
                )
                chunks = []
                size = 0
                try:
                    assert proc.stdout is not None
                    while True:
                        chunk = proc.stdout.read(min(64 * 1024, LIMIT + 1 - size))
                        if not chunk:
                            break
                        chunks.append(chunk)
                        size += len(chunk)
                        if size > LIMIT:
                            proc.kill()
                            raise ValueError('响应超过 2 MiB 上限')
                    return_code = proc.wait(timeout=30)
                except Exception:
                    proc.kill()
                    proc.wait()
                    raise
                if return_code:
                    error_output.seek(0)
                    detail = error_output.read(1024).decode(errors='replace').strip()
                    if return_code in (28, 52, 55, 56):
                        raise TransientDownloadError(detail or f'curl {return_code}')
                    raise OSError(detail or f'curl 请求失败（退出码 {return_code}）')
            raw = b''.join(chunks)
        else:
            req = Request(url, headers={'User-Agent': UA, 'Accept': accept})
            with build_opener(NoRedirect()).open(req, timeout=25) as response:
                raw = response.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError('响应过大')
        return raw.decode('utf-8-sig')
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError('curl 请求超时') from exc


def parse_table(doc, slug):
    lines = doc.splitlines()
    if 'Canonical HTML: ' + BASE + slug + '/' not in lines:
        raise ValueError(f'{slug}: 未收到该榜的 Markdown 页面')
    header = next((i for i, line in enumerate(lines) if
                   [c.strip() for c in line.strip('| ').split('|')][:2] == ['Rank', 'Code']), None)
    if header is None or header + 1 >= len(lines) or not re.match(r'^\|\s*:?-+:?\s*\|', lines[header+1]):
        raise ValueError(f'{slug}: 未找到 Rank / Code 榜单表')
    rows = []
    skipped = 0
    for line in lines[header+2:]:
        if not line.strip():
            break
        cells = line.strip().split('|', 3)
        if len(cells) != 4 or cells[0] or not cells[1].strip().isascii() or not cells[1].strip().isdigit() or not cells[3].strip().endswith('|'):
            raise ValueError(f'{slug}: 榜单行格式变化')
        rank, code = int(cells[1]), cells[2].strip().upper()
        if rank < 1:
            raise ValueError(f'{slug}: 非法名次')
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9._+ -]{0,63}', code) or not any(c.isdigit() for c in code):
            # Some DMM products have a descriptive name instead of an identifier.
            skipped += 1
            continue
        rows.append((rank, code))
    if not rows:
        raise ValueError(f'{slug}: 榜单为空，取消更新')
    if skipped * 10 > len(rows) + skipped:
        raise ValueError(f'{slug}: 无效番号超过一成，取消更新')
    return list(dict.fromkeys(code for _, code in sorted(rows, key=lambda row: row[0])))


class VideoCodeParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.capture = None
        self.codes = []

    def handle_starttag(self, tag, attrs):
        if tag == 'p' and 'video-code' in (dict(attrs).get('class') or '').split():
            self.capture = []

    def handle_data(self, data):
        if self.capture is not None:
            self.capture.append(data)

    def handle_endtag(self, tag):
        if tag == 'p' and self.capture is not None:
            self.codes.append(''.join(self.capture).strip().upper())
            self.capture = None


def valid_code(code):
    return isinstance(code, str) and AWARDED_CODE.fullmatch(code) and any(c.isdigit() for c in code)


def parse_awarded_ids(doc):
    lines = doc.splitlines()
    if f'Canonical HTML: {SITE}{AWARDED}/' not in lines:
        raise ValueError('未收到全站神作总榜的 Markdown 页面')
    ids = [m[1] for line in lines if (m := AWARDED_LINK.fullmatch(line))]
    if len(ids) != TOP_COUNT or len(set(ids)) != TOP_COUNT:
        raise ValueError(f'神作榜链接数量异常（{len(ids)} 条），保留旧榜')
    return ids


def fetch_awarded(cache_path):
    ids = parse_awarded_ids(download(f'{SITE}{AWARDED}.md', 'text/markdown'))
    cache = {}
    if cache_path is not None:
        try:
            saved = json.loads(cache_path.read_text('utf-8'))
            if isinstance(saved, dict):
                cache = {key: saved[key] for key in ids if key in saved and valid_code(saved[key])}
        except (FileNotFoundError, ValueError):
            pass
        except OSError as exc:
            logging.getLogger(__name__).warning('无法读取番号缓存，本次使用内存：%s', exc)
            cache_path = None
    for key in ids:
        if key in cache:
            continue
        parser = VideoCodeParser()
        parser.feed(download(f'{SITE}videos/{key}/', 'text/html'))
        parser.close()
        if len(parser.codes) != 1 or not valid_code(parser.codes[0]):
            raise ValueError(f'神作榜影片 {key} 缺少唯一有效番号，保留旧榜')
        cache[key] = parser.codes[0]
        if cache_path is not None:
            # Checkpoint resolved IDs, so a transient error does not force a full restart.
            try:
                with tempfile.TemporaryDirectory(dir=cache_path.parent) as tmp:
                    pending = Path(tmp) / 'numbers.json'
                    pending.write_text(json.dumps(cache), encoding='utf-8')
                    pending.replace(cache_path)
            except OSError as exc:
                logging.getLogger(__name__).warning('无法写入番号缓存，本次使用内存：%s', exc)
                cache_path = None
        time.sleep(0.35)
    numbers = [cache[key] for key in ids]
    if len(set(numbers)) != TOP_COUNT:
        raise ValueError('神作榜番号有重复，保留旧榜')
    return numbers


def fetch_with_selection(board_key, period='', directory_doc=None):
    """Fetch a board and return ``(numbers, selection)``.

    The separate selection object lets a caller persist the actual monthly
    slug/period while ``fetch`` remains the stable list-returning API.
    """
    try:
        _, configured_slug = BOARDS[board_key]
    except KeyError as exc:
        raise ValueError(f'未知榜单 board_key: {board_key}') from exc
    if board_key in MONTHLY_BOARDS:
        if directory_doc is None:
            directory_doc = read_directory()
        requested_period = period if period not in ('', 'all') else None
        slug, selected_period = resolve_monthly_slug(board_key, directory_doc, period=requested_period)
    else:
        slug, selected_period = configured_slug, 'all'
        if period not in ('', 'all'):
            raise ValueError(f'{board_key}: 固定榜单只支持 period=all')
    table_error = None
    for attempt in range(3):
        try:
            numbers = parse_table(download(BASE + slug + '.md', 'text/markdown'), slug)
            table_error = None
            break
        except ValueError as exc:
            table_error = exc
            # A generated page can be complete enough to pass canonical checks
            # while its table is still being updated. Re-read only this board.
            if '榜单行格式变化' not in str(exc) or attempt == 2:
                raise
            time.sleep(2 ** attempt)
    if table_error is not None:
        raise table_error
    minimum = MIN_ITEMS[board_key]
    if len(numbers) < minimum:
        raise ValueError(f'{BOARDS[board_key][0]} 仅抓到 {len(numbers)} 个番号（至少 {minimum} 个）')
    return numbers, BoardSelection(board_key, slug, selected_period)


def fetch(board_key, period=''):
    """Fetch and validate one board, returning its complete ranked numbers."""
    return fetch_with_selection(board_key, period)[0]
