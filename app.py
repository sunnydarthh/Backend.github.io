from flask import Flask, request, jsonify
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from datetime import datetime, timezone, timedelta
import os

# ─────────────────────────────────────────────
# APP INIT
# ─────────────────────────────────────────────

app = Flask(__name__)
CORS(app)

# ─────────────────────────────────────────────
# DATABASE CONFIG
# ─────────────────────────────────────────────

database_url = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://postgres:Masonmount6@localhost:5432/edutask_db"
)

if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://") and "+psycopg" not in database_url:
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

app.config["SQLALCHEMY_DATABASE_URI"]        = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle":  300,
    "pool_size":     5,
    "max_overflow":  10,
    "connect_args":  {"sslmode": "require"} if ("supabase" in database_url or "railway" in database_url) else {},
}

db = SQLAlchemy(app)

# ─────────────────────────────────────────────
# DB INIT — buat tabel jika belum ada
# ─────────────────────────────────────────────

def init_db():
    with db.engine.connect() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS tasks (
                id          SERIAL PRIMARY KEY,
                title       VARCHAR(255) NOT NULL,
                description TEXT         DEFAULT '',
                subject     VARCHAR(100) DEFAULT '',
                deadline    TIMESTAMPTZ,
                status      VARCHAR(20)  NOT NULL DEFAULT 'pending',
                priority    VARCHAR(20)  NOT NULL DEFAULT 'medium',
                created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
                updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
            )
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS materials (
                id          SERIAL PRIMARY KEY,
                title       VARCHAR(255) NOT NULL,
                content     TEXT         DEFAULT '',
                subject     VARCHAR(100) DEFAULT '',
                category    VARCHAR(50)  NOT NULL DEFAULT 'notes',
                tags        VARCHAR(255) DEFAULT '',
                created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
                updated_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
            )
        """))
        conn.commit()
    print("✅ Database tables ready")

# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def row_to_task(row):
    if row is None:
        return None
    return {
        "id":          row.id,
        "title":       row.title       or "",
        "description": row.description or "",
        "subject":     row.subject     or "",
        "deadline":    row.deadline.isoformat() if row.deadline else None,
        "status":      row.status,
        "priority":    row.priority,
        "created_at":  row.created_at.isoformat() if row.created_at else None,
        "updated_at":  row.updated_at.isoformat() if row.updated_at else None,
    }

def row_to_material(row):
    if row is None:
        return None
    return {
        "id":         row.id,
        "title":      row.title      or "",
        "content":    row.content    or "",
        "subject":    row.subject    or "",
        "category":   row.category,
        "tags":       row.tags       or "",
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }

def parse_deadline(value):
    """Parse ISO string → datetime object timezone-aware untuk psycopg3."""
    if not value or value in ("null", "", "None"):
        return None
    try:
        if isinstance(value, str):
            clean = value.replace('Z', '+00:00')
            dt    = datetime.fromisoformat(clean)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt  # kembalikan datetime object, psycopg3 handle sendiri
        return None
    except Exception as e:
        print(f"[EduTask] parse_deadline error '{value}': {e}")
        return None

def validate_priority(p):
    return p if p in ("low", "medium", "high") else "medium"

def validate_status(s):
    return s if s in ("pending", "completed") else "pending"

def validate_category(c):
    return c if c in ("notes", "summary", "reference", "exercise") else "notes"

# ─────────────────────────────────────────────
# ROOT
# ─────────────────────────────────────────────

@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "app": "EduTask API", "version": "2.1.0",
        "database": "PostgreSQL", "status": "running",
    })

# ─────────────────────────────────────────────
# TASKS
# ─────────────────────────────────────────────

@app.route("/api/tasks", methods=["GET"])
def get_tasks():
    status   = request.args.get("status")
    subject  = request.args.get("subject")
    priority = request.args.get("priority")

    where  = ["1=1"]
    params = {}

    if status:
        where.append("status = :status")
        params["status"] = status
    if subject:
        where.append("subject ILIKE :subject")
        params["subject"] = f"%{subject}%"
    if priority:
        where.append("priority = :priority")
        params["priority"] = priority

    sql = f"SELECT * FROM tasks WHERE {' AND '.join(where)} ORDER BY deadline ASC NULLS LAST, created_at DESC"
    with db.engine.connect() as conn:
        rows  = conn.execute(text(sql), params).fetchall()
    tasks = [row_to_task(r) for r in rows]
    return jsonify({"tasks": tasks, "total": len(tasks)})


@app.route("/api/tasks/<int:task_id>", methods=["GET"])
def get_task(task_id):
    with db.engine.connect() as conn:
        row = conn.execute(text("SELECT * FROM tasks WHERE id = :id"), {"id": task_id}).fetchone()
    if not row:
        return jsonify({"error": "Task not found"}), 404
    return jsonify(row_to_task(row))


@app.route("/api/tasks", methods=["POST"])
def create_task():
    data = request.get_json(silent=True)
    print(f"[EduTask] POST /api/tasks: {data}")

    if not data or not str(data.get("title", "")).strip():
        return jsonify({"error": "Title is required"}), 400

    title       = str(data["title"]).strip()
    description = str(data.get("description") or "")
    subject     = str(data.get("subject")     or "")
    deadline    = parse_deadline(data.get("deadline"))
    status      = validate_priority(data.get("status",   "pending"))
    priority    = validate_priority(data.get("priority", "medium"))

    # Pastikan status valid
    status   = validate_status(data.get("status",   "pending"))
    priority = validate_priority(data.get("priority", "medium"))

    try:
        with db.engine.connect() as conn:
            row = conn.execute(text("""
                INSERT INTO tasks (title, description, subject, deadline, status, priority)
                VALUES (:title, :description, :subject, :deadline, :status, :priority)
                RETURNING *
            """), {
                "title": title, "description": description, "subject": subject,
                "deadline": deadline,  # None or datetime object — psycopg3 handles both
                "status": status, "priority": priority,
            }).fetchone()
            conn.commit()
        print(f"[EduTask] Task created id={row.id}")
        return jsonify(row_to_task(row)), 201
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/tasks/<int:task_id>", methods=["PUT"])
def update_task(task_id):
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "No data"}), 400

    # Ambil data existing dulu
    with db.engine.connect() as conn:
        existing = conn.execute(text("SELECT * FROM tasks WHERE id = :id"), {"id": task_id}).fetchone()
    if not existing:
        return jsonify({"error": "Task not found"}), 404

    title       = str(data.get("title",       existing.title)       or existing.title).strip()
    description = str(data.get("description", existing.description) or "")
    subject     = str(data.get("subject",     existing.subject)     or "")
    status      = validate_status(data.get("status",     existing.status))
    priority    = validate_priority(data.get("priority", existing.priority))

    # Deadline: pakai dari request jika ada, fallback ke existing
    if "deadline" in data:
        deadline = parse_deadline(data["deadline"])  # datetime object or None
    else:
        deadline = existing.deadline  # sudah datetime object dari DB

    try:
        with db.engine.connect() as conn:
            row = conn.execute(text("""
                UPDATE tasks SET
                    title       = :title,
                    description = :description,
                    subject     = :subject,
                    deadline    = :deadline,
                    status      = :status,
                    priority    = :priority,
                    updated_at  = NOW()
                WHERE id = :id
                RETURNING *
            """), {
                "title":       title,
                "description": description,
                "subject":     subject,
                "deadline":    deadline,   # None or datetime object
                "status":      status,
                "priority":    priority,
                "id":          task_id,
            }).fetchone()
            conn.commit()
        return jsonify(row_to_task(row))
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    try:
        with db.engine.connect() as conn:
            result = conn.execute(text("DELETE FROM tasks WHERE id = :id RETURNING id"), {"id": task_id})
            conn.commit()
            if result.rowcount == 0:
                return jsonify({"error": "Task not found"}), 404
        return jsonify({"message": "Task deleted", "id": task_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/tasks/<int:task_id>/status", methods=["PATCH"])
def toggle_task_status(task_id):
    try:
        with db.engine.connect() as conn:
            existing = conn.execute(text("SELECT status FROM tasks WHERE id = :id"), {"id": task_id}).fetchone()
            if not existing:
                return jsonify({"error": "Task not found"}), 404
            new_status = "completed" if existing.status == "pending" else "pending"
            row = conn.execute(text("""
                UPDATE tasks SET status = :status, updated_at = NOW()
                WHERE id = :id RETURNING *
            """), {"status": new_status, "id": task_id}).fetchone()
            conn.commit()
        return jsonify(row_to_task(row))
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500

# ─────────────────────────────────────────────
# MATERIALS
# ─────────────────────────────────────────────

@app.route("/api/materials", methods=["GET"])
def get_materials():
    subject  = request.args.get("subject")
    category = request.args.get("category")
    where    = ["1=1"]
    params   = {}

    if subject:
        where.append("subject ILIKE :subject")
        params["subject"] = f"%{subject}%"
    if category:
        where.append("category = :category")
        params["category"] = category

    sql = f"SELECT * FROM materials WHERE {' AND '.join(where)} ORDER BY created_at DESC"
    with db.engine.connect() as conn:
        rows = conn.execute(text(sql), params).fetchall()
    return jsonify({"materials": [row_to_material(r) for r in rows], "total": len(rows)})


@app.route("/api/materials/<int:mat_id>", methods=["GET"])
def get_material(mat_id):
    with db.engine.connect() as conn:
        row = conn.execute(text("SELECT * FROM materials WHERE id = :id"), {"id": mat_id}).fetchone()
    if not row:
        return jsonify({"error": "Material not found"}), 404
    return jsonify(row_to_material(row))


@app.route("/api/materials", methods=["POST"])
def create_material():
    data = request.get_json(silent=True)
    print(f"[EduTask] POST /api/materials: {data}")

    if not data or not str(data.get("title", "")).strip():
        return jsonify({"error": "Title is required"}), 400

    title    = str(data["title"]).strip()
    content  = str(data.get("content")  or "")
    subject  = str(data.get("subject")  or "")
    category = validate_category(data.get("category", "notes"))
    tags     = str(data.get("tags") or "")

    try:
        with db.engine.connect() as conn:
            row = conn.execute(text("""
                INSERT INTO materials (title, content, subject, category, tags)
                VALUES (:title, :content, :subject, :category, :tags)
                RETURNING *
            """), {
                "title": title, "content": content, "subject": subject,
                "category": category, "tags": tags,
            }).fetchone()
            conn.commit()
        print(f"[EduTask] Material created id={row.id}")
        return jsonify(row_to_material(row)), 201
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/materials/<int:mat_id>", methods=["PUT"])
def update_material(mat_id):
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"error": "No data"}), 400

    with db.engine.connect() as conn:
        existing = conn.execute(text("SELECT * FROM materials WHERE id = :id"), {"id": mat_id}).fetchone()
    if not existing:
        return jsonify({"error": "Material not found"}), 404

    title    = str(data.get("title",    existing.title)    or existing.title).strip()
    content  = str(data.get("content",  existing.content)  or "")
    subject  = str(data.get("subject",  existing.subject)  or "")
    category = validate_category(data.get("category", existing.category))
    tags     = str(data.get("tags",     existing.tags)     or "")

    try:
        with db.engine.connect() as conn:
            row = conn.execute(text("""
                UPDATE materials SET
                    title = :title, content = :content, subject = :subject,
                    category = :category, tags = :tags, updated_at = NOW()
                WHERE id = :id RETURNING *
            """), {
                "title": title, "content": content, "subject": subject,
                "category": category, "tags": tags, "id": mat_id,
            }).fetchone()
            conn.commit()
        return jsonify(row_to_material(row))
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500


@app.route("/api/materials/<int:mat_id>", methods=["DELETE"])
def delete_material(mat_id):
    try:
        with db.engine.connect() as conn:
            result = conn.execute(text("DELETE FROM materials WHERE id = :id RETURNING id"), {"id": mat_id})
            conn.commit()
            if result.rowcount == 0:
                return jsonify({"error": "Material not found"}), 404
        return jsonify({"message": "Material deleted", "id": mat_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ─────────────────────────────────────────────
# SEARCH
# ─────────────────────────────────────────────

@app.route("/api/search", methods=["GET"])
def search():
    q = request.args.get("q", "").strip()
    if not q:
        return jsonify({"error": "Query 'q' required"}), 400

    like = f"%{q}%"
    with db.engine.connect() as conn:
        tasks = conn.execute(text("""
            SELECT * FROM tasks
            WHERE title ILIKE :q OR description ILIKE :q OR subject ILIKE :q
            ORDER BY created_at DESC
        """), {"q": like}).fetchall()

        mats = conn.execute(text("""
            SELECT * FROM materials
            WHERE title ILIKE :q OR content ILIKE :q OR subject ILIKE :q OR tags ILIKE :q
            ORDER BY created_at DESC
        """), {"q": like}).fetchall()

    return jsonify({
        "query":     q,
        "tasks":     [row_to_task(r)     for r in tasks],
        "materials": [row_to_material(r) for r in mats],
        "total":     len(tasks) + len(mats),
    })

# ─────────────────────────────────────────────
# STATS
# ─────────────────────────────────────────────

@app.route("/api/stats", methods=["GET"])
def get_stats():
    try:
        with db.engine.connect() as conn:
            total     = conn.execute(text("SELECT COUNT(*) FROM tasks")).scalar()
            completed = conn.execute(text("SELECT COUNT(*) FROM tasks WHERE status = 'completed'")).scalar()
            pending   = conn.execute(text("SELECT COUNT(*) FROM tasks WHERE status = 'pending'")).scalar()
            overdue   = conn.execute(text("SELECT COUNT(*) FROM tasks WHERE status = 'pending' AND deadline IS NOT NULL AND deadline < NOW()")).scalar()
            total_mat = conn.execute(text("SELECT COUNT(*) FROM materials")).scalar()
            upcoming_rows = conn.execute(text("""
                SELECT id, title, subject, deadline, priority FROM tasks
                WHERE status = 'pending' AND deadline IS NOT NULL AND deadline >= NOW()
                ORDER BY deadline ASC LIMIT 5
            """)).fetchall()

        rate = round(completed / total * 100, 1) if total else 0.0
        upcoming = [{
            "id": r.id, "title": r.title, "subject": r.subject or "",
            "deadline": r.deadline.isoformat() if r.deadline else None,
            "priority": r.priority,
        } for r in upcoming_rows]

        return jsonify({
            "tasks":     {"total": total, "pending": pending, "completed": completed,
                          "overdue": overdue, "completion_rate": rate},
            "materials": {"total": total_mat},
            "upcoming_deadlines": upcoming,
        })
    except Exception as e:
        import traceback; traceback.print_exc()
        return jsonify({"error": str(e)}), 500

# ─────────────────────────────────────────────
# DEADLINES
# ─────────────────────────────────────────────

@app.route("/api/deadlines", methods=["GET"])
def get_deadlines():
    days = int(request.args.get("days", 7))
    try:
        with db.engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT * FROM tasks
                WHERE status = 'pending' AND deadline IS NOT NULL
                  AND deadline >= NOW()
                  AND deadline <= NOW() + INTERVAL ':days days'
                ORDER BY deadline ASC
            """).bindparams(days=days)).fetchall()
        return jsonify({"tasks": [row_to_task(r) for r in rows], "days_ahead": days, "total": len(rows)})
    except Exception as e:
        # Fallback query
        until_dt = datetime.now(timezone.utc) + timedelta(days=days)
        with db.engine.connect() as conn:
            rows = conn.execute(text("""
                SELECT * FROM tasks
                WHERE status = 'pending' AND deadline IS NOT NULL
                  AND deadline >= NOW() AND deadline <= :until
                ORDER BY deadline ASC
            """), {"until": until_dt}).fetchall()
        return jsonify({"tasks": [row_to_task(r) for r in rows], "days_ahead": days, "total": len(rows)})

# ─────────────────────────────────────────────
# ERROR HANDLERS
# ─────────────────────────────────────────────

@app.errorhandler(404)
def not_found(e):
    return jsonify({"error": str(e)}), 404

@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": "Internal server error"}), 500

# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

if __name__ == "__main__":
    with app.app_context():
        init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(debug=True, host="0.0.0.0", port=port)

# Untuk gunicorn (Railway production)
with app.app_context():
    try:
        init_db()
    except Exception:
        pass

