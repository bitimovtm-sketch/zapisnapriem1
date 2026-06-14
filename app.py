from flask import Flask, request, jsonify, render_template
from datetime import datetime, date
import sqlite3, os

app = Flask(__name__)
DB = "bookings.db"
LIFTS = 3          # количество подъёмников
WORK_HOURS = list(range(8, 20))   # 08:00 – 19:00
WORK_DAYS  = [0,1,2,3,4,5]       # Пн–Сб (0=Пн, 6=Вс)

def get_db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with get_db() as con:
        con.execute("""
            CREATE TABLE IF NOT EXISTS bookings (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                name     TEXT NOT NULL,
                phone    TEXT NOT NULL,
                contact  TEXT,
                brand    TEXT,
                model    TEXT,
                year     TEXT,
                mileage  TEXT,
                service  TEXT,
                comment  TEXT,
                date     TEXT NOT NULL,
                time     TEXT NOT NULL,
                status   TEXT DEFAULT 'Новая',
                created  TEXT DEFAULT (datetime('now'))
            )
        """)

# ── СТРАНИЦА ──────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")

# ── СВОБОДНЫЕ СЛОТЫ ──────────────────────────────────────
@app.route("/api/slots")
def slots():
    day = request.args.get("date", "")
    if not day:
        return jsonify([])

    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        return jsonify([])

    # выходной?
    if d.weekday() not in WORK_DAYS:
        return jsonify([])

    # считаем занятые слоты на эту дату
    with get_db() as con:
        rows = con.execute(
            "SELECT time, COUNT(*) as cnt FROM bookings "
            "WHERE date=? AND status != 'Отменена' GROUP BY time",
            (day,)
        ).fetchall()

    taken = {r["time"]: r["cnt"] for r in rows}

    result = []
    for h in WORK_HOURS:
        t = f"{h:02d}:00"
        booked = taken.get(t, 0)
        free   = LIFTS - booked
        result.append({"time": t, "free": free, "available": free > 0})

    return jsonify(result)

# ── СОЗДАТЬ ЗАПИСЬ ────────────────────────────────────────
@app.route("/api/bookings", methods=["POST"])
def create_booking():
    d = request.json or {}
    required = ("name", "phone", "brand", "model", "service", "date", "time")
    if any(not d.get(f) for f in required):
        return jsonify({"error": "Заполните все обязательные поля"}), 400

    # проверяем что слот ещё свободен (race condition guard)
    with get_db() as con:
        cnt = con.execute(
            "SELECT COUNT(*) as c FROM bookings WHERE date=? AND time=? AND status != 'Отменена'",
            (d["date"], d["time"])
        ).fetchone()["c"]

        if cnt >= LIFTS:
            return jsonify({"error": "Это время уже занято, выберите другое"}), 409

        cur = con.execute(
            "INSERT INTO bookings (name,phone,contact,brand,model,year,mileage,service,comment,date,time) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (d["name"], d["phone"], d.get("contact","Звонок"),
             d["brand"], d["model"], d.get("year",""), d.get("mileage",""),
             d["service"], d.get("comment",""), d["date"], d["time"])
        )
        return jsonify({"id": cur.lastrowid}), 201

# ── СПИСОК ЗАПИСЕЙ (админ) ────────────────────────────────
@app.route("/api/bookings")
def list_bookings():
    with get_db() as con:
        rows = con.execute(
            "SELECT * FROM bookings ORDER BY created DESC"
        ).fetchall()
    return jsonify([dict(r) for r in rows])

# ── ОБНОВИТЬ СТАТУС ───────────────────────────────────────
@app.route("/api/bookings/<int:bid>", methods=["PATCH"])
def update_booking(bid):
    status = (request.json or {}).get("status")
    allowed = ("Новая","Подтверждена","В работе","Выполнена","Отменена")
    if status not in allowed:
        return jsonify({"error": "Недопустимый статус"}), 400
    with get_db() as con:
        con.execute("UPDATE bookings SET status=? WHERE id=?", (status, bid))
    return jsonify({"ok": True})

# ── УДАЛИТЬ ЗАПИСЬ ────────────────────────────────────────
@app.route("/api/bookings/<int:bid>", methods=["DELETE"])
def delete_booking(bid):
    with get_db() as con:
        con.execute("DELETE FROM bookings WHERE id=?", (bid,))
    return jsonify({"ok": True})

# ── СТАТИСТИКА ────────────────────────────────────────────
@app.route("/api/stats")
def stats():
    today = date.today().isoformat()
    with get_db() as con:
        total  = con.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]
        new    = con.execute("SELECT COUNT(*) FROM bookings WHERE status='Новая'").fetchone()[0]
        today_ = con.execute("SELECT COUNT(*) FROM bookings WHERE date=?", (today,)).fetchone()[0]
        done   = con.execute("SELECT COUNT(*) FROM bookings WHERE status='Выполнена'").fetchone()[0]
    return jsonify({"total": total, "new": new, "today": today_, "done": done})

if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
