import csv
import io
import json
import os
import sqlite3
from datetime import datetime, timezone, timedelta
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, Response

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "taxwise-ai-secret-key")

DB_PATH = os.environ.get("DB_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "taxwise.db"))
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist_str():
    return datetime.now(IST).strftime("%d %b %Y, %I:%M:%S %p")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS login_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_name TEXT NOT NULL,
            user_email TEXT NOT NULL,
            taxpayer_category TEXT NOT NULL,
            action_type TEXT NOT NULL,
            ip_address TEXT,
            logged_in_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS tax_calculations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_name TEXT NOT NULL,
            user_email TEXT NOT NULL,
            taxpayer_category TEXT NOT NULL,
            event_type TEXT NOT NULL,
            gross_income REAL NOT NULL,
            basic_salary REAL NOT NULL,
            std_deduction REAL NOT NULL,
            employer_nps REAL NOT NULL,
            total_deductions REAL NOT NULL,
            net_taxable_income REAL NOT NULL,
            tax_payable REAL NOT NULL,
            tax_saved REAL NOT NULL,
            total_corpus REAL NOT NULL,
            active_plans_count INTEGER NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS user_states (
            user_email TEXT PRIMARY KEY,
            user_name TEXT NOT NULL,
            state_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    conn.commit()
    conn.close()


init_db()


def compute_new_regime_snapshot(state_data, category="salaried"):
    gross_income = float(state_data.get("grossIncome", 1450000))
    basic_salary = float(state_data.get("basicSalary", 725000))
    emp_type = state_data.get("employmentType", category or "salaried")
    plans = state_data.get("plans", [])

    annual_nps = 0.0
    total_corpus = 0.0
    for p in plans:
        annual = float(p.get("monthly", 0)) * 12.0
        total_corpus += float(p.get("value", 0))
        if p.get("category") == "Employer NPS 80CCD(2)":
            annual_nps += annual

    is_salaried = emp_type == "salaried"
    std_ded = min(75000.0, gross_income) if is_salaried else 0.0
    max_nps_cap = round(basic_salary * 0.14) if is_salaried else 0.0
    eligible_nps = min(annual_nps, max_nps_cap if max_nps_cap > 0 else annual_nps) if is_salaried else 0.0
    total_deductions = std_ded + eligible_nps
    net_taxable = max(0.0, gross_income - total_deductions)

    def slab_tax(amt):
        t = 0.0
        if amt > 2400000:
            t += (amt - 2400000) * 0.30
        if amt > 2000000:
            t += (min(amt, 2400000) - 2000000) * 0.25
        if amt > 1600000:
            t += (min(amt, 2000000) - 1600000) * 0.20
        if amt > 1200000:
            t += (min(amt, 1600000) - 1200000) * 0.15
        if amt > 800000:
            t += (min(amt, 1200000) - 800000) * 0.10
        if amt > 400000:
            t += (min(amt, 800000) - 400000) * 0.05
        return t

    base_tax = slab_tax(net_taxable)
    if net_taxable <= 1200000:
        rebate = min(base_tax, 60000.0)
    elif base_tax > (net_taxable - 1200000):
        rebate = base_tax - (net_taxable - 1200000)
    else:
        rebate = 0.0

    tax_after_rebate = max(0.0, base_tax - rebate)
    total_tax = round(tax_after_rebate * 1.04)
    unadjusted_tax = round(slab_tax(gross_income) * 1.04)
    tax_saved = max(0.0, unadjusted_tax - total_tax)

    return {
        "gross_income": gross_income,
        "basic_salary": basic_salary,
        "std_deduction": std_ded,
        "employer_nps": eligible_nps,
        "total_deductions": total_deductions,
        "net_taxable_income": net_taxable,
        "tax_payable": total_tax,
        "tax_saved": tax_saved,
        "total_corpus": total_corpus,
        "active_plans_count": len(plans),
    }


def record_calculation_row(user_name, user_email, category, event_type, state_data):
    snap = compute_new_regime_snapshot(state_data, category)
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO tax_calculations (
            user_name, user_email, taxpayer_category, event_type,
            gross_income, basic_salary, std_deduction, employer_nps,
            total_deductions, net_taxable_income, tax_payable, tax_saved,
            total_corpus, active_plans_count, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_name,
            user_email,
            category,
            event_type,
            snap["gross_income"],
            snap["basic_salary"],
            snap["std_deduction"],
            snap["employer_nps"],
            snap["total_deductions"],
            snap["net_taxable_income"],
            snap["tax_payable"],
            snap["tax_saved"],
            snap["total_corpus"],
            snap["active_plans_count"],
            now_ist_str(),
        ),
    )
    conn.commit()
    conn.close()


@app.route("/")
def index():
    if "user" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        action = (request.form.get("action") or "login").strip()
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or request.form.get("username") or "").strip().lower()
        category = request.form.get("taxpayer_category", "salaried")

        if not email and not full_name:
            return render_template("login.html", error="Please enter your email address to continue.")

        display_name = (
            full_name
            if full_name
            else (email.split("@")[0].replace(".", " ").title() if email else "Taxpayer")
        )
        user_email = email or f"{display_name.lower().replace(' ', '_')}@taxwise.local"
        client_ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "Unknown").split(",")[0].strip()

        session["user"] = display_name
        session["user_email"] = user_email
        session["taxpayer_category"] = category

        conn = get_db()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO login_logs (user_name, user_email, taxpayer_category, action_type, ip_address, logged_in_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                display_name,
                user_email,
                category,
                "Create Account" if action == "register" else "Sign In",
                client_ip,
                now_ist_str(),
            ),
        )
        cur.execute("SELECT state_json FROM user_states WHERE user_email = ?", (user_email,))
        existing = cur.fetchone()
        conn.commit()
        conn.close()

        # Log initial calculation snapshot upon login
        if existing:
            saved_state = json.loads(existing["state_json"])
            record_calculation_row(display_name, user_email, category, "Login Session Sync", saved_state)
        else:
            default_state = {
                "grossIncome": 1450000,
                "employmentType": category,
                "basicSalary": 725000,
                "plans": [
                    {"name": "Corporate NPS Tier-I (Employer)", "category": "Employer NPS 80CCD(2)", "monthly": 5000, "value": 135000, "roi": 11.2},
                    {"name": "Nifty 50 Index Direct SIP", "category": "Equity / Index SIP", "monthly": 7500, "value": 185000, "roi": 14.5},
                    {"name": "Public Provident Fund (PPF)", "category": "PPF (Tax-Free EEE)", "monthly": 2500, "value": 105000, "roi": 7.1},
                    {"name": "Kotak Equity Arbitrage & Gold ETF", "category": "Arbitrage / Gold ETF", "monthly": 2500, "value": 60000, "roi": 8.4},
                ],
                "receipts": [
                    {"title": "HDFC Ergo Family Health Cover", "section": "Health & Insurance", "amount": 25000, "icon": "🏥"},
                    {"title": "Bengaluru House Rent Outflow", "section": "Rent / Housing", "amount": 180000, "icon": "🏠"},
                    {"title": "Professional Certification Fee", "section": "Education / Upskilling", "amount": 15000, "icon": "🎓"},
                ],
            }
            conn = get_db()
            conn.execute(
                "INSERT INTO user_states (user_email, user_name, state_json, updated_at) VALUES (?, ?, ?, ?)",
                (user_email, display_name, json.dumps(default_state), now_ist_str()),
            )
            conn.commit()
            conn.close()
            record_calculation_row(display_name, user_email, category, "Initial Profile Created", default_state)

        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("user", None)
    session.pop("user_email", None)
    session.pop("taxpayer_category", None)
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    user_name = session.get("user", "Sadhana")
    user_email = session.get("user_email", "sadhana@taxwise.local")
    taxpayer_category = session.get("taxpayer_category", "salaried")
    return render_template(
        "dashboard.html",
        user_name=user_name,
        user_email=user_email,
        taxpayer_category=taxpayer_category,
    )


