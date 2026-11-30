#!/usr/bin/env python3
"""DriveShare's dependency-free local web server."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from car_listing_builder import CarListingBuilder
from password_recovery_chain import build_password_recovery_chain
from payment_proxy import SecurePaymentProxy
from session_manager import SessionManager
from watch_observer import InAppNotificationObserver, WatchSubject

ROOT = Path(__file__).resolve().parent
DB_PATH = os.environ.get("DRIVESHARE_DB", str(ROOT / "driveshare.db"))


@contextmanager
def connect():
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def init_db():
    with connect() as db:
        db.executescript("""
        DROP TABLE IF EXISTS sessions;
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL, security TEXT NOT NULL, balance INTEGER NOT NULL DEFAULT 100000
        );
        CREATE TABLE IF NOT EXISTS cars (
            id INTEGER PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES users(id),
            make TEXT NOT NULL, model TEXT NOT NULL, year INTEGER NOT NULL, mileage INTEGER NOT NULL,
            location TEXT NOT NULL, price INTEGER NOT NULL, available_from TEXT NOT NULL,
            available_to TEXT NOT NULL, description TEXT NOT NULL, image TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY, car_id INTEGER NOT NULL REFERENCES cars(id),
            renter_id INTEGER NOT NULL REFERENCES users(id), start TEXT NOT NULL, end TEXT NOT NULL,
            amount INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS watches (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
            car_id INTEGER NOT NULL REFERENCES cars(id), start TEXT NOT NULL, end TEXT NOT NULL,
            max_price INTEGER NOT NULL, matching INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
            text TEXT NOT NULL, is_read INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY, sender_id INTEGER NOT NULL REFERENCES users(id),
            recipient_id INTEGER NOT NULL REFERENCES users(id), car_id INTEGER NOT NULL REFERENCES cars(id),
            body TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """)


def hash_secret(value):
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(value.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return f"{salt}:{digest}"


def verify_secret(value, stored):
    salt, digest = stored.split(":")
    actual = hashlib.scrypt(value.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return hmac.compare_digest(actual, digest)


def text(data, key, limit=200, required=True):
    value = data.get(key, "")
    if not isinstance(value, str) or len(value.strip()) > limit or (required and not value.strip()):
        raise ValueError(f"Please provide a valid {key.replace('_', ' ')}.")
    return value.strip()


def number(data, key, minimum, maximum):
    value = data.get(key)
    if isinstance(value, bool):
        raise ValueError(f"Please provide a valid {key.replace('_', ' ')}.")
    try:
        result = int(value)
    except (ValueError, TypeError):
        raise ValueError(f"Please provide a valid {key.replace('_', ' ')}.") from None
    if str(value).strip() != str(result) or not minimum <= result <= maximum:
        raise ValueError(f"Please provide a valid {key.replace('_', ' ')}.")
    return result


def period(data, start_key="start", end_key="end"):
    try:
        start = datetime.strptime(text(data, start_key), "%Y-%m-%dT%H:%M")
        end = datetime.strptime(text(data, end_key), "%Y-%m-%dT%H:%M")
    except ValueError:
        raise ValueError("Please enter valid start and end dates and times.") from None
    if end <= start:
        raise ValueError("The end must be after the start.")
    return start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")


def available(db, car, start, end):
    return (car["available_from"] <= start and end <= car["available_to"] and
            not db.execute("""SELECT 1 FROM bookings WHERE car_id=? AND status IN ('pending','confirmed')
                              AND start < ? AND end > ? LIMIT 1""", (car["id"], end, start)).fetchone())


WATCH_SUBJECT = WatchSubject(available)
WATCH_SUBJECT.attach(InAppNotificationObserver())
PAYMENT_PROXY = SecurePaymentProxy()


def notify(db, user_id, message):
    db.execute("INSERT INTO notifications(user_id,text) VALUES (?,?)", (user_id, message))


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data):
        if getattr(self, "_defer_reply", False):
            self._pending_reply = (status, data)
            return
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def session(self, db):
        return SessionManager.get_instance().current_user(db)

    def require_user(self, db):
        user = self.session(db)
        if not user:
            raise PermissionError("Please sign in first.")
        return user

    def do_GET(self):
        path = urlparse(self.path)
        if not path.path.startswith("/api/"):
            files = {"/": ("index.html", "text/html; charset=utf-8"),
                     "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                     "/ui_mediator.js": ("ui_mediator.js", "text/javascript; charset=utf-8"),
                     "/basic.css": ("basic.css", "text/css; charset=utf-8")}
            if path.path not in files:
                self.send_error(404)
                return
            filename, content_type = files[path.path]
            body = (ROOT / filename).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return
        try:
            with connect() as db:
                user = self.session(db)
                if path.path == "/api/session":
                    self.reply(200, {"user": dict(user) if user else None})
                elif path.path == "/api/cars":
                    query = parse_qs(path.query)
                    location = query.get("location", [""])[0].strip().lower()
                    start, end = None, None
                    if query.get("start", [""])[0] or query.get("end", [""])[0]:
                        start, end = period({"start": query.get("start", [""])[0], "end": query.get("end", [""])[0]})
                    cars = db.execute("""SELECT cars.*, users.name AS owner_name FROM cars
                                         JOIN users ON users.id=cars.owner_id ORDER BY cars.id DESC""").fetchall()
                    results = [dict(car) for car in cars if location in car["location"].lower()
                               and (not start or available(db, car, start, end))]
                    self.reply(200, {"cars": results})
                elif path.path == "/api/dashboard":
                    user = self.require_user(db)
                    uid = user["id"]
                    bookings = db.execute("""SELECT bookings.*, cars.make, cars.model, cars.year, cars.location,
                        cars.owner_id, owner.name AS owner_name, renter.name AS renter_name
                        FROM bookings JOIN cars ON cars.id=bookings.car_id
                        JOIN users owner ON owner.id=cars.owner_id JOIN users renter ON renter.id=bookings.renter_id
                        WHERE bookings.renter_id=? OR cars.owner_id=? ORDER BY bookings.id DESC""", (uid, uid)).fetchall()
                    watches = db.execute("""SELECT watches.*, cars.make, cars.model, cars.year FROM watches
                                           JOIN cars ON cars.id=watches.car_id WHERE watches.user_id=? ORDER BY watches.id DESC""", (uid,)).fetchall()
                    notifications = db.execute("SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 100", (uid,)).fetchall()
                    messages = db.execute("""SELECT messages.*, sender.name AS sender_name, recipient.name AS recipient_name,
                        cars.make, cars.model FROM messages JOIN users sender ON sender.id=messages.sender_id
                        JOIN users recipient ON recipient.id=messages.recipient_id JOIN cars ON cars.id=messages.car_id
                        WHERE sender_id=? OR recipient_id=? ORDER BY messages.id DESC LIMIT 100""", (uid, uid)).fetchall()
                    self.reply(200, {"user": dict(user), "bookings": list(map(dict, bookings)),
                                     "watches": list(map(dict, watches)), "notifications": list(map(dict, notifications)),
                                     "messages": list(map(dict, messages))})
                else:
                    self.reply(404, {"error": "Not found."})
        except ValueError as exc:
            self.reply(400, {"error": str(exc)})
        except PermissionError as exc:
            self.reply(401, {"error": str(exc)})

    def do_POST(self):
        self._defer_reply = True
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 65536:
                raise ValueError("Invalid request size.")
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise ValueError("Expected JSON.")
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            path = urlparse(self.path).path
            with connect() as db:
                db.execute("BEGIN IMMEDIATE")
                if path == "/api/register":
                    name = text(data, "name", 80)
                    email = text(data, "email", 254).lower()
                    password = text(data, "password", 256)
                    if "@" not in email or len(password) < 8:
                        raise ValueError("Enter a valid email and a password of at least 8 characters.")
                    questions = data.get("questions")
                    if not isinstance(questions, list) or len(questions) != 3 or not all(isinstance(q, dict) for q in questions):
                        raise ValueError("Provide three security questions and answers.")
                    security = [{"question": text(q, "question", 200), "answer": hash_secret(text(q, "answer", 200).casefold())} for q in questions]
                    if len({q["question"].casefold() for q in security}) != 3:
                        raise ValueError("Security questions must be different.")
                    db.execute("INSERT INTO users(name,email,password,security) VALUES (?,?,?,?)",
                               (name, email, hash_secret(password), json.dumps(security)))
                    self.reply(201, {"message": "Account created. Please sign in."})
                elif path == "/api/recovery/questions":
                    email = text(data, "email", 254).lower()
                    user = db.execute("SELECT security FROM users WHERE email=?", (email,)).fetchone()
                    if not user:
                        raise ValueError("Recovery information could not be verified.")
                    security = json.loads(user["security"])
                    self.reply(200, {"questions": [item["question"] for item in security]})
                elif path == "/api/recovery/reset":
                    email = text(data, "email", 254).lower()
                    answers = data.get("answers")
                    new_password = text(data, "new_password", 256)
                    user = db.execute("SELECT id,security FROM users WHERE email=?", (email,)).fetchone()
                    if not user:
                        raise ValueError("Recovery information could not be verified.")
                    chain = build_password_recovery_chain(verify_secret)
                    chain.handle({
                        "security": json.loads(user["security"]),
                        "answers": answers,
                        "db": db,
                        "user_id": user["id"],
                        "new_password": new_password,
                        "hash_password": hash_secret,
                    })
                    self.reply(200, {"message": "Password reset successfully. You can now sign in."})
                elif path == "/api/login":
                    email = text(data, "email", 254).lower()
                    password = text(data, "password", 256)
                    user = db.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
                    if not user or not verify_secret(password, user["password"]):
                        raise ValueError("Incorrect email or password.")
                    SessionManager.get_instance().login(user["id"])
                    self.reply(200, {"message": "Signed in."})
                else:
                    user = self.require_user(db)
                    uid = user["id"]
                    if path == "/api/logout":
                        SessionManager.get_instance().logout()
                        self.reply(200, {"message": "Signed out."})
                    elif path == "/api/cars":
                        make, model = text(data, "make", 80), text(data, "model", 80)
                        year = number(data, "year", 1900, 2100)
                        mileage = number(data, "mileage", 0, 10000000)
                        location = text(data, "location", 120)
                        price = number(data, "price", 1, 1000000) * 100
                        start, end = period(data, "available_from", "available_to")
                        description = text(data, "description", 1000, False)
                        image = text(data, "image", 1000, False)
                        if image and (not image.startswith("https://") or any(c in image for c in "\"'<> \n\r")):
                            raise ValueError("Image must be an HTTPS URL.")
                        listing = (CarListingBuilder(uid)
                                   .set_identity(make, model, year)
                                   .set_details(mileage, location)
                                   .set_pricing(price)
                                   .set_availability(start, end)
                                   .set_description(description)
                                   .set_image(image)
                                   .build())
                        car_id = data.get("id")
                        if car_id:
                            car = db.execute("SELECT * FROM cars WHERE id=? AND owner_id=?", (car_id, uid)).fetchone()
                            if not car:
                                raise ValueError("Listing not found.")
                            now = datetime.now().isoformat(timespec="minutes")
                            if db.execute("""SELECT 1 FROM bookings WHERE car_id=? AND status IN ('pending','confirmed')
                                             AND end > ? AND (start < ? OR end > ?) LIMIT 1""", (car_id, now, start, end)).fetchone():
                                raise ValueError("Availability must include all upcoming or ongoing bookings.")
                            db.execute("""UPDATE cars SET make=?,model=?,year=?,mileage=?,location=?,price=?,
                                          available_from=?,available_to=?,description=?,image=? WHERE id=?""",
                                       (listing["make"], listing["model"], listing["year"], listing["mileage"],
                                        listing["location"], listing["price"], listing["available_from"],
                                        listing["available_to"], listing["description"], listing["image"], car_id))
                            WATCH_SUBJECT.evaluate(db, car_id)
                        else:
                            db.execute("""INSERT INTO cars(owner_id,make,model,year,mileage,location,price,available_from,available_to,description,image)
                                          VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                                       (listing["owner_id"], listing["make"], listing["model"], listing["year"],
                                        listing["mileage"], listing["location"], listing["price"],
                                        listing["available_from"], listing["available_to"],
                                        listing["description"], listing["image"]))
                        self.reply(200, {"message": "Listing saved."})
                    elif path == "/api/book":
                        car_id = number(data, "car_id", 1, 2147483647)
                        start, end = period(data)
                        if datetime.fromisoformat(start) < datetime.now().replace(second=0, microsecond=0):
                            raise ValueError("Booking start must not be in the past.")
                        car = db.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone()
                        if not car or car["owner_id"] == uid:
                            raise ValueError("You cannot book this car.")
                        if not available(db, car, start, end):
                            raise ValueError("This car is not available for those dates.")
                        seconds = (datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds()
                        days = max(1, int((seconds + 86399) // 86400))
                        amount = days * car["price"]
                        db.execute("INSERT INTO bookings(car_id,renter_id,start,end,amount) VALUES (?,?,?,?,?)", (car_id, uid, start, end, amount))
                        notify(db, car["owner_id"], f"{user['name']} requested your {car['make']} {car['model']} from {start.replace('T', ' ')} to {end.replace('T', ' ')}.")
                        notify(db, uid, f"Your request for the {car['make']} {car['model']} is reserved. Pay ${amount / 100:.2f} to confirm.")
                        WATCH_SUBJECT.evaluate(db, car_id)
                        self.reply(200, {"message": f"Trip requested. Total: ${amount / 100:.2f}. Pay in your trips to confirm."})
                    elif path == "/api/booking-action":
                        booking_id = number(data, "booking_id", 1, 2147483647)
                        action = text(data, "action")
                        booking = db.execute("""SELECT bookings.*, cars.owner_id,cars.make,cars.model FROM bookings
                                                JOIN cars ON cars.id=bookings.car_id WHERE bookings.id=?""", (booking_id,)).fetchone()
                        if not booking or uid not in (booking["renter_id"], booking["owner_id"]):
                            raise ValueError("Booking not found.")
                        label = f"{booking['make']} {booking['model']}"
                        if action == "pay":
                            PAYMENT_PROXY.process(db, booking, uid)
                            notify(db, uid, f"Payment complete. Your {label} trip is confirmed.")
                            notify(db, booking["owner_id"], f"Payment received. The {label} trip is confirmed.")
                        elif action == "cancel":
                            if booking["status"] != "pending":
                                raise ValueError("Only unpaid requests can be cancelled.")
                            db.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (booking_id,))
                            notify(db, booking["renter_id"], f"The {label} booking request was cancelled.")
                            notify(db, booking["owner_id"], f"The {label} booking request was cancelled.")
                            WATCH_SUBJECT.evaluate(db, booking["car_id"])
                        else:
                            raise ValueError("Invalid booking action.")
                        self.reply(200, {"message": "Booking updated."})
                    elif path == "/api/watch":
                        car_id = number(data, "car_id", 1, 2147483647)
                        start, end = period(data)
                        max_price = number(data, "max_price", 1, 1000000) * 100
                        car = db.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone()
                        if not car or car["owner_id"] == uid:
                            raise ValueError("You cannot watch this car.")
                        db.execute("INSERT INTO watches(user_id,car_id,start,end,max_price) VALUES (?,?,?,?,?)", (uid, car_id, start, end, max_price))
                        WATCH_SUBJECT.evaluate(db, car_id)
                        self.reply(200, {"message": "Watch saved. We'll notify you when it matches."})
                    elif path == "/api/unwatch":
                        watch_id = number(data, "watch_id", 1, 2147483647)
                        if not db.execute("DELETE FROM watches WHERE id=? AND user_id=?", (watch_id, uid)).rowcount:
                            raise ValueError("Watch not found.")
                        self.reply(200, {"message": "Watch removed."})
                    elif path == "/api/message":
                        car_id = number(data, "car_id", 1, 2147483647)
                        recipient_id = number(data, "recipient_id", 1, 2147483647)
                        body = text(data, "body", 2000)
                        car = db.execute("SELECT * FROM cars WHERE id=?", (car_id,)).fetchone()
                        recipient = db.execute("SELECT id FROM users WHERE id=?", (recipient_id,)).fetchone()
                        if not car or not recipient or uid == recipient_id or car["owner_id"] not in (uid, recipient_id):
                            raise ValueError("Invalid message recipient.")
                        if uid == car["owner_id"] and not db.execute("""SELECT 1 FROM messages WHERE car_id=? AND sender_id=? AND recipient_id=?
                                UNION SELECT 1 FROM bookings WHERE car_id=? AND renter_id=? LIMIT 1""",
                                (car_id, recipient_id, uid, car_id, recipient_id)).fetchone():
                            raise ValueError("You can only reply to a renter who contacted you or booked your car.")
                        db.execute("INSERT INTO messages(sender_id,recipient_id,car_id,body) VALUES (?,?,?,?)", (uid, recipient_id, car_id, body))
                        notify(db, recipient_id, f"New message from {user['name']} about the {car['make']} {car['model']}.")
                        self.reply(200, {"message": "Message sent."})
                    elif path == "/api/notifications/read":
                        db.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (uid,))
                        self.reply(200, {"message": "Notifications marked as read."})
                    else:
                        self.reply(404, {"error": "Not found."})
            self._defer_reply = False
            self.reply(*self._pending_reply)
        except (ValueError, json.JSONDecodeError) as exc:
            self._defer_reply = False
            self.reply(400, {"error": str(exc)})
        except PermissionError as exc:
            self._defer_reply = False
            self.reply(401, {"error": str(exc)})
        except sqlite3.IntegrityError:
            self._defer_reply = False
            self.reply(409, {"error": "That account or record already exists."})
        except sqlite3.Error as exc:
            self._defer_reply = False
            self.log_error("Database error: %s", exc)
            self.reply(500, {"error": "Database error. Please try again."})


if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", "8000"))
    print(f"DriveShare running at http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
