from .i18n import lang_of


def lang(request):
    return {"LANG": lang_of(request)}
