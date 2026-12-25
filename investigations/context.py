from django.conf import settings

from .i18n import lang_of


def lang(request):
    return {"LANG": lang_of(request), "DEMO": settings.DEMO_READONLY}
