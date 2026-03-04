#!/usr/bin/env python3
"""
SoftFactory Monitor — Eduardo Felype
Banco SQLite. Zero dependências externas.

  python3 softfactory.py
  Acesse: http://localhost:8000
"""

import json, uuid, time, threading, sqlite3, os, random
from http.server import HTTPServer, BaseHTTPRequestHandler
from datetime import datetime, timezone
from urllib.parse import urlparse, parse_qs
from contextlib import contextmanager

# ─── BANCO ────────────────────────────────────────────────────────────────────

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "softfactory.db")

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    with get_db() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS members (
            id         TEXT PRIMARY KEY,
            name       TEXT NOT NULL,
            role       TEXT NOT NULL DEFAULT '',
            avatar     TEXT NOT NULL DEFAULT '',
            color      TEXT NOT NULL DEFAULT '#5b8cff',
            status     TEXT NOT NULL DEFAULT 'online',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS sprints (
            id         TEXT PRIMARY KEY,
            name       TEXT NOT NULL,
            goal       TEXT NOT NULL DEFAULT '',
            start_date TEXT NOT NULL DEFAULT '',
            end_date   TEXT NOT NULL DEFAULT '',
            status     TEXT NOT NULL DEFAULT 'planned',
            created_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS tasks (
            id           TEXT PRIMARY KEY,
            title        TEXT NOT NULL,
            description  TEXT NOT NULL DEFAULT '',
            sprint_id    TEXT,
            assignee_id  TEXT,
            status       TEXT NOT NULL DEFAULT 'todo',
            priority     TEXT NOT NULL DEFAULT 'medium',
            story_points INTEGER NOT NULL DEFAULT 1,
            tags         TEXT NOT NULL DEFAULT '[]',
            created_at   TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (sprint_id)  REFERENCES sprints(id) ON DELETE SET NULL,
            FOREIGN KEY (assignee_id) REFERENCES members(id) ON DELETE SET NULL
        );
        CREATE TABLE IF NOT EXISTS pipelines (
            id           TEXT PRIMARY KEY,
            name         TEXT NOT NULL DEFAULT '',
            branch       TEXT NOT NULL DEFAULT '',
            status       TEXT NOT NULL DEFAULT 'pending',
            duration     INTEGER,
            triggered_by TEXT,
            triggered_at TEXT NOT NULL DEFAULT (datetime('now')),
            commit_hash  TEXT NOT NULL DEFAULT '',
            commit_msg   TEXT NOT NULL DEFAULT '',
            stages       TEXT NOT NULL DEFAULT '[]',
            FOREIGN KEY (triggered_by) REFERENCES members(id) ON DELETE SET NULL
        );
        """)

# ─── QUERIES ──────────────────────────────────────────────────────────────────

def q_members():
    with get_db() as db:
        return [dict(r) for r in db.execute("SELECT * FROM members ORDER BY name")]

def q_member(mid):
    with get_db() as db:
        r = db.execute("SELECT * FROM members WHERE id=?", (mid,)).fetchone()
        return dict(r) if r else None

def q_tasks(sprint_id=None, status=None, assignee_id=None):
    with get_db() as db:
        q, p = "SELECT * FROM tasks WHERE 1=1", []
        if sprint_id:   q += " AND sprint_id=?";    p.append(sprint_id)
        if status:      q += " AND status=?";        p.append(status)
        if assignee_id: q += " AND assignee_id=?";   p.append(assignee_id)
        q += " ORDER BY created_at DESC"
        rows = [dict(r) for r in db.execute(q, p)]
    for r in rows:
        r["tags"]        = json.loads(r.get("tags") or "[]")
        r["sprintId"]    = r.pop("sprint_id",    None)
        r["assigneeId"]  = r.pop("assignee_id",  None)
        r["storyPoints"] = r.pop("story_points", 1)
        r["createdAt"]   = r.pop("created_at",   "")
        r["assignee"]    = q_member(r["assigneeId"]) if r["assigneeId"] else None
    return rows

def q_sprints():
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM sprints ORDER BY start_date")]
    for r in rows:
        r["startDate"] = r.pop("start_date", "")
        r["endDate"]   = r.pop("end_date",   "")
        r["createdAt"] = r.pop("created_at", "")
        r["tasks"]     = q_tasks(sprint_id=r["id"])
    return rows

def q_pipelines():
    with get_db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM pipelines ORDER BY triggered_at DESC")]
    result = []
    for r in rows:
        r["stages"]          = json.loads(r.get("stages") or "[]")
        r["triggeredBy"]     = r.pop("triggered_by", None)
        r["triggeredAt"]     = r.pop("triggered_at", "")
        r["commit"]          = r.pop("commit_hash",  "")
        r["commitMsg"]       = r.pop("commit_msg",   "")
        r["triggeredByUser"] = q_member(r["triggeredBy"]) if r["triggeredBy"] else None
        result.append(r)
    return result

# ─── HTML ──────────────────────────────────────────────────────────────────────

HTML = r"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8"/><meta name="viewport" content="width=device-width,initial-scale=1.0"/>
<title>SoftFactory Monitor</title>
<link href="https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&family=DM+Sans:wght@300;400;500;600;700&display=swap" rel="stylesheet"/>
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.0/chart.umd.min.js"></script>
<style>
:root{
  --bg:#0a0c10;--bg2:#111520;--bg3:#181d2a;
  --border:#232a3a;--border2:#2e3a52;
  --text:#e8eaf0;--muted:#6a7593;
  --accent:#5b8cff;--accent2:#7b5cf5;
  --green:#2dce89;--yellow:#ffb830;--red:#ff5252;--purple:#c77dff;
  --font:'DM Sans',sans-serif;--mono:'Space Mono',monospace;--r:12px;
}
*{margin:0;padding:0;box-sizing:border-box;}
body{font-family:var(--font);background:var(--bg);color:var(--text);min-height:100vh;display:flex;}
/* sidebar */
.sb{width:230px;min-height:100vh;background:var(--bg2);border-right:1px solid var(--border);display:flex;flex-direction:column;position:fixed;left:0;top:0;bottom:0;z-index:100;}
.sb-logo{padding:22px 18px;border-bottom:1px solid var(--border);display:flex;align-items:center;gap:10px;}
.sb-icon{width:36px;height:36px;background:linear-gradient(135deg,var(--accent),var(--accent2));border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:18px;}
.sb-name{font-family:var(--mono);font-size:12px;font-weight:700;letter-spacing:.5px;}
.sb-sub{font-size:10px;color:var(--muted);}
nav{flex:1;padding:14px 10px;overflow-y:auto;}
.nav-sec{font-size:10px;color:var(--muted);text-transform:uppercase;letter-spacing:1px;padding:10px 10px 5px;}
.ni{display:flex;align-items:center;gap:10px;padding:9px 12px;border-radius:8px;cursor:pointer;color:var(--muted);font-size:13px;font-weight:500;transition:all .15s;margin-bottom:1px;user-select:none;}
.ni:hover{background:var(--bg3);color:var(--text);}
.ni.active{background:rgba(91,140,255,.12);color:var(--accent);border-left:3px solid var(--accent);}
.ni-icon{font-size:15px;width:18px;text-align:center;}
.sb-footer{padding:14px;border-top:1px solid var(--border);}
.sb-owner{font-size:10px;color:var(--muted);text-align:center;margin-bottom:10px;font-family:var(--mono);letter-spacing:.5px;}
.sb-user{display:flex;align-items:center;gap:9px;}
/* main */
.main{margin-left:230px;flex:1;display:flex;flex-direction:column;min-height:100vh;}
.topbar{height:54px;background:var(--bg2);border-bottom:1px solid var(--border);display:flex;align-items:center;padding:0 26px;gap:14px;position:sticky;top:0;z-index:50;}
.topbar-title{font-size:15px;font-weight:600;}
.topbar-path{font-size:11px;color:var(--muted);font-family:var(--mono);}
.sp{flex:1;}
.chip{padding:3px 10px;border-radius:20px;font-size:11px;font-weight:600;}
.chip-green{background:rgba(45,206,137,.1);color:var(--green);border:1px solid rgba(45,206,137,.2);}
.chip-blue{background:rgba(91,140,255,.1);color:var(--accent);border:1px solid rgba(91,140,255,.2);font-family:var(--mono);}
.content{padding:26px;flex:1;}
.page{display:none;}
.page.active{display:block;animation:fu .25s ease;}
@keyframes fu{from{opacity:0;transform:translateY(10px);}to{opacity:1;transform:none;}}
/* cards */
.card{background:var(--bg2);border:1px solid var(--border);border-radius:var(--r);padding:20px;}
.g4{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:22px;}
.g2{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-bottom:22px;}
.g3{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;}
.scard{background:var(--bg2);border:1px solid var(--border);border-radius:var(--r);padding:18px;position:relative;overflow:hidden;}
.scard::before{content:'';position:absolute;top:-10px;right:-10px;width:70px;height:70px;border-radius:50%;filter:blur(30px);opacity:.35;}
.scard.c1::before{background:var(--accent);}
.scard.c2::before{background:var(--green);}
.scard.c3::before{background:var(--yellow);}
.scard.c4::before{background:var(--purple);}
.s-ico{font-size:20px;margin-bottom:10px;}
.s-val{font-size:30px;font-weight:700;font-family:var(--mono);line-height:1;}
.s-lbl{font-size:12px;color:var(--muted);margin-top:3px;}
/* section header */
.sh{display:flex;align-items:center;justify-content:space-between;margin-bottom:14px;}
.sh-title{font-size:14px;font-weight:600;}
.sh-sub{font-size:12px;color:var(--muted);}
/* buttons */
.btn{display:inline-flex;align-items:center;gap:5px;padding:8px 14px;border-radius:8px;font-size:13px;font-weight:600;cursor:pointer;border:none;font-family:var(--font);transition:all .15s;}
.bp{background:var(--accent);color:#fff;}.bp:hover{background:#4a7bf0;}
.bg{background:transparent;border:1px solid var(--border2);color:var(--muted);}.bg:hover{background:var(--bg3);color:var(--text);}
.bd{background:rgba(255,82,82,.1);color:var(--red);border:1px solid rgba(255,82,82,.2);}
.bs{padding:5px 10px;font-size:12px;}
/* badges */
.badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:20px;font-size:11px;font-weight:600;}
.b-todo{background:rgba(106,117,147,.12);color:var(--muted);}
.b-in_progress{background:rgba(91,140,255,.12);color:var(--accent);}
.b-done{background:rgba(45,206,137,.12);color:var(--green);}
.b-high{background:rgba(255,82,82,.12);color:var(--red);}
.b-medium{background:rgba(255,184,48,.12);color:var(--yellow);}
.b-low{background:rgba(106,117,147,.12);color:var(--muted);}
.b-success{background:rgba(45,206,137,.12);color:var(--green);}
.b-failed{background:rgba(255,82,82,.12);color:var(--red);}
.b-running{background:rgba(91,140,255,.12);color:var(--accent);}
.b-pending,.b-skipped{background:rgba(106,117,147,.08);color:var(--muted);}
.b-active{background:rgba(45,206,137,.12);color:var(--green);}
.b-planned{background:rgba(91,140,255,.12);color:var(--accent);}
.b-completed{background:rgba(106,117,147,.12);color:var(--muted);}
.tag{background:var(--bg3);color:var(--muted);padding:2px 6px;border-radius:4px;font-size:10px;font-family:var(--mono);}
/* table */
table{width:100%;border-collapse:collapse;}
th{font-size:10px;text-transform:uppercase;letter-spacing:.8px;color:var(--muted);padding:9px 14px;text-align:left;border-bottom:1px solid var(--border);}
td{padding:12px 14px;border-bottom:1px solid var(--border);font-size:13px;vertical-align:middle;}
tr:last-child td{border-bottom:none;}
tr:hover td{background:rgba(255,255,255,.015);}
/* avatar */
.av{border-radius:50%;display:flex;align-items:center;justify-content:center;font-weight:700;flex-shrink:0;}
/* kanban */
.kb{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;}
.kc{background:var(--bg2);border:1px solid var(--border);border-radius:var(--r);padding:14px;}
.kch{display:flex;align-items:center;justify-content:space-between;margin-bottom:12px;}
.kct{font-size:13px;font-weight:600;display:flex;align-items:center;gap:7px;}
.dot{width:7px;height:7px;border-radius:50%;}
.dt{background:var(--muted);}.di{background:var(--accent);}.dd{background:var(--green);}
.kn{background:var(--bg3);color:var(--muted);border-radius:20px;padding:1px 8px;font-size:11px;font-family:var(--mono);}
.tc{background:var(--bg3);border:1px solid var(--border);border-radius:9px;padding:13px;margin-bottom:9px;transition:all .15s;}
.tc:hover{border-color:var(--border2);transform:translateY(-1px);}
/* pipeline */
.pr{background:var(--bg2);border:1px solid var(--border);border-radius:var(--r);padding:16px;margin-bottom:10px;}
.pr:hover{border-color:var(--border2);}
.ph{display:flex;align-items:center;gap:10px;margin-bottom:12px;flex-wrap:wrap;}
.pbranch{font-family:var(--mono);font-size:13px;font-weight:700;}
.pco{font-family:var(--mono);font-size:11px;color:var(--muted);background:var(--bg3);padding:2px 7px;border-radius:4px;}
.pmsg{font-size:12px;color:var(--muted);}
.pst{display:flex;align-items:center;gap:5px;flex-wrap:wrap;}
.sp2{display:flex;align-items:center;gap:4px;background:var(--bg3);border:1px solid var(--border);border-radius:5px;padding:4px 9px;font-size:11px;font-family:var(--mono);}
.sp2.success{border-color:rgba(45,206,137,.3);color:var(--green);}
.sp2.failed{border-color:rgba(255,82,82,.3);color:var(--red);}
.sp2.running{border-color:rgba(91,140,255,.3);color:var(--accent);animation:pulse 1.4s infinite;}
.sp2.pending,.sp2.skipped{color:var(--muted);}
@keyframes pulse{0%,100%{opacity:1;}50%{opacity:.4;}}
.parr{color:var(--border2);}
.pf{display:flex;gap:14px;margin-top:10px;font-size:11px;color:var(--muted);}
/* member card */
.mc{background:var(--bg2);border:1px solid var(--border);border-radius:var(--r);padding:18px;display:flex;flex-direction:column;align-items:center;text-align:center;gap:7px;transition:all .15s;}
.mc:hover{border-color:var(--border2);transform:translateY(-2px);}
.mav{width:52px;height:52px;border-radius:14px;}
/* sprint card */
.sc2{background:var(--bg2);border:1px solid var(--border);border-radius:var(--r);padding:18px;margin-bottom:12px;}
.ss{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:12px;}
.ssv{font-size:18px;font-weight:700;font-family:var(--mono);}
.ssl{font-size:10px;color:var(--muted);}
/* progress */
.pb{height:5px;background:var(--bg3);border-radius:3px;overflow:hidden;margin-top:5px;}
.pf2{height:100%;border-radius:3px;}
.fa{background:linear-gradient(90deg,var(--accent),var(--accent2));}
.fg{background:var(--green);}
/* charts */
.ch{position:relative;height:210px;}
/* modal */
.mo{position:fixed;inset:0;background:rgba(0,0,0,.72);z-index:999;display:none;align-items:center;justify-content:center;backdrop-filter:blur(4px);}
.mo.open{display:flex;}
.mbox{background:var(--bg2);border:1px solid var(--border2);border-radius:14px;padding:26px;width:460px;max-width:92vw;}
.mt{font-size:15px;font-weight:700;margin-bottom:18px;}
.fg2{margin-bottom:14px;}
.fl{font-size:11px;font-weight:600;color:var(--muted);text-transform:uppercase;letter-spacing:.5px;margin-bottom:5px;display:block;}
.fi{width:100%;background:var(--bg3);border:1px solid var(--border);border-radius:8px;padding:9px 11px;color:var(--text);font-size:13px;font-family:var(--font);outline:none;transition:border-color .15s;}
.fi:focus{border-color:var(--accent);}
select.fi option{background:var(--bg2);}
.mf{display:flex;justify-content:flex-end;gap:9px;margin-top:20px;}
/* empty */
.empty{text-align:center;padding:48px 20px;color:var(--muted);}
.empty-ico{font-size:38px;margin-bottom:10px;}
.empty-msg{font-size:13px;margin-bottom:16px;}
/* scrollbar */
::-webkit-scrollbar{width:4px;height:4px;}::-webkit-scrollbar-track{background:var(--bg);}::-webkit-scrollbar-thumb{background:var(--border2);border-radius:2px;}
</style>
</head>
<body>

<aside class="sb">
  <div class="sb-logo">
    <div class="sb-icon">⚙️</div>
    <div><div class="sb-name">SOFTFACTORY</div><div class="sb-sub">Monitor · SQLite</div></div>
  </div>
  <nav>
    <div class="nav-sec">Visão Geral</div>
    <div class="ni active" data-page="dashboard"><span class="ni-icon">📊</span>Dashboard</div>
    <div class="nav-sec">Desenvolvimento</div>
    <div class="ni" data-page="kanban"><span class="ni-icon">🗂️</span>Kanban Board</div>
    <div class="ni" data-page="sprints"><span class="ni-icon">🏃</span>Sprints</div>
    <div class="nav-sec">DevOps</div>
    <div class="ni" data-page="pipelines"><span class="ni-icon">🔁</span>CI/CD Pipeline</div>
    <div class="nav-sec">Time</div>
    <div class="ni" data-page="members"><span class="ni-icon">👥</span>Equipe</div>
  </nav>
  <div class="sb-footer">
    <div class="sb-owner">🔑 EDUARDO FELYPE</div>
    <div class="sb-user">
      <div class="av" style="width:32px;height:32px;font-size:12px;background:linear-gradient(135deg,#6C63FF,#5b8cff);color:#fff;">EF</div>
      <div><div style="font-size:13px;font-weight:600;">Eduardo Felype</div><div style="font-size:11px;color:var(--muted);">Dono</div></div>
    </div>
  </div>
</aside>

<main class="main">
  <div class="topbar">
    <div>
      <div class="topbar-title" id="pg-title">Dashboard</div>
      <div class="topbar-path" id="pg-path">softfactory / visão geral</div>
    </div>
    <div class="sp"></div>
    <span class="chip chip-blue">🗄️ SQLite</span>
    <span class="chip chip-green">🟢 Online</span>
  </div>

  <div class="content">

    <!-- DASHBOARD -->
    <div class="page active" id="page-dashboard">
      <div class="g4">
        <div class="scard c1"><div class="s-ico">📋</div><div class="s-val" id="s-todo">0</div><div class="s-lbl">A Fazer</div></div>
        <div class="scard c1"><div class="s-ico">⚡</div><div class="s-val" id="s-prog">0</div><div class="s-lbl">Em Andamento</div></div>
        <div class="scard c2"><div class="s-ico">✅</div><div class="s-val" id="s-done">0</div><div class="s-lbl">Concluídas</div></div>
        <div class="scard c3"><div class="s-ico">👥</div><div class="s-val" id="s-mem">0</div><div class="s-lbl">Devs no Time</div></div>
      </div>

      <!-- sprint ativa -->
      <div class="card" style="margin-bottom:20px;" id="sprint-active-card">
        <div id="sprint-active-content"></div>
      </div>

      <div class="g2">
        <div class="card"><div class="sh"><div class="sh-title">📉 Burndown da Sprint</div></div><div class="ch"><canvas id="burndownChart"></canvas></div></div>
        <div class="card"><div class="sh"><div class="sh-title">🔁 Últimos Pipelines</div></div><div id="pipe-mini"></div></div>
      </div>

      <div class="card">
        <div class="sh"><div class="sh-title">📊 Distribuição de Tarefas por Dev</div></div>
        <div class="ch"><canvas id="memberChart"></canvas></div>
      </div>
    </div>

    <!-- KANBAN -->
    <div class="page" id="page-kanban">
      <div class="sh">
        <div><div class="sh-title">Kanban Board</div><div class="sh-sub" id="kb-sprint"></div></div>
        <div style="display:flex;gap:8px;">
          <select class="fi" style="width:auto;padding:7px 10px;" id="kb-sprint-filter" onchange="loadKanban()"></select>
          <button class="btn bp" onclick="openModal('task')">＋ Nova Tarefa</button>
        </div>
      </div>
      <div class="kb">
        <div class="kc"><div class="kch"><div class="kct"><span class="dot dt"></span>A Fazer</div><span class="kn" id="cnt-todo">0</span></div><div id="col-todo"></div></div>
        <div class="kc"><div class="kch"><div class="kct"><span class="dot di"></span>Em Andamento</div><span class="kn" id="cnt-in_progress">0</span></div><div id="col-in_progress"></div></div>
        <div class="kc"><div class="kch"><div class="kct"><span class="dot dd"></span>Concluído</div><span class="kn" id="cnt-done">0</span></div><div id="col-done"></div></div>
      </div>
    </div>

    <!-- SPRINTS -->
    <div class="page" id="page-sprints">
      <div class="sh">
        <div><div class="sh-title">Sprints</div><div class="sh-sub" id="spr-sub"></div></div>
        <button class="btn bp" onclick="openModal('sprint')">＋ Nova Sprint</button>
      </div>
      <div id="sprints-list"></div>
    </div>

    <!-- PIPELINES -->
    <div class="page" id="page-pipelines">
      <div class="sh">
        <div><div class="sh-title">CI/CD Pipeline</div><div class="sh-sub">Histórico de builds e deploys</div></div>
        <button class="btn bp" onclick="openModal('pipeline')">▶ Disparar Build</button>
      </div>
      <div id="pipelines-list"></div>
    </div>

    <!-- MEMBERS -->
    <div class="page" id="page-members">
      <div class="sh">
        <div><div class="sh-title">Equipe</div><div class="sh-sub" id="mem-sub">Nenhum dev adicionado ainda</div></div>
        <button class="btn bp" onclick="openModal('member')">＋ Adicionar Dev</button>
      </div>
      <div id="members-empty" class="empty" style="display:none;">
        <div class="empty-ico">👥</div>
        <div class="empty-msg">Nenhum desenvolvedor cadastrado ainda.<br>Clique em "Adicionar Dev" para começar.</div>
      </div>
      <div class="g3" id="members-grid" style="margin-bottom:22px;"></div>
      <div class="card" id="members-table-card" style="display:none;">
        <div class="sh"><div class="sh-title">Distribuição de Tarefas</div></div>
        <table><thead><tr><th>Dev</th><th>Função</th><th>Status</th><th>A Fazer</th><th>Em Andamento</th><th>Concluídas</th><th>Total</th><th></th></tr></thead>
        <tbody id="members-tbody"></tbody></table>
      </div>
    </div>

  </div>
</main>

<!-- ── MODALS ──────────────────────────────────────────────────────────────── -->

<!-- TASK -->
<div class="mo" id="modal-task">
  <div class="mbox">
    <div class="mt">＋ Nova Tarefa</div>
    <div class="fg2"><label class="fl">Título *</label><input class="fi" id="t-title" placeholder="Ex: Implementar autenticação JWT"/></div>
    <div class="fg2"><label class="fl">Descrição</label><input class="fi" id="t-desc" placeholder="Detalhes opcionais..."/></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
      <div class="fg2"><label class="fl">Prioridade</label>
        <select class="fi" id="t-prio"><option value="high">🔴 Alta</option><option value="medium" selected>🟡 Média</option><option value="low">⚪ Baixa</option></select></div>
      <div class="fg2"><label class="fl">Story Points</label>
        <select class="fi" id="t-pts"><option>1</option><option>2</option><option>3</option><option selected>5</option><option>8</option><option>13</option></select></div>
    </div>
    <div class="fg2"><label class="fl">Responsável</label><select class="fi" id="t-who"></select></div>
    <div class="fg2"><label class="fl">Sprint</label><select class="fi" id="t-sprint"></select></div>
    <div class="fg2"><label class="fl">Tags (vírgula)</label><input class="fi" id="t-tags" placeholder="frontend, api, bug..."/></div>
    <div class="mf"><button class="btn bg" onclick="closeModal('task')">Cancelar</button><button class="btn bp" onclick="saveTask()">Criar Tarefa</button></div>
  </div>
</div>

<!-- MEMBER -->
<div class="mo" id="modal-member">
  <div class="mbox">
    <div class="mt" id="member-modal-title">＋ Adicionar Dev</div>
    <input type="hidden" id="m-id"/>
    <div class="fg2"><label class="fl">Nome completo *</label><input class="fi" id="m-name" placeholder="Ex: João da Silva"/></div>
    <div class="fg2"><label class="fl">Função / Cargo</label><input class="fi" id="m-role" placeholder="Ex: Dev Backend, QA Engineer, DevOps..."/></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
      <div class="fg2"><label class="fl">Status</label>
        <select class="fi" id="m-status">
          <option value="online">🟢 Online</option>
          <option value="busy">🟡 Ocupado</option>
          <option value="offline">⚫ Offline</option>
        </select></div>
      <div class="fg2"><label class="fl">Cor do Avatar</label>
        <select class="fi" id="m-color">
          <option value="#6C63FF">🟣 Roxo</option>
          <option value="#5b8cff">🔵 Azul</option>
          <option value="#FF6584">🩷 Rosa</option>
          <option value="#43D9AD">🟢 Verde</option>
          <option value="#FFB830">🟡 Amarelo</option>
          <option value="#FF5722">🟠 Laranja</option>
          <option value="#c77dff">💜 Lilás</option>
        </select></div>
    </div>
    <div class="mf"><button class="btn bg" onclick="closeModal('member')">Cancelar</button><button class="btn bp" onclick="saveMember()">Salvar</button></div>
  </div>
</div>

<!-- SPRINT -->
<div class="mo" id="modal-sprint">
  <div class="mbox">
    <div class="mt">🏃 Nova Sprint</div>
    <div class="fg2"><label class="fl">Nome *</label><input class="fi" id="sp-name" placeholder="Ex: Sprint 1"/></div>
    <div class="fg2"><label class="fl">Objetivo</label><input class="fi" id="sp-goal" placeholder="Ex: Autenticação e setup inicial"/></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
      <div class="fg2"><label class="fl">Início</label><input class="fi" type="date" id="sp-start"/></div>
      <div class="fg2"><label class="fl">Fim</label><input class="fi" type="date" id="sp-end"/></div>
    </div>
    <div class="fg2"><label class="fl">Status</label>
      <select class="fi" id="sp-status">
        <option value="planned">🔵 Planejada</option>
        <option value="active">🟢 Ativa</option>
        <option value="completed">✅ Concluída</option>
      </select></div>
    <div class="mf"><button class="btn bg" onclick="closeModal('sprint')">Cancelar</button><button class="btn bp" onclick="saveSprint()">Criar Sprint</button></div>
  </div>
</div>

<!-- PIPELINE -->
<div class="mo" id="modal-pipeline">
  <div class="mbox">
    <div class="mt">▶ Disparar Pipeline</div>
    <div class="fg2"><label class="fl">Branch *</label><input class="fi" id="pi-branch" placeholder="Ex: main, develop, feature/login" value="develop"/></div>
    <div class="fg2"><label class="fl">Mensagem do commit</label><input class="fi" id="pi-msg" placeholder="Ex: feat: nova funcionalidade"/></div>
    <div class="fg2"><label class="fl">Disparado por</label><select class="fi" id="pi-who"></select></div>
    <div class="mf"><button class="btn bg" onclick="closeModal('pipeline')">Cancelar</button><button class="btn bp" onclick="savePipeline()">▶ Executar</button></div>
  </div>
</div>

<script>
let members=[], tasks=[], pipelines=[], sprints=[];
let burnChart, memberChart;

const pgTitles = {dashboard:'Dashboard',kanban:'Kanban Board',sprints:'Sprints',pipelines:'CI/CD Pipeline',members:'Equipe'};
const pgPaths  = {dashboard:'softfactory / visão geral',kanban:'softfactory / kanban',sprints:'softfactory / sprints',pipelines:'softfactory / ci-cd',members:'softfactory / equipe'};

// ── NAV ──────────────────────────────────────────────────────────────────────
document.querySelectorAll('.ni').forEach(n => n.addEventListener('click', () => {
  const p = n.dataset.page;
  document.querySelectorAll('.ni').forEach(x => x.classList.remove('active'));
  n.classList.add('active');
  document.querySelectorAll('.page').forEach(x => x.classList.remove('active'));
  document.getElementById('page-' + p).classList.add('active');
  document.getElementById('pg-title').textContent = pgTitles[p];
  document.getElementById('pg-path').textContent  = pgPaths[p];
  ({dashboard:loadDash, kanban:loadKanban, sprints:loadSprints, pipelines:loadPipes, members:loadMembers})[p]?.();
}));

// ── FETCH ────────────────────────────────────────────────────────────────────
async function api(url, opts){
  const r = await fetch(url, opts);
  return r.ok ? r.json() : null;
}
async function fetchAll(){
  [members, tasks, pipelines, sprints] = await Promise.all([
    api('/api/members'), api('/api/tasks'), api('/api/pipelines'), api('/api/sprints')
  ]);
  members   = members   || [];
  tasks     = tasks     || [];
  pipelines = pipelines || [];
  sprints   = sprints   || [];
}

// ── DASHBOARD ────────────────────────────────────────────────────────────────
async function loadDash(){
  await fetchAll();
  const active = sprints.find(s => s.status === 'active');
  const spTasks = active ? tasks.filter(t => t.sprintId === active.id) : [];
  const todo  = tasks.filter(t => t.status === 'todo').length;
  const prog  = tasks.filter(t => t.status === 'in_progress').length;
  const done  = tasks.filter(t => t.status === 'done').length;

  document.getElementById('s-todo').textContent = todo;
  document.getElementById('s-prog').textContent = prog;
  document.getElementById('s-done').textContent = done;
  document.getElementById('s-mem').textContent  = members.length;

  // sprint ativa
  const sc = document.getElementById('sprint-active-content');
  if(active){
    const pts    = spTasks.reduce((a,t) => a + t.storyPoints, 0);
    const dPts   = spTasks.filter(t => t.status==='done').reduce((a,t) => a + t.storyPoints, 0);
    const pct    = pts ? Math.round(dPts/pts*100) : 0;
    sc.innerHTML = `<div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;">
      <div><div style="font-size:14px;font-weight:600;">${active.name} — ${active.goal||'Sem objetivo definido'}</div>
      <div style="font-size:11px;color:var(--muted);margin-top:3px;">📅 ${active.startDate} → ${active.endDate}</div></div>
      <div style="text-align:right;"><div style="font-size:22px;font-weight:700;font-family:var(--mono);">${pct}%</div><div style="font-size:10px;color:var(--muted);">concluído</div></div>
    </div>
    <div class="pb"><div class="pf2 fa" style="width:${pct}%"></div></div>
    <div style="display:flex;justify-content:space-between;font-size:11px;color:var(--muted);margin-top:5px;"><span>${dPts} pts concluídos</span><span>${pts} pts total · ${spTasks.length} tarefas</span></div>`;
  } else {
    sc.innerHTML = `<div class="empty" style="padding:20px;"><div style="font-size:24px;">🏃</div><div style="font-size:13px;margin-top:8px;color:var(--muted);">Nenhuma sprint ativa. Crie uma sprint para começar!</div></div>`;
  }

  // burndown (simulado com base nos dados reais)
  renderBurndown(active, spTasks);

  // pipe mini
  const pm = document.getElementById('pipe-mini');
  if(!pipelines.length){
    pm.innerHTML = `<div class="empty" style="padding:20px;"><div style="font-size:11px;">Nenhum pipeline executado ainda.</div></div>`;
  } else {
    pm.innerHTML = pipelines.slice(0,5).map(p=>`
      <div style="display:flex;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid var(--border);">
        <span class="badge b-${p.status}">${si(p.status)} ${p.status}</span>
        <span style="font-family:var(--mono);font-size:12px;flex:1;">${p.branch}</span>
        <span style="font-size:11px;color:var(--muted);">${p.duration?p.duration+'s':''}</span>
      </div>`).join('');
  }

  // member chart
  renderMemberChart();
}

function renderBurndown(sprint, spTasks){
  const ctx = document.getElementById('burndownChart').getContext('2d');
  if(burnChart) burnChart.destroy();
  if(!sprint || !spTasks.length){
    ctx.canvas.parentElement.innerHTML = `<div class="empty" style="padding:30px;"><div style="font-size:11px;color:var(--muted);">Sem sprint ativa para exibir burndown.</div></div>`;
    return;
  }
  const total = spTasks.reduce((a,t)=>a+t.storyPoints,0);
  const days  = ['Seg','Ter','Qua','Qui','Sex','Sáb','Dom'];
  const ideal = days.map((_,i)=>Math.max(0,Math.round(total-(total/6)*i)));
  const done  = spTasks.filter(t=>t.status==='done').reduce((a,t)=>a+t.storyPoints,0);
  const real  = [total, ...days.slice(1,6).map((_,i)=>Math.max(0,total-Math.round(done*(i+1)/5))), null];
  burnChart = new Chart(ctx,{type:'line',data:{labels:days,datasets:[
    {label:'Ideal',data:ideal,borderColor:'rgba(106,117,147,.5)',borderDash:[5,4],pointRadius:0,tension:.3,fill:false},
    {label:'Real', data:real, borderColor:'#5b8cff',backgroundColor:'rgba(91,140,255,.07)',pointRadius:3,pointBackgroundColor:'#5b8cff',tension:.3,fill:true},
  ]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{labels:{color:'#6a7593',font:{size:11}}}},scales:{x:{ticks:{color:'#6a7593',font:{size:10}},grid:{color:'rgba(255,255,255,.03)'}},y:{ticks:{color:'#6a7593',font:{size:10}},grid:{color:'rgba(255,255,255,.03)'}}}}});
}

function renderMemberChart(){
  const ctx = document.getElementById('memberChart').getContext('2d');
  if(memberChart) memberChart.destroy();
  if(!members.length){
    ctx.canvas.parentElement.innerHTML=`<div class="empty" style="padding:30px;"><div style="font-size:11px;color:var(--muted);">Adicione devs para ver a distribuição.</div></div>`;
    return;
  }
  const labels = members.map(m=>m.name.split(' ')[0]);
  const colors = members.map(m=>m.color);
  const data   = members.map(m=>tasks.filter(t=>t.assigneeId===m.id).length);
  memberChart  = new Chart(ctx,{type:'bar',data:{labels,datasets:[{label:'Tarefas',data,backgroundColor:colors.map(c=>c+'99'),borderColor:colors,borderWidth:2,borderRadius:6}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{ticks:{color:'#6a7593'},grid:{display:false}},y:{ticks:{color:'#6a7593',stepSize:1},grid:{color:'rgba(255,255,255,.03)'}}}}});
}

function si(s){return{success:'✅',failed:'❌',running:'🔄',pending:'⏳',skipped:'⏭️'}[s]||'';}

// ── KANBAN ────────────────────────────────────────────────────────────────────
async function loadKanban(){
  await fetchAll();
  // populate sprint filter
  const sf = document.getElementById('kb-sprint-filter');
  const cur = sf.value;
  sf.innerHTML = `<option value="">Todas as sprints</option>`
    + sprints.map(s=>`<option value="${s.id}"${(cur===s.id||(!cur&&s.status==='active'))?'selected':''}>${s.name}</option>`).join('');
  const sid = sf.value;
  const active = sprints.find(s=>s.id===sid);
  document.getElementById('kb-sprint').textContent = active ? active.name+' · '+(active.goal||'') : 'Todas as sprints';

  const filtered = sid ? tasks.filter(t=>t.sprintId===sid) : tasks;
  ['todo','in_progress','done'].forEach(st=>{
    const col = filtered.filter(t=>t.status===st);
    document.getElementById('cnt-'+st).textContent = col.length;
    const el = document.getElementById('col-'+st);
    if(!col.length){
      el.innerHTML=`<div class="empty" style="padding:24px 10px;"><div style="font-size:24px;">${st==='done'?'🎉':'📭'}</div><div style="font-size:11px;margin-top:6px;">Vazio</div></div>`;
      return;
    }
    el.innerHTML = col.map(t=>`<div class="tc">
      <div style="display:flex;justify-content:space-between;gap:6px;margin-bottom:6px;">
        <div style="font-size:13px;font-weight:600;line-height:1.35;">${t.title}</div>
        <span class="badge b-${t.priority}" style="flex-shrink:0;">${t.priority==='high'?'🔴':t.priority==='medium'?'🟡':'⚪'}</span>
      </div>
      ${t.description?`<div style="font-size:11px;color:var(--muted);margin-bottom:7px;">${t.description}</div>`:''}
      <div style="display:flex;gap:4px;flex-wrap:wrap;margin-bottom:8px;">${(t.tags||[]).map(g=>`<span class="tag">${g}</span>`).join('')}</div>
      <div style="display:flex;align-items:center;justify-content:space-between;">
        <div style="display:flex;align-items:center;gap:5px;font-size:11px;color:var(--muted);">
          ${t.assignee?`<div class="av" style="width:20px;height:20px;font-size:8px;background:${t.assignee.color};color:#fff;">${t.assignee.avatar}</div>${t.assignee.name.split(' ')[0]}`:'<span>Sem responsável</span>'}
        </div>
        <span style="font-size:10px;font-family:var(--mono);color:var(--muted);background:var(--bg2);padding:1px 5px;border-radius:3px;">${t.storyPoints}pt</span>
      </div>
      <div style="display:flex;gap:5px;margin-top:9px;">
        ${st!=='todo'?`<button class="btn bg bs" onclick="moveTask('${t.id}','${prev(st)}')">◀</button>`:''}
        ${st!=='done'?`<button class="btn bp bs" onclick="moveTask('${t.id}','${next(st)}')">▶</button>`:''}
        <button class="btn bd bs" style="margin-left:auto;" onclick="delTask('${t.id}')">🗑</button>
      </div>
    </div>`).join('');
  });
}
const prev=s=>({in_progress:'todo',done:'in_progress'}[s]);
const next=s=>({todo:'in_progress',in_progress:'done'}[s]);
async function moveTask(id,st){await api('/api/tasks/'+id,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({status:st})});loadKanban();}
async function delTask(id){if(!confirm('Excluir esta tarefa?'))return;await api('/api/tasks/'+id,{method:'DELETE'});loadKanban();}

// ── SPRINTS ───────────────────────────────────────────────────────────────────
async function loadSprints(){
  await fetchAll();
  const sl = document.getElementById('sprints-list');
  document.getElementById('spr-sub').textContent = sprints.length+' sprint(s) cadastrada(s)';
  if(!sprints.length){
    sl.innerHTML=`<div class="empty"><div class="empty-ico">🏃</div><div class="empty-msg">Nenhuma sprint criada ainda.<br>Clique em "Nova Sprint" para começar.</div></div>`;
    return;
  }
  const lbl={active:'b-active',planned:'b-planned',completed:'b-completed'};
  const txt={active:'🟢 Ativa',planned:'🔵 Planejada',completed:'✅ Concluída'};
  sl.innerHTML = sprints.map(s=>{
    const st=s.tasks||[];
    const done=st.filter(t=>t.status==='done').length;
    const prog=st.filter(t=>t.status==='in_progress').length;
    const todo=st.filter(t=>t.status==='todo').length;
    const pts=st.reduce((a,t)=>a+t.storyPoints,0);
    const pct=st.length?Math.round(done/st.length*100):0;
    return `<div class="sc2">
      <div style="display:flex;align-items:center;gap:10px;margin-bottom:8px;flex-wrap:wrap;">
        <div style="font-size:15px;font-weight:700;font-family:var(--mono);">${s.name}</div>
        <span class="badge ${lbl[s.status]||'b-planned'}">${txt[s.status]||s.status}</span>
        <span style="flex:1;"></span>
        <span style="font-size:11px;color:var(--muted);">📅 ${s.startDate||'—'} → ${s.endDate||'—'}</span>
        <button class="btn bd bs" onclick="delSprint('${s.id}')">🗑 Excluir</button>
      </div>
      <div style="font-size:12px;color:var(--muted);margin-bottom:10px;">${s.goal||'Sem objetivo definido'}</div>
      <div class="pb"><div class="pf2 ${s.status==='completed'?'fg':'fa'}" style="width:${pct}%"></div></div>
      <div style="display:flex;justify-content:space-between;font-size:11px;color:var(--muted);margin-top:4px;"><span>${pct}% concluído</span><span>${pts} pts · ${st.length} tarefas</span></div>
      <div class="ss">
        <div style="background:var(--bg3);border-radius:7px;padding:9px;text-align:center;"><div class="ssv" style="color:var(--muted);">${todo}</div><div class="ssl">A Fazer</div></div>
        <div style="background:var(--bg3);border-radius:7px;padding:9px;text-align:center;"><div class="ssv" style="color:var(--accent);">${prog}</div><div class="ssl">Em Andamento</div></div>
        <div style="background:var(--bg3);border-radius:7px;padding:9px;text-align:center;"><div class="ssv" style="color:var(--green);">${done}</div><div class="ssl">Concluídas</div></div>
      </div>
    </div>`;
  }).join('');
}
async function delSprint(id){if(!confirm('Excluir esta sprint? As tarefas vinculadas perdem o vínculo.'))return;await api('/api/sprints/'+id,{method:'DELETE'});loadSprints();}

// ── PIPELINES ────────────────────────────────────────────────────────────────
async function loadPipes(){
  await fetchAll();
  const el = document.getElementById('pipelines-list');
  if(!pipelines.length){
    el.innerHTML=`<div class="empty"><div class="empty-ico">🔁</div><div class="empty-msg">Nenhum pipeline executado ainda.<br>Clique em "Disparar Build" para começar.</div></div>`;
    return;
  }
  el.innerHTML = pipelines.map(p=>`<div class="pr">
    <div class="ph">
      <span class="badge b-${p.status}">${si(p.status)} ${p.status.toUpperCase()}</span>
      <span class="pbranch">${p.branch}</span>
      <span class="pco">${p.commit}</span>
      <span class="pmsg">${p.commitMsg}</span>
      <span style="flex:1;"></span>
      ${p.triggeredByUser?`<div class="av" style="width:26px;height:26px;font-size:9px;background:${p.triggeredByUser.color};color:#fff;">${p.triggeredByUser.avatar}</div>`:''}
    </div>
    <div class="pst">
      ${p.stages.map((st,i)=>`${i>0?'<span class="parr">›</span>':''}<div class="sp2 ${st.status}">${si(st.status)} ${st.name}${st.duration?` <span style="opacity:.6;">${st.duration}s</span>`:''}</div>`).join('')}
    </div>
    <div class="pf">
      <span>🕐 ${timeAgo(p.triggeredAt)}</span>
      ${p.duration?`<span>⏱ ${p.duration}s</span>`:'<span style="color:var(--accent);">🔄 Executando...</span>'}
      ${p.triggeredByUser?`<span>👤 ${p.triggeredByUser.name}</span>`:''}
    </div>
  </div>`).join('');
}
function timeAgo(iso){const d=Math.floor((Date.now()-new Date(iso))/1000);if(d<60)return d+'s atrás';if(d<3600)return Math.floor(d/60)+'min atrás';if(d<86400)return Math.floor(d/3600)+'h atrás';return Math.floor(d/86400)+'d atrás';}

// ── MEMBERS ───────────────────────────────────────────────────────────────────
async function loadMembers(){
  await fetchAll();
  const grid  = document.getElementById('members-grid');
  const empty = document.getElementById('members-empty');
  const tcard = document.getElementById('members-table-card');
  const sub   = document.getElementById('mem-sub');
  sub.textContent = members.length ? members.length+' dev(s) cadastrado(s)' : 'Nenhum dev adicionado ainda';
  if(!members.length){
    grid.innerHTML=''; empty.style.display='block'; tcard.style.display='none'; return;
  }
  empty.style.display='none'; tcard.style.display='block';
  const statusTxt={online:'🟢 Online',busy:'🟡 Ocupado',offline:'⚫ Offline'};
  grid.innerHTML = members.map(m=>{
    const mt=tasks.filter(t=>t.assigneeId===m.id);
    return `<div class="mc">
      <div class="mav av" style="background:${m.color};color:#fff;font-size:15px;">${m.avatar}</div>
      <div style="font-size:14px;font-weight:600;">${m.name}</div>
      <div style="font-size:12px;color:var(--muted);">${m.role||'—'}</div>
      <div style="font-size:11px;color:var(--muted);">${statusTxt[m.status]||m.status}</div>
      <div style="font-size:11px;color:var(--muted);">${mt.length} tarefa(s)</div>
      <div style="display:flex;gap:6px;margin-top:4px;">
        <button class="btn bg bs" onclick="editMember('${m.id}')">✏️</button>
        <button class="btn bd bs" onclick="delMember('${m.id}')">🗑</button>
      </div>
    </div>`;
  }).join('');
  const tbody = document.getElementById('members-tbody');
  tbody.innerHTML = members.map(m=>{
    const mt=tasks.filter(t=>t.assigneeId===m.id);
    return `<tr>
      <td><div style="display:flex;align-items:center;gap:8px;"><div class="av" style="width:28px;height:28px;font-size:10px;background:${m.color};color:#fff;">${m.avatar}</div>${m.name}</div></td>
      <td><span class="tag">${m.role||'—'}</span></td>
      <td><span style="font-size:11px;">${{online:'🟢',busy:'🟡',offline:'⚫'}[m.status]||'•'} ${m.status}</span></td>
      <td style="color:var(--muted);">${mt.filter(t=>t.status==='todo').length}</td>
      <td style="color:var(--accent);">${mt.filter(t=>t.status==='in_progress').length}</td>
      <td style="color:var(--green);">${mt.filter(t=>t.status==='done').length}</td>
      <td><strong>${mt.length}</strong></td>
      <td><button class="btn bg bs" onclick="editMember('${m.id}')">✏️ Editar</button></td>
    </tr>`;
  }).join('');
}

function editMember(id){
  const m = members.find(x=>x.id===id); if(!m)return;
  document.getElementById('member-modal-title').textContent='✏️ Editar Dev';
  document.getElementById('m-id').value    = m.id;
  document.getElementById('m-name').value  = m.name;
  document.getElementById('m-role').value  = m.role||'';
  document.getElementById('m-status').value= m.status;
  document.getElementById('m-color').value = m.color;
  openModal('member');
}

async function delMember(id){
  if(!confirm('Remover este dev? As tarefas dele ficarão sem responsável.'))return;
  await api('/api/members/'+id,{method:'DELETE'});
  loadMembers();
}

// ── MODALS ────────────────────────────────────────────────────────────────────
function openModal(type){
  if(type==='task'){
    document.getElementById('t-who').innerHTML=
      `<option value="">Sem responsável</option>`+members.map(m=>`<option value="${m.id}">${m.name} (${m.role||'—'})</option>`).join('');
    document.getElementById('t-sprint').innerHTML=
      `<option value="">Sem sprint</option>`+sprints.map(s=>`<option value="${s.id}"${s.status==='active'?' selected':''}>${s.name}</option>`).join('');
  }
  if(type==='pipeline'){
    document.getElementById('pi-who').innerHTML=
      `<option value="">Não especificado</option>`+members.map(m=>`<option value="${m.id}">${m.name}</option>`).join('');
  }
  if(type==='member'){
    if(!document.getElementById('m-id').value){
      document.getElementById('member-modal-title').textContent='＋ Adicionar Dev';
      document.getElementById('m-name').value='';
      document.getElementById('m-role').value='';
      document.getElementById('m-status').value='online';
      document.getElementById('m-color').value='#6C63FF';
    }
  }
  document.getElementById('modal-'+type).classList.add('open');
}
function closeModal(type){
  document.getElementById('modal-'+type).classList.remove('open');
  document.getElementById('m-id').value='';
}

// ── SAVES ──────────────────────────────────────────────────────────────────────
async function saveTask(){
  const title=document.getElementById('t-title').value.trim();
  if(!title)return alert('Digite um título!');
  const body={title,description:document.getElementById('t-desc').value,priority:document.getElementById('t-prio').value,storyPoints:+document.getElementById('t-pts').value,assigneeId:document.getElementById('t-who').value||null,sprintId:document.getElementById('t-sprint').value||null,status:'todo',tags:document.getElementById('t-tags').value.split(',').map(x=>x.trim()).filter(Boolean)};
  await api('/api/tasks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  closeModal('task');
  document.getElementById('t-title').value='';
  document.getElementById('t-desc').value='';
  document.getElementById('t-tags').value='';
  loadKanban();
}

async function saveMember(){
  const name=document.getElementById('m-name').value.trim();
  if(!name)return alert('Digite o nome!');
  const mid=document.getElementById('m-id').value;
  const initials=name.split(' ').map(w=>w[0]).slice(0,2).join('').toUpperCase();
  const body={name,role:document.getElementById('m-role').value,status:document.getElementById('m-status').value,color:document.getElementById('m-color').value,avatar:initials};
  if(mid){
    await api('/api/members/'+mid,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  } else {
    await api('/api/members',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  }
  closeModal('member');
  loadMembers();
}

async function saveSprint(){
  const name=document.getElementById('sp-name').value.trim();
  if(!name)return alert('Digite o nome!');
  const body={name,goal:document.getElementById('sp-goal').value,startDate:document.getElementById('sp-start').value,endDate:document.getElementById('sp-end').value,status:document.getElementById('sp-status').value};
  await api('/api/sprints',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  closeModal('sprint');
  document.getElementById('sp-name').value='';
  document.getElementById('sp-goal').value='';
  loadSprints();
}

async function savePipeline(){
  const branch=document.getElementById('pi-branch').value.trim();
  if(!branch)return alert('Digite a branch!');
  const body={branch,commitMsg:document.getElementById('pi-msg').value||'Manual trigger',triggeredBy:document.getElementById('pi-who').value||null};
  await api('/api/pipelines/trigger',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  closeModal('pipeline');
  document.getElementById('pi-msg').value='';
  loadPipes();
  setTimeout(loadPipes,9500);
}

// fechar modal clicando fora
document.querySelectorAll('.mo').forEach(el=>el.addEventListener('click',e=>{if(e.target===el){el.classList.remove('open');document.getElementById('m-id').value='';}}));

// ── INIT ──────────────────────────────────────────────────────────────────────
(async()=>{ await fetchAll(); loadDash(); })();
</script>
</body>
</html>"""

# ─── HTTP HANDLER ──────────────────────────────────────────────────────────────

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass

    def send_json(self, data, status=200):
        body = json.dumps(data, default=str, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def send_html(self):
        body = HTML.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n)) if n else {}

    def parts(self):
        return urlparse(self.path).path.strip("/").split("/")

    def do_GET(self):
        p = urlparse(self.path).path
        pts = self.parts()

        if p in ("/", "/index.html"):
            self.send_html()

        elif p == "/api/members":
            self.send_json(q_members())

        elif p == "/api/tasks":
            qs = parse_qs(urlparse(self.path).query)
            self.send_json(q_tasks(
                sprint_id   = qs.get("sprintId",   [None])[0],
                status      = qs.get("status",      [None])[0],
                assignee_id = qs.get("assigneeId",  [None])[0],
            ))

        elif p == "/api/sprints":
            self.send_json(q_sprints())

        elif p == "/api/pipelines":
            self.send_json(q_pipelines())

        elif p == "/api/stats":
            sps   = q_sprints()
            active= next((s for s in sps if s["status"]=="active"), None)
            ts    = active["tasks"] if active else []
            pipes = q_pipelines()
            self.send_json({
                "activeSprint": active,
                "todo":        sum(1 for t in ts if t["status"]=="todo"),
                "inProgress":  sum(1 for t in ts if t["status"]=="in_progress"),
                "done":        sum(1 for t in ts if t["status"]=="done"),
                "totalPoints": sum(t["storyPoints"] for t in ts),
                "donePoints":  sum(t["storyPoints"] for t in ts if t["status"]=="done"),
                "pipelineOk":  sum(1 for p in pipes if p["status"]=="success"),
                "totalPipelines": len(pipes),
            })
        else:
            self.send_response(404); self.end_headers()

    def do_POST(self):
        p    = urlparse(self.path).path
        data = self.read_body()

        if p == "/api/members":
            mid = str(uuid.uuid4())
            with get_db() as db:
                db.execute("INSERT INTO members (id,name,role,avatar,color,status) VALUES (?,?,?,?,?,?)",
                    (mid, data["name"], data.get("role",""), data.get("avatar",""), data.get("color","#5b8cff"), data.get("status","online")))
            self.send_json(q_member(mid), 201)

        elif p == "/api/tasks":
            tid = str(uuid.uuid4())
            with get_db() as db:
                db.execute("""INSERT INTO tasks (id,title,description,sprint_id,assignee_id,status,priority,story_points,tags)
                    VALUES (?,?,?,?,?,?,?,?,?)""",
                    (tid, data["title"], data.get("description",""),
                     data.get("sprintId"), data.get("assigneeId"),
                     data.get("status","todo"), data.get("priority","medium"),
                     data.get("storyPoints",1), json.dumps(data.get("tags",[]))))
            result = q_tasks(); t = next((x for x in result if x["id"]==tid), {"id":tid})
            self.send_json(t, 201)

        elif p == "/api/sprints":
            sid = str(uuid.uuid4())
            with get_db() as db:
                db.execute("INSERT INTO sprints (id,name,goal,start_date,end_date,status) VALUES (?,?,?,?,?,?)",
                    (sid, data["name"], data.get("goal",""), data.get("startDate",""), data.get("endDate",""), data.get("status","planned")))
            sps = q_sprints(); s = next((x for x in sps if x["id"]==sid), {"id":sid})
            self.send_json(s, 201)

        elif p == "/api/pipelines/trigger":
            pid    = str(uuid.uuid4())
            branch = data.get("branch","develop")
            now    = datetime.now(timezone.utc).isoformat()
            chash  = uuid.uuid4().hex[:7]
            stages_init = json.dumps([
                {"name":"Checkout","status":"running","duration":None},
                {"name":"Install", "status":"pending","duration":None},
                {"name":"Lint",    "status":"pending","duration":None},
                {"name":"Build",   "status":"pending","duration":None},
                {"name":"Tests",   "status":"pending","duration":None},
                {"name":"Deploy",  "status":"pending","duration":None},
            ])
            with get_db() as db:
                db.execute("""INSERT INTO pipelines (id,name,branch,status,duration,triggered_by,triggered_at,commit_hash,commit_msg,stages)
                    VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (pid, branch.split("/")[-1], branch, "running", None,
                     data.get("triggeredBy"), now, chash, data.get("commitMsg","Manual trigger"), stages_init))

            def finish(pipeline_id):
                time.sleep(8)
                ok = random.random() > 0.2
                fs = [{"name":n,"status":"success" if(ok or i<4)else("failed" if i==4 else "skipped"),
                       "duration":random.randint(8,30) if(ok or i<4)else None}
                      for i,n in enumerate(["Checkout","Install","Lint","Build","Tests","Deploy"])]
                with get_db() as db:
                    db.execute("UPDATE pipelines SET status=?,duration=?,stages=? WHERE id=?",
                        ("success" if ok else "failed", random.randint(60,140), json.dumps(fs), pipeline_id))
            threading.Thread(target=finish, args=(pid,), daemon=True).start()

            pipes = q_pipelines(); created = next((x for x in pipes if x["id"]==pid), {"id":pid})
            self.send_json(created, 201)
        else:
            self.send_response(404); self.end_headers()

    def do_PUT(self):
        pts  = self.parts()
        data = self.read_body()
        if len(pts)==3 and pts[1]=="tasks":
            tid = pts[2]
            sets, vals = [], []
            m = {"status":"status","priority":"priority","title":"title","description":"description",
                 "storyPoints":"story_points","sprintId":"sprint_id","assigneeId":"assignee_id"}
            for k,col in m.items():
                if k in data: sets.append(f"{col}=?"); vals.append(data[k])
            if "tags" in data: sets.append("tags=?"); vals.append(json.dumps(data["tags"]))
            if sets:
                with get_db() as db:
                    db.execute(f"UPDATE tasks SET {','.join(sets)} WHERE id=?", vals+[tid])
            all_t = q_tasks(); t = next((x for x in all_t if x["id"]==tid), {"id":tid})
            self.send_json(t)

        elif len(pts)==3 and pts[1]=="members":
            mid = pts[2]
            sets, vals = [], []
            for k in ("name","role","avatar","color","status"):
                if k in data: sets.append(f"{k}=?"); vals.append(data[k])
            if sets:
                with get_db() as db:
                    db.execute(f"UPDATE members SET {','.join(sets)} WHERE id=?", vals+[mid])
            self.send_json(q_member(mid) or {"id":mid})

        elif len(pts)==3 and pts[1]=="sprints":
            sid = pts[2]
            sets, vals = [], []
            cm = {"name":"name","goal":"goal","startDate":"start_date","endDate":"end_date","status":"status"}
            for k,col in cm.items():
                if k in data: sets.append(f"{col}=?"); vals.append(data[k])
            if sets:
                with get_db() as db:
                    db.execute(f"UPDATE sprints SET {','.join(sets)} WHERE id=?", vals+[sid])
            sps = q_sprints(); s = next((x for x in sps if x["id"]==sid), {"id":sid})
            self.send_json(s)
        else:
            self.send_response(404); self.end_headers()

    def do_DELETE(self):
        pts = self.parts()
        if len(pts)==3:
            table = {"tasks":"tasks","members":"members","sprints":"sprints","pipelines":"pipelines"}.get(pts[1])
            if table:
                with get_db() as db:
                    db.execute(f"DELETE FROM {table} WHERE id=?", (pts[2],))
                self.send_json({"ok":True}); return
        self.send_response(404); self.end_headers()

# ─── MAIN ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import webbrowser
    PORT = int(os.environ.get("PORT", 8000))
    print("🗄️  Inicializando banco SQLite...")
    init_db()
    print(f"✅  Banco: {DB_PATH}")
    server = HTTPServer(("0.0.0.0", PORT), Handler)
    print(f"""
╔══════════════════════════════════════════════╗
║   🏭  SoftFactory Monitor  v2.0              ║
║   🔑  Eduardo Felype — Dono do Sistema       ║
║   🗄️   Banco: softfactory.db (SQLite)        ║
║                                              ║
║   http://localhost:{PORT}                    ║
║   Ctrl+C para encerrar                       ║
╚══════════════════════════════════════════════╝
""")
    try: webbrowser.open(f"http://localhost:{PORT}")
    except: pass
    try: server.serve_forever()
    except KeyboardInterrupt: print("\n✋  Encerrado. Dados salvos em softfactory.db")
