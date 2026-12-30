"""JavRanking public Markdown source helpers (no media downloads)."""
import json, logging, re, ssl, subprocess, tempfile, time, shutil
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

SITE='https://javranking.cc/zh-hans/'
BASE=SITE+'rankings/'
DIRECTORY_URL=BASE+'index.md'
AWARDED='most-awarded-videos'
TOP_COUNT=100
LIMIT=2*1024*1024
UA='SakuraMedia-JavRanking/2.1.1'
BOARDS={
 'weekly_hot':('JavRanking 本周热播','javranking-hottest-top250-weekly'),
 'javlibrary_monthly':('JavLibrary 月度 TOP100','javlibrary-monthly'),
 'fanza_monthly':('FANZA 月榜','dmm-monthly'),
 'javdb_censored_monthly':('JavDB 有码月榜','javdb-censored-monthly'),
 'awarded':('全站神作总榜 TOP100',AWARDED),
 'javlibrary':('JavLibrary TOP250','javlibrary-top250'),
 'javdb_top250':('JavDB TOP250 总榜','javdb-top250'),
}
MIN_ITEMS={'weekly_hot':200,'javlibrary_monthly':80,'fanza_monthly':70,'javdb_censored_monthly':50,'awarded':100,'javlibrary':200,'javdb_top250':200}
MONTHLY_BOARDS={'javlibrary_monthly':'javlibrary-monthly','fanza_monthly':'dmm-monthly','javdb_censored_monthly':'javdb-censored-monthly'}
_MONTHLY_RE=re.compile(r'^(?P<prefix>[a-z0-9-]+)-(\d{4})-(\d{2})$')
_LINK_RE=re.compile(r'\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)')

@dataclass(frozen=True)
class BoardSelection:
    board_key:str
    slug:str
    period:str='all'

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args): return None

def download(url, accept='text/markdown'):
    if not url.startswith(BASE) and not url.startswith(SITE): raise ValueError('拒绝访问非 JavRanking 地址')
    for attempt in range(3):
        try: return _download_once(url,accept)
        except (OSError,ValueError,subprocess.TimeoutExpired) as exc:
            reason=exc.reason if isinstance(exc,URLError) else exc
            transient=isinstance(reason,(TimeoutError,ConnectionResetError,ssl.SSLEOFError,UnicodeDecodeError))
            if isinstance(exc,HTTPError): transient=exc.code in (502,503,504)
            if not transient or attempt==2: raise RuntimeError(f'JavRanking 请求失败 {url}: {exc}') from exc
            time.sleep(2**attempt)

def _download_once(url,accept):
    curl=shutil.which('curl')
    try:
        if curl:
            with tempfile.TemporaryFile() as errfile:
                proc=subprocess.Popen([curl,'-q','--fail','--silent','--show-error','--max-time','25','--user-agent',UA,'-H',f'Accept: {accept}',url],stdout=subprocess.PIPE,stderr=errfile)
                chunks=[]; size=0
                try:
                    assert proc.stdout is not None
                    while True:
                        chunk=proc.stdout.read(min(64*1024,LIMIT+1-size))
                        if not chunk: break
                        chunks.append(chunk); size+=len(chunk)
                        if size>LIMIT: proc.kill(); raise ValueError('响应超过 2 MiB 上限')
                    code=proc.wait(timeout=30)
                except Exception:
                    proc.kill(); proc.wait(); raise
                if code:
                    errfile.seek(0); detail=errfile.read(1024).decode(errors='replace').strip()
                    if code in (28,52,55,56): raise ConnectionResetError(detail or f'curl {code}')
                    raise OSError(detail or f'curl 请求失败（退出码 {code}）')
            raw=b''.join(chunks)
        else:
            req=Request(url,headers={'User-Agent':UA,'Accept':accept})
            with build_opener(NoRedirect()).open(req,timeout=25) as response: raw=response.read(LIMIT+1)
        if len(raw)>LIMIT: raise ValueError('响应超过 2 MiB 上限')
        return raw.decode('utf-8-sig')
    except subprocess.TimeoutExpired as exc: raise TimeoutError('curl 请求超时') from exc

def _canonical(doc,url): return f'Canonical HTML: {url}' in doc.splitlines() or f'Canonical: {url}' in doc.splitlines()

def read_directory():
    doc=download(DIRECTORY_URL)
    if not any(_canonical(doc,u) for u in (BASE,BASE+'index.md',BASE+'index.html')): raise ValueError('排行榜目录 canonical 校验失败')
    return doc

