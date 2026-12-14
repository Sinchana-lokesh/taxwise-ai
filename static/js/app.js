const DEFAULT_STATE = {
  grossIncome: 1450000,
  employmentType: 'salaried',
  basicSalary: 725000,
  plans: [
    { name: 'Corporate NPS Tier-I (Employer)', category: 'Employer NPS 80CCD(2)', monthly: 5000, value: 135000, roi: 11.2 },
    { name: 'Nifty 50 Index Direct SIP', category: 'Equity / Index SIP', monthly: 7500, value: 185000, roi: 14.5 },
    { name: 'Public Provident Fund (PPF)', category: 'PPF (Tax-Free EEE)', monthly: 2500, value: 105000, roi: 7.1 },
    { name: 'Kotak Equity Arbitrage & Gold ETF', category: 'Arbitrage / Gold ETF', monthly: 2500, value: 60000, roi: 8.4 }
  ],
  receipts: [
    { title: 'HDFC Ergo Family Health Cover', section: 'Health & Insurance', amount: 25000, icon: '🏥' },
    { title: 'Bengaluru House Rent Outflow', section: 'Rent / Housing', amount: 180000, icon: '🏠' },
    { title: 'Professional Certification Fee', section: 'Education / Upskilling', amount: 15000, icon: '🎓' }
  ]
};

const CURRENT_USER_EMAIL = document.body.dataset.userEmail || 'default';
const STORAGE_KEY = `taxwise_state_${CURRENT_USER_EMAIL}`;

window.TaxWiseState = JSON.parse(localStorage.getItem(STORAGE_KEY)) || structuredClone(DEFAULT_STATE);
window.RecordsScope = 'all';

const formatINR = (num) =>
  '₹' + Math.round(Number(num) || 0).toLocaleString('en-IN');

function showStatusToast(message) {
  let toast = document.getElementById('taxwise-toast');
  if (!toast) {
    toast = document.createElement('div');
    toast.id = 'taxwise-toast';
    toast.style.cssText =
      'position:fixed;bottom:24px;left:24px;z-index:200;background:#154734;color:#fff;' +
      'padding:12px 18px;border-radius:12px;font-size:13.5px;font-weight:600;' +
      'box-shadow:0 10px 25px rgba(0,0,0,0.18);max-width:460px;line-height:1.4;transition:opacity 0.25s ease;';
    document.body.appendChild(toast);
  }
  toast.textContent = message;
  toast.style.opacity = '1';
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(() => {
    toast.style.opacity = '0';
  }, 5000);
}

async function saveState(eventType = 'Calculation Updated') {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(window.TaxWiseState));
  try {
    await fetch('/api/state', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...window.TaxWiseState, _eventType: eventType })
    });
    loadRecordsTable();
  } catch (_) {}
}

async function loadStateFromBackend() {
  try {
    const res = await fetch('/api/state');
    if (res.ok) {
      const data = await res.json();
      if (data && Array.isArray(data.plans) && data.plans.length > 0) {
        window.TaxWiseState = data;
        localStorage.setItem(STORAGE_KEY, JSON.stringify(data));
        renderDashboard();
        syncSimulatorWithActuals();
      }
    }
  } catch (_) {}
}

// =========================================================================
// DATABASE HISTORY & RECORDS LOADER
// =========================================================================
function setRecordsScope(scope) {
  window.RecordsScope = scope;
  document.getElementById('scope-all-btn').classList.toggle('active', scope === 'all');
  document.getElementById('scope-mine-btn').classList.toggle('active', scope === 'mine');
  loadRecordsTable();
}

async function saveManualSnapshot() {
  await saveState('Manual Snapshot');
  showStatusToast('Current New Regime tax calculation saved to database.');
}

