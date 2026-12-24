# -*- coding: utf-8 -*-
"""Сайт зоомагазина «SIGMADog» (Flask + Microsoft Access)."""
import datetime as dt
from flask import Flask, render_template, request, redirect, url_for, flash, abort
from db import q, session

app = Flask(__name__)
app.secret_key = "zoo-demo"
ITEM_STATUSES = ["В наличии", "Зарезервирован", "Закончился"]
PAY_METHODS = ["Наличными", "Безналичный расчёт", "Онлайн-платёж"]
ORDER_STATUSES = ["оформлен", "оплачен", "собран", "выдан", "отменён"]

# ---------- фильтры шаблонов ----------
@app.template_filter("money")
def money(v):
    if v is None: return "—"
    v = float(v)
    s = ("{:,.0f}" if abs(v - round(v)) < 0.005 else "{:,.2f}").format(v)
    return s.replace(",", "\u00a0") + "\u00a0₽"

@app.template_filter("date")
def fdate(v):
    if v is None or v == "": return "—"
    if isinstance(v, str): v = dt.date.fromisoformat(v[:10])
    return v.strftime("%d.%m.%Y")

@app.context_processor
def inject():
    return dict(ITEM_STATUSES=ITEM_STATUSES, PAY_METHODS=PAY_METHODS, ORDER_STATUSES=ORDER_STATUSES)

def fnum_in(name, default=None):
    v = (request.form.get(name) or "").strip().replace(",", ".").replace("\u00a0", "").replace(" ", "")
    return float(v) if v else default

def sval(name):
    return (request.form.get(name) or "").strip() or None

ORDER_SELECT = """SELECT z.[НомерЗаказа], z.[Дата], z.[Статус], z.[ИтоговаяСумма], c.[ФИО] AS [ФИОКлиента], m.[ФИО] AS [ФИОМенеджера], u.[Название] AS [НазваниеУслуги]
FROM (([Заказ] AS z INNER JOIN [Клиент] AS c ON z.[КодКлиента] = c.[КодКлиента])
      INNER JOIN [Менеджер] AS m ON z.[КодМенеджера] = m.[КодМенеджера])
      LEFT JOIN [Услуга] AS u ON z.[КодУслуги] = u.[КодУслуги] """

# ---------- главная ----------
@app.route("/")
def index():
    with session() as s:
        st = dict(
            stock=s.scalar("SELECT COUNT(*) FROM [Товар] WHERE [Статус] = 'В наличии'"),
            items=s.scalar("SELECT COUNT(*) FROM [Товар]"),
            open=s.scalar("SELECT COUNT(*) FROM [Заказ] WHERE [Статус] IN ('оформлен', 'оплачен', 'собран')"),
            orders=s.scalar("SELECT COUNT(*) FROM [Заказ]"),
            revenue=s.scalar("SELECT SUM([Сумма]) FROM [Оплата]"),
            clients=s.scalar("SELECT COUNT(*) FROM [Клиент]"))
        last = s.all(ORDER_SELECT + "ORDER BY z.[Дата] DESC, z.[НомерЗаказа] DESC")[:6]
    return render_template("index.html", st=st, last=last)

