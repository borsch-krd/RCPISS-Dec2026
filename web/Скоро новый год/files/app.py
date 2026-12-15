"""
«Момент» — студия персональных открыток (task #5, SSTI / Jinja2).

Пользователь вводит имя получателя и текст поздравления, а сервер собирает
HTML-открытку. Пользовательские строки подставляются прямо в исходник
Jinja-шаблона и затем рендерятся через render_template_string() — классическая
Server-Side Template Injection.

Флаг лежит в /flag.txt (вне шаблонов и статики).
"""

import os

from flask import Flask, jsonify, render_template, render_template_string, request

app = Flask(__name__)

FLAG_PATH = os.environ.get("FLAG_PATH", "/flag.txt")

OCCASIONS = {
    "birthday": {"label": "День рождения", "icon": "✦"},
    "newyear": {"label": "Новый год", "icon": "❄"},
    "anniversary": {"label": "Годовщина", "icon": "♥"},
    "thanks": {"label": "Просто спасибо", "icon": "☀"},
}

STYLES = {
    "midnight": {"label": "Полночь", "hint": "глубокий синий"},
    "sunset": {"label": "Закат", "hint": "тёплый розовый"},
    "emerald": {"label": "Изумруд", "hint": "спокойный зелёный"},
}

# Шаблон открытки. Пользовательские значения подставляются в него как есть,
# после чего получившаяся строка компилируется Jinja2.
CARD_TEMPLATE = """
<article class="ecard ecard--{style}">
  <div class="ecard__inner">
    <p class="ecard__eyebrow"><span class="ecard__icon">{icon}</span> {occasion}</p>
    <h1 class="ecard__title">Для тебя,<br><span class="ecard__name">{name}</span></h1>
    <div class="ecard__rule"><span></span></div>
    <p class="ecard__message">{message}</p>
    <p class="ecard__sign">Момент · персональные открытки</p>
  </div>
</article>
"""


def build_card(name, message, occasion, style):
    """Собирает открытку. Возвращает HTML или None при ошибке шаблона."""
    meta = OCCASIONS.get(occasion, OCCASIONS["birthday"])
    style_key = style if style in STYLES else "midnight"

    source = CARD_TEMPLATE.format(
        style=style_key,
        icon=meta["icon"],
        occasion=meta["label"],
        name=name,
        message=message,
    )

    try:
        return render_template_string(source)
    except Exception:
        return None


def form_payload():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        data = request.form
    name = str(data.get("name", "") or "").strip()[:200]
    message = str(data.get("message", "") or "").strip()[:2000]
    occasion = str(data.get("occasion", "birthday") or "birthday")
    style = str(data.get("style", "midnight") or "midnight")
    return name, message, occasion, style


@app.get("/")
def index():
    demo = build_card(
        "Аня",
        "Пусть этот год принесёт больше поводов для смеха, меньше дедлайнов "
        "и хотя бы одно спонтанное путешествие.",
        "birthday",
        "midnight",
    )
    return render_template(
        "index.html",
        active="create",
        occasions=OCCASIONS,
        styles=STYLES,
        demo=demo,
    )


@app.get("/gallery")
def gallery():
    cards = [
        build_card(
            "Команда «Полярник»",
            "Спасибо за сезон, который мы точно не забудем. До встречи на льду!",
            "thanks",
            "emerald",
        ),
        build_card(
            "Марина",
            "Пять лет — это только начало. Спасибо, что выбираешь меня каждый день.",
            "anniversary",
            "sunset",
        ),
        build_card(
            "Дядя Гриша",
            "С Новым годом! Оливье уже на столе, ёлка наряжена, ждём только тебя.",
            "newyear",
            "midnight",
        ),
    ]
    return render_template("gallery.html", active="gallery", cards=cards)


@app.get("/about")
def about():
    return render_template("about.html", active="about")


@app.post("/preview")
def preview():
    name, message, occasion, style = form_payload()
    html = build_card(name, message, occasion, style)
    return render_template(
        "preview.html",
        active="create",
        card=html,
        name=name,
        style=style if style in STYLES else "midnight",
        occasion=occasion if occasion in OCCASIONS else "birthday",
        occasions=OCCASIONS,
        styles=STYLES,
    )


@app.get("/health")
def health():
    return jsonify(status="ok", service="moment-cards")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "8080")))