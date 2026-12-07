import os
import sqlite3
import json
import requests
from functools import wraps
from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from werkzeug.security import generate_password_hash, check_password_hash
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "taxwise-dev-secret-key-2026")
DB_PATH = os.environ.get("DB_PATH", "taxwise.db")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            employment_type TEXT DEFAULT 'salaried',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS tax_calculations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            employment_type TEXT NOT NULL,
            gross_salary REAL NOT NULL,
            basic_salary REAL NOT NULL,
            employer_nps REAL NOT NULL,
            other_income REAL NOT NULL,
            standard_deduction REAL NOT NULL,
            nps_deduction REAL NOT NULL,
            net_taxable_income REAL NOT NULL,
            total_tax REAL NOT NULL,
            effective_rate REAL NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            sender TEXT NOT NULL,
            message TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users (id)
        )
    """)

    conn.commit()
    conn.close()


init_db()


@app.after_request
def add_no_cache_headers(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


def get_authenticated_user():
    user_id = session.get("user_id")
    user_email = session.get("user_email")
    if not user_id or not user_email:
        return None

    conn = get_db()
    user = conn.execute(
        "SELECT id, full_name, email, employment_type FROM users WHERE id = ? AND email = ?",
        (user_id, user_email)
    ).fetchone()
    conn.close()

    if not user:
        session.clear()
        return None

    return dict(user)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        user = get_authenticated_user()
        if not user:
            session.clear()
            if request.path.startswith("/api/"):
                return jsonify({"error": "Session expired. Please log in again."}), 401
            return redirect(url_for("login_page"))
        return f(*args, **kwargs)
    return decorated


@app.route("/")
def index():
    if get_authenticated_user():
        return redirect(url_for("dashboard_page"))
    return redirect(url_for("login_page"))


@app.route("/login")
def login_page():
    if get_authenticated_user():
        return redirect(url_for("dashboard_page"))
    return render_template("login.html")


@app.route("/dashboard")
@login_required
def dashboard_page():
    user = get_authenticated_user()
    return render_template("dashboard.html", user_name=user["full_name"])


@app.route("/api/register", methods=["POST"])
def api_register():
    data = request.get_json() or {}
    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    employment_type = data.get("employment_type", "salaried")

    if employment_type not in ("salaried", "individual"):
        return jsonify({"error": "This portal is strictly for salaried employees and individuals, not firms or organizations."}), 400

    if not full_name or not email or len(password) < 6:
        return jsonify({"error": "Name, valid email, and a password of at least 6 characters are required."}), 400

    conn = get_db()
    try:
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO users (full_name, email, password_hash, employment_type) VALUES (?, ?, ?, ?)",
            (full_name, email, generate_password_hash(password), employment_type)
        )
        conn.commit()
        user_id = cursor.lastrowid
        session.clear()
        session["user_id"] = user_id
        session["user_name"] = full_name
        session["user_email"] = email
        session["employment_type"] = employment_type
        return jsonify({"message": "Account created successfully!", "redirect": "/dashboard"})
    except sqlite3.IntegrityError:
        return jsonify({"error": "An account with this email already exists."}), 409
    finally:
        conn.close()


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json() or {}
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")

    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    conn.close()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid email or password."}), 401

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["full_name"]
    session["user_email"] = user["email"]
    session["employment_type"] = user["employment_type"]
    return jsonify({"message": "Login successful!", "redirect": "/dashboard"})


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))


def calculate_new_regime_tax(employment_type, gross_salary, basic_salary, employer_nps_pct, other_income):
    gross_salary = max(0.0, float(gross_salary))
    basic_salary = max(0.0, float(basic_salary))
    employer_nps_pct = min(14.0, max(0.0, float(employer_nps_pct)))
    other_income = max(0.0, float(other_income))

    total_gross = gross_salary + other_income
    standard_deduction = min(75000.0, gross_salary) if employment_type == "salaried" else 0.0

    nps_deduction = 0.0
    if employment_type == "salaried" and basic_salary > 0 and employer_nps_pct > 0:
        nps_deduction = min(basic_salary * (employer_nps_pct / 100.0), 750000.0)

    net_taxable = max(0.0, total_gross - standard_deduction - nps_deduction)

    slabs = [
        (0, 400000, 0.00, "Up to ₹4,00,000"),
        (400000, 800000, 0.05, "₹4,00,001 – ₹8,00,000"),
        (800000, 1200000, 0.10, "₹8,00,001 – ₹12,00,000"),
        (1200000, 1600000, 0.15, "₹12,00,001 – ₹16,00,000"),
        (1600000, 2000000, 0.20, "₹16,00,001 – ₹20,00,000"),
        (2000000, 2400000, 0.25, "₹20,00,001 – ₹24,00,000"),
        (2400000, float("inf"), 0.30, "Above ₹24,00,000"),
    ]

    slab_tax = 0.0
    slab_breakdown = []
    marginal_rate = 0.0

    for lower, upper, rate, label in slabs:
        if net_taxable > lower:
            taxable_in_slab = min(net_taxable, upper) - lower
            tax_for_slab = taxable_in_slab * rate
            slab_tax += tax_for_slab
            marginal_rate = rate * 100
            slab_breakdown.append({
                "slab": label,
                "rate": f"{int(rate * 100)}%",
                "taxable_amount": round(taxable_in_slab, 2),
                "tax": round(tax_for_slab, 2)
            })
        else:
            slab_breakdown.append({
                "slab": label,
                "rate": f"{int(rate * 100)}%",
                "taxable_amount": 0.0,
                "tax": 0.0
            })

    rebate_87a = 0.0
    marginal_relief = 0.0
    if net_taxable <= 1200000.0:
        rebate_87a = min(slab_tax, 60000.0)
        tax_after_rebate = max(0.0, slab_tax - rebate_87a)
    else:
        excess_income = net_taxable - 1200000.0
        if slab_tax > excess_income:
            marginal_relief = slab_tax - excess_income
        tax_after_rebate = slab_tax - marginal_relief

    surcharge = 0.0
    if net_taxable > 20000000:
        surcharge = tax_after_rebate * 0.25
    elif net_taxable > 10000000:
        surcharge = tax_after_rebate * 0.15
    elif net_taxable > 5000000:
        surcharge = tax_after_rebate * 0.10

    cess = (tax_after_rebate + surcharge) * 0.04
    total_tax = round(tax_after_rebate + surcharge + cess, 2)
    effective_rate = round((total_tax / total_gross * 100), 2) if total_gross > 0 else 0.0

    max_possible_nps = min(basic_salary * 0.14, 750000.0) if employment_type == "salaried" else 0.0
    unused_nps_room = max(0.0, max_possible_nps - nps_deduction)
    potential_nps_tax_saving = round(unused_nps_room * (marginal_rate / 100.0) * 1.04, 2) if net_taxable > 1200000 else 0.0

    return {
        "employment_type": employment_type,
        "total_gross_income": round(total_gross, 2),
        "standard_deduction": round(standard_deduction, 2),
        "nps_deduction": round(nps_deduction, 2),
        "net_taxable_income": round(net_taxable, 2),
        "slab_tax": round(slab_tax, 2),
        "rebate_87a": round(rebate_87a, 2),
        "marginal_relief": round(marginal_relief, 2),
        "surcharge": round(surcharge, 2),
        "cess": round(cess, 2),
        "total_tax": total_tax,
        "effective_rate": effective_rate,
        "marginal_slab_rate": marginal_rate,
        "slab_breakdown": slab_breakdown,
        "potential_nps_tax_saving": potential_nps_tax_saving
    }


@app.route("/api/calculate-tax", methods=["POST"])
@login_required
def api_calculate_tax():
    user = get_authenticated_user()
    data = request.get_json() or {}
    employment_type = data.get("employment_type", "salaried")

    if employment_type not in ("salaried", "individual"):
        return jsonify({"error": "Only individual or salaried employee profiles are supported."}), 400

    result = calculate_new_regime_tax(
        employment_type=employment_type,
        gross_salary=data.get("gross_salary", 0),
        basic_salary=data.get("basic_salary", 0),
        employer_nps_pct=data.get("employer_nps_pct", 0),
        other_income=data.get("other_income", 0)
    )

    conn = get_db()
    conn.execute("""
        INSERT INTO tax_calculations (
            user_id, employment_type, gross_salary, basic_salary, employer_nps,
            other_income, standard_deduction, nps_deduction, net_taxable_income,
            total_tax, effective_rate
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        user["id"],
        employment_type,
        float(data.get("gross_salary", 0)),
        float(data.get("basic_salary", 0)),
        result["nps_deduction"],
        float(data.get("other_income", 0)),
        result["standard_deduction"],
        result["nps_deduction"],
        result["net_taxable_income"],
        result["total_tax"],
        result["effective_rate"]
    ))
    conn.commit()
    conn.close()

    return jsonify(result)


