import os
from flask import Flask, render_template, request, redirect, url_for, session, jsonify

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "taxwise-ai-secret-key")

USER_TAX_PROFILES = {}


@app.route("/")
def index():
    if "user" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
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
        session["user"] = display_name
        session["user_email"] = email or display_name.lower()
        session["taxpayer_category"] = category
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
    user_key = session.get("user_email") or session.get("user", "default_user")
    if request.method == "POST":
        data = request.get_json(silent=True) or {}
        USER_TAX_PROFILES[user_key] = data
        return jsonify({"status": "saved"})
    return jsonify(USER_TAX_PROFILES.get(user_key, {}))


@app.route("/api/chat", methods=["POST"])
def chat_advisor():
    payload = request.get_json(silent=True) or {}
    user_message = payload.get("message", "")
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

    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        try:
            import google.generativeai as genai

            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel("gemini-2.5-flash")
            prompt = (
                "You are TaxWise AI, an explainable Indian Income Tax Planning & Wealth Advisory assistant. "
                "Calculate and explain everything strictly under the New Tax Regime (do NOT mention Old Regime "
                "or any financial year labels). Focus on New Tax Regime slabs, ₹75,000 Standard Deduction, "
                "Employer NPS contribution under Section 80CCD(2) (up to 14% of Basic), Section 87A rebate "
                "(zero tax up to ₹12,00,000 net taxable income / ₹12,75,000 gross salary), and tax-efficient "
                "investments (Equity SIPs, PPF, Arbitrage & Gold ETFs). Include a brief note that complex cases "
                "should be verified with a Chartered Accountant.\n"
                f"User Profile: Gross Income=₹{gross_income:,.0f}, Net Taxable=₹{net_taxable:,.0f}, "
                f"Eligible Employer NPS 80CCD(2)=₹{eligible_nps:,.0f}, Estimated New Regime Tax=₹{total_tax:,.0f}, "
                f"Total Portfolio Corpus=₹{total_corpus:,.0f}, Active Plans={plans}.\n"
                f"User Question: {user_message}"
            )
            response = model.generate_content(prompt)
            return jsonify({"reply": response.text})
        except Exception:
            pass

    nps_gap = max(0, max_nps_cap - eligible_nps)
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
        f"Note: Automated estimates are for educational tax planning; consult a CA for complex filings."
    )
    return jsonify({"reply": reply})


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
