const DEFAULT_STATE = {
  grossIncome: 1450000,
  employmentType: 'salaried',
  hraExemption: 120000,
  plans: [
    { name: 'Mirae Asset ELSS Tax Saver Fund', category: 'Section 80C', monthly: 7500, value: 215000, roi: 15.8 },
    { name: 'Public Provident Fund (PPF)', category: 'Section 80C', monthly: 2500, value: 145000, roi: 7.1 },
    { name: 'NPS Tier-I Retirement Fund', category: 'Section 80CCD(1B)', monthly: 2500, value: 65000, roi: 11.4 },
    { name: 'Nifty 50 Index Direct SIP', category: 'Index / Equity', monthly: 5000, value: 60000, roi: 14.2 }
  ],
  receipts: [
    { title: 'HDFC Ergo Health Insurance', section: 'Section 80D', amount: 25000, icon: '🏥' },
    { title: 'LIC Term & Endowment Policy', section: 'Section 80C', amount: 18000, icon: '🛡️' },
    { title: 'Bengaluru House Rent Receipt', section: 'HRA / Rent', amount: 120000, icon: '🏠' }
  ]
};

window.TaxWiseState = JSON.parse(localStorage.getItem('taxwise_state_v1')) || structuredClone(DEFAULT_STATE);

const formatINR = (num) =>
  '₹' + Math.round(Number(num) || 0).toLocaleString('en-IN');

async function saveState() {
  localStorage.setItem('taxwise_state_v1', JSON.stringify(window.TaxWiseState));
  try {
    await fetch('/api/state', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(window.TaxWiseState)
    });
  } catch (_) {
    // Graceful offline fallback
  }
}

async function loadStateFromBackend() {
  try {
    const res = await fetch('/api/state');
    if (res.ok) {
      const data = await res.json();
      if (data && Array.isArray(data.plans) && data.plans.length > 0) {
        window.TaxWiseState = data;
        localStorage.setItem('taxwise_state_v1', JSON.stringify(data));
        renderDashboard();
      }
    }
  } catch (_) {}
}

// =========================================================================
// RULE-BASED INDIAN INCOME TAX ENGINE (Old Regime vs. New Regime)
// =========================================================================
function calculateTaxComparison({ grossIncome, employmentType, sec80C, sec80D, sec80CCD1B, hraExemption }) {
  const isSalaried = employmentType === 'salaried';

  // 1. NEW TAX REGIME (Standard Deduction ₹75,000 for salaried; 87A rebate up to ₹12L taxable)
  const newStdDed = isSalaried ? 75000 : 0;
  const newTaxable = Math.max(0, grossIncome - newStdDed);
  let newBaseTax = 0;

  if (newTaxable > 2400000) newBaseTax += (newTaxable - 2400000) * 0.30;
  if (newTaxable > 2000000) newBaseTax += (Math.min(newTaxable, 2400000) - 2000000) * 0.25;
  if (newTaxable > 1600000) newBaseTax += (Math.min(newTaxable, 2000000) - 1600000) * 0.20;
  if (newTaxable > 1200000) newBaseTax += (Math.min(newTaxable, 1600000) - 1200000) * 0.15;
  if (newTaxable > 800000)  newBaseTax += (Math.min(newTaxable, 1200000) - 800000) * 0.10;
  if (newTaxable > 400000)  newBaseTax += (Math.min(newTaxable, 800000) - 400000) * 0.05;

  const newRebate = newTaxable <= 1200000 ? Math.min(newBaseTax, 60000) : 0;
  const newTaxAfterRebate = Math.max(0, newBaseTax - newRebate);
  const newCess = newTaxAfterRebate * 0.04;
  const newTotalTax = Math.round(newTaxAfterRebate + newCess);

  // 2. OLD TAX REGIME (Standard Deduction ₹50,000 + 80C + 80D + 80CCD(1B) + HRA)
  const oldStdDed = isSalaried ? 50000 : 0;
  const capped80C = Math.min(sec80C, 150000);
  const capped80D = Math.min(sec80D, 75000);
  const cappedNPS = Math.min(sec80CCD1B, 50000);
  const totalOldDeductions = oldStdDed + capped80C + capped80D + cappedNPS + hraExemption;
  const oldTaxable = Math.max(0, grossIncome - totalOldDeductions);

  let oldBaseTax = 0;
  if (oldTaxable > 1000000) oldBaseTax += (oldTaxable - 1000000) * 0.30;
  if (oldTaxable > 500000)  oldBaseTax += (Math.min(oldTaxable, 1000000) - 500000) * 0.20;
  if (oldTaxable > 250000)  oldBaseTax += (Math.min(oldTaxable, 500000) - 250000) * 0.05;

  const oldRebate = oldTaxable <= 500000 ? Math.min(oldBaseTax, 12500) : 0;
  const oldTaxAfterRebate = Math.max(0, oldBaseTax - oldRebate);
  const oldCess = oldTaxAfterRebate * 0.04;
  const oldTotalTax = Math.round(oldTaxAfterRebate + oldCess);

  const recommended = newTotalTax <= oldTotalTax ? 'New Regime' : 'Old Regime';
  const bestTax = Math.min(newTotalTax, oldTotalTax);
  const taxSaved = Math.abs(oldTotalTax - newTotalTax);

  return {
    grossIncome,
    newRegime: { stdDed: newStdDed, taxable: newTaxable, rebate: newRebate, cess: Math.round(newCess), totalTax: newTotalTax },
    oldRegime: { stdDed: oldStdDed, totalDeductions: totalOldDeductions, taxable: oldTaxable, rebate: oldRebate, cess: Math.round(oldCess), totalTax: oldTotalTax },
    recommended,
    bestTax,
    taxSaved
  };
}