async function loadRecordsTable() {
  try {
    const res = await fetch(`/api/records?scope=${encodeURIComponent(window.RecordsScope)}`);
    if (!res.ok) return;
    const data = await res.json();
    const calcs = data.calculations || [];
    const logins = data.logins || [];

    document.getElementById('db-calc-count').textContent = calcs.length;
    document.getElementById('db-login-count').textContent = logins.length;

    if (calcs.length > 0) {
      document.getElementById('db-latest-tax').textContent = formatINR(calcs[0].tax_payable);
      document.getElementById('db-latest-corpus').textContent = formatINR(calcs[0].total_corpus);
    }

    const calcTbody = document.getElementById('db-calculations-tbody');
    calcTbody.innerHTML = calcs.length
      ? calcs.map(c => `
          <tr>
            <td>${c.id}</td>
            <td style="white-space:nowrap;">${c.created_at}</td>
            <td>
              <div style="font-weight:600;">${c.user_name}</div>
              <div style="font-size:11px;color:var(--muted);">${c.user_email}</div>
            </td>
            <td><span class="cat-pill">${c.event_type}</span></td>
            <td><strong>${formatINR(c.gross_income)}</strong></td>
            <td>${formatINR(c.total_deductions)}</td>
            <td>${formatINR(c.net_taxable_income)}</td>
            <td class="roi-positive">${formatINR(c.tax_payable)}</td>
            <td>${formatINR(c.tax_saved)}</td>
            <td><strong>${formatINR(c.total_corpus)}</strong></td>
          </tr>
        `).join('')
      : `<tr><td colspan="10" style="text-align:center;color:var(--muted);">No calculation records found yet.</td></tr>`;

    const loginTbody = document.getElementById('db-logins-tbody');
    loginTbody.innerHTML = logins.length
      ? logins.map(l => `
          <tr>
            <td>${l.id}</td>
            <td style="white-space:nowrap;">${l.logged_in_at}</td>
            <td><strong>${l.user_name}</strong></td>
            <td>${l.user_email}</td>
            <td>${l.taxpayer_category === 'salaried' ? 'Salaried' : 'Self-Employed'}</td>
            <td><span class="cat-pill">${l.action_type}</span></td>
            <td>${l.ip_address || '—'}</td>
          </tr>
        `).join('')
      : `<tr><td colspan="7" style="text-align:center;color:var(--muted);">No login records found yet.</td></tr>`;
  } catch (_) {}
}

// =========================================================================
// NEW TAX REGIME ENGINE
// =========================================================================
function computeSlabTaxOnly(taxableAmount) {
  let tax = 0;
  if (taxableAmount > 2400000) tax += (taxableAmount - 2400000) * 0.30;
  if (taxableAmount > 2000000) tax += (Math.min(taxableAmount, 2400000) - 2000000) * 0.25;
  if (taxableAmount > 1600000) tax += (Math.min(taxableAmount, 2000000) - 1600000) * 0.20;
  if (taxableAmount > 1200000) tax += (Math.min(taxableAmount, 1600000) - 1200000) * 0.15;
  if (taxableAmount > 800000)  tax += (Math.min(taxableAmount, 1200000) - 800000) * 0.10;
  if (taxableAmount > 400000)  tax += (Math.min(taxableAmount, 800000) - 400000) * 0.05;
  return tax;
}

function calculateNewRegimeTax({ grossIncome, employmentType, employerNps }) {
  const isSalaried = employmentType === 'salaried';
  const stdDed = isSalaried ? Math.min(75000, grossIncome) : 0;
  const npsDed = isSalaried ? Math.max(0, Number(employerNps) || 0) : 0;
  const totalDeductions = stdDed + npsDed;
  const netTaxable = Math.max(0, grossIncome - totalDeductions);

  const slab1 = Math.min(Math.max(0, netTaxable - 400000), 400000) * 0.05;
  const slab2 = Math.min(Math.max(0, netTaxable - 800000), 400000) * 0.10;
  const slab3 = Math.min(Math.max(0, netTaxable - 1200000), 400000) * 0.15;
  const slab4 = Math.min(Math.max(0, netTaxable - 1600000), 400000) * 0.20;
  const slab5 = Math.min(Math.max(0, netTaxable - 2000000), 400000) * 0.25;
  const slab6 = Math.max(0, netTaxable - 2400000) * 0.30;

  const baseTax = slab1 + slab2 + slab3 + slab4 + slab5 + slab6;

  let rebate = 0;
  if (netTaxable <= 1200000) {
    rebate = Math.min(baseTax, 60000);
  } else if (baseTax > (netTaxable - 1200000)) {
    rebate = baseTax - (netTaxable - 1200000);
  }

  const taxAfterRebate = Math.max(0, baseTax - rebate);
  const cess = Math.round(taxAfterRebate * 0.04);
  const totalTax = Math.round(taxAfterRebate + cess);

  const unadjustedTax = Math.round(computeSlabTaxOnly(grossIncome) * 1.04);
  const taxSaved = Math.max(0, unadjustedTax - totalTax);

  return {
    grossIncome,
    stdDed,
    npsDed,
    totalDeductions,
    netTaxable,
    slabs: { slab1, slab2, slab3, slab4, slab5, slab6 },
    baseTax: Math.round(baseTax),
    rebate: Math.round(rebate),
    cess,
    totalTax,
    taxSaved
  };
}

