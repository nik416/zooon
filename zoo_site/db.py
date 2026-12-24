# -*- coding: utf-8 -*-
"""Доступ к БД: Microsoft Access (.accdb) через pyodbc; для демонстрации без Access - SQLite."""
import os, re, sqlite3, datetime, decimal
from contextlib import contextmanager
try:
    import pyodbc
except ImportError:
    pyodbc = None

BASE = os.path.dirname(os.path.abspath(__file__))
import glob

def _find_db():
    """Ищем файл Access (.accdb или .mdb) рядом с app.py или в папке data_files."""
    if os.environ.get("JEWELRY_DB") and os.path.exists(os.environ["JEWELRY_DB"]):
        return os.environ["JEWELRY_DB"]
    for folder in (BASE, os.path.join(BASE, "data_files")):
        for mask in ("*.accdb", "*.mdb"):
            files = sorted(glob.glob(os.path.join(folder, mask)))
            if files:
                return files[0]
    return os.path.join(BASE, "data_files", "zoo_demo.sqlite")

DB_PATH = _find_db()
IS_ACCESS = DB_PATH.lower().endswith((".accdb", ".mdb"))
ENGINE = "Microsoft Access" if IS_ACCESS else "SQLite (демо)"

def _like(pattern, text):
    if pattern is None or text is None: return None
    rx = "^" + re.escape(pattern).replace("%", ".*").replace("_", ".") + "$"
    return 1 if re.match(rx, str(text), re.I | re.S) else 0

def _connect():
    if IS_ACCESS:
        if pyodbc is None:
            raise RuntimeError("Установите pyodbc: pip install pyodbc")
        return pyodbc.connect("DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};DBQ=%s;" % DB_PATH)
    c = sqlite3.connect(DB_PATH)
    c.execute("PRAGMA foreign_keys=ON")
    c.create_function("LIKE", 2, _like)   # LIKE без учёта регистра для кириллицы, как в Access
    return c

def _prep(params):
    out = []
    for p in params:
        if not IS_ACCESS:
            if isinstance(p, (datetime.date, datetime.datetime)): p = p.isoformat()[:10]
            elif isinstance(p, decimal.Decimal): p = float(p)
        out.append(p)
    return out

def _fix(sql, params):
    """Access ODBC плохо принимает None как параметр - подставляем NULL прямо в SQL."""
    params = list(params)
    if not IS_ACCESS or all(p is not None for p in params):
        return sql, params
    parts = sql.split("?"); out = parts[0]; rest = []
    for part, p in zip(parts[1:], params):
        if p is None: out += "NULL" + part
        else: out += "?" + part; rest.append(p)
    return out, rest

class Session:
    def __init__(self, conn): self.conn = conn; self.cur = conn.cursor()
    def _x(self, sql, params):
        sql, params = _fix(sql, params); return sql, _prep(params)
    def all(self, sql, params=()):
        self.cur.execute(*self._x(sql, params))
        if self.cur.description is None: return []
        names = [d[0] for d in self.cur.description]
        return [dict(zip(names, r)) for r in self.cur.fetchall()]
    def one(self, sql, params=()):
        rows = self.all(sql, params); return rows[0] if rows else None
    def scalar(self, sql, params=()):
        self.cur.execute(*self._x(sql, params)); r = self.cur.fetchone(); return r[0] if r else None
    def run(self, sql, params=()):
        self.cur.execute(*self._x(sql, params))
    def insert(self, sql, params=()):
        self.cur.execute(*self._x(sql, params))
        if IS_ACCESS:
            self.cur.execute("SELECT @@IDENTITY"); return int(self.cur.fetchone()[0])
        return self.cur.lastrowid

@contextmanager
def session(write=False):
    conn = _connect()
    try:
        yield Session(conn)
        if write: conn.commit()
    except Exception:
        conn.rollback(); raise
    finally:
        conn.close()

def q(sql, params=()):
    with session() as s: return s.all(sql, params)
def q1(sql, params=()):
    with session() as s: return s.one(sql, params)
