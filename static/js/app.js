<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>TaxWise AI — New Regime Tax Planning & Wealth Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"
          onerror="this.onerror=null;this.src='https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js';"></script>
  <style>
    :root {
      --bg-page: #F3F6F4;
      --bg-card: #FFFFFF;
      --border: #E5ECE8;
      --text: #111827;
      --muted: #6B7280;
      --brand: #154734;
      --brand-hover: #0F3526;
      --green-bg: #E6F5EE;
      --green-text: #15803D;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg-page);
      color: var(--text);
      line-height: 1.5;
    }
    .navbar {
      background: #FFF;
      border-bottom: 1px solid var(--border);
      height: 64px;
      padding: 0 28px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      position: sticky;
      top: 0;
      z-index: 40;
    }
    .brand {
      display: flex;
      align-items: center;
      gap: 10px;
      font-weight: 700;
      font-size: 18px;
      color: var(--text);
      text-decoration: none;
    }
    .brand-icon {
      width: 32px;
      height: 32px;
      border-radius: 9px;
      background: var(--brand);
      color: #FFF;
      display: grid;
      place-items: center;
      font-weight: 700;
      font-size: 13px;
    }
    .nav-tabs { display: flex; gap: 6px; flex-wrap: wrap; }
    .nav-tab {
      border: none;
      background: transparent;
      color: var(--muted);
      font-size: 13.5px;
      font-weight: 600;
      padding: 8px 14px;
      border-radius: 999px;
      cursor: pointer;
    }
    .nav-tab:hover { background: var(--bg-page); color: var(--text); }
    .nav-tab.active { background: var(--brand); color: #FFF; }
    .nav-actions { display: flex; align-items: center; gap: 10px; }
    .icon-btn {
      width: 36px;
      height: 36px;
      border-radius: 50%;
      border: 1px solid var(--border);
      background: #FFF;
      display: grid;
      place-items: center;
      cursor: pointer;
      position: relative;
      color: var(--muted);
    }
    .notif-dot {
      width: 7px;
      height: 7px;
      background: #EF4444;
      border-radius: 50%;
      position: absolute;
      top: 8px;
      right: 9px;
    }
    .profile-pill {
      display: flex;
      align-items: center;
      gap: 8px;
      background: var(--bg-page);
      border: 1px solid var(--border);
      padding: 4px 12px 4px 6px;
      border-radius: 999px;
      font-size: 13px;
      font-weight: 600;
    }
    .avatar {
      width: 26px;
      height: 26px;
      border-radius: 50%;
      background: var(--brand);
      color: #FFF;
      font-size: 11px;
      display: grid;
      place-items: center;
    }
    .container { max-width: 1260px; margin: 0 auto; padding: 26px 28px 72px; }
    .page-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      margin-bottom: 22px;
      flex-wrap: wrap;
    }
    .page-title { font-size: 25px; font-weight: 700; }
    .page-subtitle { font-size: 13.5px; color: var(--muted); margin-top: 2px; }
    .header-buttons { display: flex; gap: 10px; flex-wrap: wrap; }
    .btn-primary {
      background: var(--brand);
      color: #FFF;
      border: none;
      border-radius: 10px;
      padding: 10px 16px;
      font-size: 13.5px;
      font-weight: 600;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .btn-primary:hover { background: var(--brand-hover); }
    .btn-secondary {
      background: #FFF;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 9px 14px;
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      text-decoration: none;
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }
    .btn-secondary:hover { background: var(--bg-page); }
    .btn-sm { padding: 6px 12px; font-size: 12.5px; }
    .view-section { display: none; }
    .view-section.active { display: block; }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 16px;
      margin-bottom: 20px;
    }
    .card {
      background: #FFF;
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 20px;
      box-shadow: 0 1px 3px rgba(16,24,40,0.04);
    }
    .kpi-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
    .kpi-label { font-size: 13px; font-weight: 500; color: var(--muted); }
    .kpi-icon {
      width: 30px;
      height: 30px;
      border-radius: 8px;
      background: var(--bg-page);
      color: var(--brand);
      display: grid;
      place-items: center;
      font-weight: 700;
      font-size: 13px;
    }
    .kpi-value { font-size: 24px; font-weight: 700; margin-bottom: 8px; }
    .kpi-meta { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--muted); }
    .trend-badge {
      background: var(--green-bg);
      color: var(--green-text);
      font-weight: 600;
      padding: 2px 8px;
      border-radius: 999px;
      font-size: 11px;
    }
    .main-grid {
      display: grid;
      grid-template-columns: 1.75fr 1fr;
      gap: 20px;
      margin-bottom: 20px;
    }
    .equal-grid {
      display: grid;
      grid-template-columns: 1fr 1.25fr;
      gap: 20px;
      align-items: center;
    }
    .card-header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 12px;
      margin-bottom: 16px;
      flex-wrap: wrap;
    }
    .card-title { font-size: 16px; font-weight: 700; }
    .card-subtitle { font-size: 12.5px; color: var(--muted); margin-top: 2px; }
    .link-action {
      font-size: 13px;
      font-weight: 600;
      color: var(--brand);
      background: none;
      border: none;
      cursor: pointer;
    }
    .chart-wrapper { position: relative; height: 240px; min-height: 240px; width: 100%; }
    .svg-fallback-box { width: 100%; height: 100%; display: none; }
    .regime-summary-strip {
      margin-top: 14px;
      padding: 11px 14px;
      border-radius: 10px;
      background: var(--bg-page);
      border: 1px solid var(--border);
      font-size: 13px;
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 10px;
    }
    .donut-wrapper { position: relative; height: 190px; width: 190px; margin: 0 auto 14px; }
    .donut-center {
      position: absolute;
      inset: 0;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      pointer-events: none;
    }
    .donut-center-label { font-size: 11px; color: var(--muted); }
    .donut-center-value { font-size: 18px; font-weight: 700; }
    .