function getAggregatedProfile() {
  const s = window.TaxWiseState;
  let annualEmployerNps = 0;
  let annualWealthSip = 0;
  let totalCorpus = 0;

  s.plans.forEach(p => {
    const annual = (Number(p.monthly) || 0) * 12;
    totalCorpus += Number(p.value) || 0;
    if (p.category === 'Employer NPS 80CCD(2)') {
      annualEmployerNps += annual;
    } else {
      annualWealthSip += annual;
    }
  });

  const maxNpsCap = s.employmentType === 'salaried' ? Math.round((Number(s.basicSalary) || 0) * 0.14) : 0;
  const eligibleNps = Math.min(annualEmployerNps, maxNpsCap > 0 ? maxNpsCap : annualEmployerNps);

  const taxReport = calculateNewRegimeTax({
    grossIncome: Number(s.grossIncome),
    employmentType: s.employmentType,
    employerNps: eligibleNps
  });

  return {
    grossIncome: Number(s.grossIncome),
    basicSalary: Number(s.basicSalary) || 0,
    employmentType: s.employmentType,
    annualEmployerNps,
    eligibleNps,
    maxNpsCap,
    annualWealthSip,
    totalAnnualContribution: annualEmployerNps + annualWealthSip,
    totalCorpus,
    taxReport,
    activePlans: s.plans
  };
}

window.getTaxSummaryForBot = getAggregatedProfile;

let incomeChartInstance = null;
let allocationChartInstance = null;

function switchTab(tabId, btn) {
  document.querySelectorAll('.view-section').forEach(el => el.classList.remove('active'));
  const target = document.getElementById('tab-' + tabId);
  if (target) target.classList.add('active');
  document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
  if (btn) btn.classList.add('active');
  if (tabId === 'simulator') syncSimulatorWithActuals();
  if (tabId === 'records') loadRecordsTable();
}

function renderDashboard() {
  const profile = getAggregatedProfile();
  const { taxReport } = profile;
  const effectiveRate = profile.grossIncome > 0
    ? ((taxReport.totalTax / profile.grossIncome) * 100).toFixed(1)
    : '0.0';

  document.getElementById('kpi-gross-income').textContent = formatINR(profile.grossIncome);
  document.getElementById('kpi-salaried-badge').textContent = profile.employmentType === 'salaried' ? 'Salaried' : 'Self-Employed';
  document.getElementById('kpi-best-tax').textContent = formatINR(taxReport.totalTax);
  document.getElementById('kpi-effective-rate').textContent = `${effectiveRate}% effective rate`;
  document.getElementById('kpi-tax-saved').textContent = formatINR(taxReport.taxSaved);
  document.getElementById('kpi-total-deductions').textContent = formatINR(taxReport.totalDeductions);
  document.getElementById('kpi-portfolio-value').textContent = formatINR(profile.totalCorpus);
  document.getElementById('kpi-annual-sip').textContent = `${formatINR(profile.totalAnnualContribution)}/yr`;
  document.getElementById('donut-total-assets').textContent = `₹${(profile.totalCorpus / 100000).toFixed(2)}L`;

  document.getElementById('regime-summary-strip').innerHTML = `
    <span><strong>New Tax Regime Summary:</strong> Net Taxable Income <strong>${formatINR(taxReport.netTaxable)}</strong></span>
    <span>Slab Tax: <strong>${formatINR(taxReport.baseTax)}</strong> | Rebate: <strong>-${formatINR(taxReport.rebate)}</strong> | 4% Cess: <strong>${formatINR(taxReport.cess)}</strong> | Payable: <strong>${formatINR(taxReport.totalTax)}</strong></span>
  `;

  renderExplainableRecommendations(profile);

  const overviewTbody = document.getElementById('overview-plans-tbody');
  overviewTbody.innerHTML = profile.activePlans.length
    ? profile.activePlans.map(plan => `
        <tr>
          <td class="plan-name-cell">${plan.name}</td>
          <td><span class="cat-pill">${plan.category}</span></td>
          <td>${formatINR(plan.monthly * 12)} / yr</td>
          <td style="font-weight:600;">${formatINR(plan.value)}</td>
          <td class="roi-positive">+${Number(plan.roi).toFixed(1)}%</td>
        </tr>
      `).join('')
    : `<tr><td colspan="5" style="text-align:center;color:var(--muted);">No investment plans yet. Click "+ Add Investment Plan" to add one.</td></tr>`;

  const fullTbody = document.getElementById('full-plans-tbody');
  fullTbody.innerHTML = profile.activePlans.map((plan, idx) => `
    <tr>
      <td class="plan-name-cell">${plan.name}</td>
      <td><span class="cat-pill">${plan.category}</span></td>
      <td>${formatINR(plan.monthly)} / mo</td>
      <td>${formatINR(plan.monthly * 12)} / yr</td>
      <td style="font-weight:600;">${formatINR(plan.value)}</td>
      <td class="roi-positive">+${Number(plan.roi).toFixed(1)}%</td>
      <td>
        <button class="action-icon-btn" style="color:#154734;" onclick="editPlan(${idx})">Edit</button>
        <button class="action-icon-btn" onclick="deletePlan(${idx})">Delete</button>
      </td>
    </tr>
  `).join('');

  document.getElementById('overview-expenses-list').innerHTML = window.TaxWiseState.receipts.map(r => `
    <div class="expense-item">
      <div class="expense-left">
        <div class="expense-icon">${r.icon || '🧾'}</div>
        <div>
          <div class="expense-title">${r.title}</div>
          <div class="expense-date">${r.section}</div>
        </div>
      </div>
      <div class="expense-amount">${formatINR(r.amount)}</div>
    </div>
  `).join('');

  renderCharts(profile);
}