def list_monthly_periods(prefix,doc,today=None):
    today=today or date.today()
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',prefix): raise ValueError('月榜前缀不合法')
    if not any(_canonical(doc,u) for u in (BASE,BASE+'index.md',BASE+'index.html')): raise ValueError('排行榜目录 canonical 校验失败')
    found={}
    for link in _LINK_RE.findall(doc):
        parsed=urlsplit(link)
        if parsed.scheme or parsed.netloc:
            if parsed.scheme!='https' or parsed.netloc!='javranking.cc' or not parsed.path.startswith('/zh-hans/rankings/'): continue
            slug=parsed.path.rstrip('/').rsplit('/',1)[-1].removesuffix('.md')
        else: slug=link.split('#')[0].split('?')[0].rstrip('/').rsplit('/',1)[-1].removesuffix('.md')
        m=_MONTHLY_RE.fullmatch(slug)
        if m and m.group('prefix')==prefix:
            y,mo=int(m.group(2)),int(m.group(3))
            if 2000<=y<=today.year and 1<=mo<=12 and (y,mo)<=(today.year,today.month): found[f'{y:04d}-{mo:02d}']=slug
    return dict(sorted(found.items(),reverse=True))

def resolve_monthly_prefix(prefix,doc,today=None,period=None):
    today=today or date.today()
    if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',prefix): raise ValueError('月榜前缀不合法')
    if not any(_canonical(doc,u) for u in (BASE,BASE+'index.md',BASE+'index.html')): raise ValueError('排行榜目录 canonical 校验失败')
    found=list_monthly_periods(prefix,doc,today)
    if not found: raise ValueError(f'{prefix}: 没有已发布的有效月份')
    selected=period or max(found)
    if selected not in found: raise ValueError(f'{prefix}: MD 目录中没有发布 {selected} 月份')
    return found[selected],selected

class TableRowError(ValueError):
    """A transient partial row while the upstream table is being generated."""


def fetch_table(slug):
    for attempt in range(3):
        try:
            return parse_table(download(BASE + slug + '.md'), slug)
        except TableRowError:
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def parse_table(doc,slug):
    if not _canonical(doc,BASE+slug+'/'): raise ValueError(f'{slug}: canonical 页面校验失败')
    lines=doc.splitlines()
    header=next((i for i,l in enumerate(lines) if [x.strip() for x in l.strip('| ').split('|')][:2]==['Rank','Code']),None)
    if header is None or header+1>=len(lines) or not re.match(r'^\|\s*:?-+:?\s*\|',lines[header+1]): raise ValueError(f'{slug}: 未找到 Rank / Code 表格')
    rows=[]; skipped=0
    for line in lines[header+2:]:
        if not line.strip(): break
        cells=line.strip().split('|',3)
        if len(cells)!=4 or cells[0] or not re.fullmatch('[0-9]+', cells[1].strip()) or not cells[3].strip().endswith('|'):
            raise TableRowError(f'{slug}: 榜单行格式变化')
        rank=int(cells[1]); code=cells[2].strip().upper()
        if rank<1: raise ValueError('非法名次')
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9._+ -]{0,63}',code) or not any(c.isdigit() for c in code): skipped+=1; continue
        rows.append((rank,code))
    if not rows or skipped*10>len(rows)+skipped: raise ValueError(f'{slug}: 空榜或无效番号比例过高')
    return list(dict.fromkeys(c for _,c in sorted(rows, key=lambda row: row[0])))

class VideoCodeParser(HTMLParser):
    def __init__(self): super().__init__(); self.capture=None; self.codes=[]
    def handle_starttag(self,tag,attrs):
        if tag=='p' and 'video-code' in (dict(attrs).get('class') or '').split(): self.capture=[]
    def handle_data(self,data):
        if self.capture is not None: self.capture.append(data)
    def handle_endtag(self,tag):
        if tag=='p' and self.capture is not None: self.codes.append(''.join(self.capture).strip().upper()); self.capture=None

def fetch_awarded(cache_path=None):
    """Read awarded video codes directly from the canonical Markdown list.

    cache_path remains an optional compatibility argument for plugin.py callers;
    the Markdown now contains the codes, so detail-page lookups and the old
    ID-to-code cache are no longer needed.
    """
    doc=download(SITE+AWARDED+'.md')
    if not _canonical(doc,SITE+AWARDED+'/'):
        raise ValueError('神作榜 canonical 校验失败')
    numbers=[]
    video_ids=[]
    for line in doc.splitlines():
        match=re.match(r'^\s*-\s+\[([^\]]+)\]\((https://javranking\.cc/zh-hans/videos/[0-9]{1,12}/)\)\s*$',line)
        if not match:
            continue
        label,url=match.groups()
        parsed=urlsplit(url)
        if parsed.scheme!='https' or parsed.netloc!='javranking.cc' or not re.fullmatch(r'/zh-hans/videos/[0-9]{1,12}/',parsed.path):
            raise ValueError('神作榜包含非预期影片链接')
        if ':' not in label:
            raise ValueError('神作榜 Markdown 记录缺少番号分隔符')
        code=label.split(':',1)[0].strip().upper()
        if not re.fullmatch(r'[A-Z0-9][A-Z0-9._+ -]{0,63}',code) or not any(c.isdigit() for c in code):
            raise ValueError(f'神作榜存在无效番号：{code!r}')
        numbers.append(code)
        video_ids.append(parsed.path.rstrip('/').rsplit('/',1)[-1])
    if len(numbers)!=TOP_COUNT:
        raise ValueError(f'神作榜 Markdown 仅解析到 {len(numbers)} 条影片（应为 {TOP_COUNT} 条）')
    if len(set(video_ids))!=TOP_COUNT:
        raise ValueError('神作榜影片详情链接重复')
    if len(set(numbers))!=TOP_COUNT:
        raise ValueError('神作榜番号重复')
    return numbers

