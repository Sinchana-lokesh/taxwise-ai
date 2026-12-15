from contextlib import contextmanager
import csv
import io
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from flask import (
    Flask,
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:
    psycopg = None
    dict_row = None

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "taxwise-ai-secret-key-2026")

# Admin email(s) from Render Environment Variables
ADMIN_EMAILS = {
    e.strip().lower()
    for e in os.environ.get("ADMIN_EMAILS", "raam@example.com").split(",")
    if e.strip()
}

DATABASE_URL = (os.environ.get("DATABASE_URL") or "").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

USE_POSTGRES = bool(DATABASE_URL and psycopg is not None)
DB_PATH = os.environ.get("DB_PATH", "taxwise.db")
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist():
    return datetime.now(IST).strftime("%d %b %Y, %I:%M %p")


@contextmanager
def get_db():
    if USE_POSTGRES:
        conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)
    else:
        conn = sqlite3.connect(DB_PATH)
        conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def db_execute(conn, sql, params=()):
    if USE_POSTGRES:
        sql = sql.replace("?", "%s")
        cur = conn.cursor()
        cur.execute(sql, params)
        return cur
    return conn.execute(sql, params)


def init_db():
    pk_col = "SERIAL PRIMARY KEY" if USE_POSTGRES else "INTEGER PRIMARY KEY AUTOINCREMENT"
    statements = [
        f"""
        CREATE TABLE IF NOT EXISTS users (
            id {pk_col},
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            taxpayer_category TEXT DEFAULT 'salaried',
            created_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS user_states (
            user_email TEXT PRIMARY KEY,
            state_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS calculations (
            id {pk_col},
            created_at TEXT NOT NULL,
            user_name TEXT NOT NULL,
            user_email TEXT NOT NULL,
            event_type TEXT NOT NULL,
            gross_income DOUBLE PRECISION NOT NULL,
            total_deductions DOUBLE PRECISION NOT NULL,
            net_taxable_income DOUBLE PRECISION NOT NULL,
            tax_payable DOUBLE PRECISION NOT NULL,
            tax_saved DOUBLE PRECISION NOT NULL,
            total_corpus DOUBLE PRECISION NOT NULL
        )
        """,
        f"""
        CREATE TABLE IF NOT EXISTS logins (
            id {pk_col},
            logged_in_at TEXT NOT NULL,
            user_name TEXT NOT NULL,
            user_email TEXT NOT NULL,
            taxpayer_category TEXT NOT NULL,
            action_type TEXT NOT NULL,
            ip_address TEXT
        )
        """,
    ]
    with get_db() as conn:
        for stmt in statements:
            db_execute(conn, stmt)


init_db()


def is_admin_user():
    email = (session.get("user_email") or "").strip().lower()
    return email in ADMIN_EMAILS


def default_state(category="salaried"):
    return {
        "grossIncome": 1450000,
        "employmentType": category or "salaried",
        "basicSalary": 725000,
        "plans": [
            {
                "name": "Corporate NPS Tier-I (Employer)",
                "category": "Employer NPS 80CCD(2)",
                "monthly": 5000,
                "value": 135000,
                "roi": 11.2,
            },
            {
                "name": "Nifty 50 Index Direct SIP",
                "category": "Equity / Index SIP",
                "monthly": 7500,
                "value": 185000,
                "roi": 14.5,
            },
            {
                "name": "Public Provident Fund (PPF)",
                "category": "PPF (Tax-Free EEE)",
                "monthly": 2500,
                "value": 105000,
                "roi": 7.1,
            },
            {
                "name": "Kotak Equity Arbitrage & Gold ETF",
                "category": "Arbitrage / Gold ETF",
                "monthly": 2500,
                "value": 60000,
                "roi": 8.4,
            },
        ],
        "receipts": [
            {
                "title": "HDFC Ergo Family Health Cover",
                "section": "Health & Insurance",
                "amount": 25000,
                "icon": "🏥",
            },
            {
                "title": "Bengaluru House Rent Outflow",
                "section": "Rent / Housing",
                "amount": 180000,
                "icon": "🏠",
            },
            {
                "title": "Professional Certification Fee",
                "section": "Education / Upskilling",
                "amount": 15000,
                "icon": "🎓",
            },
        ],
    }