@app.route("/api/state", methods=["GET", "POST"])
def tax_profile_state():
    user_email = session.get("user_email") or "guest@taxwise.local"
    user_name = session.get("user") or "Taxpayer"
    category = session.get("taxpayer_category") or "salaried"

    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        event_type = payload.pop("_eventType", "Calculation Updated")

        conn = get_db()
        conn.execute(
            """
            INSERT INTO user_states (user_email, user_name, state_json, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_email) DO UPDATE SET
                user_name = excluded.user_name,
                state_json = excluded.state_json,
                updated_at = excluded.updated_at
            """,
            (user_email, user_name, json.dumps(payload), now_ist_str()),
        )
        conn.commit()
        conn.close()

        record_calculation_row(user_name, user_email, category, event_type, payload)
        return jsonify({"status": "saved"})

    conn = get_db()
    row = conn.execute("SELECT state_json FROM user_states WHERE user_email = ?", (user_email,)).fetchone()
    conn.close()
    if row:
        return jsonify(json.loads(row["state_json"]))
    return jsonify({})


@app.route("/api/records", methods=["GET"])
def get_database_records():
    scope = request.args.get("scope", "all")
    user_email = session.get("user_email") or ""

    conn = get_db()
    if scope == "mine" and user_email:
        calc_rows = conn.execute(
            "SELECT * FROM tax_calculations WHERE user_email = ? ORDER BY id DESC LIMIT 100",
            (user_email,),
        ).fetchall()
        login_rows = conn.execute(
            "SELECT * FROM login_logs WHERE user_email = ? ORDER BY id DESC LIMIT 100",
            (user_email,),
        ).fetchall()
    else:
        calc_rows = conn.execute(
            "SELECT * FROM tax_calculations ORDER BY id DESC LIMIT 100"
        ).fetchall()
        login_rows = conn.execute(
            "SELECT * FROM login_logs ORDER BY id DESC LIMIT 100"
        ).fetchall()
    conn.close()

    return jsonify({
        "calculations": [dict(r) for r in calc_rows],
        "logins": [dict(r) for r in login_rows],
        "current_email": user_email,
    })