function renderExplainableRecommendations(profile) {
  const npsHeadroom = Math.max(0, profile.maxNpsCap - profile.annualEmployerNps);
  const isZeroTax = profile.taxReport.totalTax === 0;

  const cards = [
    {
      tag: npsHeadroom > 0 ? 'Sec 80CCD(2) Tax Saver' : 'Employer NPS Maxed',
      title: npsHeadroom > 0 ? `Add up to ${formatINR(npsHeadroom)} in Employer NPS` : '14% Basic Employer NPS Utilized',
      desc: npsHeadroom > 0
        ? `Reason: Under the New Tax Regime, Employer NPS (Sec 80CCD(2)) up to 14% of Basic (${formatINR(profile.maxNpsCap)}) is deductible, saving up to ${formatINR(npsHeadroom * 0.156)} in tax.`
        : 'Reason: Your corporate NPS contribution already utilizes the full 14% Basic Salary deduction permitted under the New Tax Regime.'
    },
    {
      tag: isZeroTax ? 'Zero-Tax Slab Achieved' : 'Rebate Threshold Insight',
      title: isZeroTax ? '₹0 Tax Liability under New Regime' : '₹75,000 Standard Deduction Applied',
      desc: isZeroTax
        ? `Reason: Your Net Taxable Income of ${formatINR(profile.taxReport.netTaxable)} qualifies for the full Section 87A rebate, resulting in zero tax payable.`
        : `Reason: Salaried individuals automatically receive a ₹75,000 Standard Deduction, lowering taxable income from ${formatINR(profile.grossIncome)} to ${formatINR(profile.taxReport.netTaxable)}.`
    },
    {
      tag: 'Tax-Efficient Wealth',
      title: `Active SIPs Building ${formatINR(profile.totalAnnualContribution)}/yr`,
      desc: 'Reason: Combining Equity SIPs (₹1.25L annual LTCG exemption), PPF (tax-free EEE), and Arbitrage/Gold ETFs maximizes post-tax compounding without lock-in clutter.'
    }
  ];

  document.getElementById('ai-recommendations-grid').innerHTML = cards.map(c => `
    <div class="rec-card">
      <span class="rec-tag">${c.tag}</span>
      <div class="rec-title">${c.title}</div>
      <div class="rec-desc">${c.desc}</div>
    </div>
  `).join('');
}