@app.route("/api/history", methods=["GET"])
@login_required
def api_history():
    user = get_authenticated_user()
    conn = get_db()
    rows = conn.execute("""
        SELECT id, employment_type, gross_salary, nps_deduction,
               net_taxable_income, total_tax, effective_rate, created_at
        FROM tax_calculations
        WHERE user_id = ?
        ORDER BY created_at DESC LIMIT 10
    """, (user["id"],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


def get_investment_comparison(marginal_rate):
    slab = marginal_rate if marginal_rate > 0 else 10.0
    fd_pretax = 7.0
    fd_posttax = round(fd_pretax * (1 - (slab * 1.04 / 100.0)), 2)

    return [
        {
            "instrument": "Employer NPS (Sec 80CCD(2))",
            "new_regime_deduction": "YES (Up to 14% of Basic)",
            "expected_return": "9% – 11% p.a.",
            "return_taxation": "60% corpus tax-free at 60; 40% annuity",
            "post_tax_edge": "Best for Upfront Tax Reduction",
            "best_for": "Salaried employees in 15%–30% tax slabs"
        },
        {
            "instrument": "Equity Mutual Fund SIP",
            "new_regime_deduction": "No (80C not in New Regime)",
            "expected_return": "12% – 15% p.a.",
            "return_taxation": "LTCG > 1 yr: ₹1.25L/yr FREE, then 12.5%",
            "post_tax_edge": "~11.2% – 13.8% effective return",
            "best_for": "Best Overall Wealth + Post-Tax Efficiency"
        },
        {
            "instrument": "ELSS Tax-Saver Mutual Fund",
            "new_regime_deduction": "No (Only gives 80C in Old Regime)",
            "expected_return": "12% – 14% p.a.",
            "return_taxation": "LTCG > 1 yr: ₹1.25L/yr FREE, then 12.5%",
            "post_tax_edge": "Same tax as regular equity SIP, 3-yr lock-in",
            "best_for": "Not needed under New Regime; pick flexi-cap SIP"
        },
        {
            "instrument": "Fixed Deposit (FD)",
            "new_regime_deduction": "No",
            "expected_return": "6.5% – 7.25% p.a.",
            "return_taxation": f"Taxed yearly at your {int(slab)}% slab + 4% cess",
            "post_tax_edge": f"~{fd_posttax}% post-tax (often below inflation)",
            "best_for": "Emergency fund only (3–6 months expenses)"
        },
        {
            "instrument": "Public Provident Fund (PPF)",
            "new_regime_deduction": "No (Maturity interest is tax-free)",
            "expected_return": "7.1% p.a. (Govt backed)",
            "return_taxation": "100% Tax-Free (EEE status)",
            "post_tax_edge": "7.1% tax-free (beats FD for 20–30% slabs)",
            "best_for": "Safe debt allocation for high-slab taxpayers"
        }
    ]


def generate_fallback_advice(user_message, latest_tax):
    msg = user_message.lower()

    if any(word in msg for word in ["company", "firm", "llp", "corporate", "partnership", "business gst"]):
        return (
            "I am strictly designed for **Indian Salaried Employees and Individual Taxpayers** under the New Tax Regime. "
            "Corporate, partnership firm, and LLP taxation are outside my scope."
        )

    gross = latest_tax.get("gross_salary", 1500000) if latest_tax else 1500000
    net_taxable = latest_tax.get("net_taxable_income", 1425000) if latest_tax else 1425000
    tax = latest_tax.get("total_tax", 97500) if latest_tax else 97500
    slab = latest_tax.get("marginal_slab_rate", 15.0) if latest_tax else 15.0
    nps_save = latest_tax.get("potential_nps_tax_saving", 0.0) if latest_tax else 13104

    if any(k in msg for k in ["sip", "mutual", "fd", "fixed deposit", "compare", "best"]):
        fd_post = round(7.0 * (1 - (slab * 1.04 / 100.0)), 2)
        return (
            f"Based on your profile (Net Taxable Income: **₹{net_taxable:,.0f}**, Marginal Slab: **{int(slab)}%** under the New Tax Regime):\n\n"
            f"1. **Why traditional 80C (ELSS / Tax-Saver FD) doesn't cut tax here:** Under the New Tax Regime (FY 2026–27), Section 80C deductions are not available. Investing in an ELSS or 5-year FD will **not** lower your ₹{tax:,.0f} income tax.\n"
            f"2. **SIP (Equity Mutual Funds) vs. Fixed Deposit (FD):**\n"
            f"   • **Fixed Deposit (~7% return):** Interest is added to your income and taxed at **{int(slab)}% + 4% cess**, leaving you with just **~{fd_post}% post-tax**.\n"
            f"   • **Equity Mutual Fund SIP (~12–14% return):** Held over 1 year, gains up to **₹1.25 Lakh/year are 100% tax-free**, and gains above that are taxed at only **12.5% LTCG**.\n"
            f"3. **Best Action Plan for You:**\n"
            f"   • **Step 1 (Direct Tax Cut):** Ask HR to allocate up to **14% of Basic Salary** into **Employer NPS (Section 80CCD(2))** — this is deductible in the New Regime and can save you up to **₹{nps_save:,.0f}** in tax.\n"
            f"   • **Step 2 (Best Growth Investment):** Route monthly surplus into a diversified **Nifty 50 / Flexi-Cap Mutual Fund SIP** instead of FDs, and harvest ₹1.25L of LTCG tax-free every financial year."
        )

    return (
        f"Here is your personalized **New Tax Regime (FY 2026–27)** optimization summary:\n\n"
        f"• **Your Recorded Gross Income:** ₹{gross:,.0f} | **Estimated Tax:** ₹{tax:,.0f}\n"
        f"• **How to legally reduce your tax in the New Regime:**\n"
        f"  1. **Employer NPS (Section 80CCD(2)):** Deductible up to **14% of Basic + DA** (potential extra tax saving of **₹{nps_save:,.0f}** on your profile).\n"
        f"  2. **EPF Employer Contribution:** Up to 12% of Basic is tax-exempt (within the ₹7.5L combined cap).\n"
        f"  3. **Tax-Efficient Investing (SIP vs FD):** Switch excess FD money into **Equity Mutual Fund SIPs** to enjoy ₹1.25L/year tax-free LTCG instead of paying {int(slab)}% slab tax on FD interest.\n\n"
        f"Ask me to **compare SIP vs FD vs NPS** in detail for your exact monthly investment budget!"
    )


@app.route("/api/chat", methods=["POST"])
@login_required
def api_chat():
    user = get_authenticated_user()
    data = request.get_json() or {}
    user_message = data.get("message", "").strip()
    if not user_message:
        return jsonify({"error": "Message cannot be empty."}), 400

    conn = get_db()
    conn.execute(
        "INSERT INTO chat_messages (user_id, sender, message) VALUES (?, ?, ?)",
        (user["id"], "user", user_message)
    )
    conn.commit()

    latest_row = conn.execute("""
        SELECT * FROM tax_calculations WHERE user_id = ? ORDER BY created_at DESC LIMIT 1
    """, (user["id"],)).fetchone()
    latest_tax = dict(latest_row) if latest_row else None

    if latest_tax:
        recalc = calculate_new_regime_tax(
            latest_tax["employment_type"],
            latest_tax["gross_salary"],
            latest_tax["basic_salary"],
            (latest_tax["nps_deduction"] / latest_tax["basic_salary"] * 100) if latest_tax["basic_salary"] > 0 else 0,
            latest_tax["other_income"]
        )
        latest_tax["marginal_slab_rate"] = recalc["marginal_slab_rate"]
        latest_tax["potential_nps_tax_saving"] = recalc["potential_nps_tax_saving"]

    if GEMINI_API_KEY:
        system_prompt = (
            "You are TaxWise AI, an expert Indian Personal Tax & Wealth Advisor strictly for salaried employees "
            "and individual taxpayers (never firms, companies, or LLPs). Always base tax advice on the Indian "
            "New Tax Regime for FY 2026-27 (AY 2027-28): Slabs 0-4L Nil, 4-8L 5%, 8-12L 10%, 12-16L 15%, 16-20L 20%, "
            "20-24L 25%, >24L 30%; ₹75,000 Standard Deduction; Section 87A rebate up to ₹12L taxable income (zero tax "
            "up to ₹12.75L salary); Section 80CCD(2) Employer NPS deduction up to 14% of Basic+DA; 4% Cess. "
            "Clarify that Section 80C (ELSS, 5-yr FD, PPF) gives NO upfront deduction in the New Regime, so compare "
            "SIP/Mutual Funds, FD, NPS, and PPF on post-tax returns (Equity LTCG ₹1.25L/yr exempt then 12.5% vs FD "
            "taxed at marginal slab rate) and recommend the best option clearly in INR (₹)."
        )
        profile_context = (
            f"User's Latest Tax Profile: {json.dumps(latest_tax)}"
            if latest_tax else "User has not run a tax calculation yet."
        )

        try:
            url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
            headers = {
                "Content-Type": "application/json",
                "x-goog-api-key": GEMINI_API_KEY
            }
            payload = {
                "contents": [
                    {
                        "role": "user",
                        "parts": [{"text": f"{system_prompt}\n\n{profile_context}\n\nUser Question: {user_message}"}]
                    }
                ]
            }
            resp = requests.post(url, headers=headers, json=payload, timeout=15)
            resp.raise_for_status()
            resp_json = resp.json()
            reply_text = resp_json["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            reply_text = generate_fallback_advice(user_message, latest_tax)
    else:
        reply_text = generate_fallback_advice(user_message, latest_tax)

    conn.execute(
        "INSERT INTO chat_messages (user_id, sender, message) VALUES (?, ?, ?)",
        (user["id"], "ai", reply_text)
    )
    conn.commit()
    conn.close()

    marginal_rate = latest_tax.get("marginal_slab_rate", 15.0) if latest_tax else 15.0
    return jsonify({
        "reply": reply_text,
        "comparison": get_investment_comparison(marginal_rate)
    })


@app.route("/api/chat-history", methods=["GET"])
@login_required
def api_chat_history():
    user = get_authenticated_user()
    conn = get_db()
    rows = conn.execute("""
        SELECT sender, message, created_at FROM chat_messages
        WHERE user_id = ? ORDER BY id ASC LIMIT 30
    """, (user["id"],)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)