def slab_tax_only(taxable):
    tax = 0.0
    if taxable > 2400000:
        tax += (taxable - 2400000) * 0.30
    if taxable > 2000000:
        tax += (min(taxable, 2400000) - 2000000) * 0.25
    if taxable > 1600000:
        tax += (min(taxable, 2000000) - 1600000) * 0.20
    if taxable > 1200000:
        tax += (min(taxable, 1600000) - 1200000) * 0.15
    if taxable > 800000:
        tax += (min(taxable, 1200000) - 800000) * 0.10
    if taxable > 400000:
        tax += (min(taxable, 800000) - 400000) * 0.05
    return tax


def compute_metrics(state):
    gross = float(state.get("grossIncome") or 0)
    emp_type = state.get("employmentType") or "salaried"
    basic = float(state.get("basicSalary") or 0)
    plans = state.get("plans") or []

    annual_nps = sum(
        (float(p.get("monthly") or 0) * 12)
        for p in plans
        if p.get("category") == "Employer NPS 80CCD(2)"
    )
    total_corpus = sum(float(p.get("value") or 0) for p in plans)

    is_salaried = emp_type == "salaried"
    std_ded = min(75000.0, gross) if is_salaried else 0.0
    max_nps = round(basic * 0.14) if is_salaried else 0.0
    eligible_nps = (
        min(annual_nps, max_nps if max_nps > 0 else annual_nps) if is_salaried else 0.0
    )
    total_deductions = std_ded + eligible_nps
    net_taxable = max(0.0, gross - total_deductions)

    base_tax = slab_tax_only(net_taxable)
    rebate = 0.0
    if net_taxable <= 1200000:
        rebate = min(base_tax, 60000.0)
    elif base_tax > (net_taxable - 1200000):
        rebate = base_tax - (net_taxable - 1200000)

    tax_after_rebate = max(0.0, base_tax - rebate)
    cess = round(tax_after_rebate * 0.04)
    total_tax = round(tax_after_rebate + cess)
    unadjusted_tax = round(slab_tax_only(gross) * 1.04)
    tax_saved = max(0, unadjusted_tax - total_tax)

    return {
        "gross_income": round(gross),
        "total_deductions": round(total_deductions),
        "net_taxable_income": round(net_taxable),
        "tax_payable": total_tax,
        "tax_saved": tax_saved,
        "total_corpus": round(total_corpus),
    }


