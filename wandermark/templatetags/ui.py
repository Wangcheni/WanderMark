from django import template
from django.utils.html import format_html


register = template.Library()


@register.simple_tag
def icon(name):
    return format_html(
        '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-{}"></use></svg>', name,
    )
