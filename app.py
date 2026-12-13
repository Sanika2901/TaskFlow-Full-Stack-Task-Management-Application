from flask import Flask, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import sqlite3
from pathlib import Path

app = Flask(__name__)
app.secret_key = "change-this-secret-key-before-deployment"
DB_PATH = Path(__file__).with_name("taskflow.db")

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            priority TEXT NOT NULL DEFAULT 'Medium',
            status TEXT NOT NULL DEFAULT 'Pending',
            due_date TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        );
        """)

def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped

@app.route("/")
def index():
    return redirect(url_for("dashboard") if "user_id" in session else url_for("login"))

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 6:
            flash("Enter your name, a valid email and a password of at least 6 characters.", "error")
            return render_template("register.html")
        try:
            with get_db() as db:
                db.execute(
                    "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                    (name, email, generate_password_hash(password))
                )
            flash("Account created. Please log in.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            flash("An account with that email already exists.", "error")
    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with get_db() as db:
            user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            return redirect(url_for("dashboard"))
        flash("Incorrect email or password.", "error")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))

@app.route("/dashboard")
@login_required
def dashboard():
    search = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    query = "SELECT * FROM tasks WHERE user_id = ?"
    params = [session["user_id"]]
    if search:
        query += " AND (title LIKE ? OR description LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    if status in ("Pending", "In Progress", "Completed"):
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, due_date IS NULL, due_date"
    with get_db() as db:
        tasks = db.execute(query, params).fetchall()
        counts = db.execute("""
            SELECT COUNT(*) AS total,
            SUM(status = 'Pending') AS pending,
            SUM(status = 'In Progress') AS progress,
            SUM(status = 'Completed') AS completed
            FROM tasks WHERE user_id = ?
        """, (session["user_id"],)).fetchone()
    return render_template("dashboard.html", tasks=tasks, counts=counts, search=search, selected_status=status)

@app.route("/tasks/add", methods=["GET", "POST"])
@login_required
def add_task():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        if not title:
            flash("Task title is required.", "error")
            return render_template("task_form.html", task=None)
        with get_db() as db:
            db.execute("""
                INSERT INTO tasks (user_id, title, description, priority, status, due_date)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                session["user_id"], title,
                request.form.get("description", "").strip(),
                request.form.get("priority", "Medium"),
                request.form.get("status", "Pending"),
                request.form.get("due_date") or None
            ))
        flash("Task added successfully.", "success")
        return redirect(url_for("dashboard"))
    return render_template("task_form.html", task=None)

@app.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
@login_required
def edit_task(task_id):
    with get_db() as db:
        task = db.execute("SELECT * FROM tasks WHERE id = ? AND user_id = ?",
                          (task_id, session["user_id"])).fetchone()
        if not task:
            flash("Task not found.", "error")
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            title = request.form.get("title", "").strip()
            if not title:
                flash("Task title is required.", "error")
                return render_template("task_form.html", task=task)
            db.execute("""
                UPDATE tasks SET title=?, description=?, priority=?, status=?, due_date=?
                WHERE id=? AND user_id=?
            """, (title, request.form.get("description", "").strip(),
                  request.form.get("priority", "Medium"),
                  request.form.get("status", "Pending"),
                  request.form.get("due_date") or None,
                  task_id, session["user_id"]))
        if request.method == "POST":
            flash("Task updated successfully.", "success")
            return redirect(url_for("dashboard"))
    return render_template("task_form.html", task=task)

@app.route("/tasks/<int:task_id>/delete", methods=["POST"])
@login_required
def delete_task(task_id):
    with get_db() as db:
        db.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?",
                   (task_id, session["user_id"]))
    flash("Task deleted.", "success")
    return redirect(url_for("dashboard"))

if __name__ == "__main__":
    init_db()
    app.run(debug=True)