def log_calculation(user_name, user_email, state, event_type="Calculation Updated"):
    m = compute_metrics(state)
    with get_db() as conn:
        db_execute(
            conn,
            """
            INSERT INTO calculations (
                created_at, user_name, user_email, event_type,
                gross_income, total_deductions, net_taxable_income,
                tax_payable, tax_saved, total_corpus
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                now_ist(),
                user_name,
                user_email,
                event_type,
                m["gross_income"],
                m["total_deductions"],
                m["net_taxable_income"],
                m["tax_payable"],
                m["tax_saved"],
                m["total_corpus"],
            ),
        )


def log_login(user_name, user_email, category, action_type):
    ip_addr = request.headers.get("X-Forwarded-For", request.remote_addr or "")
    if "," in ip_addr:
        ip_addr = ip_addr.split(",")[0].strip()
    with get_db() as conn:
        db_execute(
            conn,
            """
            INSERT INTO logins (
                logged_in_at, user_name, user_email, taxpayer_category, action_type, ip_address
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (now_ist(), user_name, user_email, category, action_type, ip_addr),
        )


def get_or_create_user_state(email, category="salaried"):
    with get_db() as conn:
        row = db_execute(
            conn,
            "SELECT state_json FROM user_states WHERE LOWER(user_email) = ?",
            (email.lower(),),
        ).fetchone()
        if row:
            return json.loads(row["state_json"])
        state = default_state(category)
        db_execute(
            conn,
            "INSERT INTO user_states (user_email, state_json, updated_at) VALUES (?, ?, ?)",
            (email.lower(), json.dumps(state), now_ist()),
        )
        return state


@app.route("/")
def index():
    if "user_email" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        mode = (request.form.get("mode") or "login").strip().lower()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        name_input = (request.form.get("name") or "").strip()
        category = request.form.get("category") or "salaried"

        if not email or not password:
            return render_template(
                "login.html", error="Email and password are required.", active_mode=mode
            )

        with get_db() as conn:
            user = db_execute(
                conn,
                "SELECT * FROM users WHERE LOWER(email) = ?",
                (email,),
            ).fetchone()

            if mode == "register":
                if user:
                    return render_template(
                        "login.html",
                        error="An account with this email already exists. Please sign in.",
                        active_mode="login",
                    )
                user_name = name_input or email.split("@")[0].title()
                db_execute(
                    conn,
                    "INSERT INTO users (name, email, password_hash, taxpayer_category, created_at) VALUES (?, ?, ?, ?, ?)",
                    (
                        user_name,
                        email,
                        generate_password_hash(password),
                        category,
                        now_ist(),
                    ),
                )
                action_type = "Register"
            else:
                if not user:
                    return render_template(
                        "login.html",
                        error="No account found with this email. Switch to Create Account.",
                        active_mode="register",
                    )
                if not check_password_hash(user["password_hash"], password):
                    return render_template(
                        "login.html",
                        error="Incorrect password. Please try again.",
                        active_mode="login",
                    )
                user_name = user["name"]
                category = user["taxpayer_category"]
                action_type = "Login"

        session["user_email"] = email
        session["user_name"] = user_name
        session["taxpayer_category"] = category

        state = get_or_create_user_state(email, category)
        log_login(user_name, email, category, action_type)
        log_calculation(user_name, email, state, f"{action_type} Session Sync")
        return redirect(url_for("dashboard"))

    return render_template("login.html", error=None, active_mode="login")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        return login()
    return render_template("login.html", error=None, active_mode="register")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    if "user_email" not in session:
        return redirect(url_for("login"))
    return render_template(
        "dashboard.html",
        user_name=session.get("user_name", "Taxpayer Profile"),
        user_email=session.get("user_email", ""),
        is_admin=is_admin_user(),
    )


@app.route("/api/state", methods=["GET", "POST"])
def api_state():
    if "user_email" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    email = session["user_email"].strip().lower()
    user_name = session.get("user_name", email)
    category = session.get("taxpayer_category", "salaried")

    if request.method == "GET":
        return jsonify(get_or_create_user_state(email, category))

    data = request.get_json(silent=True) or {}
    event_type = data.pop("_eventType", "Calculation Updated")
    with get_db() as conn:
        db_execute(
            conn,
            """
            INSERT INTO user_states (user_email, state_json, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_email) DO UPDATE SET state_json = EXCLUDED.state_json, updated_at = EXCLUDED.updated_at
            """,
            (email, json.dumps(data), now_ist()),
        )
    log_calculation(user_name, email, data, event_type)
    return jsonify({"status": "saved"})


@app.route("/api/records")
def api_records():
    if "user_email" not in session:
        return jsonify({"error": "Unauthorized"}), 401

    email = session["user_email"].strip().lower()
    admin = is_admin_user()
    requested_scope = request.args.get("scope", "all" if admin else "mine")
    effective_scope = requested_scope if admin else "mine"

    with get_db() as conn:
        if effective_scope == "mine":
            calcs = db_execute(
                conn,
                "SELECT * FROM calculations WHERE LOWER(user_email) = ? ORDER BY id DESC LIMIT 200",
                (email,),
            ).fetchall()
            logins = db_execute(
                conn,
                "SELECT * FROM logins WHERE LOWER(user_email) = ? ORDER BY id DESC LIMIT 200",
                (email,),
            ).fetchall()
        else:
            calcs = db_execute(
                conn,
                "SELECT * FROM calculations ORDER BY id DESC LIMIT 200",
            ).fetchall()
            logins = db_execute(
                conn,
                "SELECT * FROM logins ORDER BY id DESC LIMIT 200",
            ).fetchall()

    return jsonify(
        {
            "storage_engine": "PostgreSQL (Persistent Cloud DB)" if USE_POSTGRES else "SQLite (Local Disk)",
            "is_admin": admin,
            "scope": effective_scope,
            "calculations": [dict(r) for r in calcs],
            "logins": [dict(r) for r in logins],
        }
    )


@app.route("/api/export/calculations.csv")
def export_calculations_csv():
    if "user_email" not in session:
        return redirect(url_for("login"))

    email = session["user_email"].strip().lower()
    admin = is_admin_user()
    requested_scope = request.args.get("scope", "all" if admin else "mine")
    effective_scope = requested_scope if admin else "mine"

    with get_db() as conn:
        if effective_scope == "mine":
            rows = db_execute(
                conn,
                "SELECT * FROM calculations WHERE LOWER(user_email) = ? ORDER BY id DESC",
                (email,),
            ).fetchall()
        else:
            rows = db_execute(
                conn,
                "SELECT * FROM calculations ORDER BY id DESC",
            ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "ID",
            "Date & Time (IST)",
            "User Name",
            "User Email",
            "Event",
            "Gross Income",
            "Total Deductions",
            "Net Taxable Income",
            "Tax Payable",
            "Tax Saved",
            "Portfolio Corpus",
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r["id"],
                r["created_at"],
                r["user_name"],
                r["user_email"],
                r["event_type"],
                r["gross_income"],
                r["total_deductions"],
                r["net_taxable_income"],
                r["tax_payable"],
                r["tax_saved"],
                r["total_corpus"],
            ]
        )

    filename = (
        "taxwise_all_users_calculations.csv"
        if effective_scope == "all"
        else "taxwise_my_calculations.csv"
    )
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@app.route("/api/chat", methods=["POST"])
def api_chat():
    payload = request.get_json(silent=True) or {}
    message = (payload.get("message") or "").strip().lower()
    profile = payload.get("profile") or {}
    gross = int(profile.get("grossIncome") or 1450000)
    tax_report = profile.get("taxReport") or {}
    total_tax = int(tax_report.get("totalTax") or 0)
    net_taxable = int(tax_report.get("netTaxable") or 0)
    deductions = int(tax_report.get("totalDeductions") or 0)
    nps_gap = max(
        0,
        int(profile.get("maxNpsCap") or 0)
        - int(profile.get("annualEmployerNps") or 0),
    )

    if any(
        k in message
        for k in ["compar", "invest", "option", "nps", "ppf", "sip", "chart", "pie"]
    ):
        return jsonify(
            {
                "reply": (
                    f"Here is a visual comparison of New-Regime-efficient investment options for your ₹{gross:,} income:\n\n"
                    f"• Employer NPS Sec 80CCD(2) (30%): Deductible up to 14% of Basic (₹{nps_gap:,} remaining room).\n"
                    f"• Nifty 50 Equity SIP (35%): Long-term compounding (~14.5% CAGR) with ₹1.25L/yr LTCG exemption.\n"
                    f"• PPF (15%): 7.1% tax-free EEE returns.\n"
                    f"• Arbitrage Funds (10%) & Gold ETFs (10%): Tax-efficient liquidity & hedge."
                ),
                "chart": {
                    "title": "Recommended New-Regime Investment Allocation",
                    "subtitle": f"Tailored for Gross Income ₹{gross:,}",
                    "defaultType": "pie",
                    "labels": [
                        "Employer NPS 80CCD(2)",
                        "Nifty 50 Equity SIP",
                        "PPF (Tax-Free EEE)",
                        "Arbitrage Funds",
                        "Gold ETFs",
                    ],
                    "pieValues": [30, 35, 15, 10, 10],
                    "pieUnit": "%",
                    "barValues": [11.2, 14.5, 7.1, 7.4, 9.5],
                    "barLabel": "Expected Annual Return (%)",
                    "barUnit": "%",
                    "rows": [
                        [
                            "Employer NPS 80CCD(2)",
                            "10%–12%",
                            "Up to 14% Basic Deductible",
                            "Retirement",
                        ],
                        [
                            "Equity / Index SIP",
                            "12%–15%",
                            "₹1.25L/yr LTCG Tax-Free",
                            "Long-Term",
                        ],
                        [
                            "PPF (EEE)",
                            "7.10%",
                            "100% Tax-Free Interest & Maturity",
                            "15 Yrs",
                        ],
                        [
                            "Arbitrage Fund",
                            "7.0%–7.8%",
                            "12.5% LTCG (>1 Yr)",
                            "High Liquidity",
                        ],
                        [
                            "Gold ETF",
                            "8.5%–10%",
                            "12.5% LTCG (>12 Mo)",
                            "Medium-Term",
                        ],
                    ],
                },
            }
        )

    return jsonify(
        {
            "reply": (
                f"New Tax Regime Summary for Gross Income ₹{gross:,}:\n"
                f"• Total Deductions (Std. Ded + Employer NPS): ₹{deductions:,}\n"
                f"• Net Taxable Income: ₹{net_taxable:,}\n"
                f"• Estimated Tax Payable: ₹{total_tax:,}\n"
                f"• Remaining Employer NPS Sec 80CCD(2) Headroom: ₹{nps_gap:,}"
            )
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