function getAggregatedProfile() {
  const s = window.TaxWiseState;
  let annual80C = 0;
  let annual80D = 0;
  let annualNPS = 0;
  let totalCorpus = 0;

  s.plans.forEach(p => {
    const annual = Number(p.monthly) * 12;
    totalCorpus += Number(p.value) || 0;
    if (p.category === 'Section 80C') annual80C += annual;
    else if (p.category === 'Section 80D') annual80D += annual;
    else if (p.category === 'Section 80CCD(1B)') annualNPS += annual;
  });

  s.receipts.forEach(r => {
    const amt = Number(r.amount) || 0;
    if (r.section === 'Section 80C') annual80C += amt;
    else if (r.section === 'Section 80D') annual80D += amt;
  });

  const taxReport = calculateTaxComparison({
    grossIncome: Number(s.grossIncome),
    employmentType: s.employmentType,
    sec80C: annual80C,
    sec80D: annual80D,
    sec80CCD1B: annualNPS,
    hraExemption: Number(s.hraExemption)
  });

  return {
    grossIncome: Number(s.grossIncome),
    employmentType: s.employmentType,
    annual80C,
    annual80D,
    annualNPS,
    hraExemption: Number(s.hraExemption),
    totalCorpus,
    taxReport,
    activePlans: s.plans
  };
}

window.getTaxSummaryForBot = getAggregatedProfile;

let regimeChartInstance = null;
let allocationChartInstance = null;

function switchTab(tabId, btn) {
  document.querySelectorAll('.view-section').forEach(el => el.classList.remove('active'));
  const target = document.getElementById('tab-' + tabId);
  if (target) target.classList.add('active');
  document.querySelectorAll('.nav-tab').forEach(t => t.classList.remove('active'));
  if (btn) btn.classList.add('active');
  if (tabId === 'simulator') syncSimulatorWithActuals();
}

