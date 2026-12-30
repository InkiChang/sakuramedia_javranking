"""Validated plugin settings; custom board URLs are never user supplied."""
import json,re
from collections.abc import Mapping
from typing import Any
from pydantic import BaseModel,ConfigDict,Field,field_validator,model_validator
from .source import BOARDS

class BuiltinBoardSettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    weekly_hot:bool=Field(default=True,title='JavRanking 本周热播（weekly_hot）',json_schema_extra={'title_i18n':{'zh-CN':'JavRanking 本周热播（weekly_hot）','en':'JavRanking Weekly Hot (weekly_hot)'}})
    javlibrary_monthly:bool=Field(default=True,title='JavLibrary 月度 TOP100（javlibrary_monthly）',json_schema_extra={'title_i18n':{'zh-CN':'JavLibrary 月度 TOP100（javlibrary_monthly）','en':'JavLibrary Monthly TOP100 (javlibrary_monthly)'}})
    fanza_monthly:bool=Field(default=True,title='FANZA 月榜（fanza_monthly）',json_schema_extra={'title_i18n':{'zh-CN':'FANZA 月榜（fanza_monthly）','en':'FANZA Monthly Ranking (fanza_monthly)'}})
    javdb_censored_monthly:bool=Field(default=True,title='JavDB 有码月榜（javdb_censored_monthly）',json_schema_extra={'title_i18n':{'zh-CN':'JavDB 有码月榜（javdb_censored_monthly）','en':'JavDB Censored Monthly Ranking (javdb_censored_monthly)'}})
    awarded:bool=Field(default=True,title='全站神作总榜 TOP100（awarded）',json_schema_extra={'title_i18n':{'zh-CN':'全站神作总榜 TOP100（awarded）','en':'All-time Awarded TOP100 (awarded)'}})
    javlibrary:bool=Field(default=True,title='JavLibrary TOP250（javlibrary）',json_schema_extra={'title_i18n':{'zh-CN':'JavLibrary TOP250（javlibrary）','en':'JavLibrary TOP250 (javlibrary)'}})
    javdb_top250:bool=Field(default=True,title='JavDB TOP250 总榜（javdb_top250）',json_schema_extra={'title_i18n':{'zh-CN':'JavDB TOP250 总榜（javdb_top250）','en':'JavDB TOP250 Overall (javdb_top250)'}})

class CustomBoard(BaseModel):
    model_config=ConfigDict(extra='forbid')
    key:str=Field(min_length=3,max_length=40)
    name:str=Field(min_length=1,max_length=80)
    slug:str|None=None
    monthly_prefix:str|None=None
    period:str=Field(default='all',min_length=1,max_length=32)
    min_items:int=Field(default=20,ge=1,le=10000)
    enabled:bool=True
    @field_validator('key')
    @classmethod
    def valid_key(cls,v):
        if not re.fullmatch(r'[a-z][a-z0-9_]{2,39}',v): raise ValueError('key 必须为小写 snake_case')
        if v in BOARDS: raise ValueError('key 与内置榜单冲突')
        if v.startswith(('system_','javranking_')): raise ValueError('key 使用了保留前缀')
        return v
    @field_validator('period')
    @classmethod
    def valid_period(cls,v):
        v=v.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,31}',v): raise ValueError('period 必须为 1-32 位小写字母、数字、点、下划线或连字符')
        return v
    @field_validator('slug','monthly_prefix')
    @classmethod
    def valid_slug(cls,v):
        if v is not None and not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*',v): raise ValueError('slug 只能包含小写字母、数字和连字符')
        return v
    @model_validator(mode='after')
    def one_locator(self):
        if bool(self.slug)==bool(self.monthly_prefix): raise ValueError('slug 与 monthly_prefix 必须且只能填写一个')
        return self

