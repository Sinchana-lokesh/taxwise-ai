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

window.TaxWiseState = JSON.parse(localStorage.getItem('taxwise_new_regime_v1')) || structuredClone(DEFAULT_STATE);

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