# ---------- товары ----------
@app.route("/items")
def items():
    qs = (request.args.get("q") or "").strip()
    cat = request.args.get("cat", ""); an = request.args.get("an", ""); stt = request.args.get("st", "")
    where, par = [], []
    if qs:
        where.append("(t.[Название] LIKE ? OR t.[Артикул] LIKE ? OR t.[Производитель] LIKE ?)"); par += ["%" + qs + "%"] * 3
    if cat: where.append("t.[Категория] = ?"); par.append(cat)
    if an: where.append("t.[ВидЖивотного] = ?"); par.append(an)
    if stt in ITEM_STATUSES: where.append("t.[Статус] = ?"); par.append(stt)
    sql = ("SELECT t.[Артикул], t.[Название], t.[Категория], t.[Производитель], t.[Цена], t.[Статус], t.[ВидЖивотного], t.[ВесОбъём] FROM [Товар] AS t"
           + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY t.[Артикул]")
    with session() as s:
        rows = s.all(sql, par)
        cats = [r["Категория"] for r in s.all("SELECT DISTINCT [Категория] FROM [Товар] ORDER BY [Категория]")]
        animals = [r["ВидЖивотного"] for r in s.all("SELECT DISTINCT [ВидЖивотного] FROM [Товар] ORDER BY [ВидЖивотного]")]
    return render_template("items.html", rows=rows, cats=cats, animals=animals, f=dict(q=qs, cat=cat, an=an, st=stt))

@app.route("/items/<art>")
def item_detail(art):
    with session() as s:
        it = s.one("""SELECT t.*, d.[Дата] AS [ДатаПоставки], d.[КодПоставки] AS [НомерПоставки], p.[Название] AS [НазваниеПоставщика]
            FROM ([Товар] AS t INNER JOIN [Поставка] AS d ON t.[КодПоставки] = d.[КодПоставки])
                 INNER JOIN [Поставщик] AS p ON d.[КодПоставщика] = p.[КодПоставщика] WHERE t.[Артикул] = ?""", (art,))
        if not it: abort(404)
        hist = s.all("""SELECT z.[НомерЗаказа], z.[Дата], z.[Статус], sz.[Количество], sz.[ЦенаНаМоментПродажи]
            FROM [СоставЗаказа] AS sz INNER JOIN [Заказ] AS z ON sz.[НомерЗаказа] = z.[НомерЗаказа]
            WHERE sz.[Артикул] = ? ORDER BY z.[Дата] DESC""", (art,))
    return render_template("item_detail.html", it=it, hist=hist)

def item_lookups(s):
    return dict(dlvs=s.all("SELECT [КодПоставки], [Дата] FROM [Поставка] ORDER BY [Дата] DESC"))

@app.route("/items/new", methods=["GET", "POST"])
@app.route("/items/<art>/edit", methods=["GET", "POST"])
def item_form(art=None):
    with session(write=request.method == "POST") as s:
        it = s.one("SELECT * FROM [Товар] WHERE [Артикул] = ?", (art,)) if art else {}
        if art and not it: abort(404)
        if request.method == "POST":
            f = request.form
            try:
                new_art = art or f["art"].strip()
                price = fnum_in("price")
                expiry = dt.date.fromisoformat(f["expiry"]) if f.get("expiry") else None
                vals = (f["name"].strip(), f["cat"].strip(), f["maker"].strip(), price, f["status"], f["animal"].strip(),
                        sval("desc"), sval("comp"), sval("vol"), expiry, sval("photo"), int(f["dlv"]))
                if not new_art or not all(vals[:3]) or price is None or not vals[5]: raise ValueError
                if not art and s.scalar("SELECT COUNT(*) FROM [Товар] WHERE [Артикул] = ?", (new_art,)):
                    flash("Товар с таким артикулом уже есть.", "err")
                    return render_template("item_form.html", it=_form_item(), edit=bool(art), **item_lookups(s))
            except (ValueError, KeyError):
                flash("Заполните обязательные поля корректно.", "err")
                return render_template("item_form.html", it=_form_item(), edit=bool(art), **item_lookups(s))
            if art:
                s.run("""UPDATE [Товар] SET [Название]=?, [Категория]=?, [Производитель]=?, [Цена]=?, [Статус]=?, [ВидЖивотного]=?, [Описание]=?,
                         [Состав]=?, [ВесОбъём]=?, [СрокГодности]=?, [Фото]=?, [КодПоставки]=? WHERE [Артикул]=?""", vals + (art,))
            else:
                s.run("""INSERT INTO [Товар] ([Артикул],[Название],[Категория],[Производитель],[Цена],[Статус],[ВидЖивотного],[Описание],
                         [Состав],[ВесОбъём],[СрокГодности],[Фото],[КодПоставки]) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", (new_art,) + vals)
            flash("Товар сохранён.", "ok")
            return redirect(url_for("item_detail", art=new_art))
        return render_template("item_form.html", it=it, edit=bool(art), **item_lookups(s))

def _form_item():
    f = request.form
    return {"Артикул": f.get("art"), "Название": f.get("name"), "Категория": f.get("cat"), "Производитель": f.get("maker"), "Цена": f.get("price"),
            "Статус": f.get("status"), "ВидЖивотного": f.get("animal"), "Описание": f.get("desc"), "Состав": f.get("comp"), "ВесОбъём": f.get("vol"),
            "СрокГодности": f.get("expiry"), "Фото": f.get("photo"), "КодПоставки": f.get("dlv")}

@app.post("/items/<art>/delete")
def item_delete(art):
    with session(write=True) as s:
        if s.scalar("SELECT COUNT(*) FROM [СоставЗаказа] WHERE [Артикул] = ?", (art,)):
            flash("Нельзя удалить: товар есть в заказах.", "err"); return redirect(url_for("item_detail", art=art))
        s.run("DELETE FROM [Товар] WHERE [Артикул] = ?", (art,))
    flash("Товар удалён.", "ok"); return redirect(url_for("items"))

# ---------- заказы ----------
@app.route("/orders")
def orders():
    stt = request.args.get("st", "")
    with session() as s:
        if stt in ORDER_STATUSES:
            rows = s.all(ORDER_SELECT + "WHERE z.[Статус] = ? ORDER BY z.[Дата] DESC, z.[НомерЗаказа] DESC", (stt,))
        else:
            rows = s.all(ORDER_SELECT + "ORDER BY z.[Дата] DESC, z.[НомерЗаказа] DESC")
    return render_template("orders.html", rows=rows, st=stt)

@app.route("/orders/new", methods=["GET", "POST"])
def order_new():
    with session(write=request.method == "POST") as s:
        if request.method == "POST":
            qtys = {}
            for key, val in request.form.items():
                if key.startswith("qty_") and val.strip().isdigit() and int(val) > 0:
                    qtys[key[4:]] = int(val)
            if not qtys:
                flash("Укажите количество хотя бы у одного товара.", "err"); return redirect(url_for("order_new"))
            serv = int(request.form["serv"]) if request.form.get("serv") else None
            num = s.insert("INSERT INTO [Заказ] ([Дата],[Статус],[ИтоговаяСумма],[КодКлиента],[КодМенеджера],[КодУслуги]) VALUES (?,?,?,?,?,?)",
                           (dt.date.today(), "оформлен", 0, int(request.form["client"]), int(request.form["manager"]), serv))
            total = 0
            for art, qty in qtys.items():
                t = s.one("SELECT [Цена], [Статус] FROM [Товар] WHERE [Артикул] = ?", (art,))
                if not t or t["Статус"] != "В наличии":
                    raise ValueError("Товар %s недоступен" % art)
                s.run("INSERT INTO [СоставЗаказа] ([Количество],[ЦенаНаМоментПродажи],[НомерЗаказа],[Артикул]) VALUES (?,?,?,?)",
                      (qty, float(t["Цена"]), num, art))
                s.run("UPDATE [Товар] SET [Статус] = 'Зарезервирован' WHERE [Артикул] = ?", (art,))
                total += qty * float(t["Цена"])
            if serv:
                total += float(s.scalar("SELECT [Стоимость] FROM [Услуга] WHERE [КодУслуги] = ?", (serv,)))
            s.run("UPDATE [Заказ] SET [ИтоговаяСумма] = ? WHERE [НомерЗаказа] = ?", (total, num))
            flash("Заказ №%d оформлен, товары зарезервированы." % num, "ok")
            return redirect(url_for("order_detail", num=num))
        stock = s.all("SELECT [Артикул], [Название], [Категория], [Цена], [ВесОбъём] FROM [Товар] WHERE [Статус] = 'В наличии' ORDER BY [Артикул]")
        clients = s.all("SELECT [КодКлиента], [ФИО] FROM [Клиент] ORDER BY [ФИО]")
        managers = s.all("SELECT [КодМенеджера], [ФИО] FROM [Менеджер] ORDER BY [КодМенеджера]")
        services = s.all("SELECT [КодУслуги], [Название], [Стоимость] FROM [Услуга] ORDER BY [КодУслуги]")
    return render_template("order_new.html", stock=stock, clients=clients, managers=managers, services=services)

@app.route("/orders/<int:num>")
def order_detail(num):
    with session() as s:
        o = s.one(ORDER_SELECT + "WHERE z.[НомерЗаказа] = ?", (num,))
        if not o: abort(404)
        lines = s.all("""SELECT sz.[Артикул], t.[Название], sz.[Количество], sz.[ЦенаНаМоментПродажи]
            FROM [СоставЗаказа] AS sz INNER JOIN [Товар] AS t ON sz.[Артикул] = t.[Артикул]
            WHERE sz.[НомерЗаказа] = ? ORDER BY sz.[КодСостава]""", (num,))
        pay = s.one("SELECT * FROM [Оплата] WHERE [НомерЗаказа] = ?", (num,))
        serv = s.one("""SELECT u.[Название], u.[Категория], u.[Стоимость] FROM [Заказ] AS z INNER JOIN [Услуга] AS u ON z.[КодУслуги] = u.[КодУслуги]
                        WHERE z.[НомерЗаказа] = ?""", (num,))
    for l in lines: l["Сумма"] = int(l["Количество"]) * float(l["ЦенаНаМоментПродажи"])
    return render_template("order_detail.html", o=o, lines=lines, pay=pay, serv=serv)

@app.post("/orders/<int:num>/action")
def order_action(num):
    action = request.form.get("action")
    with session(write=True) as s:
        o = s.one("SELECT [Статус], [ИтоговаяСумма] FROM [Заказ] WHERE [НомерЗаказа] = ?", (num,))
        if not o: abort(404)
        st = o["Статус"]
        arts = [r["Артикул"] for r in s.all("SELECT [Артикул] FROM [СоставЗаказа] WHERE [НомерЗаказа] = ?", (num,))]
        def free_items():
            for a in arts:
                s.run("UPDATE [Товар] SET [Статус] = 'В наличии' WHERE [Артикул] = ? AND [Статус] = 'Зарезервирован'", (a,))
        if action == "pay" and st == "оформлен":
            method = request.form.get("method") if request.form.get("method") in PAY_METHODS else PAY_METHODS[0]
            s.run("INSERT INTO [Оплата] ([Дата],[Сумма],[СпособОплаты],[НомерЗаказа]) VALUES (?,?,?,?)", (dt.date.today(), float(o["ИтоговаяСумма"]), method, num))
            s.run("UPDATE [Заказ] SET [Статус] = 'оплачен' WHERE [НомерЗаказа] = ?", (num,)); flash("Оплата принята, заказ оплачен.", "ok")
        elif action == "collect" and st == "оплачен":
            s.run("UPDATE [Заказ] SET [Статус] = 'собран' WHERE [НомерЗаказа] = ?", (num,)); flash("Заказ собран.", "ok")
        elif action == "issue" and st == "собран":
            s.run("UPDATE [Заказ] SET [Статус] = 'выдан' WHERE [НомерЗаказа] = ?", (num,)); free_items(); flash("Заказ выдан клиенту.", "ok")
        elif action == "cancel" and st in ("оформлен", "оплачен", "собран"):
            s.run("DELETE FROM [Оплата] WHERE [НомерЗаказа] = ?", (num,))
            s.run("UPDATE [Заказ] SET [Статус] = 'отменён' WHERE [НомерЗаказа] = ?", (num,)); free_items()
            flash("Заказ отменён, товары снова доступны для продажи.", "ok")
        else:
            flash("Это действие сейчас недоступно.", "err")
    return redirect(url_for("order_detail", num=num))

# ---------- клиенты, менеджеры, услуги ----------
@app.route("/clients")
def clients():
    rows = q("""SELECT c.[КодКлиента], c.[ФИО], c.[Телефон], c.[Адрес], c.[Email],
        (SELECT COUNT(*) FROM [Заказ] AS z WHERE z.[КодКлиента] = c.[КодКлиента]) AS [Заказов]
        FROM [Клиент] AS c ORDER BY c.[ФИО]""")
    return render_template("clients.html", rows=rows)

@app.route("/clients/new", methods=["GET", "POST"])
@app.route("/clients/<int:cid>/edit", methods=["GET", "POST"])
def client_form(cid=None):
    with session(write=request.method == "POST") as s:
        c = s.one("SELECT * FROM [Клиент] WHERE [КодКлиента] = ?", (cid,)) if cid else {}
        if cid and not c: abort(404)
        orders_ = s.all(ORDER_SELECT + "WHERE z.[КодКлиента] = ? ORDER BY z.[Дата] DESC", (cid,)) if cid else []
        if request.method == "POST":
            f = request.form
            if not f.get("fio", "").strip() or not f.get("phone", "").strip() or not f.get("addr", "").strip():
                flash("Укажите ФИО, телефон и адрес.", "err")
                return render_template("client_form.html", c={"ФИО": f.get("fio"), "Телефон": f.get("phone"), "Адрес": f.get("addr"), "Email": f.get("email"), "КодКлиента": cid}, orders=orders_)
            vals = (f["fio"].strip(), f["phone"].strip(), f["addr"].strip(), sval("email"))
            if cid: s.run("UPDATE [Клиент] SET [ФИО]=?, [Телефон]=?, [Адрес]=?, [Email]=? WHERE [КодКлиента]=?", vals + (cid,))
            else: s.run("INSERT INTO [Клиент] ([ФИО],[Телефон],[Адрес],[Email]) VALUES (?,?,?,?)", vals)
            flash("Клиент сохранён.", "ok"); return redirect(url_for("clients"))
        return render_template("client_form.html", c=c, orders=orders_)

@app.post("/clients/<int:cid>/delete")
def client_delete(cid):
    with session(write=True) as s:
        if s.scalar("SELECT COUNT(*) FROM [Заказ] WHERE [КодКлиента] = ?", (cid,)):
            flash("Нельзя удалить: у клиента есть заказы.", "err"); return redirect(url_for("client_form", cid=cid))
        s.run("DELETE FROM [Клиент] WHERE [КодКлиента] = ?", (cid,))
    flash("Клиент удалён.", "ok"); return redirect(url_for("clients"))

@app.route("/managers")
def managers():
    rows = q("""SELECT m.[КодМенеджера], m.[ФИО], m.[Телефон], m.[Email],
        (SELECT COUNT(*) FROM [Заказ] AS z WHERE z.[КодМенеджера] = m.[КодМенеджера]) AS [Заказов]
        FROM [Менеджер] AS m ORDER BY m.[КодМенеджера]""")
    return render_template("managers.html", rows=rows)

@app.route("/services", methods=["GET", "POST"])
def services():
    if request.method == "POST":
        try:
            name, cat, cost = request.form["name"].strip(), request.form["cat"].strip(), fnum_in("cost")
            if not name or not cat or cost is None: raise ValueError
            with session(write=True) as s:
                s.run("INSERT INTO [Услуга] ([Название],[Категория],[Стоимость]) VALUES (?,?,?)", (name, cat, cost))
            flash("Услуга добавлена.", "ok")
        except (ValueError, KeyError):
            flash("Заполните название, категорию и стоимость.", "err")
        return redirect(url_for("services"))
    rows = q("""SELECT u.[КодУслуги], u.[Название], u.[Категория], u.[Стоимость],
        (SELECT COUNT(*) FROM [Заказ] AS z WHERE z.[КодУслуги] = u.[КодУслуги]) AS [Заказов]
        FROM [Услуга] AS u ORDER BY u.[КодУслуги]""")
    return render_template("services.html", rows=rows)

# ---------- поставки, оплаты ----------
@app.route("/supplies")
def supplies():
    rows = q("""SELECT d.[КодПоставки], d.[Дата], d.[Сумма], p.[Название] AS [НазваниеПоставщика],
            (SELECT COUNT(*) FROM [Товар] AS t WHERE t.[КодПоставки] = d.[КодПоставки]) AS [Товаров]
        FROM [Поставка] AS d INNER JOIN [Поставщик] AS p ON d.[КодПоставщика] = p.[КодПоставщика] ORDER BY d.[Дата] DESC""")
    sup = q("SELECT * FROM [Поставщик] ORDER BY [КодПоставщика]")
    return render_template("supplies.html", rows=rows, sup=sup)

@app.route("/supplies/<int:did>")
def supply_detail(did):
    with session() as s:
        d = s.one("""SELECT d.[КодПоставки], d.[Дата], d.[Сумма], p.[Название] AS [НазваниеПоставщика], p.[Город], p.[Телефон], p.[Email]
            FROM [Поставка] AS d INNER JOIN [Поставщик] AS p ON d.[КодПоставщика] = p.[КодПоставщика] WHERE d.[КодПоставки] = ?""", (did,))
        if not d: abort(404)
        rows = s.all("SELECT [Артикул], [Название], [Категория], [Цена], [Статус] FROM [Товар] WHERE [КодПоставки] = ? ORDER BY [Артикул]", (did,))
    return render_template("supply_detail.html", d=d, rows=rows)

@app.route("/payments")
def payments():
    rows = q("""SELECT o.[КодОплаты], o.[Дата], o.[Сумма], o.[СпособОплаты], o.[НомерЗаказа], c.[ФИО] AS [ФИОКлиента]
        FROM ([Оплата] AS o INNER JOIN [Заказ] AS z ON o.[НомерЗаказа] = z.[НомерЗаказа])
             INNER JOIN [Клиент] AS c ON z.[КодКлиента] = c.[КодКлиента] ORDER BY o.[Дата] DESC, o.[КодОплаты] DESC""")
    return render_template("payments.html", rows=rows, total=sum(float(r["Сумма"]) for r in rows))

# ---------- отчёты ----------
@app.route("/reports")
def reports():
    with session() as s:
        by_cat = s.all("""SELECT t.[Категория], SUM(sz.[Количество]) AS [Штук], SUM(sz.[Количество] * sz.[ЦенаНаМоментПродажи]) AS [Выручка]
            FROM ([СоставЗаказа] AS sz INNER JOIN [Товар] AS t ON sz.[Артикул] = t.[Артикул])
                 INNER JOIN [Заказ] AS z ON sz.[НомерЗаказа] = z.[НомерЗаказа]
            WHERE z.[Статус] = 'выдан' GROUP BY t.[Категория] ORDER BY SUM(sz.[Количество] * sz.[ЦенаНаМоментПродажи]) DESC""")
        by_mgr = s.all("""SELECT m.[ФИО] AS [ФИОМенеджера], COUNT(*) AS [Заказов], SUM(z.[ИтоговаяСумма]) AS [Сумма]
            FROM [Заказ] AS z INNER JOIN [Менеджер] AS m ON z.[КодМенеджера] = m.[КодМенеджера]
            WHERE z.[Статус] = 'выдан' GROUP BY m.[ФИО] ORDER BY SUM(z.[ИтоговаяСумма]) DESC""")
        by_st = s.all("SELECT [Статус], COUNT(*) AS [Заказов] FROM [Заказ] GROUP BY [Статус] ORDER BY COUNT(*) DESC")
        by_pay = s.all("SELECT [СпособОплаты], COUNT(*) AS [Платежей], SUM([Сумма]) AS [Сумма] FROM [Оплата] GROUP BY [СпособОплаты]")
        top = s.all("""SELECT t.[Название], SUM(sz.[Количество]) AS [Штук]
            FROM ([СоставЗаказа] AS sz INNER JOIN [Товар] AS t ON sz.[Артикул] = t.[Артикул])
                 INNER JOIN [Заказ] AS z ON sz.[НомерЗаказа] = z.[НомерЗаказа]
            WHERE z.[Статус] <> 'отменён' GROUP BY t.[Название] ORDER BY SUM(sz.[Количество]) DESC""")[:5]
    return render_template("reports.html", by_cat=by_cat, by_mgr=by_mgr, by_st=by_st, by_pay=by_pay, top=top)

if __name__ == "__main__":
    app.run(debug=True, port=5000)