class Settings(BaseModel):
    model_config=ConfigDict(extra='ignore')
    auto_sync_enabled:bool=Field(default=True,title='启用每日自动同步',description='控制现有每日自动同步任务是否启用。',json_schema_extra={'title_i18n':{'zh-CN':'启用每日自动同步','en':'Enable daily automatic sync'},'description_i18n':{'zh-CN':'控制现有每日自动同步任务是否启用。','en':'Enable or disable the existing daily automatic sync job.'}})
    builtin_boards:BuiltinBoardSettings=Field(default_factory=BuiltinBoardSettings,title='内置榜单开关',description='选择需要参与同步的内置榜单。',json_schema_extra={'title_i18n':{'zh-CN':'内置榜单开关','en':'Built-in board switches'},'description_i18n':{'zh-CN':'选择需要参与同步的内置榜单。','en':'Choose which built-in boards are included in synchronization.'}})
    javdb_top250_years_json:str=Field(
        default='{"2025":false,"2024":false,"2023":false,"2022":false,"2021":false,"2020":false,"2019":false,"2018":false,"2017":false,"2016":false,"2015":false,"2014":false,"2013":false,"2012":false,"2011":false,"2010":false,"2009":false,"2008":false}',
        title='JavDB TOP250 年度榜单开关',
        description='按年份独立启用年度榜单。填写 JSON 对象，年份为键、true/false 为值；未填写或新发现的年份默认关闭。例如：{"2025": true, "2024": false}。总榜开关仍由“内置榜单开关”中的 JavDB TOP250 总榜控制。',
        json_schema_extra={'x-multiline':True,'title_i18n':{'zh-CN':'JavDB TOP250 年度榜单开关','en':'JavDB TOP250 annual board switches'},'description_i18n':{'zh-CN':'按年份独立启用年度榜单。填写 JSON 对象，年份为键、true/false 为值；未填写或新发现的年份默认关闭。总榜开关仍由内置榜单开关控制。','en':'Enable annual boards by year. Enter a JSON object with years as keys and true/false values. Missing or newly discovered years default to disabled. The overall board is controlled separately under Built-in board switches.'}}
    )
    custom_boards_json:str=Field(
        default='[{"key":"ltx_ai_uncensored","name":"LTX 模型 AI 破解精选","slug":"curated-ltx-ai-uncensored","period":"all","min_items":50,"enabled":true}]',
        title='自定义榜单 JSON',
        description='自定义榜单 JSON 数组。初始默认预置 LTX 模型 AI 破解精选，可按需修改或删除。每项填写 key、name，并在 slug 与 monthly_prefix 中二选一；period 为同步周期/数据分区标识，默认 all，可填写 all、monthly、2025 等 1-32 位小写字母、数字、点、下划线或连字符。monthly_prefix 月榜按目录选择最新月份；period 用于 SakuraMedia 中的周期分区。min_items=最低影片数量；enabled=是否启用。最多 20 项，仅支持 JavRanking 站内榜单，不接受外部 URL.',
        json_schema_extra={'x-multiline':True,'title_i18n':{'zh-CN':'自定义榜单 JSON','en':'Custom boards JSON'},'description_i18n':{'zh-CN':'自定义榜单 JSON 数组。初始默认预置 LTX 模型 AI 破解精选，可按需修改或删除。每项填写 key、name，并在 slug 与 monthly_prefix 中二选一；period 为同步周期/数据分区标识，默认 all。monthly_prefix 月榜按目录选择最新月份；min_items 为最低影片数量，enabled 为是否启用。最多 20 项，仅支持 JavRanking 站内榜单，不接受外部 URL。','en':'A JSON array of custom boards. The initial default includes the LTX 模型 AI 破解精选 board, which can be edited or removed. Each item requires key and name, plus exactly one of slug or monthly_prefix. period is the sync period/data partition identifier and defaults to all. Monthly-prefix boards use the latest month discovered in the directory; min_items is the minimum number of videos and enabled controls whether the board is synced. Up to 20 boards; only JavRanking-hosted boards are supported, not external URLs.'}}
    )
    @field_validator('javdb_top250_years_json')
    @classmethod
    def validate_javdb_years(cls,value):
        try: raw=json.loads(value or '{}')
        except (TypeError,json.JSONDecodeError) as exc: raise ValueError('JavDB 年度榜单开关必须是有效 JSON 对象') from exc
        if not isinstance(raw,dict): raise ValueError('JavDB 年度榜单开关必须是 JSON 对象')
        for year,enabled in raw.items():
            if not isinstance(year,str) or not re.fullmatch(r'20\d{2}',year) or not 2008<=int(year)<=2099:
                raise ValueError(f'无效的 JavDB 年度榜年份：{year!r}')
            if not isinstance(enabled,bool): raise ValueError(f'{year} 的开关值必须是 true 或 false')
        return json.dumps(raw,ensure_ascii=False,sort_keys=True)
    def enabled_javdb_years(self):
        return {year for year,enabled in json.loads(self.javdb_top250_years_json).items() if enabled}
    @field_validator('custom_boards_json')
    @classmethod
    def validate_custom(cls,value):
        try: raw=json.loads(value or '[]')
        except (TypeError,json.JSONDecodeError) as exc: raise ValueError('自定义榜单必须是有效 JSON 数组') from exc
        if not isinstance(raw,list): raise ValueError('自定义榜单必须是 JSON 数组')
        if len(raw)>20: raise ValueError('最多允许 20 个自定义榜单')
        boards=[CustomBoard.model_validate(x) for x in raw]
        keys=[b.key for b in boards]
        if len(keys)!=len(set(keys)): raise ValueError('自定义榜单 key 不能重复')
        return json.dumps([b.model_dump() for b in boards],ensure_ascii=False)
    @model_validator(mode='before')
    @classmethod
    def old_settings_compatible(cls,data:Any):
        if isinstance(data,Mapping): return dict(data)
        return data
    def custom_boards(self):
        return [CustomBoard.model_validate(x) for x in json.loads(self.custom_boards_json)]
