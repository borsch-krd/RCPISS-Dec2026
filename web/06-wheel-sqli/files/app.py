#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Колесо Фортуны — task #6 (hard, PRNG + second-order SQLi)."""

import os
import random
import secrets
import sqlite3
import threading
from datetime import datetime, timezone

from flask import Flask, g, jsonify, redirect, render_template, request, session, url_for

FLAG_FALLBACK = "RCPISS{f0rtun3_pr3d1ct10n_2nd_0rd3r_sql1}"
FLAG_FILE = os.environ.get("FLAG_FILE", "/flag.txt")
DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(__file__), "wheel.db"))

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["JSON_AS_ASCII"] = False

# ---------------------------------------------------------------------------
#  База данных
# ---------------------------------------------------------------------------

def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS issued_tokens (
            token TEXT PRIMARY KEY,
            uid TEXT NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS promos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            uid TEXT NOT NULL,
            token TEXT NOT NULL,
            code TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL
        );
        """
    )
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
#  Состояние сессии (PRNG и история)
# ---------------------------------------------------------------------------

STATE = {}
STATE_LOCK = threading.Lock()

SEED = 67
WARMUP = 2
STREAK_REQUIRED = 10


def get_uid():
    if "uid" not in session:
        session["uid"] = secrets.token_hex(8)
    return session["uid"]


def get_state(uid):
    with STATE_LOCK:
        if uid not in STATE:
            rng = random.Random(SEED)
            # Первые значения генератора не участвуют в игре.
            for _ in range(WARMUP):
                rng.randrange(0, 7)
            STATE[uid] = {
                "rng": rng,
                "history": [],
                "streak": 0,
            }
        return STATE[uid]


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def read_flag():
    try:
        with open(FLAG_FILE, "r", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return FLAG_FALLBACK


# ---------------------------------------------------------------------------
#  Токены
# ---------------------------------------------------------------------------

TOKEN_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def issue_token(uid):
    db = get_db()
    while True:
        chars = [secrets.choice(TOKEN_ALPHABET) for _ in range(16)]
        chars[7] = "X"
        chars[14] = "Y"
        token = "".join(chars)
        try:
            db.execute(
                "INSERT INTO issued_tokens (token, uid, used, created_at) VALUES (?, ?, 0, ?)",
                (token, uid, now()),
            )
            db.commit()
            return token
        except sqlite3.IntegrityError:
            continue


def token_looks_valid(token):
    return (
        isinstance(token, str)
        and len(token) == 16
        and token[7] == "X"
        and token[14] == "Y"
    )


# ---------------------------------------------------------------------------
#  Страницы
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    get_uid()
    return render_template("index.html")


@app.post("/api/spin")
def api_spin():
    uid = get_uid()
    data = request.get_json(silent=True) or request.form
    try:
        bet = int(data.get("bet", 0))
    except (TypeError, ValueError):
        return jsonify(ok=False, error="Ставка должна быть числом от 0 до 7"), 400
    if bet < 0 or bet > 7:
        return jsonify(ok=False, error="Ставка должна быть от 0 до 7"), 400

    state = get_state(uid)

    with STATE_LOCK:
        base = state["rng"].randrange(0, 7)
        sector = (base + bet) % 8
        win = sector == 7
        state["streak"] = state["streak"] + 1 if win else 0
        streak = state["streak"]

        token = None
        if streak >= STREAK_REQUIRED:
            token = issue_token(uid)
            state["streak"] = 0

        entry = {
            "base": base,
            "bet": bet,
            "sector": sector,
            "win": win,
            "streak": streak,
        }
        if token:
            entry["token"] = token

        state["history"].append(entry)
        if len(state["history"]) > 50:
            state["history"] = state["history"][-50:]

    return jsonify(
        ok=True,
        base=entry["base"],
        bet=entry["bet"],
        sector=entry["sector"],
        win=entry["win"],
        streak=streak,
        required=STREAK_REQUIRED,
        token=token,
    )


@app.get("/api/history")
def api_history():
    uid = get_uid()
    state = get_state(uid)
    with STATE_LOCK:
        spins = [dict(item) for item in state["history"]]
        streak = state["streak"]
    return jsonify(
        ok=True,
        spins=spins,
        count=len(spins),
        streak=streak,
        required=STREAK_REQUIRED,
    )


def check_promo(db, promo):
    try:
        checked = db.execute(
            f"SELECT status FROM promos WHERE code = '{promo}'"
        ).fetchone()
        status = checked["status"] if checked else "not_found"
    except sqlite3.Error:
        status = "error"
    flag = read_flag() if status == "gold" else None
    return status, flag


@app.get("/vault")
def vault():
    uid = get_uid()
    unlocked = bool(session.get("vault_unlocked"))
    promo = None
    status = None
    flag = None

    if unlocked:
        db = get_db()
        row = db.execute(
            "SELECT code FROM promos WHERE uid = ? ORDER BY id DESC LIMIT 1",
            (uid,),
        ).fetchone()
        if row:
            promo = row["code"]
            # Промокод сохранён выше и только сейчас попадает в SQL-запрос.
            status, flag = check_promo(db, promo)

    return render_template(
        "vault.html",
        unlocked=unlocked,
        promo=promo,
        status=status,
        flag=flag,
    )


@app.post("/vault/unlock")
def vault_unlock():
    uid = get_uid()
    data = request.get_json(silent=True) or request.form
    token = str(data.get("token", "")).strip()

    if not token_looks_valid(token):
        return (
            render_template(
                "vault.html",
                unlocked=False,
                promo=None,
                status=None,
                flag=None,
                error="Неверный формат токена",
            ),
            400,
        )

    db = get_db()
    row = db.execute(
        "SELECT uid, used FROM issued_tokens WHERE token = ?", (token,)
    ).fetchone()

    if row is None or row["uid"] != uid:
        return (
            render_template(
                "vault.html",
                unlocked=False,
                promo=None,
                status=None,
                flag=None,
                error="Токен не найден",
            ),
            403,
        )

    if row["used"]:
        return (
            render_template(
                "vault.html",
                unlocked=bool(session.get("vault_unlocked")),
                promo=None,
                status=None,
                flag=None,
                error="Токен уже использован",
            ),
            403,
        )

    db.execute("UPDATE issued_tokens SET used = 1 WHERE token = ?", (token,))
    db.commit()
    session["vault_unlocked"] = True
    session["unlock_token"] = token
    return redirect(url_for("vault"))


@app.post("/vault/promo")
def vault_promo():
    uid = get_uid()
    if not session.get("vault_unlocked"):
        return "Хранилище закрыто", 403

    code = str(request.form.get("code", "")).strip()
    if not code or len(code) > 128:
        return (
            render_template(
                "vault.html",
                unlocked=True,
                promo=None,
                status=None,
                flag=None,
                error="Введите промокод.",
            ),
            400,
        )

    db = get_db()
    token = str(session.get("unlock_token", ""))
    db.execute(
        "INSERT INTO promos (uid, token, code, status, created_at) VALUES (?, ?, ?, 'pending', ?)",
        (uid, token, code, now()),
    )
    db.commit()

    # Промокод только что сохранён; проверка выполняется в этом же запросе,
    # а результат сразу попадает в ответ.
    status, flag = check_promo(db, code)
    return render_template(
        "vault.html",
        unlocked=True,
        promo=code,
        status=status,
        flag=flag,
    )


@app.post("/reset")
def reset():
    uid = get_uid()
    db = get_db()
    db.execute("DELETE FROM promos WHERE uid = ?", (uid,))
    db.execute("DELETE FROM issued_tokens WHERE uid = ?", (uid,))
    db.commit()

    with STATE_LOCK:
        STATE.pop(uid, None)

    session.clear()
    return redirect(url_for("index"))


@app.get("/health")
def health():
    return jsonify(status="ok", service="wheel-of-fortune")


init_db()


if __name__ == "__main__":
    app.run(
        host="0.0.0.0",
        port=int(os.environ.get("PORT", "3002")),
        threaded=True,
    )