function renderCharts(profile) {
  if (typeof Chart === 'undefined') return;
  const { taxReport } = profile;

  const incomeCtx = document.getElementById('regimeChart').getContext('2d');
  if (incomeChartInstance) incomeChartInstance.destroy();
  incomeChartInstance = new Chart(incomeCtx, {
    type: 'bar',
    data: {
      labels: ['Gross Income', 'New Regime Deductions', 'Net Taxable Income', 'Final Tax Payable'],
      datasets: [
        {
          label: 'New Tax Regime (₹)',
          data: [
            taxReport.grossIncome,
            taxReport.totalDeductions,
            taxReport.netTaxable,
            taxReport.totalTax
          ],
          backgroundColor: ['#154734', '#34A873', '#2E7D5B', '#7BC9A6'],
          borderRadius: 8
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: { label: (ctx) => ` ${ctx.label}: ${formatINR(ctx.parsed.y)}` }
        }
      },
      scales: {
        x: { grid: { display: false } },
        y: {
          grid: { color: '#EEF2F0' },
          ticks: {
            callback: (val) => '₹' + (val / 100000).toFixed(1) + 'L'
          }
        }
      }
    }
  });

  const buckets = {
    'Employer NPS 80CCD(2)': 0,
    'Equity / Index SIP': 0,
    'PPF (Tax-Free EEE)': 0,
    'Arbitrage / Gold ETF': 0,
    'Debt / Liquid': 0
  };
  profile.activePlans.forEach(p => {
    buckets[p.category] = (buckets[p.category] || 0) + (Number(p.value) || 0);
  });

  const labels = Object.keys(buckets);
  const values = Object.values(buckets);
  const total = values.reduce((a, b) => a + b, 0) || 1;
  const colors = ['#154734', '#2E7D5B', '#34A873', '#7BC9A6', '#C8DDD3'];

  document.getElementById('allocation-legend').innerHTML = labels.map((lbl, i) => `
    <div class="legend-row">
      <div class="legend-left">
        <span class="legend-dot" style="background:${colors[i]}"></span>
        <span>${lbl}</span>
      </div>
      <span class="legend-pct">${Math.round((values[i] / total) * 100)}%</span>
    </div>
  `).join('');

  const allocCtx = document.getElementById('allocationChart').getContext('2d');
  if (allocationChartInstance) allocationChartInstance.destroy();
  allocationChartInstance = new Chart(allocCtx, {
    type: 'doughnut',
    data: {
      labels,
      datasets: [{ data: values, backgroundColor: colors, borderWidth: 2, borderColor: '#FFFFFF' }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      cutout: '74%',
      plugins: {
        legend: { display: false },
        tooltip: { callbacks: { label: (ctx) => ` ${ctx.label}: ${formatINR(ctx.parsed)}` } }
      }
    }
  });
}

// =========================================================================
// NEW REGIME TAX-IMPACT SIMULATOR
// =========================================================================
function syncSimulatorWithActuals() {
  const p = getAggregatedProfile();
  document.getElementById('sim-income').value = Math.min(5000000, p.grossIncome);
  document.getElementById('sim-nps').value = Math.min(250000, p.eligibleNps);
  document.getElementById('sim-sip').value = Math.min(100000, Math.round(p.annualWealthSip / 12));
  runSimulator();
}

function runSimulator() {
  const income = Number(document.getElementById('sim-income').value);
  const nps = Number(document.getElementById('sim-nps').value);
  const monthlySip = Number(document.getElementById('sim-sip').value);

  document.getElementById('sim-income-val').textContent = formatINR(income);
  document.getElementById('sim-nps-val').textContent = formatINR(nps);
  document.getElementById('sim-sip-val').textContent = `${formatINR(monthlySip)} / mo`;

  const res = calculateNewRegimeTax({
    grossIncome: income,
    employmentType: window.TaxWiseState.employmentType,
    employerNps: nps
  });

  const r = 0.12 / 12;
  const n = 60;
  const projected5YrSip = monthlySip > 0 ? monthlySip * ((Math.pow(1 + r, n) - 1) / r) : 0;

  document.getElementById('sim-verdict-box').innerHTML = `
    <strong>New Tax Regime Payable: ${formatINR(res.totalTax)}</strong> (Net Taxable: ${formatINR(res.netTaxable)})<br/>
    Tax Saved via Std. Deduction + Sec 80CCD(2) + Rebate: <strong>${formatINR(res.taxSaved)}</strong> |
    5-Yr Projected SIP Corpus: <strong>${formatINR(projected5YrSip)}</strong>
  `;

  document.getElementById('sim-breakdown-table').innerHTML = `
    <table>
      <thead>
        <tr>
          <th>New Regime Slab / Component</th>
          <th>Rate</th>
          <th>Tax Amount</th>
        </tr>
      </thead>
      <tbody>
        <tr><td>Up to ₹4,00,000</td><td>0%</td><td>₹0</td></tr>
        <tr><td>₹4,00,001 – ₹8,00,000</td><td>5%</td><td>${formatINR(res.slabs.slab1)}</td></tr>
        <tr><td>₹8,00,001 – ₹12,00,000</td><td>10%</td><td>${formatINR(res.slabs.slab2)}</td></tr>
        <tr><td>₹12,00,001 – ₹16,00,000</td><td>15%</td><td>${formatINR(res.slabs.slab3)}</td></tr>
        <tr><td>₹16,00,001 – ₹20,00,000</td><td>20%</td><td>${formatINR(res.slabs.slab4)}</td></tr>
        <tr><td>₹20,00,001 – ₹24,00,000</td><td>25%</td><td>${formatINR(res.slabs.slab5)}</td></tr>
        <tr><td>Above ₹24,00,000</td><td>30%</td><td>${formatINR(res.slabs.slab6)}</td></tr>
        <tr><td>Section 87A Rebate / Relief</td><td>—</td><td>-${formatINR(res.rebate)}</td></tr>
        <tr><td>Health & Education Cess</td><td>4%</td><td>${formatINR(res.cess)}</td></tr>
        <tr>
          <td><strong>Total New Regime Tax</strong></td>
          <td>—</td>
          <td><strong class="roi-positive">${formatINR(res.totalTax)}</strong></td>
        </tr>
      </tbody>
    </table>
  `;
}

// =========================================================================
// INVESTMENT PLAN, RECEIPT & PROFILE MODALS
// =========================================================================
function openPlanModal() {
  document.getElementById('planIndex').value = -1;
  document.getElementById('planModalTitle').textContent = 'Add Investment / Tax Plan';
  document.getElementById('planForm').reset();
  document.getElementById('planModal').classList.add('open');
}

function editPlan(idx) {
  const plan = window.TaxWiseState.plans[idx];
  document.getElementById('planIndex').value = idx;
  document.getElementById('planModalTitle').textContent = 'Edit Investment / Tax Plan';
  document.getElementById('planName').value = plan.name;
  document.getElementById('planCategory').value = plan.category;
  document.getElementById('planRoi').value = plan.roi;
  document.getElementById('planMonthly').value = plan.monthly;
  document.getElementById('planValue').value = plan.value;
  document.getElementById('planModal').classList.add('open');
}

function closePlanModal() {
  document.getElementById('planModal').classList.remove('open');
}

function handleSavePlan(e) {
  e.preventDefault();
  const idx = Number(document.getElementById('planIndex').value);
  const monthly = parseFloat(document.getElementById('planMonthly').value) || 0;
  const enteredValue = parseFloat(document.getElementById('planValue').value) || 0;

  const newPlan = {
    name: document.getElementById('planName').value.trim(),
    category: document.getElementById('planCategory').value,
    roi: parseFloat(document.getElementById('planRoi').value) || 0,
    monthly: monthly,
    value: enteredValue > 0 ? enteredValue : monthly * 12
  };

  if (idx >= 0) window.TaxWiseState.plans[idx] = newPlan;
  else window.TaxWiseState.plans.unshift(newPlan);

  saveState(idx >= 0 ? `Edited Plan: ${newPlan.name}` : `Added Plan: ${newPlan.name}`);
  closePlanModal();
  renderDashboard();
  syncSimulatorWithActuals();

  const updated = getAggregatedProfile();
  showStatusToast(
    `Saved "${newPlan.name}" (${newPlan.category}) to DB. Corpus: ${formatINR(updated.totalCorpus)} | ` +
    `New Regime Tax: ${formatINR(updated.taxReport.totalTax)}`
  );
}

function deletePlan(idx) {
  const removed = window.TaxWiseState.plans[idx];
  window.TaxWiseState.plans.splice(idx, 1);
  saveState(removed ? `Deleted Plan: ${removed.name}` : 'Deleted Plan');
  renderDashboard();
  syncSimulatorWithActuals();
  if (removed) showStatusToast(`Removed "${removed.name}" and logged updated calculation.`);
}

function resetDemoData() {
  window.TaxWiseState = structuredClone(DEFAULT_STATE);
  saveState('Reset Sample Profile');
  renderDashboard();
  syncSimulatorWithActuals();
  showStatusToast('Sample profile restored and saved to database.');
}

function openExpenseModal() {
  document.getElementById('expenseModal').classList.add('open');
}
function closeExpenseModal() {
  document.getElementById('expenseModal').classList.remove('open');
}
function handleSaveExpense(e) {
  e.preventDefault();
  const title = document.getElementById('expMerchant').value.trim();
  window.TaxWiseState.receipts.unshift({
    title,
    section: document.getElementById('expSection').value,
    amount: parseFloat(document.getElementById('expAmount').value) || 0,
    icon: '🧾'
  });
  saveState(`Logged Receipt: ${title}`);
  closeExpenseModal();
  renderDashboard();
  showStatusToast(`Logged "${title}" to your financial receipts.`);
}

function openProfileModal() {
  document.getElementById('profGrossIncome').value = window.TaxWiseState.grossIncome;
  document.getElementById('profEmployment').value = window.TaxWiseState.employmentType;
  document.getElementById('profBasicSalary').value = window.TaxWiseState.basicSalary;
  document.getElementById('profileModal').classList.add('open');
}
function closeProfileModal() {
  document.getElementById('profileModal').classList.remove('open');
}
function handleSaveProfile(e) {
  e.preventDefault();
  window.TaxWiseState.grossIncome = parseFloat(document.getElementById('profGrossIncome').value) || 0;
  window.TaxWiseState.employmentType = document.getElementById('profEmployment').value;
  window.TaxWiseState.basicSalary = parseFloat(document.getElementById('profBasicSalary').value) || 0;
  saveState('Updated Income & Salary Profile');
  closeProfileModal();
  renderDashboard();
  syncSimulatorWithActuals();
  showStatusToast('Tax profile updated and saved to Calculation History.');
}

// =========================================================================
// AI TAX & WEALTH ADVISOR CHATBOT WITH EMBEDDED PIE / BAR CHARTS
// =========================================================================
function toggleFloatingChat(forceOpen) {
  const box = document.getElementById('floating-chat-box');
  if (typeof forceOpen === 'boolean') box.classList.toggle('open', forceOpen);
  else box.classList.toggle('open');
}

function renderChartOnCanvas(canvas, chartData, mode) {
  if (typeof Chart === 'undefined' || !canvas) return;
  if (canvas._chartInstance) {
    canvas._chartInstance.destroy();
  }

  const palette = ['#154734', '#2E7D5B', '#34A873', '#7BC9A6', '#A7F3D0', '#0F3526'];
  const isBar = mode === 'bar' && Array.isArray(chartData.barValues);
  const values = isBar ? chartData.barValues : (chartData.pieValues || []);
  const unit = isBar ? (chartData.barUnit || '%') : (chartData.pieUnit || '%');

  canvas._chartInstance = new Chart(canvas.getContext('2d'), {
    type: isBar ? 'bar' : 'pie',
    data: {
      labels: chartData.labels || [],
      datasets: [
        {
          label: isBar ? (chartData.barLabel || 'Expected Return (%)') : 'Recommended Share (%)',
          data: values,
          backgroundColor: palette.slice(0, (chartData.labels || []).length),
          borderColor: '#FFFFFF',
          borderWidth: isBar ? 0 : 2,
          borderRadius: isBar ? 6 : 0
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: !isBar,
          position: 'right',
          labels: { boxWidth: 11, font: { size: 11 } }
        },
        tooltip: {
          callbacks: {
            label: (ctx) => {
              const val = isBar ? ctx.parsed.y : ctx.parsed;
              return ` ${ctx.label}: ${val}${unit}`;
            }
          }
        }
      },
      scales: isBar
        ? {
            x: { grid: { display: false }, ticks: { font: { size: 10.5 } } },
            y: {
              grid: { color: '#EEF2F0' },
              ticks: { callback: (v) => `${v}${unit}`, font: { size: 10.5 } }
            }
          }
        : {}
    }
  });
}

function buildChartCardElement(chartData) {
  const card = document.createElement('div');
  card.className = 'chat-chart-card';

  const header = document.createElement('div');
  header.className = 'chat-chart-header';

  const titleWrap = document.createElement('div');
  const titleEl = document.createElement('div');
  titleEl.className = 'chat-chart-title';
  titleEl.textContent = chartData.title || 'Investment Comparison';
  titleWrap.appendChild(titleEl);

  if (chartData.subtitle) {
    const subEl = document.createElement('div');
    subEl.className = 'chat-chart-sub';
    subEl.textContent = chartData.subtitle;
    titleWrap.appendChild(subEl);
  }
  header.appendChild(titleWrap);

  const canvasWrap = document.createElement('div');
  canvasWrap.className = 'chat-chart-canvas-wrap';
  const canvas = document.createElement('canvas');
  canvasWrap.appendChild(canvas);

  if (Array.isArray(chartData.barValues) && chartData.barValues.length > 0) {
    const toggle = document.createElement('div');
    toggle.className = 'chart-mode-toggle';

    const pieBtn = document.createElement('button');
    pieBtn.type = 'button';
    pieBtn.className = 'chart-mode-btn active';
    pieBtn.textContent = 'Pie Chart';

    const barBtn = document.createElement('button');
    barBtn.type = 'button';
    barBtn.className = 'chart-mode-btn';
    barBtn.textContent = 'Bar Chart';

    pieBtn.onclick = () => {
      pieBtn.classList.add('active');
      barBtn.classList.remove('active');
      renderChartOnCanvas(canvas, chartData, 'pie');
    };
    barBtn.onclick = () => {
      barBtn.classList.add('active');
      pieBtn.classList.remove('active');
      renderChartOnCanvas(canvas, chartData, 'bar');
    };

    toggle.appendChild(pieBtn);
    toggle.appendChild(barBtn);
    header.appendChild(toggle);
  }

  card.appendChild(header);
  card.appendChild(canvasWrap);

  if (Array.isArray(chartData.rows) && chartData.rows.length > 0) {
    const tableWrap = document.createElement('div');
    tableWrap.className = 'table-responsive';
    const rowsHtml = chartData.rows
      .map(r => `<tr>${r.map(cell => `<td>${cell}</td>`).join('')}</tr>`)
      .join('');
    tableWrap.innerHTML = `
      <table class="chat-mini-table">
        <thead>
          <tr>
            <th>Option</th>
            <th>Est. Return</th>
            <th>New Regime Tax Rule</th>
            <th>Horizon</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    `;
    card.appendChild(tableWrap);
  }

  requestAnimationFrame(() => renderChartOnCanvas(canvas, chartData, chartData.defaultType || 'pie'));
  return card;
}

function appendChatMessage(containerId, text, sender, chartData = null) {
  const container = document.getElementById(containerId);
  const wrapper = document.createElement('div');
  wrapper.className = `chat-msg ${sender}`;

  const bubble = document.createElement('div');
  bubble.className = 'chat-bubble';
  if (chartData) {
    bubble.style.maxWidth = '92%';
    bubble.style.width = '100%';
  }
  bubble.textContent = text;

  if (chartData && Array.isArray(chartData.labels) && chartData.labels.length > 0) {
    bubble.appendChild(buildChartCardElement(chartData));
  }

  wrapper.appendChild(bubble);
  container.appendChild(wrapper);
  container.scrollTop = container.scrollHeight;
}

function sendQuickPrompt(promptText) {
  const input = document.getElementById('advisor-input');
  input.value = promptText;
  handleChatSubmit(new Event('submit'), 'advisor-input', 'advisor-messages');
}

function getFallbackComparisonResponse(profile) {
  const npsGap = Math.max(0, profile.maxNpsCap - profile.annualEmployerNps);
  return {
    reply:
      `Here is a visual comparison of the top New-Regime-friendly investment options for your ${formatINR(profile.grossIncome)} income:\n\n` +
      `• Employer NPS Sec 80CCD(2) (30%): Deductible up to 14% of Basic Salary (${formatINR(npsGap)} remaining headroom).\n` +
      `• Nifty 50 Equity SIP (35%): High long-term compounding (~14.5% CAGR) with ₹1.25 Lakh/yr LTCG exemption.\n` +
      `• PPF (15%): Guaranteed 7.1% tax-free returns (EEE).\n` +
      `• Arbitrage Funds (10%) & Gold ETFs (10%): Tax-efficient liquidity and inflation protection.`,
    chart: {
      title: 'Recommended New-Regime Investment Allocation',
      subtitle: `Tailored for Gross Income ${formatINR(profile.grossIncome)}`,
      defaultType: 'pie',
      labels: ['Employer NPS 80CCD(2)', 'Nifty 50 Equity SIP', 'PPF (Tax-Free EEE)', 'Arbitrage Funds', 'Gold ETFs'],
      pieValues: [30, 35, 15, 10, 10],
      pieUnit: '%',
      barValues: [11.2, 14.5, 7.1, 7.4, 9.5],
      barLabel: 'Expected Annual Return (%)',
      barUnit: '%',
      rows: [
        ['Employer NPS 80CCD(2)', '10%–12%', 'Up to 14% Basic Deductible', 'Retirement'],
        ['Equity / Index SIP', '12%–15%', '₹1.25L/yr LTCG Tax-Free', 'Long-Term'],
        ['PPF (EEE)', '7.10%', '100% Tax-Free Interest & Maturity', '15 Yrs'],
        ['Arbitrage Fund', '7.0%–7.8%', '12.5% LTCG (>1 Yr)', 'High Liquidity'],
        ['Gold ETF', '8.5%–10%', '12.5% LTCG (>12 Mo)', 'Medium-Term']
      ]
    }
  };
}

async function handleChatSubmit(e, inputId, containerId) {
  e.preventDefault();
  const input = document.getElementById(inputId);
  const message = input.value.trim();
  if (!message) return;

  appendChatMessage(containerId, message, 'user');
  input.value = '';

  const profile = getAggregatedProfile();

  try {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message, profile })
    });
    if (response.ok) {
      const data = await response.json();
      if (data.reply) {
        appendChatMessage(containerId, data.reply, 'bot', data.chart || null);
        return;
      }
    }
  } catch (_) {}

  const lower = message.toLowerCase();
  if (/compar|invest|option|nps|ppf|sip|gold|fd|arbitrage|allocat|portfol|where|suggest|chart|graph|pie/.test(lower)) {
    const fallback = getFallbackComparisonResponse(profile);
    appendChatMessage(containerId, fallback.reply, 'bot', fallback.chart);
    return;
  }

  const r = profile.taxReport;
  const npsGap = Math.max(0, profile.maxNpsCap - profile.annualEmployerNps);

  const reply =
    `TaxWise AI New Regime Summary for Gross Income ${formatINR(profile.grossIncome)}:\n` +
    `• Standard Deduction + Eligible NPS: ${formatINR(r.totalDeductions)}\n` +
    `• Net Taxable Income: ${formatINR(r.netTaxable)}\n` +
    `• New Regime Tax Payable: ${formatINR(r.totalTax)} (Rebate: ${formatINR(r.rebate)} | Cess: ${formatINR(r.cess)})\n` +
    `• Additional Employer NPS Sec 80CCD(2) Room: ${formatINR(npsGap)}\n` +
    `• Active Plans: ${profile.activePlans.length} (Total Corpus: ${formatINR(profile.totalCorpus)})`;

  appendChatMessage(containerId, reply, 'bot');
}

document.addEventListener('DOMContentLoaded', () => {
  renderDashboard();
  syncSimulatorWithActuals();
  loadStateFromBackend();
  loadRecordsTable();
});
