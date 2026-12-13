import json

from django import template

register = template.Library()


@register.filter
def tojson(v):
    return json.dumps(v, ensure_ascii=False, default=str)