@app.route("/api/export/calculations.csv", methods=["GET"])
def export_calculations_csv():
    conn = get_db()
    rows = conn.execute("SELECT * FROM tax_calculations ORDER BY id DESC").fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Date & Time (IST)", "User Name", "Email", "Category", "Event",
        "Gross Income (INR)", "Basic Salary (INR)", "Std Deduction (INR)",
        "Employer NPS 80CCD(2) (INR)", "Total Deductions (INR)",
        "Net Taxable Income (INR)", "Tax Payable (INR)", "Tax Saved (INR)",
        "Total Portfolio Corpus (INR)", "Active Plans Count"
    ])
    for r in rows:
        writer.writerow([
            r["id"], r["created_at"], r["user_name"], r["user_email"],
            r["taxpayer_category"], r["event_type"], r["gross_income"],
            r["basic_salary"], r["std_deduction"], r["employer_nps"],
            r["total_deductions"], r["net_taxable_income"], r["tax_payable"],
            r["tax_saved"], r["total_corpus"], r["active_plans_count"]
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=taxwise_calculations_history.csv"},
    )


def build_investment_comparison_chart(gross_income, eligible_nps, max_nps_cap):
    nps_gap = max(0, max_nps_cap - eligible_nps)
    has_nps_room = nps_gap > 0 or eligible_nps > 0

    if has_nps_room:
        labels = [
            "Employer NPS 80CCD(2)",
            "Nifty 50 Equity SIP",
            "PPF (Tax-Free EEE)",
            "Arbitrage Funds",
            "Gold ETFs",
        ]
        pie_values = [30, 35, 15, 10, 10]
        bar_values = [11.2, 14.5, 7.1, 7.4, 9.5]
    else:
        labels = [
            "Nifty 50 Equity SIP",
            "PPF (Tax-Free EEE)",
            "Arbitrage Funds",
            "Gold ETFs",
            "Liquid / Short-Term Debt",
        ]
        pie_values = [45, 20, 15, 10, 10]
        bar_values = [14.5, 7.1, 7.4, 9.5, 6.8]

    return {
        "title": "Recommended New-Regime Investment Allocation",
        "subtitle": f"Tailored for Gross Income ₹{gross_income:,.0f} (Post-Tax Efficiency & Growth)",
        "defaultType": "pie",
        "labels": labels,
        "pieValues": pie_values,
        "pieUnit": "%",
        "barValues": bar_values,
        "barLabel": "Expected Annual Return (%)",
        "barUnit": "%",
        "rows": [
            ["Employer NPS 80CCD(2)", "10%–12%", "Up to 14% Basic Deductible", "Retirement"],
            ["Equity / Index SIP", "12%–15%", "₹1.25L/yr LTCG Tax-Free", "Long-Term"],
            ["PPF (EEE)", "7.10%", "100% Tax-Free Interest & Maturity", "15 Yrs"],
            ["Arbitrage Fund", "7.0%–7.8%", "Equity Taxation (12.5% >1 Yr)", "High Liquidity"],
            ["Gold ETF", "8.5%–10%", "Hedge + LTCG 12.5% (>12 Mo)", "Medium-Term"],
        ],
    }


@app.route("/api/chat", methods=["POST"])
def chat_advisor():
    payload = request.get_json(silent=True) or {}
    user_message = (payload.get("message") or "").strip()
    profile = payload.get("profile", {})

    gross_income = float(profile.get("grossIncome", 0))
    eligible_nps = float(profile.get("eligibleNps", 0))
    max_nps_cap = float(profile.get("maxNpsCap", 0))
    total_corpus = float(profile.get("totalCorpus", 0))
    tax_report = profile.get("taxReport", {})
    net_taxable = float(tax_report.get("netTaxable", 0))
    total_tax = float(tax_report.get("totalTax", 0))
    tax_saved = float(tax_report.get("taxSaved", 0))
    plans = profile.get("activePlans", [])

    msg_lower = user_message.lower()
    is_comparison_query = any(
        kw in msg_lower
        for kw in [
            "compar", "invest", "option", "nps", "ppf", "sip", "gold",
            "fd", "arbitrage", "allocat", "portfol", "where", "suggest", "chart", "graph", "pie"
        ]
    )

    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        try:
            import google.generativeai as genai

            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel("gemini-2.5-flash")
            prompt = (
                "You are TaxWise AI, an explainable Indian Income Tax Planning & Wealth Advisory assistant. "
                "Calculate and explain everything strictly under the New Tax Regime (NEVER mention Old Regime "
                "or any financial year labels). Focus on New Tax Regime slabs, ₹75,000 Standard Deduction, "
                "Employer NPS contribution under Section 80CCD(2) (up to 14% of Basic), Section 87A rebate "
                "(zero tax up to ₹12,00,000 net taxable income / ₹12,75,000 gross salary), and tax-efficient "
                "investments (Equity SIPs, PPF, Arbitrage Funds, Gold ETFs).\n"
                "Return ONLY valid JSON with two keys:\n"
                '1. "reply": string with clear bullet points (include a brief note to consult a CA for complex filings).\n'
                '2. "chart": null if the user is not comparing/asking about investments, OR an object with:\n'
                '   {"title": "...", "subtitle": "...", "defaultType": "pie", "labels": [...], '
                '"pieValues": [numbers summing to 100], "pieUnit": "%", "barValues": [expected return % numbers], '
                '"barLabel": "Expected Return (%)", "barUnit": "%", '
                '"rows": [["Option", "Est. Return", "New Regime Tax Benefit", "Horizon"], ...]}\n'
                f"User Profile: Gross Income=₹{gross_income:,.0f}, Net Taxable=₹{net_taxable:,.0f}, "
                f"Eligible Employer NPS 80CCD(2)=₹{eligible_nps:,.0f}, Max 14% NPS Cap=₹{max_nps_cap:,.0f}, "
                f"Estimated New Regime Tax=₹{total_tax:,.0f}, Total Corpus=₹{total_corpus:,.0f}, Active Plans={plans}.\n"
                f"User Question: {user_message}"
            )
            response = model.generate_content(prompt)
            raw_text = (response.text or "").strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.strip("`")
                if raw_text.startswith("json"):
                    raw_text = raw_text[4:].strip()
            parsed = json.loads(raw_text)
            return jsonify({
                "reply": parsed.get("reply", ""),
                "chart": parsed.get("chart")
            })
        except Exception:
            pass

    nps_gap = max(0, max_nps_cap - eligible_nps)

    if is_comparison_query:
        chart_data = build_investment_comparison_chart(gross_income, eligible_nps, max_nps_cap)
        reply = (
            f"Here is a visual breakdown comparing the best New-Regime-friendly investment options "
            f"for your ₹{gross_income:,.0f} income profile:\n\n"
            f"• Employer NPS Sec 80CCD(2) (30%): Directly reduces New Regime taxable income up to 14% of Basic "
            f"(you still have ₹{nps_gap:,.0f} tax-deductible headroom).\n"
            f"• Nifty 50 Equity SIP (35%): Highest long-term compounding (~14.5% historical CAGR) with ₹1.25 Lakh/yr LTCG tax exemption.\n"
            f"• PPF — Public Provident Fund (15%): Guaranteed 7.1% tax-free returns (EEE status).\n"
            f"• Arbitrage Funds (10%): Better post-tax returns than Fixed Deposits for emergency/short-term goals.\n"
            f"• Gold ETFs (10%): Inflation hedge with 12.5% LTCG tax after 12 months.\n\n"
            f"Use the Pie / Bar toggle on the chart below to compare allocation share vs. expected returns."
        )
        return jsonify({"reply": reply, "chart": chart_data})

    plan_summary = "\n".join(
        [
            f"• {p.get('name')} [{p.get('category')}]: ₹{float(p.get('monthly', 0)) * 12:,.0f}/yr "
            f"(Corpus: ₹{float(p.get('value', 0)):,.0f})"
            for p in plans
        ]
    ) or "• No active investment plans recorded yet."

    reply = (
        f"TaxWise AI New Tax Regime Assessment:\n\n"
        f"1. New Regime Tax Computation:\n"
        f"• Gross Income: ₹{gross_income:,.0f} | Net Taxable Income: ₹{net_taxable:,.0f}\n"
        f"• New Regime Tax Payable: ₹{total_tax:,.0f} (Tax Relief Saved: ₹{tax_saved:,.0f})\n\n"
        f"2. Active Investment & Tax-Advantaged Plans:\n"
        f"{plan_summary}\n\n"
        f"3. New Regime Optimization Opportunity:\n"
        f"• Remaining Employer NPS Sec 80CCD(2) Headroom (14% Basic): ₹{nps_gap:,.0f}\n\n"
        f"Tip: Ask me to 'Compare investment options' to view a visual allocation Pie Chart & return comparison."
    )
    return jsonify({"reply": reply, "chart": None})


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