function renderDashboard() {
  const profile = getAggregatedProfile();
  const { taxReport } = profile;
  const effectiveRate = profile.grossIncome > 0
    ? ((taxReport.bestTax / profile.grossIncome) * 100).toFixed(1)
    : '0.0';

  const totalEligibleDeductions =
    Math.min(profile.annual80C, 150000) +
    Math.min(profile.annual80D, 75000) +
    Math.min(profile.annualNPS, 50000) +
    profile.hraExemption;

  // Update Top 4 KPI Cards
  document.getElementById('kpi-gross-income').textContent = formatINR(profile.grossIncome);
  document.getElementById('kpi-salaried-badge').textContent = profile.employmentType === 'salaried' ? 'Salaried' : 'Self-Employed';
  document.getElementById('kpi-best-tax').textContent = formatINR(taxReport.bestTax);
  document.getElementById('kpi-best-regime').textContent = taxReport.recommended;
  document.getElementById('kpi-effective-rate').textContent = `${effectiveRate}% effective rate`;
  document.getElementById('kpi-tax-saved').textContent = formatINR(taxReport.taxSaved);
  document.getElementById('kpi-portfolio-value').textContent = formatINR(profile.totalCorpus);
  document.getElementById('kpi-annual-deductions').textContent = formatINR(totalEligibleDeductions);
  document.getElementById('donut-total-assets').textContent = `₹${(profile.totalCorpus / 100000).toFixed(2)}L`;

  // Regime Summary Strip
  document.getElementById('regime-summary-strip').innerHTML = `
    <span><strong>Optimal Choice:</strong> ${taxReport.recommended} saves <strong>${formatINR(taxReport.taxSaved)}</strong> annually.</span>
    <span>New Regime Tax: <strong>${formatINR(taxReport.newRegime.totalTax)}</strong> | Old Regime Tax: <strong>${formatINR(taxReport.oldRegime.totalTax)}</strong></span>
  `;

  // Render Explainable AI Recommendations
  renderExplainableRecommendations(profile);

  // Render Overview Investment & Tax Plans Table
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
    : `<tr><td colspan="5" style="text-align:center;color:var(--text-secondary);">No investment plans yet. Click "+ Add Investment Plan" to add one.</td></tr>`;

  // Render Full Plans Manager Table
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

  // Render Receipts / Deductions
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
  const gap80C = Math.max(0, 150000 - profile.annual80C);
  const gap80D = Math.max(0, 50000 - profile.annual80D);
  const gapNPS = Math.max(0, 50000 - profile.annualNPS);

  const cards = [
    {
      tag: gap80C > 0 ? 'Section 80C Opportunity' : 'Section 80C Maxed',
      title: gap80C > 0 ? `Invest ${formatINR(gap80C)} more in ELSS / PPF` : 'Full ₹1,50,000 Limit Utilized',
      desc: gap80C > 0
        ? `Reason: You have utilized ${formatINR(profile.annual80C)} of your ₹1,50,000 Section 80C cap. Adding ${formatINR(gap80C)} lowers Old Regime taxable income directly.`
        : 'Reason: Your active 80C SIPs and policies already cover the maximum ₹1,50,000 statutory deduction limit.'
    },
    {
      tag: gapNPS > 0 ? 'Exclusive NPS Benefit' : 'NPS Limit Utilized',
      title: gapNPS > 0 ? `Add ${formatINR(gapNPS)} in NPS 80CCD(1B)` : 'Full ₹50,000 NPS Claimed',
      desc: gapNPS > 0
        ? `Reason: Section 80CCD(1B) provides an exclusive ₹50,000 deduction over and above Section 80C, reducing Old Regime tax by up to ${formatINR(gapNPS * 0.312)}.`
        : 'Reason: You are claiming the full ₹50,000 additional retirement deduction under Section 80CCD(1B).'
    },
    {
      tag: 'Regime Strategy',
      title: `${profile.taxReport.recommended} is Optimal`,
      desc: `Reason: Under your current income of ${formatINR(profile.grossIncome)}, ${profile.taxReport.recommended} yields ${formatINR(profile.taxReport.taxSaved)} lower tax liability than the alternative regime.`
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
  const { taxReport } = profile;

  // 1. Old vs New Regime Grouped Bar Chart
  const regimeCtx = document.getElementById('regimeChart').getContext('2d');
  if (regimeChartInstance) regimeChartInstance.destroy();
  regimeChartInstance = new Chart(regimeCtx, {
    type: 'bar',
    data: {
      labels: ['Net Taxable Income', 'Total Deductions & Rebate', 'Final Tax Payable'],
      datasets: [
        {
          label: 'New Tax Regime',
          data: [
            taxReport.newRegime.taxable,
            taxReport.newRegime.stdDed + taxReport.newRegime.rebate,
            taxReport.newRegime.totalTax
          ],
          backgroundColor: '#154734',
          borderRadius: 8
        },
        {
          label: 'Old Tax Regime',
          data: [
            taxReport.oldRegime.taxable,
            taxReport.oldRegime.totalDeductions + taxReport.oldRegime.rebate,
            taxReport.oldRegime.totalTax
          ],
          backgroundColor: '#7BC9A6',
          borderRadius: 8
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: 'top', labels: { usePointStyle: true, font: { size: 12 } } },
        tooltip: {
          callbacks: { label: (ctx) => ` ${ctx.dataset.label}: ${formatINR(ctx.parsed.y)}` }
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

  // 2. Portfolio & Tax Bucket Donut Chart
  const buckets = {
    'Section 80C': 0,
    'Section 80CCD(1B)': 0,
    'Section 80D': 0,
    'Index / Equity': 0,
    'Debt / FD': 0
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
// TAX-IMPACT SIMULATOR HANDLERS
// =========================================================================
function syncSimulatorWithActuals() {
  const p = getAggregatedProfile();
  document.getElementById('sim-income').value = Math.min(5000000, p.grossIncome);
  document.getElementById('sim-80c').value = Math.min(150000, p.annual80C);
  document.getElementById('sim-80d').value = Math.min(75000, p.annual80D);
  document.getElementById('sim-nps').value = Math.min(50000, p.annualNPS);
  document.getElementById('sim-hra').value = Math.min(400000, p.hraExemption);
  runSimulator();
}

function runSimulator() {
  const income = Number(document.getElementById('sim-income').value);
  const s80c = Number(document.getElementById('sim-80c').value);
  const s80d = Number(document.getElementById('sim-80d').value);
  const nps = Number(document.getElementById('sim-nps').value);
  const hra = Number(document.getElementById('sim-hra').value);

  document.getElementById('sim-income-val').textContent = formatINR(income);
  document.getElementById('sim-80c-val').textContent = formatINR(s80c);
  document.getElementById('sim-80d-val').textContent = formatINR(s80d);
  document.getElementById('sim-nps-val').textContent = formatINR(nps);
  document.getElementById('sim-hra-val').textContent = formatINR(hra);

  const res = calculateTaxComparison({
    grossIncome: income,
    employmentType: window.TaxWiseState.employmentType,
    sec80C: s80c,
    sec80D: s80d,
    sec80CCD1B: nps,
    hraExemption: hra
  });

  document.getElementById('sim-verdict-box').innerHTML = `
    <strong>Simulated Recommendation: ${res.recommended}</strong><br/>
    You pay <strong>${formatINR(res.bestTax)}</strong> and save <strong>${formatINR(res.taxSaved)}</strong> compared to the other regime.
  `;

  document.getElementById('sim-breakdown-table').innerHTML = `
    <table>
      <thead>
        <tr>
          <th>Component</th>
          <th>New Regime</th>
          <th>Old Regime</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>Gross Income</td>
          <td>${formatINR(res.grossIncome)}</td>
          <td>${formatINR(res.grossIncome)}</td>
        </tr>
        <tr>
          <td>Eligible Deductions</td>
          <td>${formatINR(res.newRegime.stdDed)}</td>
          <td>${formatINR(res.oldRegime.totalDeductions)}</td>
        </tr>
        <tr>
          <td>Net Taxable Income</td>
          <td><strong>${formatINR(res.newRegime.taxable)}</strong></td>
          <td><strong>${formatINR(res.oldRegime.taxable)}</strong></td>
        </tr>
        <tr>
          <td>Sec 87A Rebate</td>
          <td>-${formatINR(res.newRegime.rebate)}</td>
          <td>-${formatINR(res.oldRegime.rebate)}</td>
        </tr>
        <tr>
          <td>4% Health & Edu Cess</td>
          <td>${formatINR(res.newRegime.cess)}</td>
          <td>${formatINR(res.oldRegime.cess)}</td>
        </tr>
        <tr>
          <td><strong>Total Tax Liability</strong></td>
          <td><strong class="roi-positive">${formatINR(res.newRegime.totalTax)}</strong></td>
          <td><strong class="roi-positive">${formatINR(res.oldRegime.totalTax)}</strong></td>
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
  const newPlan = {
    name: document.getElementById('planName').value.trim(),
    category: document.getElementById('planCategory').value,
    roi: parseFloat(document.getElementById('planRoi').value),
    monthly: parseFloat(document.getElementById('planMonthly').value),
    value: parseFloat(document.getElementById('planValue').value)
  };
  if (idx >= 0) window.TaxWiseState.plans[idx] = newPlan;
  else window.TaxWiseState.plans.unshift(newPlan);

  saveState();
  closePlanModal();
  renderDashboard();
}

function deletePlan(idx) {
  window.TaxWiseState.plans.splice(idx, 1);
  saveState();
  renderDashboard();
}

function resetDemoData() {
  window.TaxWiseState = structuredClone(DEFAULT_STATE);
  saveState();
  renderDashboard();
}

function openExpenseModal() {
  document.getElementById('expenseModal').classList.add('open');
}
function closeExpenseModal() {
  document.getElementById('expenseModal').classList.remove('open');
}
function handleSaveExpense(e) {
  e.preventDefault();
  window.TaxWiseState.receipts.unshift({
    title: document.getElementById('expMerchant').value.trim(),
    section: document.getElementById('expSection').value,
    amount: parseFloat(document.getElementById('expAmount').value),
    icon: '🧾'
  });
  saveState();
  closeExpenseModal();
  renderDashboard();
}

function openProfileModal() {
  document.getElementById('profGrossIncome').value = window.TaxWiseState.grossIncome;
  document.getElementById('profEmployment').value = window.TaxWiseState.employmentType;
  document.getElementById('profHra').value = window.TaxWiseState.hraExemption;
  document.getElementById('profileModal').classList.add('open');
}
function closeProfileModal() {
  document.getElementById('profileModal').classList.remove('open');
}
function handleSaveProfile(e) {
  e.preventDefault();
  window.TaxWiseState.grossIncome = parseFloat(document.getElementById('profGrossIncome').value);
  window.TaxWiseState.employmentType = document.getElementById('profEmployment').value;
  window.TaxWiseState.hraExemption = parseFloat(document.getElementById('profHra').value);
  saveState();
  closeProfileModal();
  renderDashboard();
}

// =========================================================================
// AI TAX & FINANCIAL ADVISOR CHATBOT
// =========================================================================
function toggleFloatingChat(forceOpen) {
  const box = document.getElementById('floating-chat-box');
  if (typeof forceOpen === 'boolean') box.classList.toggle('open', forceOpen);
  else box.classList.toggle('open');
}

function appendChatMessage(containerId, text, sender) {
  const container = document.getElementById(containerId);
  const wrapper = document.createElement('div');
  wrapper.className = `chat-msg ${sender}`;
  const bubble = document.createElement('div');
  bubble.className = 'chat-bubble';
  bubble.textContent = text;
  wrapper.appendChild(bubble);
  container.appendChild(wrapper);
  container.scrollTop = container.scrollHeight;
}

function sendQuickPrompt(promptText) {
  const input = document.getElementById('advisor-input');
  input.value = promptText;
  handleChatSubmit(new Event('submit'), 'advisor-input', 'advisor-messages');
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
        appendChatMessage(containerId, data.reply, 'bot');
        return;
      }
    }
  } catch (_) {}

  // Built-in Rule-Based Explainable Tax Advisor Fallback
  const r = profile.taxReport;
  const gap80C = Math.max(0, 150000 - profile.annual80C);
  const gapNPS = Math.max(0, 50000 - profile.annualNPS);

  const reply =
    `TaxWise AI Analysis for Gross Income ${formatINR(profile.grossIncome)}:\n` +
    `• Optimal Regime: ${r.recommended} (saves ${formatINR(r.taxSaved)})\n` +
    `• New Regime Tax: ${formatINR(r.newRegime.totalTax)} | Old Regime Tax: ${formatINR(r.oldRegime.totalTax)}\n` +
    `• Unused Section 80C Room: ${formatINR(gap80C)} | Unused NPS 80CCD(1B) Room: ${formatINR(gapNPS)}\n` +
    `• Active Plans Tracked: ${profile.activePlans.length} (Total Corpus: ${formatINR(profile.totalCorpus)})`;

  appendChatMessage(containerId, reply, 'bot');
}

document.addEventListener('DOMContentLoaded', () => {
  renderDashboard();
  syncSimulatorWithActuals();
  loadStateFromBackend();
});
