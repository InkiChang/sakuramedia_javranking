from .settings import Settings, BuiltinBoardSettings, CustomBoard

def register(context):
    from .plugin import register as _register
    return _register(context)

__all__=['register','Settings','BuiltinBoardSettings','CustomBoard']
