"""A small site for the page of the app to point at, in place of the agent's browser: it lies in a frame out of sight,
asked by the app's own probe (sim_gui/engine/point_probe.js), and its pictures are taken beforehand."""
from __future__ import annotations

import base64
from pathlib import Path

HOME, MENU = "http://localhost:5173/", "http://localhost:5173/menu"
SIZE = {"width": 1100, "height": 760}
STYLE = """<style>body{margin:0;background:#fbf7f0;color:#241a12;font:17px/1.55 Georgia,serif}header{display:flex;justify-content:space-between;padding:26px 56px}
nav a{margin-left:26px;color:inherit;text-decoration:none;font-size:15px}main{padding:20px 56px}h1{font-size:46px;line-height:1.15;margin:20px 0;width:480px}
p{width:430px;color:#6a5a4c;margin:0 0 22px}.cta{border:0;border-radius:6px;background:%s;color:#fff;font:600 15px sans-serif;padding:%s}
.row{display:flex;gap:18px;margin-top:70px}.card{flex:1;background:#fff;border-radius:12px;padding:18px 20px;box-shadow:0 1px 3px #0002}h3{margin:0;font-size:18px}small{color:#85705e}
.cup{position:absolute;inset-inline-end:80px;top:130px;width:250px;height:250px;border-radius:50%%;background:#ead9c4}</style>"""
WORDS = {
    "ru": ("Зерно", "Меню", "О нас", "Адрес", "Кофе, который ждёт тебя", "Обжариваем по средам, варим каждый день. Закажи заранее, и чашка будет готова к твоему приходу.", "Заказать",
           [("Эспрессо", "плотный, с шоколадом"), ("Флэт уайт", "мягкий, без горечи"), ("Фильтр", "светлая обжарка, ягоды")]),
    "ar": ("بُن", "القائمة", "من نحن", "العنوان", "قهوة تنتظرك", "نحمّص كل أربعاء ونحضّر كل يوم. اطلب مسبقًا وسيكون فنجانك جاهزًا.", "اطلب الآن",
           [("إسبريسو", "كثيف مع شوكولاتة"), ("فلات وايت", "ناعم بلا مرارة"), ("فلتر", "تحميص فاتح")]),
}


def pages(language="ru", colour="#7a4a2b", padding="11px 18px") -> dict:
    name, menu, about, address, title, text, order, cards = WORDS[language]
    head = f'<!doctype html><html dir="{"rtl" if language == "ar" else "ltr"}"><title>{name}</title>{STYLE % (colour, padding)}<header><b>{name}</b><nav aria-label="{menu}"><a href="/menu">{menu}</a><a href="/about">{about}</a><a href="/where">{address}</a></nav></header>'
    row = '<section class="row" id="cards">' + "".join(f'<div class="card"><h3>{one}</h3><small>{two}</small></div>' for one, two in cards) + "</section>"
    return {HOME: f'{head}<div class="cup"></div><main><h1>{title}</h1><p>{text}</p><button class="cta"><span>{order}</span></button>{row}</main>',
            MENU: f'{head}<main><h1>{menu}</h1>{row}</main>'}


def open_site(page, language="ru", scale=1, **look):
    """The app's page gets a browser with the site in it, on its first page."""
    probe = (Path(__file__).resolve().parents[1] / "sim_gui" / "engine" / "point_probe.js").read_text(encoding="utf-8")
    context = page.context.browser.new_context(viewport=SIZE, device_scale_factor=scale)
    shots, html = {}, pages(language, **look)
    camera = context.new_page()
    for url, text in html.items():
        camera.set_content(text)
        shots[url] = "data:image/jpeg;base64," + base64.b64encode(camera.screenshot(type="jpeg", quality=88)).decode()
    context.close()
    page.add_script_tag(path=str(Path(__file__).with_name("point_site.js")))
    page.evaluate("(site) => window.pointSite.open(site)", {"html": html, "shots": shots, "probe": probe, "home": HOME, "size": SIZE})
    page.evaluate("() => { window.__fixture.session.browser_connected = true; }")
