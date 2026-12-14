import csv
import io
import json
import os
import sqlite3
from datetime import datetime, timezone, timedelta
from flask import Flask, render_template, request, redirect, url_for, session, jsonify, Response

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "taxwise-ai-secret-key")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "taxwise.db"))
IST = timezone(timedelta(hours=5, minutes=30))


def now_ist():
    return datetime.now(IST).strftime("%d %b %Y, %I:%M %p")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS login_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_name TEXT NOT NULL,
                email TEXT NOT NULL,
                taxpayer_category TEXT NOT NULL,
                action_type TEXT NOT NULL,
                ip_address TEXT,
                logged_in_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS tax_calculations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_name TEXT NOT NULL,
                email TEXT NOT NULL,
                taxpayer_category TEXT NOT NULL,
                gross_income REAL NOT NULL,
                basic_salary REAL NOT NULL,
                std_deduction REAL NOT NULL,
                employer_nps REAL NOT NULL,
                total_deductions REAL NOT NULL,
                net_taxable REAL NOT NULL,
                rebate REAL NOT NULL,
                cess REAL NOT NULL,
                total_tax REAL NOT NULL,
                tax_saved REAL NOT NULL,
                total_corpus REAL NOT NULL,
                plans_count INTEGER NOT NULL,
                event_source TEXT NOT NULL,
                calculated_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_states (
                user_key TEXT PRIMARY KEY,
                state_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        conn.commit()


init_db()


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
        email = (request.form.get("email") or request.form.get("username") or "").strip()
        category = request.form.get("taxpayer_category", "salaried")

        if not email and not full_name:
            return render_template("login.html", error="Please enter your email address to continue.")

        display_name = (
            full_name
            if full_name
            else (email.split("@")[0].replace(".", " ").title() if email else "Taxpayer")
        )
        user_email = email or f"{display_name.lower().replace(' ', '.')}@taxwise.local"
        action_label = "Create Account" if action == "register" else "Sign In"
        forwarded_for = request.headers.get("X-Forwarded-For", request.remote_addr or "127.0.0.1")
        client_ip = forwarded_for.split(",")[0].strip()

        session["user"] = display_name
        session["user_email"] = user_email
        session["taxpayer_category"] = category

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO login_logs (user_name, email, taxpayer_category, action_type, ip_address, logged_in_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (display_name, user_email, category, action_label, client_ip, now_ist()),
            )
            conn.commit()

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
    taxpayer_category = session.get("taxpayer_category", "salaried")
    return render_template(
        "dashboard.html",
        user_name=user_name,
        taxpayer_category=taxpayer_category,
    )


@app.route("/api/state", methods=["GET", "POST"])
def tax_profile_state():
    user_name = session.get("user", "Guest Taxpayer")
    user_key = session.get("user_email") or user_name

    if request.method == "POST":
        payload = request.get_json(silent=True) or {}
        state_data = payload.get("state", payload)
        summary = payload.get("summary")
        event_source = payload.get("eventSource")

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO user_states (user_key, state_json, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(user_key) DO UPDATE SET
                    state_json = excluded.state_json,
                    updated_at = excluded.updated_at
                """,
                (user_key, json.dumps(state_data), now_ist()),
            )

            if summary and event_source:
                tax_report = summary.get("taxReport", {})
                plans = summary.get("activePlans", [])
                conn.execute(
                    """
                    INSERT INTO tax_calculations (
                        user_name, email, taxpayer_category, gross_income, basic_salary,
                        std_deduction, employer_nps, total_deductions, net_taxable,
                        rebate, cess, total_tax, tax_saved, total_corpus,
                        plans_count, event_source, calculated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        user_name,
                        user_key,
                        summary.get("employmentType", "salaried"),
                        float(summary.get("grossIncome", 0)),
                        float(summary.get("basicSalary", 0)),
                        float(tax_report.get("stdDed", 0)),
                        float(tax_report.get("npsDed", 0)),
                        float(tax_report.get("totalDeductions", 0)),
                        float(tax_report.get("netTaxable", 0)),
                        float(tax_report.get("rebate", 0)),
                        float(tax_report.get("cess", 0)),
                        float(tax_report.get("totalTax", 0)),
                        float(tax_report.get("taxSaved", 0)),
                        float(summary.get("totalCorpus", 0)),
                        len(plans),
                        event_source,
                        now_ist(),
                    ),
                )
            conn.commit()

        return jsonify({"status": "saved"})

    with get_db() as conn:
        row = conn.execute(
            "SELECT state_json FROM user_states WHERE user_key = ?", (user_key,)
        ).fetchone()
    if row:
        try:
            return jsonify(json.loads(row["state_json"]))
        except Exception:
            pass
    return jsonify({})


@app.route("/api/records", methods=["GET"])
def get_database_records():
    with get_db() as conn:
        calc_rows = conn.execute(
            "SELECT * FROM tax_calculations ORDER BY id DESC LIMIT 100"
        ).fetchall()
        login_rows = conn.execute(
            "SELECT * FROM login_logs ORDER BY id DESC LIMIT 100"
        ).fetchall()

    return jsonify({
        "calculations": [dict(r) for r in calc_rows],
        "logins": [dict(r) for r in login_rows],
    })


@app.route("/api/records/export.csv", methods=["GET"])
def export_calculations_csv():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM tax_calculations ORDER BY id DESC"
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "ID", "Timestamp", "User Name", "Email", "Category",
        "Gross Income (INR)", "Basic Salary (INR)", "Std Deduction (INR)",
        "Employer NPS 80CCD(2) (INR)", "Total Deductions (INR)",
        "Net Taxable Income (INR)", "Sec 87A Rebate (INR)", "4% Cess (INR)",
        "Final Tax Payable (INR)", "Tax Saved (INR)", "Portfolio Corpus (INR)",
        "Active Plans", "Trigger Event"
    ])
    for r in rows:
        writer.writerow([
            r["id"], r["calculated_at"], r["user_name"], r["email"], r["taxpayer_category"],
            r["gross_income"], r["basic_salary"], r["std_deduction"],
            r["employer_nps"], r["total_deductions"],
            r["net_taxable"], r["rebate"], r["cess"],
            r["total_tax"], r["tax_saved"], r["total_corpus"],
            r["plans_count"], r["event_source"]
        ])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=taxwise_calculations.csv"},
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
