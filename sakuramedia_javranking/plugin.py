import json,logging
from tempfile import NamedTemporaryFile
from threading import RLock
from contextvars import ContextVar
from functools import partial
from pathlib import Path
from pydantic import BaseModel,ConfigDict,Field,field_validator
from src.plugins import PluginExtension,PluginRankingBoard,PluginRankingSource,PluginRegistration,RANKING_SOURCE_EXTENSION_KEY
from src.scheduler.contracts import JobDefinition
from .source import BOARDS,MIN_ITEMS,MONTHLY_BOARDS,fetch_builtin,fetch_custom,read_directory,parse_javdb_top250_years,list_monthly_periods,load_period_cache
from .settings import Settings

M=json.loads(Path(__file__).with_name('manifest.json').read_text('utf-8'))
SOURCE='javranking_cc'

def register(context):
    settings=Settings.model_validate(dict(context.settings))
    def tr(key, default, **params):
        return context.i18n.t(key, default=default, **params)
    board_names_i18n={
        'weekly_hot': {'zh-CN':'JavRanking 本周热播','en':'JavRanking Weekly Hot'},
        'javlibrary_monthly': {'zh-CN':'JavLibrary 月度 TOP100','en':'JavLibrary Monthly TOP100'},
        'fanza_monthly': {'zh-CN':'FANZA 月榜','en':'FANZA Monthly Ranking'},
        'javdb_censored_monthly': {'zh-CN':'JavDB 有码月榜','en':'JavDB Censored Monthly Ranking'},
        'awarded': {'zh-CN':'全站神作总榜 TOP100','en':'All-time Awarded TOP100'},
        'javlibrary': {'zh-CN':'JavLibrary TOP250','en':'JavLibrary TOP250'},
        'javdb_top250': {'zh-CN':'JavDB TOP250 总榜','en':'JavDB TOP250 Overall'},
    }
    custom=settings.custom_boards()
    custom_map={b.key:b.model_dump() for b in custom}
    all_names={k:v[0] for k,v in BOARDS.items()}
    all_names.update({b.key:b.name for b in custom})
    def board_label(key):
        return tr(f'board.{key}', all_names[key])
    enabled={k:getattr(settings.builtin_boards,k) for k in BOARDS}
    enabled.update({b.key:b.enabled for b in custom})
    enabled_years=settings.enabled_javdb_years()
    periods_cache=context.data_dir/'javranking-periods.json'

    def load_periods():
        return load_period_cache(periods_cache, MONTHLY_BOARDS)

    cached_periods=load_periods()
    discovered_years=list(cached_periods['years'])
    discovered_months=dict(cached_periods['months'])

    refresh_lock = RLock()

    def save_periods(years, months):
        payload = {'years': {'javdb_top250': years}, 'months': months}
        tmp = None
        try:
            periods_cache.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode='w', encoding='utf-8', dir=periods_cache.parent,
                                    prefix='javranking-', suffix='.tmp', delete=False) as stream:
                tmp = Path(stream.name)
                json.dump(payload, stream, ensure_ascii=False, indent=2)
            tmp.replace(periods_cache)
        except OSError as exc:
            logging.warning('Cannot persist JavRanking periods: %s', exc)
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError as exc:
                    logging.warning('Cannot remove temporary period cache: %s', exc)

    def refresh(reporter):
        # One complete snapshot per run; never mix withdrawn and current periods.
        with refresh_lock:
            try:
                doc = read_directory()
                months = {k: tuple(list_monthly_periods(prefix, doc))
                          for k, prefix in MONTHLY_BOARDS.items()}
                years = parse_javdb_top250_years(doc)
            except (RuntimeError, OSError) as exc:
                reporter.emit(text=tr('runtime.error.directory_refresh',
                                      'Directory unavailable, using cached periods: {error}', error=str(exc)))
                return dict(directory_doc=None, months=dict(discovered_months),
                            years=tuple(discovered_years), offline=True)
            discovered_years[:] = years
            discovered_months.update(months)
            for board in boards:
                if board.key in months:
                    board.default_period = next(iter(months[board.key]), None)
            save_periods(years, months)
            reporter.emit(text=tr('runtime.status.directory_updated',
                                  'Updated ranking periods ({year_count} years)', year_count=len(years)))
            return dict(directory_doc=doc, months=months, years=years)

    def year_enabled(period):
        return period in enabled_years and period in discovered_years

    snapshot=ContextVar('javranking_snapshot',default=None)
    def fetch_checked(key,period='all'):
        if key not in enabled or not enabled[key]: raise RuntimeError(tr('runtime.error.board_disabled','Board {board} is disabled',board=key))
        if key=='javdb_top250' and period!='all' and not year_enabled(str(period)):
            raise RuntimeError(tr('runtime.error.javdb_year_unavailable','JavDB TOP250 year {year} is disabled or has not been discovered',year=period))
        snap=snapshot.get()
        if snap and snap['key']==key and snap['period']==period: return list(snap['numbers'])
        try:
            if key in custom_map: numbers,_=fetch_custom(custom_map[key])
            else: numbers,_=fetch_builtin(key,period,cache_path=context.data_dir/'awarded-numbers.json' if key=='awarded' else None)
        except Exception as exc:
            raise RuntimeError(tr('runtime.error.source_fetch_failed','Failed to fetch {board} from JavRanking: {detail}',board=board_label(key),detail=str(exc))) from exc
        minimum=custom_map[key]['min_items'] if key in custom_map else MIN_ITEMS[key]
        if len(numbers)<minimum:
            raise RuntimeError(tr('runtime.error.too_few_items','{board} returned only {count} items; at least {minimum} are required. The existing ranking was kept.',board=board_label(key),count=len(numbers),minimum=minimum))
        return numbers

    def should_fetch_javdb(period,has_items):
        if not enabled.get('javdb_top250',False): return False
        if period=='all': return True
        return year_enabled(str(period))

    def sync_one(reporter,params,round_cache=None):
        key=params.get('board_key') if isinstance(params,dict) else getattr(params,'board_key',None)
        period=params.get('period','auto') if isinstance(params,dict) else getattr(params,'period','auto')
        period=str(period or 'auto').strip().lower()
        if key not in all_names: raise ValueError(tr('runtime.error.unknown_board','Unknown board_key. Valid values: {keys}',keys=', '.join(all_names)))
        if not enabled[key]: raise ValueError(tr('runtime.error.board_disabled','Board {board} is disabled',board=board_label(key)))
        if period == 'all' and (key in MONTHLY_BOARDS or key == 'weekly_hot'):
            period = 'auto'  # Legacy v2.0 job parameters; leave old partitions intact.
        if round_cache is None and (key in MONTHLY_BOARDS or
                                    (key == 'javdb_top250' and period not in ('auto', 'all'))):
            round_cache = refresh(reporter)
        months = (round_cache or {}).get('months', {}).get(key, ())
        if period=='auto':
            if key in custom_map: period=custom_map[key]['period']
            elif key in MONTHLY_BOARDS:
                if not months: raise ValueError(tr('runtime.error.monthly_period_unknown','{board} has no discovered YYYY-MM period yet',board=board_label(key),period=period))
                period=months[0]
            elif key=='weekly_hot': period='weekly'
            else: period='all'
        if key in custom_map and period!=custom_map[key]['period']:
            raise ValueError(tr('runtime.error.custom_period','Custom board {board} only supports period {period}',board=board_label(key),period=custom_map[key]['period']))
        if key not in custom_map and key not in MONTHLY_BOARDS and key not in ('javdb_top250','weekly_hot') and period!='all': raise ValueError(tr('runtime.error.all_only','This board only supports the all period'))
        if key=='weekly_hot' and period!='weekly': raise ValueError(tr('runtime.error.weekly_only','Weekly Hot only supports the weekly period'))
        if key in MONTHLY_BOARDS and period not in months:
            raise ValueError(tr('runtime.error.monthly_period_unknown','{board} has not discovered period {period}; monthly boards only accept discovered YYYY-MM periods',board=board_label(key),period=period))
        if key=='javdb_top250' and period!='all' and not year_enabled(period):
            raise ValueError(tr('runtime.error.javdb_year_unavailable','JavDB TOP250 year {year} is disabled or has not been discovered',year=period))
        reporter.emit(text=tr('runtime.status.fetching','Fetching {board}{period_suffix}',board=board_label(key),period_suffix=(' '+period if period!='all' else '')))
        directory_doc=None
        is_monthly=(custom_map[key].get('monthly_prefix') is not None) if key in custom_map else key in ('javlibrary_monthly','fanza_monthly','javdb_censored_monthly')
        if is_monthly and round_cache is not None:
            if round_cache.get('error'):
                raise RuntimeError(round_cache['error'])
            if key in custom_map and round_cache.get('offline'):
                raise RuntimeError('Custom monthly boards require the live directory')
            directory_doc=round_cache['directory_doc']
        try:
            if key in custom_map: numbers,selection=fetch_custom(custom_map[key],directory_doc=directory_doc)
            else:
                cached = months if (round_cache or {}).get('offline') else None
                numbers,selection=fetch_builtin(key,period,directory_doc=directory_doc,cached_months=cached,
                                                cache_path=context.data_dir/'awarded-numbers.json' if key=='awarded' else None)
        except Exception as exc:
            raise RuntimeError(tr('runtime.error.source_fetch_failed','Failed to fetch {board} from JavRanking: {detail}',board=board_label(key),detail=str(exc))) from exc
        actual_period=selection.period
        if key in MONTHLY_BOARDS and actual_period!=period:
            period=actual_period
        probes=list(dict.fromkeys(numbers[i] for i in (0, min(1, len(numbers)-1), len(numbers)//4, len(numbers)//2, len(numbers)-1)))
        if not context.movies.find_by_numbers(probes):
            failures=[]
            for number in probes:
                try: context.import_movie_by_number(number)
                except PermissionError as exc: raise RuntimeError('元数据源目录权限不足，保留旧榜单') from exc
                except Exception as exc: failures.append(f'{number}: {type(exc).__name__}')
                else: break
            else: raise RuntimeError('候选影片均未解析，保留旧榜单；检查元数据源：'+', '.join(failures))
        token=snapshot.set({'key':key,'period':period,'numbers':tuple(numbers)})
        def on_board_progress(event):
            if not isinstance(event,dict):
                return
            reporter.emit(
                current=event.get('current'),
                total=event.get('total'),
                text=event.get('text'),
                summary_patch=event.get('summary_patch'),
                force=bool(event.get('force',False)),
            )
        try: result=context.sync_ranking_board(SOURCE,key,period=period,progress_callback=on_board_progress)
        finally: snapshot.reset(token)
        reporter.emit(text=str(result))
        if selection.period!=period: reporter.emit(text=tr('runtime.status.actual_period','Selected source period: {period}',period=selection.period))
        return result

    def sync_all(reporter,params):
        results = {}
        errors = []
        round_cache = {}
        need_years = enabled['javdb_top250'] and enabled_years
        if need_years or any(enabled[k] and (k in MONTHLY_BOARDS or custom_map.get(k, {}).get('monthly_prefix'))
                             for k in all_names):
            try:
                round_cache = refresh(reporter)
            except ValueError as exc:
                # Invalid canonical or malformed directory: fail closed for dynamic boards.
                round_cache = {'error': str(exc)}
                errors.append(str(exc))
            if need_years and not round_cache.get('years'):
                errors.append('javdb_top250: no annual periods available')
        targets=[]
        for key in all_names:
            if not enabled[key]: continue
            if key in MONTHLY_BOARDS:
                months=round_cache.get('months', {}).get(key, ())
                if not months:
                    errors.append(f'{key}: 没有可用的月榜周期')
                    continue
                targets.append((key,months[0]))
            else:
                targets.append((key,custom_map[key]['period'] if key in custom_map else ('weekly' if key=='weekly_hot' else 'all'))) 
            if key=='javdb_top250':
                targets.extend((key,year) for year in round_cache.get('years', ()) if year in enabled_years)
        total=len(targets)
        def report_progress(current,text):
            if total:
                reporter.emit(current=current,total=total,text=text,force=True)
        if total: report_progress(0,tr('runtime.status.sync_preparing','JavRanking: preparing to sync {total} enabled board periods',total=total))
        for index,(key,period) in enumerate(targets,1):
            try:
                results[f'{key}:{period}']=sync_one(reporter,{'board_key':key,'period':period},round_cache)
            except Exception as exc:
                errors.append(f'{key}/{period}: {exc}')
            finally:
                report_progress(index,tr('runtime.status.sync_progress','JavRanking: processed {current}/{total} · {board} {period} (failures: {failures})',current=index,total=total,board=board_label(key),period=period,failures=len(errors)))
        if errors: raise RuntimeError('; '.join(errors))
        return results

    def supported_javdb_periods():
        return tuple(['all',*discovered_years])

    def supported_monthly_periods(key):
        return tuple(discovered_months.get(key,()))

    boards=[]
    for key,(name,_) in BOARDS.items():
        if key=='javdb_top250':
            boards.append(PluginRankingBoard(key=key,name=name,default_period='all',supported_periods_provider=supported_javdb_periods,should_fetch=should_fetch_javdb,fetch_numbers=partial(fetch_checked,key)))
        elif key=='weekly_hot':
            boards.append(PluginRankingBoard(key=key,name=name,supported_periods=('weekly',),default_period='weekly',fetch_numbers=partial(fetch_checked,key)))
        elif key in MONTHLY_BOARDS:
            monthly_periods=discovered_months.get(key,())
            default_month=monthly_periods[0] if monthly_periods else None
            boards.append(PluginRankingBoard(key=key,name=name,default_period=default_month,supported_periods_provider=partial(supported_monthly_periods,key),fetch_numbers=partial(fetch_checked,key)))
        else:
            boards.append(PluginRankingBoard(key=key,name=name,supported_periods=('all',),default_period='all',fetch_numbers=partial(fetch_checked,key)))
    for b in custom:
        boards.append(PluginRankingBoard(key=b.key,name=b.name,supported_periods=(b.period,),default_period=b.period,fetch_numbers=partial(fetch_checked,b.key)))
    for board in boards:
        if board.key in board_names_i18n:
            board.name_i18n=board_names_i18n[board.key]
    source=PluginRankingSource(source_key=SOURCE,name='JavRanking',name_i18n={'zh-CN':'JavRanking','en':'JavRanking'},boards=tuple(boards))
    allowed=tuple(all_names)
    class ManualBoard(BaseModel):
        model_config=ConfigDict(extra='forbid')
        board_key:str=Field(
            title='榜单标识',
            description='选择要同步的榜单，必须填写。示例：weekly_hot、javdb_top250，或已配置的自定义榜单 key。',
            json_schema_extra={'title_i18n':{'zh-CN':'榜单标识','en':'Board key'},'description_i18n':{'zh-CN':'选择要同步的榜单，必须填写。示例：weekly_hot、javdb_top250，或已配置的自定义榜单 key。','en':'Select the ranking board to synchronize. Required. Examples: weekly_hot, javdb_top250, or a configured custom board key.'}}
        )
        period:str=Field(
            default='auto',
            title='同步周期',
            description='留空或填写 auto 时自动选择：月榜取已发现的最新 YYYY-MM，周榜取 weekly，固定榜取 all；JavDB TOP250 可填写已启用年份。',
            json_schema_extra={'title_i18n':{'zh-CN':'同步周期','en':'Sync period'},'description_i18n':{'zh-CN':'留空或填写 auto 时自动选择：月榜取已发现的最新 YYYY-MM，周榜取 weekly，固定榜取 all；JavDB TOP250 可填写已启用年份。','en':'Leave blank or use auto to select the latest discovered YYYY-MM for monthly boards, weekly for Weekly Hot, and all for fixed boards. For JavDB TOP250, enter an enabled year when needed.'}}
        )
        @field_validator('board_key')
        @classmethod
        def valid(cls,v):
            if v not in allowed: raise ValueError(tr('runtime.error.unknown_board','Unknown board_key. Valid values: {keys}',keys=', '.join(allowed)))
            return v
    return PluginRegistration(plugin_id=M['plugin_id'],version=M['version'],host_api_version=M['host_api_version'],display_name=M['display_name'],display_name_i18n={'zh-CN':'JavRanking 影片排行榜','en':'JavRanking Movie Rankings'},extensions=(PluginExtension(key=RANKING_SOURCE_EXTENSION_KEY,data=source),),jobs=(
      JobDefinition(task_key='javranking_weekly',log_name='javranking-weekly',cli_name='javranking-weekly',cli_help='同步已启用的 JavRanking 榜单',cli_help_i18n={'zh-CN':'同步已启用的 JavRanking 榜单','en':'Sync all enabled JavRanking boards'},default_cron='20 4 * * *' if settings.auto_sync_enabled else None,manual_only=not settings.auto_sync_enabled,handler=sync_all),
      JobDefinition(task_key='javranking_board',log_name='javranking-board',cli_name='javranking-board',cli_help='同步指定 JavRanking 榜单及周期',cli_help_i18n={'zh-CN':'同步指定 JavRanking 榜单及周期','en':'Sync a selected JavRanking board and period'},manual_only=True,params_schema=ManualBoard,handler=sync_one)))
