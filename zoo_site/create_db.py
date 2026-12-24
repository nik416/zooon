# -*- coding: utf-8 -*-
# Заполняет базу Access (файл .accdb или .mdb рядом с app.py или в папке data_files):
# создаёт 9 таблиц, добавляет данные и связи.
# Если файла Access нет - создаёт новый zoo.mdb.
# Запуск:  python create_db.py          (пересоздать таблицы:  python create_db.py --force)
import os, sys, glob, ctypes
import pyodbc

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data_files")
DRIVER = "Microsoft Access Driver (*.mdb, *.accdb)"
TABLES = ["Поставщик", "Менеджер", "Клиент", "Услуга", "Поставка", "Товар", "Заказ", "СоставЗаказа", "Оплата"]
force = "--force" in sys.argv

if DRIVER not in pyodbc.drivers():
    print("Не найден драйвер Access. Установленные драйверы:", pyodbc.drivers())
    print("Нужны Microsoft Access и Python одной разрядности (оба 64-бит или оба 32-бит).")
    sys.exit(1)

# 1. ищем файл базы
db = None
for folder in (BASE, DATA):
    for mask in ("*.accdb", "*.mdb"):
        files = sorted(glob.glob(os.path.join(folder, mask)))
        if files:
            db = files[0]
            break
    if db:
        break

# если файла нет - создаём новый .mdb
if db is None:
    db = os.path.join(BASE, "zoo.mdb")
    attrs = 'CREATE_DB="%s" General' % db
    buf = ctypes.create_unicode_buffer(attrs, len(attrs) + 2)
    ctypes.windll.ODBCCP32.SQLConfigDataSourceW(None, 1, DRIVER, buf)
    if not os.path.exists(db):
        print("Не удалось создать файл базы. Создайте пустую базу в Access и положите в папку data_files.")
        sys.exit(1)
print("База:", db)

# 2. подключаемся
try:
    conn = pyodbc.connect("DRIVER={%s};DBQ=%s;" % (DRIVER, db), autocommit=True)
except Exception as e:
    print("Не удалось открыть базу. Закройте её в Access и запустите снова.\n", e)
    sys.exit(1)
cur = conn.cursor()

# 3. уже заполнена?
try:
    n = cur.execute("SELECT COUNT(*) FROM [Товар]").fetchone()[0]
except Exception:
    n = None
if n and not force:
    print("В базе уже есть данные (товаров: %d). Ничего не меняю." % n)
    print("Чтобы создать таблицы заново: python create_db.py --force")
    sys.exit(0)

# 4. удаляем старые таблицы с такими же именами (сначала зависимые)
for t in reversed(TABLES):
    try:
        cur.execute("DROP TABLE [%s]" % t)
    except Exception:
        pass

# 5. создаём таблицы, добавляем данные и связи (один оператор SQL на строку)
for name in ["schema_access.sql", "data_access.sql", "constraints_access.sql"]:
    count = 0
    with open(os.path.join(DATA, name), encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("--"):
                continue
            try:
                cur.execute(line)
                count += 1
            except Exception as e:
                print("Ошибка:", line[:80], "...", e)
    print(name, "- выполнено:", count)
conn.close()
print("Готово. Теперь можно запускать сайт.")