def parse_javdb_top250_years(doc,today=None):
    """Extract published JavDB TOP250 years from the canonical directory Markdown."""
    today=today or date.today()
    if not _canonical(doc,BASE) and not _canonical(doc,BASE+'index.md') and not _canonical(doc,BASE+'index.html'):
        raise ValueError('排行榜目录 canonical 校验失败')
    years=set()
    for link in _LINK_RE.findall(doc):
        parsed=urlsplit(link)
        if parsed.scheme or parsed.netloc:
            if parsed.scheme!='https' or parsed.netloc!='javranking.cc' or not parsed.path.startswith('/zh-hans/rankings/'):
                continue
            slug=parsed.path.rstrip('/').rsplit('/',1)[-1].removesuffix('.md')
        else:
            slug=link.split('#')[0].split('?')[0].rstrip('/').rsplit('/',1)[-1].removesuffix('.md')
        match=re.fullmatch(r'javdb-top250-(20\d{2})',slug)
        if match:
            year=int(match.group(1))
            if 2008<=year<=today.year:
                years.add(str(year))
    return tuple(sorted(years,reverse=True))



def load_period_cache(path, monthly_board_keys):
    """Load discovered ranking periods; return a consistently shaped empty cache on failure."""
    empty={'years':(), 'months':{key:() for key in monthly_board_keys}}
    try:
        raw=json.loads(Path(path).read_text('utf-8'))
        years=raw.get('years',{}).get('javdb_top250',[])
        if not isinstance(years,list) or any(not isinstance(y,str) or len(y)!=4 or not y.isdigit() for y in years):
            years=[]
        today = date.today()
        years = [y for y in years if y.isascii() and 2008 <= int(y) <= today.year]
        months_raw=raw.get('months',{})
        months={}
        for key in monthly_board_keys:
            values=months_raw.get(key,[]) if isinstance(months_raw,dict) else []
            if isinstance(values,list) and all(isinstance(v,str) and re.fullmatch(r'20\d{2}-(0[1-9]|1[0-2])',v) for v in values):
                months[key]=tuple(sorted({v for v in values if v.isascii() and v <= today.strftime('%Y-%m')},reverse=True))
            else:
                months[key]=()
        return {'years':tuple(sorted(set(years),reverse=True)),'months':months}
    except (OSError,ValueError,TypeError,AttributeError):
        return empty


def fetch_builtin(key,period='all',directory_doc=None,cache_path=None,*,cached_months=None):
    if key not in BOARDS: raise ValueError(f'未知内置榜单：{key}')
    if key=='awarded': numbers=fetch_awarded(cache_path); slug=AWARDED; selected='all'
    elif key in MONTHLY_BOARDS:
        if cached_months is not None:
            if period not in cached_months or not re.fullmatch(r'20[0-9]{2}-(0[1-9]|1[0-2])', period):
                raise ValueError(f'{key}: invalid cached month {period}')
            slug, selected = f'{MONTHLY_BOARDS[key]}-{period}', period
        else:
            slug,selected=resolve_monthly_prefix(MONTHLY_BOARDS[key],directory_doc or read_directory(),period=None if period in ('','all') else str(period))
        numbers=fetch_table(slug)
    else:
        if key=='weekly_hot':
            if period!='weekly': raise ValueError('本周热播只支持 weekly 周期')
            slug=BOARDS[key][1]; selected='weekly'
        elif key=='javdb_top250' and re.fullmatch(r'20\d{2}',str(period)):
            year=int(period)
            if not 2008<=year<=date.today().year: raise ValueError(f'不支持的 JavDB TOP250 年份：{period}')
            slug=f'javdb-top250-{period}'
            selected=str(period)
        else:
            if period not in ('','all'): raise ValueError('固定榜单只支持 all 周期')
            slug=BOARDS[key][1]; selected='all'
        numbers=fetch_table(slug)
    minimum=MIN_ITEMS[key]
    if len(numbers)<minimum: raise ValueError(f'{BOARDS[key][0]} 仅抓到 {len(numbers)} 个番号（至少 {minimum} 个）')
    return numbers,BoardSelection(key,slug,selected)

def fetch_custom(board, directory_doc=None):
    if board.get('monthly_prefix'):
        slug,period=resolve_monthly_prefix(board['monthly_prefix'],directory_doc or read_directory())
    else: slug,period=board['slug'],'all'
    numbers=fetch_table(slug)
    if len(numbers)<board['min_items']: raise ValueError(f"{board['name']} 仅抓到 {len(numbers)} 个番号（至少 {board['min_items']} 个）")
    return numbers,BoardSelection(board['key'],slug,str(board.get('period') or 'all'))
