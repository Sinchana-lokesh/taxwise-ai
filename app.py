import os
from flask import Flask, render_template, request, redirect, url_for, session, jsonify

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "taxwise-ai-secret-key")

# In-memory store per logged-in user (persists across requests on Render/Gunicorn worker)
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
    sec80c = float(profile.get("annual80C", 0))
    sec80d = float(profile.get("annual80D", 0))
    nps = float(profile.get("annualNPS", 0))
    tax_report = profile.get("taxReport", {})
    recommended = tax_report.get("recommended", "New Regime")
    best_tax = float(tax_report.get("bestTax", 0))
    tax_saved = float(tax_report.get("taxSaved", 0))
    plans = profile.get("activePlans", [])

    # Optional live Gemini integration when GEMINI_API_KEY is set in environment variables
    gemini_key = os.environ.get("GEMINI_API_KEY")
    if gemini_key:
        try:
            import google.generativeai as genai

            genai.configure(api_key=gemini_key)
            model = genai.GenerativeModel("gemini-2.5-flash")
            prompt = (
                "You are TaxWise AI, an explainable Indian Income Tax Planning & Advisory assistant. "
                "Refer to the tax systems strictly as 'New Tax Regime' and 'Old Tax Regime' without citing "
                "any financial year labels. Provide clear, structured guidance based on Indian Income Tax rules "
                "(Sections 80C, 80D, 80CCD(1B), Standard Deduction, and Section 87A rebate). Include a brief "
                "note that complex tax cases should be verified with a Chartered Accountant.\n"
                f"User Profile: Gross Income=₹{gross_income:,.0f}, 80C=₹{sec80c:,.0f}, 80D=₹{sec80d:,.0f}, "
                f"NPS 80CCD(1B)=₹{nps:,.0f}, Optimal Regime={recommended}, Estimated Tax=₹{best_tax:,.0f}, "
                f"Active Investment Plans={plans}.\n"
                f"User Question: {user_message}"
            )
            response = model.generate_content(prompt)
            return jsonify({"reply": response.text})
        except Exception:
            pass

    # Deterministic Explainable Tax Advisory Fallback
    gap_80c = max(0, 150000 - sec80c)
    gap_80d = max(0, 50000 - sec80d)
    gap_nps = max(0, 50000 - nps)

    plan_summary = "\n".join(
        [
            f"• {p.get('name')} [{p.get('category')}]: ₹{float(p.get('monthly', 0)) * 12:,.0f}/yr "
            f"(Corpus: ₹{float(p.get('value', 0)):,.0f})"
            for p in plans
        ]
    ) or "• No active tax-saving plans recorded yet."

    reply = (
        f"TaxWise AI Explainable Assessment:\n\n"
        f"1. Regime Comparison:\n"
        f"• Recommended Regime: {recommended} (Tax Liability: ₹{best_tax:,.0f} | Saves ₹{tax_saved:,.0f})\n\n"
        f"2. Active Investment & Tax Plans:\n"
        f"{plan_summary}\n\n"
        f"3. Remaining Deduction Headroom (Old Regime):\n"
        f"• Section 80C remaining: ₹{gap_80c:,.0f} (out of ₹1,50,000)\n"
        f"• Section 80CCD(1B) NPS remaining: ₹{gap_nps:,.0f} (out of ₹50,000)\n"
        f"• Section 80D Health remaining: ₹{gap_80d:,.0f} (out of ₹50,000)\n\n"
        f"Note: Automated estimates are for educational tax planning; consult a CA for complex filings."
    )
    return jsonify({"reply": reply})


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
