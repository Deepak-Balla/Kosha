import re

from django import template
from django.templatetags.static import static
from django.utils.html import conditional_escape, format_html
from django.utils.safestring import mark_safe

from engine import dates, money

register = template.Library()


@register.simple_tag
def icon(name, cls=""):
    return format_html('<svg class="i {}" aria-hidden="true"><use href="{}#{}"></use></svg>', cls, static("img/icons.svg"), name)


@register.simple_tag(takes_context=True)
def amt(context, minor, exact=False):
    """An amount that the hide-amounts button can blur."""
    if minor is None:
        return ""
    return format_html('<span class="amt">{}</span>', money.fmt(minor, context["user"].currency, exact))


@register.simple_tag(takes_context=True)
def signed(context, minor):
    text = money.fmt(minor, context["user"].currency, True)
    return format_html('<span class="amt {}">{}{}</span>', "in" if minor > 0 else "", "+" if minor > 0 else "", text)


_SYMBOLS = "|".join(re.escape(v[0]) for v in sorted(money.CURRENCIES.values(), key=lambda v: -len(v[0])))
_AMOUNTS = re.compile(rf"(−?(?:{_SYMBOLS})\d[\d,]*(?:\.\d{{2}})?)")


@register.filter
def amts(text):
    """Make amounts inside a sentence stand out (and blur when hidden)."""
    return mark_safe(_AMOUNTS.sub(r'<span class="amt">\1</span>', str(conditional_escape(text))))


@register.filter
def news(message):
    """Take a message from web.pop() apart again: what happened, and what it changed."""
    text, *changes = str(message).split("\n")
    return {"text": text, "changes": [c.split("\t") for c in changes]}


@register.filter
def whole(minor, currency):
    """Whole rupees or dollars as a bare number, for the scripts."""
    return minor // money.unit(currency)


@register.filter
def symbol(currency):
    return money.symbol(currency)


@register.filter
def nice_day(d, today=None):
    return dates.day_name(d, today)


@register.filter
def short_day(d):
    return dates.short_date(d)


@register.filter
def ordinal(n):
    return dates.ordinal(int(n))


@register.filter
def get(mapping, key):
    return mapping.get(key)


@register.filter
def times(n):
    return range(int(n))


@register.simple_tag
def spark(days):
    """A small line of the last weeks' balances. The words beside it say the same, so it's hidden from screen readers."""
    if len(days) < 4:
        return ""
    values = [v for _, v in days]
    low, high = min(values), max(values)
    span = (high - low) or 1
    points = [(i * 300 / (len(values) - 1), 6 + (high - v) * 44 / span if high != low else 28) for i, v in enumerate(values)]
    line = "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in points)
    return format_html('<div class="spark" aria-hidden="true"><svg viewBox="0 0 300 56" preserveAspectRatio="none"><path class="under" d="{}L300 56L0 56Z"/><path class="over" d="{}"/></svg>'
                       '<i style="top:{}%"></i></div>', line, line, f"{points[-1][1] * 100 / 56:.1f}")


@register.filter
def absolute(n):
    return abs(n)


# ---------------------------------------------------------------- the house
_TIERS = [(332, 11), (276, 9), (220, 7), (164, 5), (108, 3)]     # width, windows: ground floor first
_H = 44
_LINKS = {1: "/#road", 2: "/plan/cushion/", 3: "/plan/debts/", 4: "/plan/leaks/", 5: "/plan/goals/"}


def _arch(x, y, w, h):
    """An Indian window arch: straight sides meeting in a soft point."""
    return f"M{x:.1f} {y + h}V{y + h * 0.42:.1f}Q{x:.1f} {y + h * 0.16:.1f} {x + w / 2:.1f} {y}Q{x + w:.1f} {y + h * 0.16:.1f} {x + w:.1f} {y + h * 0.42:.1f}V{y + h}Z"


@register.simple_tag
def house(floors=None, links=True):
    """The five money floors as a building. Healthy floors have their lights on."""
    base, out = 288, []
    for i, (width, windows) in enumerate(_TIERS):
        n = i + 1
        f = floors[i] if floors else None
        progress = f.progress if f else 1
        lit = windows if progress >= 1 else max(1 if progress > 0 else 0, int(progress * windows))
        x, y = 180 - width / 2, base - (i + 1) * _H
        gap = width / windows
        panes = []
        order = sorted(range(windows), key=lambda k: abs(k - windows // 2))      # lights come on from the middle
        on = set(order[:lit])
        for k in range(windows):
            door = i == 0 and k == windows // 2
            w, h = (17, 32) if door else (12, 21)
            cx = x + gap * (k + 0.5)
            top = y + _H - h if door else y + 13
            panes.append(f'<path class="{"lit" if k in on else "dark"}" style="--d:{abs(k - windows // 2) + i * 2}" d="{_arch(cx - w / 2, top, w, h)}"/>')
        state = f.state if f else "done"
        body = (f'<rect class="wall" x="{x}" y="{y}" width="{width}" height="{_H}"/>'
                f'<rect class="ledge" x="{x - 5}" y="{y - 2.5}" width="{width + 10}" height="5" rx="2.5"/>' + "".join(panes))
        title = format_html("<title>Floor {}: {}. {}</title>", n, f.name, f.line) if f else ""
        group = f'<g class="tier {state}">{title}{body}</g>'
        out.append(f'<a href="{_LINKS[n]}" aria-label="{conditional_escape(f.name)}">{group}</a>' if f and links else group)
    top = base - 5 * _H
    dome = (f'<g class="crown"><path class="wall" d="M146 {top - 2}Q146 {top - 26} 180 {top - 40}Q214 {top - 26} 214 {top - 2}Z"/>'
            f'<path class="mast" d="M180 {top - 40}V{top - 60}"/><path class="flag" d="M180 {top - 60}L198 {top - 54}L180 {top - 48}Z"/></g>')
    label = "Your five money floors" if floors else "A building with five floors, all lights on"
    return mark_safe(f'<svg class="house" viewBox="0 0 360 292" role="{"group" if floors and links else "img"}" aria-label="{label}">{"".join(out)}{dome}<path class="ground" d="M0 289.5H360"/></svg>')
