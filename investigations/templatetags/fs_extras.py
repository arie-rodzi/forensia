from django import template

register = template.Library()


@register.filter
def get_item(d, key):
    return d.get(key) if hasattr(d, "get") else None


@register.filter
def t(value, lang):
    """Translate interface / generated text to the user's language (EN / BM / ID)."""
    from investigations.i18n import T
    return T(str(value), lang or "en") if value not in (None, "") else value
