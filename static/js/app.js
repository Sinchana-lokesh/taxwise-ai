const formatINR = (num) => {
  return '₹' + Number(num || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 });
};

function toggleSalariedFields() {
  const type = document.getElementById('employment_type').value;
  const basicGroup = document.getElementById('basic-group');
  const npsGroup = document.getElementById('nps-group');
  if (type === 'salaried') {
    basicGroup.style.display = 'block';
    npsGroup.style.display = 'block';
  } else {
    basicGroup.style.display = 'none';
    npsGroup.style.display = 'none';
  }
}

async function calculateTax(event) {
  if (event) event.preventDefault();

  const payload = {
    employment_type: document.getElementById('employment_type').value,
    gross_salary: document.getElementById('gross_salary').value,
    basic_salary: document.getElementById('basic_salary').value,
    employer_nps_pct: document.getElementById('employer_nps_pct').value,
    other_income: document.getElementById('other_income').value
  };

  const res = await fetch('/api/calculate-tax', {
    method: 'POST',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });

  if (res.status === 401) {
    window.location.href = '/login';
    return;
  }

  const data = await res.json();
  if (!res.ok) {
    alert(data.error || 'Calculation failed');
    return;
  }

  document.getElementById('kpi-taxable').textContent = formatINR(data.net_taxable_income);
  document.getElementById('kpi-tax').textContent = formatINR(data.total_tax);
  document.getElementById('kpi-rate').textContent = data.effective_rate + '%';
  document.getElementById('kpi-nps-save').textContent = formatINR(data.potential_nps_tax_saving);

  document.getElementById('deduction-strip').innerHTML = `
    Standard Deduction: <strong>${formatINR(data.standard_deduction)}</strong> |
    Employer NPS: <strong>${formatINR(data.nps_deduction)}</strong> |
    Sec 156 Rebate: <strong>${formatINR(data.rebate_87a)}</strong> |
    4% Cess: <strong>${formatINR(data.cess)}</strong>
  `;

  const tbody = document.getElementById('slab-table-body');
  tbody.innerHTML = data.slab_breakdown.map(row => `
    <tr>
      <td>${row.slab}</td>
      <td>${row.rate}</td>
      <td>${formatINR(row.taxable_amount)}</td>
      <td><strong>${formatINR(row.tax)}</strong></td>
    </tr>
  `).join('');

  loadHistory();
}

async function loadHistory() {
  const res = await fetch('/api/history', { cache: 'no-store' });
  if (res.status === 401) {
    window.location.href = '/login';
    return;
  }
  if (!res.ok) return;
  const rows = await res.json();
  const tbody = document.getElementById('history-table-body');

  if (!rows.length) {
    tbody.innerHTML = '<tr><td colspan="7" class="muted">No saved calculations yet.</td></tr>';
    return;
  }

  tbody.innerHTML = rows.map(r => `
    <tr>
      <td>${r.created_at}</td>
      <td>${r.employment_type === 'salaried' ? 'Salaried Employee' : 'Individual'}</td>
      <td>${formatINR(r.gross_salary)}</td>
      <td>${formatINR(r.nps_deduction)}</td>
      <td>${formatINR(r.net_taxable_income)}</td>
      <td><strong>${formatINR(r.total_tax)}</strong></td>
      <td>${r.effective_rate}%</td>
    </tr>
  `).join('');
}

function appendMessage(sender, text) {
  const chatWindow = document.getElementById('chat-window');
  const div = document.createElement('div');
  div.className = `msg ${sender}`;
  const safeHtml = text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
  div.innerHTML = safeHtml;
  chatWindow.appendChild(div);
  chatWindow.scrollTop = chatWindow.scrollHeight;
}

function sendQuickPrompt(text) {
  document.getElementById('chat-input').value = text;
  sendChatMessage();
}

async function sendChatMessage(event) {
  if (event) event.preventDefault();
  const input = document.getElementById('chat-input');
  const message = input.value.trim();
  if (!message) return;

  appendMessage('user', message);
  input.value = '';

  const chatWindow = document.getElementById('chat-window');
  const loadingDiv = document.createElement('div');
  loadingDiv.className = 'msg ai';
  loadingDiv.textContent = 'Analyzing your TY 2026–27 tax profile...';
  chatWindow.appendChild(loadingDiv);
  chatWindow.scrollTop = chatWindow.scrollHeight;

  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      cache: 'no-store',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message })
    });

    loadingDiv.remove();

    if (res.status === 401) {
      window.location.href = '/login';
      return;
    }

    const contentType = res.headers.get('content-type') || '';
    if (!contentType.includes('application/json')) {
      appendMessage('ai', 'Server error (' + res.status + '). Please refresh the page and try again.');
      return;
    }

    const data = await res.json();
    if (res.ok) {
      appendMessage('ai', data.reply);
      if (data.comparison) {
        updateComparisonTable(data.comparison);
      }
    } else {
      appendMessage('ai', data.error || 'Error connecting to advisor.');
    }
  } catch (err) {
    loadingDiv.remove();
    appendMessage('ai', 'Network error while contacting the advisor. Please try again in a few seconds.');
  }
}

function updateComparisonTable(items) {
  const tbody = document.getElementById('comparison-table-body');
  tbody.innerHTML = items.map(item => `
    <tr>
      <td><strong>${item.instrument}</strong></td>
      <td><span class="${item.new_regime_deduction.startsWith('YES') ? 'badge-green' : 'badge-gray'}">${item.new_regime_deduction}</span></td>
      <td>${item.expected_return} | ${item.return_taxation} (<em>${item.post_tax_edge}</em>)</td>
      <td>${item.best_for}</td>
    </tr>
  `).join('');
}

async function loadChatHistory() {
  const res = await fetch('/api/chat-history', { cache: 'no-store' });
  if (res.status === 401) {
    window.location.href = '/login';
    return;
  }
  if (!res.ok) return;
  const messages = await res.json();
  if (messages.length > 0) {
    document.getElementById('chat-window').innerHTML = '';
    messages.forEach(m => appendMessage(m.sender, m.message));
  }
}

window.addEventListener('DOMContentLoaded', () => {
  calculateTax();
  loadHistory();
  loadChatHistory();
});