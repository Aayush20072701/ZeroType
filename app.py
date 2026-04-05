"""
ZeroType - Step 4: Web UI
=========================
Flask backend + browser mic via Web Speech API.
Run: python app.py -> open http://localhost:5000
"""

import datetime
import hashlib
import json

from flask import Flask, jsonify, redirect, render_template_string, request, session, url_for
import importlib.util
from pathlib import Path


def _load_pipeline_class():
    """Load ZeroType from pipeline.py."""
    pipeline_path = Path(__file__).with_name("pipeline.py")
    spec = importlib.util.spec_from_file_location("zerotype_pipeline", pipeline_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Could not load pipeline module from {pipeline_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.ZeroType


ZeroType = _load_pipeline_class()

app = Flask(__name__)
app.secret_key = "zerotype-demo-secret"
zt = None
USERS_FILE = Path(__file__).with_name("users.json")


def _hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _load_users() -> dict:
    if USERS_FILE.exists():
        try:
            return json.loads(USERS_FILE.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_users(users: dict) -> None:
    USERS_FILE.write_text(json.dumps(users, indent=2), encoding="utf-8")


def _ensure_demo_user() -> None:
    users = _load_users()
    if "demo@zerotype.ai" not in users:
        users["demo@zerotype.ai"] = {
            "name": "Demo User",
            "password_hash": _hash_password("demo12345"),
        }
        _save_users(users)

HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ZeroType</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=JetBrains+Mono:wght@400;500&family=Geist:wght@300;400;500&display=swap" rel="stylesheet">
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }

    :root {
      --bg:        #0e0f11;
      --bg1:       #141518;
      --bg2:       #1b1d21;
      --bg3:       #222429;
      --border:    rgba(255,255,255,0.07);
      --border2:   rgba(255,255,255,0.12);
      --text:      #e8e6e0;
      --text2:     #8c8a83;
      --text3:     #55534e;
      --accent:    #c8f55a;
      --accent2:   rgba(200,245,90,0.12);
      --accent3:   rgba(200,245,90,0.06);
      --red:       #f4614a;
      --red-bg:    rgba(244,97,74,0.10);
      --amber:     #f5a623;
      --amber-bg:  rgba(245,166,35,0.10);
      --blue:      #5ab4f5;
      --blue-bg:   rgba(90,180,245,0.10);
      --mono:      'JetBrains Mono', monospace;
      --sans:      'Geist', sans-serif;
      --serif:     'DM Serif Display', serif;
      --radius:    16px;
      --radius-sm: 10px;
    }

    html { scroll-behavior: smooth; }

    body {
      font-family: var(--sans);
      background: var(--bg);
      color: var(--text);
      min-height: 100vh;
      overflow-x: hidden;
    }

    /* ── noise grain overlay ── */
    body::before {
      content: '';
      position: fixed;
      inset: 0;
      background-image: url("data:image/svg+xml,%3Csvg viewBox='0 0 256 256' xmlns='http://www.w3.org/2000/svg'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='4' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)' opacity='0.04'/%3E%3C/svg%3E");
      pointer-events: none;
      z-index: 0;
      opacity: 0.6;
    }

    /* ── glow pulse behind mic ── */
    @keyframes micglow {
      0%, 100% { box-shadow: 0 0 0 0 rgba(200,245,90,0); }
      50%       { box-shadow: 0 0 60px 16px rgba(200,245,90,0.15); }
    }
    @keyframes recglow {
      0%, 100% { box-shadow: 0 0 0 0 rgba(244,97,74,0); }
      50%       { box-shadow: 0 0 80px 24px rgba(244,97,74,0.22); }
    }
    @keyframes spin { to { transform: rotate(360deg); } }
    @keyframes fadeup {
      from { opacity:0; transform:translateY(8px); }
      to   { opacity:1; transform:translateY(0); }
    }
    @keyframes ripple {
      0%   { transform: scale(1);   opacity: 0.6; }
      100% { transform: scale(2.2); opacity: 0; }
    }
    @keyframes blink { 0%,100%{opacity:1} 50%{opacity:0} }

    .page {
      position: relative;
      z-index: 1;
      max-width: 1280px;
      margin: 0 auto;
      padding: 32px 24px 80px;
    }

    /* ── TOP BAR ── */
    .topbar {
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 40px;
    }
    .wordmark {
      font-family: var(--serif);
      font-size: 2rem;
      color: var(--text);
      letter-spacing: -0.03em;
    }
    .wordmark em {
      font-style: italic;
      color: var(--accent);
    }
    .topbar-meta {
      display: flex;
      align-items: center;
      gap: 12px;
    }
    .tag {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      padding: 5px 10px;
      border: 1px solid var(--border);
      border-radius: 999px;
      letter-spacing: 0.06em;
      text-transform: uppercase;
    }
    .tag-link {
      text-decoration: none;
      color: var(--accent);
      border-color: rgba(200,245,90,0.18);
      background: rgba(200,245,90,0.05);
    }
    .dot-live {
      width: 8px; height: 8px;
      background: var(--accent);
      border-radius: 50%;
      display: inline-block;
      animation: blink 2.4s ease-in-out infinite;
    }

    /* ── HERO GRID ── */
    .hero-grid {
      display: grid;
      grid-template-columns: 1fr 420px;
      gap: 16px;
      margin-bottom: 16px;
    }

    /* ── CARD BASE ── */
    .card {
      background: var(--bg1);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      overflow: hidden;
    }

    /* ── BRIEFING CARD ── */
    .briefing-card {
      padding: 28px 32px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      min-height: 200px;
      position: relative;
    }
    .briefing-card::after {
      content: '';
      position: absolute;
      bottom: 0; left: 0; right: 0;
      height: 1px;
      background: linear-gradient(90deg, transparent, var(--accent), transparent);
      opacity: 0.3;
    }
    .briefing-eyebrow {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      letter-spacing: 0.1em;
      text-transform: uppercase;
      margin-bottom: 10px;
    }
    .briefing-text {
      font-family: var(--serif);
      font-size: clamp(1.4rem, 2vw, 2rem);
      line-height: 1.3;
      color: var(--text);
      letter-spacing: -0.02em;
      animation: fadeup 0.5s ease both;
    }
    .briefing-sub {
      font-family: var(--mono);
      font-size: 12px;
      color: var(--text3);
      margin-top: 14px;
    }

    /* ── STATS CARD ── */
    .stats-card {
      padding: 24px;
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 1px;
      background: var(--border);
    }
    .stat-cell {
      background: var(--bg1);
      padding: 20px 22px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    .stat-cell:first-child { border-radius: var(--radius) 0 0 0; }
    .stat-cell:nth-child(2) { border-radius: 0 var(--radius) 0 0; }
    .stat-cell:nth-child(3) { border-radius: 0 0 0 var(--radius); }
    .stat-cell:last-child  { border-radius: 0 0 var(--radius) 0; }
    .stat-number {
      font-family: var(--mono);
      font-size: 2rem;
      font-weight: 500;
      color: var(--text);
      line-height: 1;
      transition: color 0.3s;
    }
    .stat-number.highlight { color: var(--accent); }
    .stat-label {
      font-size: 12px;
      color: var(--text3);
      font-family: var(--mono);
      text-transform: uppercase;
      letter-spacing: 0.07em;
    }

    /* ── MAIN LAYOUT ── */
    .main-grid {
      display: grid;
      grid-template-columns: 1fr 420px;
      gap: 16px;
    }

    /* ── PLANNER CARD ── */
    .planner-card {
      padding: 0;
    }
    .planner-header {
      padding: 22px 28px 0;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }
    .planner-title {
      font-family: var(--serif);
      font-size: 1.3rem;
      letter-spacing: -0.02em;
    }
    .filter-strip {
      display: flex;
      gap: 6px;
      padding: 16px 28px;
      overflow-x: auto;
      scrollbar-width: none;
    }
    .filter-strip::-webkit-scrollbar { display: none; }
    .chip {
      font-family: var(--mono);
      font-size: 11px;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      padding: 6px 12px;
      border: 1px solid var(--border);
      border-radius: 999px;
      background: transparent;
      color: var(--text2);
      cursor: pointer;
      white-space: nowrap;
      transition: all 0.15s ease;
    }
    .chip:hover { border-color: var(--border2); color: var(--text); }
    .chip.active {
      border-color: var(--accent);
      background: var(--accent2);
      color: var(--accent);
    }

    .task-feed {
      padding: 0 28px 28px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      max-height: 420px;
      overflow-y: auto;
      scrollbar-width: thin;
      scrollbar-color: var(--border) transparent;
    }

    .task-row {
      display: grid;
      grid-template-columns: auto 1fr auto;
      gap: 14px;
      align-items: center;
      padding: 14px 16px;
      border-radius: var(--radius-sm);
      background: var(--bg2);
      border: 1px solid var(--border);
      animation: fadeup 0.3s ease both;
      transition: border-color 0.2s, background 0.2s;
    }
    .task-row:hover { border-color: var(--border2); background: var(--bg3); }

    .urgency-dot {
      width: 8px; height: 8px;
      border-radius: 50%;
      flex-shrink: 0;
    }
    .urgency-dot.urgent { background: var(--red); }
    .urgency-dot.today  { background: var(--amber); }
    .urgency-dot.later  { background: var(--text3); }

    .task-info { min-width: 0; }
    .task-name {
      font-size: 14px;
      color: var(--text);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      margin-bottom: 3px;
    }
    .task-meta-row {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
    }
    .conflict-flag {
      font-family: var(--mono);
      font-size: 10px;
      color: var(--amber);
      margin-top: 3px;
    }

    .badge {
      font-family: var(--mono);
      font-size: 10px;
      letter-spacing: 0.07em;
      text-transform: uppercase;
      padding: 4px 10px;
      border-radius: 999px;
      flex-shrink: 0;
    }
    .badge.urgent { background: var(--red-bg);   color: var(--red); }
    .badge.today  { background: var(--amber-bg); color: var(--amber); }
    .badge.later  { background: var(--bg3);      color: var(--text3); }
    .badge.note   { background: var(--blue-bg);  color: var(--blue); }
    .badge.done   { background: var(--accent3);  color: var(--accent); }

    .empty-feed {
      padding: 28px;
      font-family: var(--mono);
      font-size: 12px;
      color: var(--text3);
      text-align: center;
      border: 1px dashed var(--border);
      border-radius: var(--radius-sm);
    }

    /* ── SECONDARY ROW ── */
    .secondary-row {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 16px;
      margin-top: 16px;
    }
    .mini-card { padding: 22px 24px; }
    .mini-title {
      font-family: var(--serif);
      font-size: 1.05rem;
      margin-bottom: 14px;
    }
    .mini-feed { display: flex; flex-direction: column; gap: 8px; }
    .mini-item {
      padding: 10px 14px;
      border-radius: 8px;
      background: var(--bg2);
      border: 1px solid var(--border);
    }
    .mini-item-name {
      font-size: 13px;
      color: var(--text);
      margin-bottom: 2px;
    }
    .mini-item-meta {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
    }

    /* ── VOICE CONSOLE ── */
    .console-card {
      padding: 28px;
      display: flex;
      flex-direction: column;
      gap: 20px;
      height: 100%;
    }
    .console-title {
      font-family: var(--serif);
      font-size: 1.3rem;
      letter-spacing: -0.02em;
    }

    /* MIC AREA */
    .mic-area {
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 14px;
      padding: 8px 0;
    }
    .mic-wrap {
      position: relative;
      width: 88px; height: 88px;
    }
    .mic-ripple {
      position: absolute;
      inset: 0;
      border-radius: 50%;
      background: var(--accent);
      opacity: 0;
    }
    .mic-wrap.recording .mic-ripple {
      animation: ripple 1.2s ease-out infinite;
    }
    .mic-btn {
      position: relative;
      z-index: 1;
      width: 88px; height: 88px;
      border: none;
      border-radius: 50%;
      background: var(--bg2);
      border: 1.5px solid var(--border2);
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      transition: all 0.2s ease;
      animation: micglow 4s ease-in-out infinite;
    }
    .mic-btn svg { transition: all 0.2s ease; }
    .mic-btn:hover {
      background: var(--bg3);
      border-color: var(--accent);
      transform: scale(1.04);
    }
    .mic-btn.recording {
      background: var(--red-bg);
      border-color: var(--red);
      animation: recglow 1.2s ease-in-out infinite;
    }
    .mic-btn.recording svg { color: var(--red); }
    .mic-hint {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      letter-spacing: 0.06em;
    }

    /* TRANSCRIPT */
    .transcript-box {
      font-family: var(--mono);
      font-size: 12px;
      color: var(--text2);
      padding: 12px 16px;
      background: var(--bg2);
      border: 1px solid var(--border);
      border-radius: var(--radius-sm);
      min-height: 44px;
      line-height: 1.5;
      font-style: italic;
    }
    .reply-box {
      font-size: 13px;
      line-height: 1.6;
      padding: 14px 16px;
      background: var(--accent3);
      border: 1px solid rgba(200,245,90,0.15);
      border-left: 2px solid var(--accent);
      border-radius: var(--radius-sm);
      color: var(--text);
      min-height: 52px;
    }
    .reply-box .zt-prefix {
      font-family: var(--mono);
      font-size: 10px;
      color: var(--accent);
      letter-spacing: 0.1em;
      text-transform: uppercase;
      display: block;
      margin-bottom: 4px;
    }
    .reply-box.awaiting {
      border-left-color: var(--amber);
      background: rgba(245,166,35,0.08);
    }
    .status-line {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      display: flex;
      align-items: center;
      gap: 8px;
    }
    .status-spinner {
      width: 12px; height: 12px;
      border: 1.5px solid var(--border2);
      border-top-color: var(--accent);
      border-radius: 50%;
      display: none;
    }
    .status-spinner.active {
      display: block;
      animation: spin 0.7s linear infinite;
    }

    /* TEXT INPUT */
    .input-area {
      display: grid;
      grid-template-columns: 1fr auto;
      gap: 10px;
    }
    .cmd-input {
      font-family: var(--mono);
      font-size: 12px;
      color: var(--text);
      background: var(--bg2);
      border: 1px solid var(--border);
      border-radius: var(--radius-sm);
      padding: 12px 14px;
      resize: none;
      min-height: 72px;
      line-height: 1.5;
      transition: border-color 0.2s;
    }
    .cmd-input::placeholder { color: var(--text3); }
    .cmd-input:focus {
      outline: none;
      border-color: rgba(200,245,90,0.35);
      background: var(--bg3);
    }
    .run-btn {
      padding: 12px 18px;
      background: var(--accent);
      color: #0e0f11;
      border: none;
      border-radius: var(--radius-sm);
      font-family: var(--mono);
      font-size: 12px;
      font-weight: 500;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      cursor: pointer;
      align-self: stretch;
      transition: all 0.15s ease;
    }
    .run-btn:hover { background: #d8ff70; transform: translateY(-1px); }
    .run-btn:active { transform: translateY(0); }

    /* EXAMPLE COMMANDS */
    .examples-label {
      font-family: var(--mono);
      font-size: 10px;
      color: var(--text3);
      letter-spacing: 0.1em;
      text-transform: uppercase;
      margin-bottom: 8px;
    }
    .example-grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
    }
    .example-btn {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text2);
      background: var(--bg2);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 10px;
      cursor: pointer;
      text-align: left;
      line-height: 1.4;
      transition: all 0.15s ease;
    }
    .example-btn:hover {
      border-color: var(--border2);
      color: var(--text);
      background: var(--bg3);
    }

    /* ACTION BUTTONS */
    .action-row {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
    }
    .action-btn {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      background: transparent;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 12px;
      cursor: pointer;
      letter-spacing: 0.04em;
      transition: all 0.15s ease;
    }
    .action-btn:hover {
      border-color: var(--border2);
      color: var(--text2);
    }
    .action-btn.danger:hover {
      border-color: rgba(244,97,74,0.4);
      color: var(--red);
      background: var(--red-bg);
    }
    .agent-panel {
      padding: 14px 16px;
      background: var(--bg2);
      border: 1px solid var(--border);
      border-radius: var(--radius-sm);
      display: grid;
      gap: 10px;
    }
    .agent-header {
      display: flex;
      justify-content: space-between;
      gap: 12px;
      align-items: center;
    }
    .agent-title {
      font-family: var(--mono);
      font-size: 10px;
      color: var(--text3);
      letter-spacing: 0.1em;
      text-transform: uppercase;
    }
    .agent-subtext {
      color: var(--text2);
      font-size: 12px;
      line-height: 1.6;
    }
    .draft-stack, .log-stack {
      display: grid;
      gap: 8px;
      max-height: 220px;
      overflow-y: auto;
    }
    .draft-card, .log-card {
      padding: 12px 13px;
      border-radius: 10px;
      background: var(--bg1);
      border: 1px solid var(--border);
    }
    .draft-title, .log-title {
      color: var(--text);
      font-size: 13px;
      line-height: 1.5;
      margin-bottom: 4px;
    }
    .draft-preview, .log-detail {
      color: var(--text2);
      font-size: 12px;
      line-height: 1.55;
      white-space: pre-wrap;
      margin-top: 8px;
    }
    .agent-form {
      display: grid;
      gap: 8px;
    }
    .agent-form input {
      width: 100%;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--bg1);
      color: var(--text);
      padding: 10px 12px;
      font: inherit;
    }
    .agent-form input:focus {
      outline: none;
      border-color: rgba(200,245,90,0.35);
    }
    .small-btn {
      font-family: var(--mono);
      font-size: 10px;
      border: none;
      border-radius: 10px;
      padding: 10px 12px;
      background: var(--accent);
      color: #11130d;
      cursor: pointer;
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }
    .contact-card {
      padding: 10px 12px;
      border-radius: 10px;
      background: var(--bg1);
      border: 1px solid var(--border);
    }
    .contact-name {
      color: var(--text);
      font-size: 13px;
      margin-bottom: 4px;
    }
    .contact-meta {
      font-family: var(--mono);
      font-size: 10px;
      color: var(--text3);
      line-height: 1.5;
      text-transform: uppercase;
    }
    .draft-meta, .log-meta {
      font-family: var(--mono);
      font-size: 10px;
      color: var(--text3);
      line-height: 1.6;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }
    .draft-actions {
      display: flex;
      gap: 8px;
      margin-top: 10px;
    }
    .mini-action {
      font-family: var(--mono);
      font-size: 10px;
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 7px 10px;
      cursor: pointer;
      background: transparent;
      color: var(--text2);
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }
    .mini-action:hover {
      border-color: var(--border2);
      color: var(--text);
    }
    .mini-action.approve:hover {
      border-color: rgba(200,245,90,0.35);
      color: var(--accent);
      background: var(--accent3);
    }
    .mini-action.reject:hover {
      border-color: rgba(244,97,74,0.35);
      color: var(--red);
      background: var(--red-bg);
    }
    .inline-pill {
      font-family: var(--mono);
      font-size: 10px;
      padding: 4px 8px;
      border-radius: 999px;
      border: 1px solid var(--border);
      color: var(--text2);
      text-transform: uppercase;
      letter-spacing: 0.06em;
    }

    .footer-hint {
      font-family: var(--mono);
      font-size: 10px;
      color: var(--text3);
      line-height: 1.5;
    }

    /* ── SCROLLBAR ── */
    ::-webkit-scrollbar { width: 4px; height: 4px; }
    ::-webkit-scrollbar-track { background: transparent; }
    ::-webkit-scrollbar-thumb { background: var(--border2); border-radius: 99px; }

    /* ── RESPONSIVE ── */
    @media (max-width: 960px) {
      .hero-grid, .main-grid { grid-template-columns: 1fr; }
      .secondary-row { grid-template-columns: 1fr; }
      .example-grid { grid-template-columns: 1fr; }
    }
  </style>
</head>
<body>
<main class="page">

  <!-- TOP BAR -->
  <nav class="topbar">
    <div class="wordmark">Zero<em>Type</em></div>
    <div class="topbar-meta">
      <span class="tag">Captcha Kings</span>
      <span class="tag">EC602</span>
      <a class="tag tag-link" href="/logout">Logout</a>
      <span class="dot-live"></span>
    </div>
  </nav>

  <!-- HERO -->
  <div class="hero-grid">
    <div class="card briefing-card">
      <div>
        <div class="briefing-eyebrow">Morning briefing</div>
        <div class="briefing-text" id="briefingText">Loading your priorities...</div>
      </div>
      <div class="briefing-sub" id="briefingSub">— speak a command or tap a filter to dive in</div>
    </div>

    <div class="stats-card card">
      <div class="stat-cell">
        <span class="stat-number" id="statPending">0</span>
        <span class="stat-label">Pending</span>
      </div>
      <div class="stat-cell">
        <span class="stat-number" id="statToday">0</span>
        <span class="stat-label">Due today</span>
      </div>
      <div class="stat-cell">
        <span class="stat-number" id="statWeek">0</span>
        <span class="stat-label">This week</span>
      </div>
      <div class="stat-cell">
        <span class="stat-number" id="statNotes">0</span>
        <span class="stat-label">Notes</span>
      </div>
    </div>
  </div>

  <!-- MAIN LAYOUT -->
  <div class="main-grid">

    <!-- LEFT: PLANNER -->
    <div>
      <div class="card planner-card">
        <div class="planner-header">
          <span class="planner-title">Planner</span>
        </div>

        <div class="filter-strip">
          <button class="chip active" data-filter="all">All</button>
          <button class="chip" data-filter="today">Today</button>
          <button class="chip" data-filter="tomorrow">Tomorrow</button>
          <button class="chip" data-filter="this_week">This week</button>
          <button class="chip" data-filter="academic">Academic</button>
          <button class="chip" data-filter="reminders">Reminders</button>
          <button class="chip" data-filter="completed">Completed</button>
          <button class="chip" data-filter="notes">Notes</button>
        </div>

        <div class="task-feed" id="taskFeed">
          <div class="empty-feed">Connecting to planner...</div>
        </div>
      </div>

      <!-- NOTES + COMPLETED -->
      <div class="secondary-row">
        <div class="card mini-card">
          <div class="mini-title">Notes</div>
          <div class="mini-feed" id="notesFeed">
            <div class="empty-feed">No notes yet.</div>
          </div>
        </div>
        <div class="card mini-card">
          <div class="mini-title">Completed</div>
          <div class="mini-feed" id="completedFeed">
            <div class="empty-feed">No completed tasks yet.</div>
          </div>
        </div>
      </div>
    </div>

    <!-- RIGHT: CONSOLE -->
    <div class="card console-card">
      <div class="console-title">Voice &amp; Command</div>

      <!-- MIC -->
      <div class="mic-area">
        <div class="mic-wrap" id="micWrap">
          <div class="mic-ripple"></div>
          <button class="mic-btn" id="micBtn" title="Tap to speak">
            <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" color="#c8f55a">
              <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
              <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
              <line x1="12" y1="19" x2="12" y2="23"/>
              <line x1="8" y1="23" x2="16" y2="23"/>
            </svg>
          </button>
        </div>
        <span class="mic-hint" id="micHint">TAP TO SPEAK</span>
      </div>

      <!-- TRANSCRIPT -->
      <div class="transcript-box" id="transcript">Tap the mic or type a command below.</div>

      <!-- REPLY -->
      <div class="reply-box" id="replyBox">
        <span class="zt-prefix">ZeroType</span>
        <span id="replyText">Waiting for your command.</span>
      </div>

      <div class="agent-panel">
        <div class="agent-header">
          <span class="agent-title">Business dispatcher</span>
          <span class="inline-pill" id="dispatcherMode">local</span>
        </div>
        <div class="agent-subtext" id="dispatcherText">Business actions will be drafted here before dispatch.</div>
      </div>

      <div class="agent-panel">
        <div class="agent-header">
          <span class="agent-title">Pending approvals</span>
          <span class="inline-pill" id="draftCount">0 drafts</span>
        </div>
        <div class="draft-stack" id="draftFeed">
          <div class="empty-feed">No drafts waiting for approval.</div>
        </div>
      </div>

      <!-- STATUS -->
      <div class="status-line">
        <div class="status-spinner" id="spinner"></div>
        <span id="statusText">Ready.</span>
      </div>

      <!-- TEXT INPUT -->
      <div class="input-area">
        <textarea
          class="cmd-input"
          id="cmdInput"
          placeholder="type: remind me to join the lab at 4 PM&#10;or: add task submit ML report by Friday"
        ></textarea>
        <button class="run-btn" id="runBtn">Run</button>
      </div>

      <!-- EXAMPLES -->
      <div>
        <div class="examples-label">Quick commands</div>
        <div class="example-grid">
          <button class="example-btn" data-cmd="Add task submit ML report by Friday 11 PM">Add task submit ML report by Friday 11 PM</button>
          <button class="example-btn" data-cmd="What are my tasks for Friday?">What are my tasks for Friday?</button>
          <button class="example-btn" data-cmd="Remind me to join the lab at 4 PM">Remind me to join the lab at 4 PM</button>
          <button class="example-btn" data-cmd="Add note project demo in room 204">Add note project demo in room 204</button>
          <button class="example-btn" data-cmd="Email Priya about tomorrow's client review">Email Priya about tomorrow's client review</button>
          <button class="example-btn" data-cmd="Prepare a weekly report for leadership">Prepare a weekly report for leadership</button>
          <button class="example-btn" data-cmd="What should I focus on next?">What should I focus on next?</button>
          <button class="example-btn" data-cmd="Mark complete submit ML report">Mark complete submit ML report</button>
        </div>
      </div>

      <!-- ACTIONS -->
      <div class="action-row">
        <button class="action-btn" id="briefingBtn">Morning briefing</button>
        <button class="action-btn" id="conflictBtn">Demo conflict</button>
        <button class="action-btn danger" id="clearBtn">Clear data</button>
      </div>

      <div class="agent-panel">
        <div class="agent-header">
          <span class="agent-title">Action log</span>
          <span class="inline-pill">audit trail</span>
        </div>
        <div class="log-stack" id="logFeed">
          <div class="empty-feed">No business actions logged yet.</div>
        </div>
      </div>

      <div class="agent-panel">
        <div class="agent-header">
          <span class="agent-title">Contacts</span>
          <span class="inline-pill" id="contactCount">0 contacts</span>
        </div>
        <form class="agent-form" id="contactForm">
          <input id="contactName" type="text" placeholder="Name, e.g. Priya">
          <input id="contactValue" type="text" placeholder="Email, e.g. priya@company.com">
          <button class="small-btn" type="submit">Save contact</button>
        </form>
        <div class="log-stack" id="contactFeed">
          <div class="empty-feed">No contacts saved yet.</div>
        </div>
      </div>

      <div class="footer-hint">Chrome / Edge for mic access. Typed commands always work.</div>
    </div>

  </div>
</main>

<script>
  /* ── REFS ── */
  const micBtn       = document.getElementById('micBtn');
  const micWrap      = document.getElementById('micWrap');
  const micHint      = document.getElementById('micHint');
  const transcript   = document.getElementById('transcript');
  const replyText    = document.getElementById('replyText');
  const spinner      = document.getElementById('spinner');
  const statusText   = document.getElementById('statusText');
  const briefingText = document.getElementById('briefingText');
  const briefingSub  = document.getElementById('briefingSub');
  const cmdInput     = document.getElementById('cmdInput');
  const runBtn       = document.getElementById('runBtn');
  const taskFeed     = document.getElementById('taskFeed');
  const notesFeed    = document.getElementById('notesFeed');
  const completedFeed= document.getElementById('completedFeed');
  const replyBox      = document.getElementById('replyBox');
  const draftFeed     = document.getElementById('draftFeed');
  const logFeed       = document.getElementById('logFeed');
  const draftCount    = document.getElementById('draftCount');
  const dispatcherMode= document.getElementById('dispatcherMode');
  const dispatcherText= document.getElementById('dispatcherText');
  const contactForm   = document.getElementById('contactForm');
  const contactName   = document.getElementById('contactName');
  const contactValue  = document.getElementById('contactValue');
  const contactFeed   = document.getElementById('contactFeed');
  const contactCount  = document.getElementById('contactCount');

  let dashState   = null;
  let activeFilter= 'all';

  /* ── UTILS ── */
  function esc(v) {
    return String(v ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  }
  function setStatus(msg, busy) {
    statusText.textContent = msg;
    spinner.classList.toggle('active', !!busy);
  }

  /* ── STAT UPDATE ── */
  function updateStats(s) {
    const set = (id, val) => {
      const el = document.getElementById(id);
      el.textContent = val ?? 0;
      el.classList.toggle('highlight', (val ?? 0) > 0);
    };
    set('statPending', s.pending_count);
    set('statToday',   s.today_count);
    set('statWeek',    s.week_count);
    set('statNotes',   s.notes_count);
  }

  /* ── TASK RENDER ── */
  function taskHTML(task) {
    const urg   = task.urgency || 'later';
    const meta  = [task.category || 'general', task.deadline || 'no deadline'].join(' · ');
    const flag  = task.conflict_hint
      ? `<div class="conflict-flag">⚑ ${esc(task.conflict_hint)}</div>` : '';
    return `<div class="task-row">
      <span class="urgency-dot ${urg}"></span>
      <div class="task-info">
        <div class="task-name">${esc(task.task)}</div>
        <div class="task-meta-row">${esc(meta)}</div>
        ${flag}
      </div>
      <span class="badge ${urg}">${urg}</span>
    </div>`;
  }

  function noteHTML(item) {
    return `<div class="mini-item">
      <div class="mini-item-name">${esc(item.note)}</div>
      <div class="mini-item-meta">${esc(item.created_at || 'saved')}</div>
    </div>`;
  }

  function completedHTML(item) {
    return `<div class="mini-item">
      <div class="mini-item-name">${esc(item.task)}</div>
      <div class="mini-item-meta">${esc((item.category||'general') + ' · ' + (item.deadline||'no deadline'))}</div>
    </div>`;
  }

  /* ── FILTER RENDER ── */
  function draftHTML(draft) {
    const payload = draft.payload || {};
    const preview = payload.preview ? esc(payload.preview) : '';
    const status = draft.delivery_status || draft.status || 'draft';
    const actionLabel = status === 'failed' || status === 'resolution_required' ? 'Retry' : 'Approve';
    const actionName = status === 'failed' || status === 'resolution_required' ? 'retry' : 'approve';
    const detail = draft.intent === 'send_email'
      ? `${payload.recipient || 'team'} - ${payload.subject || 'no subject'}`
      : `${payload.report_type || 'report'} - ${payload.audience || 'stakeholders'}`;
    return `<div class="draft-card">
      <div class="draft-title">${esc(draft.summary || draft.intent || 'Draft')}</div>
      <div class="draft-meta">#${esc(draft.id)} - ${esc(draft.dispatch_target || 'local')} - ${esc(detail)} - ${esc(status)}</div>
      ${preview ? `<div class="draft-preview">${preview}</div>` : ''}
      <div class="draft-actions">
        <button class="mini-action approve" data-draft-action="${actionName}" data-draft-id="${esc(draft.id)}">${actionLabel}</button>
        <button class="mini-action reject" data-draft-action="reject" data-draft-id="${esc(draft.id)}">Reject</button>
      </div>
    </div>`;
  }

  function logHTML(item) {
    const details = item.details || {};
    const detailText = details.preview || details.local_message || details.response || '';
    return `<div class="log-card">
      <div class="log-title">${esc(item.message || item.event_type || 'log')}</div>
      <div class="log-meta">${esc((item.status || 'status') + ' - ' + (item.created_at || 'now'))}</div>
      ${detailText ? `<div class="log-detail">${esc(detailText)}</div>` : ''}
    </div>`;
  }

  function contactHTML(item) {
    return `<div class="contact-card">
      <div class="contact-name">${esc(item.name || 'Contact')}</div>
      <div class="contact-meta">${esc((item.channel || 'email') + ' - ' + (item.value || 'missing'))}</div>
    </div>`;
  }

  function getItems(filter) {
    if (!dashState) return [];
    if (filter === 'completed') return dashState.completed || [];
    if (filter === 'notes')     return dashState.notes || [];
    if (filter === 'all')       return dashState.all_tasks || [];
    return dashState.filters?.[filter] || [];
  }

  function renderFilter() {
    const items = getItems(activeFilter);
    if (activeFilter === 'notes') {
      taskFeed.innerHTML = items.length
        ? items.map(i => `<div class="task-row">
            <span class="urgency-dot" style="background:var(--blue)"></span>
            <div class="task-info">
              <div class="task-name">${esc(i.note)}</div>
              <div class="task-meta-row">${esc(i.created_at||'saved')}</div>
            </div>
            <span class="badge note">note</span>
          </div>`).join('')
        : '<div class="empty-feed">No notes yet.</div>';
      return;
    }
    if (activeFilter === 'completed') {
      taskFeed.innerHTML = items.length
        ? items.map(i => `<div class="task-row">
            <span class="urgency-dot" style="background:var(--accent)"></span>
            <div class="task-info">
              <div class="task-name">${esc(i.task)}</div>
              <div class="task-meta-row">${esc((i.category||'general')+' · '+(i.deadline||'—'))}</div>
            </div>
            <span class="badge done">done</span>
          </div>`).join('')
        : '<div class="empty-feed">No completed tasks yet.</div>';
      return;
    }
    taskFeed.innerHTML = items.length
      ? items.map(taskHTML).join('')
      : `<div class="empty-feed">Nothing in "${activeFilter.replace('_',' ')}". Add a task with voice or text.</div>`;
  }

  function renderSidePanels() {
    const notes     = dashState?.notes     || [];
    const completed = dashState?.completed || [];
    notesFeed.innerHTML = notes.length
      ? notes.slice(0,4).map(noteHTML).join('')
      : '<div class="empty-feed">No notes yet.</div>';
    completedFeed.innerHTML = completed.length
      ? completed.slice(0,4).map(completedHTML).join('')
      : '<div class="empty-feed">Mark a task complete and it appears here.</div>';
  }

  function renderBusinessPanels() {
    const drafts = dashState?.drafts || [];
    const recentDrafts = dashState?.recent_drafts || [];
    const logs = dashState?.logs || [];
    const contacts = dashState?.contacts || [];
    const dispatcher = dashState?.dispatcher || {};

    draftCount.textContent = `${drafts.length} draft${drafts.length === 1 ? '' : 's'}`;
    const draftItems = drafts.length ? drafts : recentDrafts.filter(item => ['failed', 'resolution_required', 'pending'].includes(item.delivery_status || item.status)).slice(0, 8);
    draftFeed.innerHTML = draftItems.length
      ? draftItems.map(draftHTML).join('')
      : '<div class="empty-feed">No drafts waiting for approval.</div>';

    logFeed.innerHTML = logs.length
      ? logs.map(logHTML).join('')
      : '<div class="empty-feed">No business actions logged yet.</div>';

    contactCount.textContent = `${contacts.length} contact${contacts.length === 1 ? '' : 's'}`;
    contactFeed.innerHTML = contacts.length
      ? contacts.map(contactHTML).join('')
      : '<div class="empty-feed">No contacts saved yet.</div>';

    dispatcherMode.textContent = dispatcher.mode || 'local';
    dispatcherText.textContent = dispatcher.n8n_enabled
      ? 'Approved actions will post to your configured n8n webhook.'
      : (dispatcher.smtp_enabled
        ? 'Approved email drafts can send through SMTP; reports still fall back to n8n or local mode.'
        : 'No n8n webhook or SMTP configured, so approved actions execute in local dispatcher mode.');
  }

  function applyResponseState(data) {
    const preview = data.dispatched?.preview;
    replyText.textContent = preview ? `${data.reply || 'Done.'}\n\n${preview}` : (data.reply || 'Done.');
    replyBox.classList.toggle('awaiting', ['awaiting_confirmation', 'resolution_required'].includes(data.status));
    if (data.status === 'awaiting_confirmation') {
      setStatus('Draft created. Approval required.', false);
    } else if (data.status === 'resolution_required') {
      setStatus('Draft needs a saved contact before delivery.', false);
    } else {
      setStatus('Done.', false);
    }
  }

  /* ── DASHBOARD ── */
  async function loadDashboard() {
    try {
      const res  = await fetch('/dashboard');
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'failed');
      dashState = data;
      updateStats(data.stats || {});
      renderSidePanels();
      renderBusinessPanels();
      renderFilter();
      briefingText.textContent = data.briefing || "You're all clear. Go build something.";
      briefingText.style.animation = 'none';
      void briefingText.offsetWidth;
      briefingText.style.animation = '';
    } catch (e) {
      taskFeed.innerHTML = `<div class="empty-feed">Dashboard error: ${esc(e.message)}</div>`;
    }
  }

  /* ── RUN COMMAND ── */
  async function runCommand(text) {
    setStatus('Processing...', true);
    transcript.textContent = text;
    try {
      const res  = await fetch('/command', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'failed');
      applyResponseState(data);
      cmdInput.value = text;
      await loadDashboard();
      if ('speechSynthesis' in window && data.reply) {
        const u = new SpeechSynthesisUtterance(data.reply);
        u.rate = 1.04;
        speechSynthesis.cancel();
        speechSynthesis.speak(u);
      }
    } catch (e) {
      replyText.textContent = 'Error: ' + e.message;
      replyBox.classList.remove('awaiting');
      setStatus('Command failed. Try again.', false);
    }
  }

  /* ── INIT ── */
  loadDashboard();

  /* ── SPEECH ── */
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recog = null, listening = false;

  if (SR) {
    recog = new SR();
    recog.lang = 'en-US';
    recog.interimResults = true;
    recog.maxAlternatives = 1;

    recog.onresult = async (e) => {
      const text = Array.from(e.results).map(r => r[0].transcript).join('');
      transcript.textContent = text;
      if (e.results[e.results.length-1].isFinal) {
        try { await runCommand(text); }
        finally {
          micBtn.classList.remove('recording');
          micWrap.classList.remove('recording');
          micHint.textContent = 'TAP TO SPEAK';
          listening = false;
        }
      }
    };
    recog.onend  = () => {
      micBtn.classList.remove('recording');
      micWrap.classList.remove('recording');
      micHint.textContent = 'TAP TO SPEAK';
      listening = false;
    };
    recog.onerror = (e) => {
      setStatus('Mic error: ' + e.error, false);
      micBtn.classList.remove('recording');
      micWrap.classList.remove('recording');
      micHint.textContent = 'TAP TO SPEAK';
      listening = false;
    };
  } else {
    setStatus('Speech not supported — use Chrome or Edge, or type below.', false);
    micBtn.disabled = true;
    micBtn.style.opacity = '0.4';
  }

  micBtn.addEventListener('click', () => {
    if (!recog) return;
    if (!listening) {
      replyText.textContent = 'Listening...';
      transcript.textContent = '...';
      setStatus('Speak now — ZeroType is listening.', false);
      micBtn.classList.add('recording');
      micWrap.classList.add('recording');
      micHint.textContent = 'LISTENING...';
      recog.start();
      listening = true;
    } else {
      recog.stop();
    }
  });

  /* ── TEXT INPUT ── */
  runBtn.addEventListener('click', () => {
    const t = cmdInput.value.trim();
    if (!t) { setStatus('Type a command first.', false); return; }
    runCommand(t);
  });
  cmdInput.addEventListener('keydown', e => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault(); runBtn.click();
    }
  });

  /* ── EXAMPLE BUTTONS ── */
  document.querySelectorAll('.example-btn').forEach(btn => {
    btn.addEventListener('click', () => runCommand(btn.dataset.cmd));
  });

  /* ── FILTER CHIPS ── */
  draftFeed.addEventListener('click', async (event) => {
    const btn = event.target.closest('[data-draft-action]');
    if (!btn) return;
    const draftId = btn.dataset.draftId;
    const action = btn.dataset.draftAction;
    const actionText = action === 'approve' ? 'Approving draft...' : action === 'retry' ? 'Retrying draft...' : 'Rejecting draft...';
    setStatus(actionText, true);
    try {
      const res = await fetch(`/drafts/${draftId}/${action}`, { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Draft action failed');
      applyResponseState(data);
      await loadDashboard();
    } catch (e) {
      replyText.textContent = 'Error: ' + e.message;
      replyBox.classList.remove('awaiting');
      setStatus('Draft action failed.', false);
    }
  });

  contactForm.addEventListener('submit', async (event) => {
    event.preventDefault();
    const name = contactName.value.trim();
    const value = contactValue.value.trim();
    if (!name || !value) {
      setStatus('Add both a contact name and email.', false);
      return;
    }
    setStatus('Saving contact...', true);
    try {
      const res = await fetch('/contacts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, value, channel: 'email', label: 'primary' })
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'Contact save failed');
      replyText.textContent = `Saved contact ${data.contact.name} -> ${data.contact.value}.`;
      replyBox.classList.remove('awaiting');
      contactName.value = '';
      contactValue.value = '';
      setStatus('Contact saved.', false);
      await loadDashboard();
    } catch (e) {
      replyText.textContent = 'Error: ' + e.message;
      setStatus('Contact save failed.', false);
    }
  });

  document.querySelectorAll('.chip').forEach(chip => {
    chip.addEventListener('click', () => {
      activeFilter = chip.dataset.filter;
      document.querySelectorAll('.chip').forEach(c => c.classList.remove('active'));
      chip.classList.add('active');
      renderFilter();
    });
  });

  /* ── ACTION BUTTONS ── */
  document.getElementById('briefingBtn').addEventListener('click', () => runCommand('morning briefing'));

  document.getElementById('conflictBtn').addEventListener('click', async () => {
    await runCommand('Add task submit AI report by Friday 11 PM');
    await runCommand('Add task send final PPT by Friday 11 PM');
    activeFilter = 'all';
    document.querySelectorAll('.chip').forEach(c => c.classList.toggle('active', c.dataset.filter==='all'));
    renderFilter();
  });

  document.getElementById('clearBtn').addEventListener('click', async () => {
    if (!confirm('Clear all tasks and notes for a clean demo state?')) return;
    setStatus('Resetting...', true);
    try {
      const res  = await fetch('/reset', { method: 'POST' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || 'reset failed');
      replyText.textContent = data.reply;
      setStatus('Cleared.', false);
      briefingText.textContent = "You're all clear. Ready for a fresh run.";
      await loadDashboard();
    } catch (e) {
      replyText.textContent = 'Error: ' + e.message;
      setStatus('Reset failed.', false);
    }
  });
</script>
</body>
</html>
"""

LOGIN_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>ZeroType Login</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=JetBrains+Mono:wght@400;500&family=Geist:wght@300;400;500&display=swap" rel="stylesheet">
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    :root {
      --bg: #0e0f11;
      --bg1: #141518;
      --bg2: #1b1d21;
      --border: rgba(255,255,255,0.08);
      --text: #e8e6e0;
      --text2: #8c8a83;
      --text3: #55534e;
      --accent: #c8f55a;
      --accent2: rgba(200,245,90,0.12);
      --danger: #f4614a;
      --mono: 'JetBrains Mono', monospace;
      --sans: 'Geist', sans-serif;
      --serif: 'DM Serif Display', serif;
    }
    body {
      min-height: 100vh;
      font-family: var(--sans);
      color: var(--text);
      background:
        radial-gradient(circle at top left, rgba(200,245,90,0.08), transparent 28%),
        radial-gradient(circle at bottom right, rgba(90,180,245,0.08), transparent 26%),
        var(--bg);
      display: grid;
      place-items: center;
      padding: 28px;
    }
    .shell {
      width: min(1040px, 100%);
      display: grid;
      grid-template-columns: 1.05fr 0.95fr;
      gap: 18px;
    }
    .card {
      background: var(--bg1);
      border: 1px solid var(--border);
      border-radius: 22px;
      overflow: hidden;
    }
    .story {
      padding: 34px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      min-height: 620px;
    }
    .eyebrow {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      letter-spacing: 0.10em;
      text-transform: uppercase;
      margin-bottom: 16px;
    }
    h1 {
      font-family: var(--serif);
      font-size: clamp(3rem, 5vw, 4.8rem);
      line-height: 0.92;
      letter-spacing: -0.04em;
      margin-bottom: 14px;
    }
    .lead {
      color: var(--text2);
      line-height: 1.75;
      max-width: 44ch;
      margin-bottom: 24px;
    }
    .pill-row {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
    }
    .pill {
      padding: 9px 12px;
      border-radius: 999px;
      border: 1px solid var(--border);
      background: rgba(255,255,255,0.02);
      color: var(--text2);
      font-size: 13px;
    }
    .quote {
      padding-top: 34px;
      border-top: 1px solid var(--border);
      color: var(--text2);
      line-height: 1.7;
    }
    .quote strong {
      color: var(--accent);
      display: block;
      margin-bottom: 12px;
      font-family: var(--mono);
      font-size: 12px;
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }
    .login {
      padding: 34px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      min-height: 620px;
      background:
        linear-gradient(180deg, rgba(255,255,255,0.01), rgba(255,255,255,0)),
        var(--bg2);
    }
    .login h2 {
      font-family: var(--serif);
      font-size: 2rem;
      margin-bottom: 10px;
    }
    .login p {
      color: var(--text2);
      line-height: 1.65;
      margin-bottom: 24px;
    }
    form {
      display: grid;
      gap: 14px;
    }
    label {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }
    input {
      width: 100%;
      border-radius: 16px;
      border: 1px solid var(--border);
      background: #101113;
      color: var(--text);
      font: inherit;
      padding: 15px 16px;
      outline: none;
    }
    input:focus {
      border-color: rgba(200,245,90,0.35);
      box-shadow: 0 0 0 1px rgba(200,245,90,0.12);
    }
    .btn {
      margin-top: 8px;
      border: none;
      border-radius: 16px;
      padding: 15px 18px;
      background: var(--accent);
      color: #151711;
      font-family: var(--mono);
      font-weight: 500;
      cursor: pointer;
    }
    .hint {
      margin-top: 16px;
      color: var(--text3);
      font-size: 13px;
      line-height: 1.6;
    }
    .error {
      margin-bottom: 14px;
      border: 1px solid rgba(244,97,74,0.22);
      background: rgba(244,97,74,0.08);
      color: #ffb4a9;
      padding: 12px 14px;
      border-radius: 14px;
      line-height: 1.5;
    }
    @media (max-width: 900px) {
      .shell { grid-template-columns: 1fr; }
      .story, .login { min-height: auto; }
    }
  </style>
</head>
<body>
  <main class="shell">
    <section class="card story">
      <div>
        <div class="eyebrow">Captcha Kings · ZeroType</div>
        <h1>Plan faster.<br>Think less.</h1>
        <p class="lead">
          ZeroType is your student-first planner for tasks, reminders, notes, and next-step suggestions.
          The same dark frame, the same voice-first product, now with a polished sign-in experience.
        </p>
        <div class="pill-row">
          <span class="pill">Task capture</span>
          <span class="pill">Morning briefing</span>
          <span class="pill">Notes and reminders</span>
          <span class="pill">Conflict-aware planning</span>
        </div>
      </div>
      <div class="quote">
        <strong>Why ZeroType</strong>
        Other apps store information. ZeroType turns natural student input into organized action. Sign in to open your planner workspace.
      </div>
    </section>

    <section class="card login">
      <div>
        <h2>Welcome back</h2>
        <p>Use any demo email and password to enter the planner. This keeps the flow realistic without adding heavy backend auth complexity before the hackathon.</p>
        {{ error_block|safe }}
        <form method="post" action="/login">
          <div>
            <label for="email">Email</label>
            <input id="email" name="email" type="email" placeholder="student@college.edu" required>
          </div>
          <div>
            <label for="password">Password</label>
            <input id="password" name="password" type="password" placeholder="Enter password" required>
          </div>
          <button class="btn" type="submit">Enter ZeroType</button>
        </form>
        <div class="hint">
          Demo account: demo@zerotype.ai / demo12345
        </div>
        <div class="hint">
          New here? <a href="/register" style="color: var(--accent); text-decoration: none;">Create an account</a>
        </div>
      </div>
    </section>
  </main>
</body>
</html>
"""

REGISTER_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Create ZeroType Account</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=DM+Serif+Display:ital@0;1&family=JetBrains+Mono:wght@400;500&family=Geist:wght@300;400;500&display=swap" rel="stylesheet">
  <style>
    *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
    :root {
      --bg: #0e0f11;
      --bg1: #141518;
      --bg2: #1b1d21;
      --border: rgba(255,255,255,0.08);
      --text: #e8e6e0;
      --text2: #8c8a83;
      --text3: #55534e;
      --accent: #c8f55a;
      --danger: #f4614a;
      --mono: 'JetBrains Mono', monospace;
      --sans: 'Geist', sans-serif;
      --serif: 'DM Serif Display', serif;
    }
    body {
      min-height: 100vh;
      font-family: var(--sans);
      color: var(--text);
      background:
        radial-gradient(circle at top left, rgba(200,245,90,0.08), transparent 28%),
        radial-gradient(circle at bottom right, rgba(90,180,245,0.08), transparent 26%),
        var(--bg);
      display: grid;
      place-items: center;
      padding: 28px;
    }
    .shell {
      width: min(1040px, 100%);
      display: grid;
      grid-template-columns: 1.05fr 0.95fr;
      gap: 18px;
    }
    .card {
      background: var(--bg1);
      border: 1px solid var(--border);
      border-radius: 22px;
      overflow: hidden;
    }
    .story {
      padding: 34px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      min-height: 680px;
    }
    .eyebrow {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      letter-spacing: 0.10em;
      text-transform: uppercase;
      margin-bottom: 16px;
    }
    h1 {
      font-family: var(--serif);
      font-size: clamp(3rem, 5vw, 4.8rem);
      line-height: 0.92;
      letter-spacing: -0.04em;
      margin-bottom: 14px;
    }
    .lead {
      color: var(--text2);
      line-height: 1.75;
      max-width: 44ch;
      margin-bottom: 24px;
    }
    .list {
      display: grid;
      gap: 12px;
      margin-top: 14px;
    }
    .list-item {
      padding: 12px 14px;
      border-radius: 14px;
      border: 1px solid var(--border);
      background: rgba(255,255,255,0.02);
      color: var(--text2);
      line-height: 1.6;
    }
    .register {
      padding: 34px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      min-height: 680px;
      background:
        linear-gradient(180deg, rgba(255,255,255,0.01), rgba(255,255,255,0)),
        var(--bg2);
    }
    .register h2 {
      font-family: var(--serif);
      font-size: 2rem;
      margin-bottom: 10px;
    }
    .register p {
      color: var(--text2);
      line-height: 1.65;
      margin-bottom: 24px;
    }
    form {
      display: grid;
      gap: 14px;
    }
    label {
      font-family: var(--mono);
      font-size: 11px;
      color: var(--text3);
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }
    input {
      width: 100%;
      border-radius: 16px;
      border: 1px solid var(--border);
      background: #101113;
      color: var(--text);
      font: inherit;
      padding: 15px 16px;
      outline: none;
    }
    input:focus {
      border-color: rgba(200,245,90,0.35);
      box-shadow: 0 0 0 1px rgba(200,245,90,0.12);
    }
    .btn {
      margin-top: 8px;
      border: none;
      border-radius: 16px;
      padding: 15px 18px;
      background: var(--accent);
      color: #151711;
      font-family: var(--mono);
      font-weight: 500;
      cursor: pointer;
    }
    .hint {
      margin-top: 16px;
      color: var(--text3);
      font-size: 13px;
      line-height: 1.6;
    }
    .error {
      margin-bottom: 14px;
      border: 1px solid rgba(244,97,74,0.22);
      background: rgba(244,97,74,0.08);
      color: #ffb4a9;
      padding: 12px 14px;
      border-radius: 14px;
      line-height: 1.5;
    }
    @media (max-width: 900px) {
      .shell { grid-template-columns: 1fr; }
      .story, .register { min-height: auto; }
    }
  </style>
</head>
<body>
  <main class="shell">
    <section class="card story">
      <div>
        <div class="eyebrow">Captcha Kings · ZeroType</div>
        <h1>Create your<br>planner space.</h1>
        <p class="lead">
          Register once and get a dedicated ZeroType workspace for tasks, reminders, notes, and your daily planning rhythm.
        </p>
        <div class="list">
          <div class="list-item">Capture academic deadlines quickly.</div>
          <div class="list-item">Save notes and reminders in one place.</div>
          <div class="list-item">See priorities, progress, and conflicts clearly.</div>
        </div>
      </div>
      <div class="hint">
        Already have an account? <a href="/login" style="color: var(--accent); text-decoration: none;">Sign in here</a>
      </div>
    </section>

    <section class="card register">
      <div>
        <h2>Create account</h2>
        <p>Set up a simple local account for the demo. Your credentials are stored locally, not in the cloud.</p>
        {{ error_block|safe }}
        <form method="post" action="/register">
          <div>
            <label for="name">Full name</label>
            <input id="name" name="name" type="text" placeholder="Aayush Dhawan" required>
          </div>
          <div>
            <label for="email">Email</label>
            <input id="email" name="email" type="email" placeholder="student@college.edu" required>
          </div>
          <div>
            <label for="password">Password</label>
            <input id="password" name="password" type="password" placeholder="Create password" required>
          </div>
          <div>
            <label for="confirm_password">Confirm password</label>
            <input id="confirm_password" name="confirm_password" type="password" placeholder="Repeat password" required>
          </div>
          <button class="btn" type="submit">Create ZeroType account</button>
        </form>
      </div>
    </section>
  </main>
</body>
</html>
"""


def _ensure_zt():
    global zt
    if zt is None:
        zt = ZeroType()
    return zt


_ensure_demo_user()


def _current_user_email() -> str:
    return session.get("user_email", "demo@zerotype.ai")


def _task_urgency(task: dict) -> str:
    deadline_dt = task.get("deadline_dt")
    if not deadline_dt:
        return "later"

    parsed = datetime.datetime.fromisoformat(deadline_dt)
    hours_away = (parsed - datetime.datetime.now()).total_seconds() / 3600
    if hours_away < 24:
        return "urgent"
    if hours_away < 48:
        return "today"
    return "later"


def _conflict_hints(tasks: list[dict]) -> dict[str, str]:
    counts = {}
    for task in tasks:
        deadline_dt = task.get("deadline_dt")
        if deadline_dt:
            counts[deadline_dt] = counts.get(deadline_dt, 0) + 1

    hints = {}
    for task in tasks:
        deadline_dt = task.get("deadline_dt")
        if deadline_dt and counts.get(deadline_dt, 0) > 1:
            hints[task["task"]] = f"Shared slot with {counts[deadline_dt] - 1} other task"
    return hints


def _serialize_task(task: dict, conflict_hints: dict[str, str] | None = None) -> dict:
    payload = {
        "task": task["task"],
        "deadline": task.get("deadline"),
        "deadline_dt": task.get("deadline_dt"),
        "category": task.get("category", "general"),
        "urgency": _task_urgency(task),
    }
    if conflict_hints and task["task"] in conflict_hints:
        payload["conflict_hint"] = conflict_hints[task["task"]]
    return payload


def _serialize_log(log: dict) -> dict:
    return {
        "id": log.get("id"),
        "draft_id": log.get("draft_id"),
        "event_type": log.get("event_type"),
        "status": log.get("status"),
        "message": log.get("message"),
        "details": log.get("details", {}),
        "created_at": log.get("created_at"),
    }


def _serialize_contact(contact: dict) -> dict:
    return {
        "id": contact.get("id"),
        "name": contact.get("name"),
        "channel": contact.get("channel"),
        "value": contact.get("value"),
        "label": contact.get("label"),
        "is_default": contact.get("is_default", False),
    }


def _serialize_attempt(attempt: dict) -> dict:
    return {
        "id": attempt.get("id"),
        "draft_id": attempt.get("draft_id"),
        "adapter": attempt.get("adapter"),
        "status": attempt.get("status"),
        "attempt_number": attempt.get("attempt_number"),
        "error_text": attempt.get("error_text"),
        "next_retry_at": attempt.get("next_retry_at"),
        "created_at": attempt.get("created_at"),
    }


def _dashboard_payload():
    current = _ensure_zt()
    user_email = _current_user_email()
    all_tasks = current.db.get_tasks("all", user_email=user_email)
    conflict_hints = _conflict_hints(all_tasks)
    all_serialized = [_serialize_task(task, conflict_hints) for task in all_tasks]
    all_serialized.sort(key=lambda item: ({"urgent": 0, "today": 1, "later": 2}[item["urgency"]], item.get("deadline_dt") or "9999"))

    filters = {}
    for name in ["today", "tomorrow", "this_week", "academic", "reminders"]:
        filters[name] = [_serialize_task(task, conflict_hints) for task in current.db.get_tasks(name, user_email=user_email)]

    completed = current.db.get_completed_tasks(12, user_email=user_email)
    notes = current.db.get_notes(12, user_email=user_email)
    drafts = current.db.get_pending_drafts(user_email=user_email, limit=8)
    recent_drafts = current.db.get_recent_drafts(user_email=user_email, limit=12)
    logs = current.db.get_action_logs(user_email=user_email, limit=16)
    contacts = current.db.get_contacts(user_email=user_email, limit=20)
    attempts = current.db.get_delivery_attempts(user_email=user_email, limit=20)

    briefing = "Good morning. You're all clear today."
    if all_serialized:
        top = all_serialized[0]
        briefing = f"Good morning. Start with {top['task']}" + (f" by {top['deadline']}." if top.get("deadline") else ".")

    return {
        "briefing": briefing,
        "all_tasks": all_serialized,
        "filters": filters,
        "completed": completed,
        "notes": notes,
        "drafts": drafts,
        "recent_drafts": recent_drafts,
        "logs": [_serialize_log(log) for log in logs],
        "contacts": [_serialize_contact(contact) for contact in contacts],
        "delivery_attempts": [_serialize_attempt(attempt) for attempt in attempts],
        "dispatcher": {
            "mode": getattr(current, "dispatch_mode", "local"),
            "n8n_enabled": bool(getattr(current, "n8n_webhook_url", "")),
            "smtp_enabled": bool(getattr(current, "smtp_host", "") and getattr(current, "smtp_from", "")),
        },
        "stats": {
            "pending_count": len(all_serialized),
            "today_count": len(filters["today"]),
            "week_count": len(filters["this_week"]),
            "urgent_count": len([task for task in all_serialized if task["urgency"] == "urgent"]),
            "notes_count": len(notes),
            "draft_count": len(drafts),
            "contact_count": len(contacts),
        },
    }


@app.route("/")
def index():
    if not session.get("logged_in"):
        return redirect(url_for("login"))
    return render_template_string(HTML)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""
    if request.method == "POST":
        email = str(request.form.get("email", "")).strip()
        password = str(request.form.get("password", "")).strip()
        users = _load_users()
        user = users.get(email)
        if user and user.get("password_hash") == _hash_password(password):
            session["logged_in"] = True
            session["user_email"] = email
            session["user_name"] = user.get("name", email.split("@")[0])
            return redirect(url_for("index"))
        error = "Invalid email or password."

    error_block = f'<div class="error">{error}</div>' if error else ""
    return render_template_string(LOGIN_HTML, error_block=error_block)


@app.route("/register", methods=["GET", "POST"])
def register():
    error = ""
    if request.method == "POST":
        name = str(request.form.get("name", "")).strip()
        email = str(request.form.get("email", "")).strip().lower()
        password = str(request.form.get("password", "")).strip()
        confirm_password = str(request.form.get("confirm_password", "")).strip()

        if not all([name, email, password, confirm_password]):
            error = "Please fill in all fields."
        elif password != confirm_password:
            error = "Passwords do not match."
        elif len(password) < 6:
            error = "Password should be at least 6 characters."
        else:
            users = _load_users()
            if email in users:
                error = "An account with that email already exists."
            else:
                users[email] = {
                    "name": name,
                    "password_hash": _hash_password(password),
                }
                _save_users(users)
                session["logged_in"] = True
                session["user_email"] = email
                session["user_name"] = name
                return redirect(url_for("index"))

    error_block = f'<div class="error">{error}</div>' if error else ""
    return render_template_string(REGISTER_HTML, error_block=error_block)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
def dashboard():
    try:
        return jsonify(_dashboard_payload())
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/tasks")
def get_tasks():
    try:
        return jsonify({"tasks": _dashboard_payload()["all_tasks"][:3]})
    except Exception as exc:
        return jsonify({"error": str(exc), "tasks": []}), 500


@app.route("/command", methods=["POST"])
def command():
    current = _ensure_zt()

    try:
        payload = request.get_json(silent=True) or {}
        text = str(payload.get("text", "")).strip()
        if not text:
            return jsonify({"error": "No command received"}), 400

        result = current.process_text_rich(text, user_email=_current_user_email())
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/drafts/<int:draft_id>/approve", methods=["POST"])
def approve_draft(draft_id: int):
    current = _ensure_zt()

    try:
        result = current.approve_draft(draft_id, user_email=_current_user_email())
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/drafts/<int:draft_id>/reject", methods=["POST"])
def reject_draft(draft_id: int):
    current = _ensure_zt()

    try:
        result = current.reject_draft(draft_id, user_email=_current_user_email())
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/drafts/<int:draft_id>/retry", methods=["POST"])
def retry_draft(draft_id: int):
    current = _ensure_zt()

    try:
        result = current.retry_draft(draft_id, user_email=_current_user_email())
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/contacts", methods=["GET", "POST"])
def contacts():
    current = _ensure_zt()
    user_email = _current_user_email()

    try:
        if request.method == "GET":
            return jsonify({"contacts": current.db.get_contacts(user_email=user_email, limit=50)})

        payload = request.get_json(silent=True) or {}
        name = str(payload.get("name", "")).strip()
        value = str(payload.get("value", "")).strip()
        channel = str(payload.get("channel", "email")).strip() or "email"
        label = str(payload.get("label", "primary")).strip() or "primary"
        if not name or not value:
            return jsonify({"error": "Both name and value are required."}), 400

        contact = current.db.add_contact(
            name=name,
            value=value,
            channel=channel,
            label=label,
            user_email=user_email,
        )
        current.db.log_action(
            event_type="contact",
            status="saved",
            message=f"Saved contact {name} ({value}).",
            user_email=user_email,
            detail=contact,
        )
        return jsonify({"contact": contact})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


@app.route("/reset", methods=["POST"])
def reset():
    current = _ensure_zt()

    try:
        user_email = _current_user_email()
        current.db.conn.execute("DELETE FROM tasks WHERE user_email=?", (user_email,))
        current.db.conn.execute("DELETE FROM notes WHERE user_email=?", (user_email,))
        current.db.conn.execute("DELETE FROM business_drafts WHERE user_email=?", (user_email,))
        current.db.conn.execute("DELETE FROM action_logs WHERE user_email=?", (user_email,))
        current.db.conn.execute("DELETE FROM contacts WHERE user_email=?", (user_email,))
        current.db.conn.execute("DELETE FROM delivery_attempts WHERE user_email=?", (user_email,))
        current.db.conn.commit()
        return jsonify({"reply": "Demo data cleared. You're ready for a fresh run."})
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500


if __name__ == "__main__":
    print("Starting ZeroType at http://localhost:5000")
    print("Open Chrome and allow microphone access.")
    app.run(debug=False, port=5000)
