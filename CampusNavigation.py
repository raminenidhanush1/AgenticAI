# -*- coding: utf-8 -*-
"""
Vignan University — Campus Prototype (single-file Flask app)
- Opens in browser automatically
- Clickable map based on user's hand-drawn layout & description
- Shows open/close status, menus, events, departments
- Simple built-in Q&A search over campus facts (no external APIs)
"""

import json, datetime, threading, webbrowser, os
from pathlib import Path
from flask import Flask, jsonify, request, make_response

app = Flask(__name__)

# ----------------------------
# Data model (edit as you like)
# ----------------------------
TZ_OFFSET_MINUTES = 0  # keep 0; change if you want to force a timezone offset

def now_time():
    return datetime.datetime.utcnow() + datetime.timedelta(minutes=TZ_OFFSET_MINUTES)

def time_in_range(start_hm, end_hm, t=None):
    """start_hm/end_hm = ('HH','MM'); handles overnight wrap."""
    if t is None: t = now_time().time()
    sh, sm = map(int, start_hm)
    eh, em = map(int, end_hm)
    start = datetime.time(sh, sm)
    end = datetime.time(eh, em)
    if start <= end:
        return start <= t <= end
    # overnight window
    return t >= start or t <= end

WEEKDAY = now_time().strftime("%A")

def schedule_open(range_list):
    """range_list e.g. [('08','00','18','00'), ...] -> True if now in any range."""
    t = now_time().time()
    for sh, sm, eh, em in range_list:
        if time_in_range((sh,sm),(eh,em),t):
            return True
    return False

CAMPUS = {
    "meta": {
        "name": "Vignan University",
        "gates": ["Main Gate - 1", "Main Gate - 2 (near Girls Hostel)", "Library Gate"],
    },
    "hours": {
        # 24h clock; tuples: (start_h, start_m, end_h, end_m)
        "library":        { "mon_fri":[('08','30','20','00')], "sat":[('09','00','17','00')], "sun":[] },
        "exam_cell":      { "mon_fri":[('09','00','17','00')], "sat":[('09','00','13','00')], "sun":[] },
        "finance_office": { "mon_fri":[('09','30','17','30')], "sat":[('09','30','13','00')], "sun":[] },
        "canteen":        { "mon_sun":[('07','30','21','30')] },
        "mhp":            { "mon_sun":[('10','00','22','00')] },
        "pharmacy":       { "mon_fri":[('09','00','17','00')], "sat":[('09','00','13','00')], "sun":[] },
    },
    "library": {
        "available_books": [
            "Operating System Concepts – Silberschatz",
            "Database System Concepts – Korth",
            "Digital Signal Processing – Proakis",
            "Introduction to Algorithms – CLRS",
            "Machine Learning – Tom M. Mitchell",
            "Signals & Systems – Oppenheim",
            "Strength of Materials – Bansal",
            "Pharmaceutical Chemistry – Chatwal",
        ],
        "unavailable_books": [
            "Computer Networks – Tanenbaum",
            "Clean Code – Robert C. Martin",
            "Thermodynamics – Cengel",
        ]
    },
    "canteen_menu": [
        # Indian bakery + snacks
        {"section":"Bakery", "items":[
            "Veg Puff", "Egg Puff", "Chicken Puff", "Paneer Puff", "Croissant (Plain)",
            "Veg Patty Roll", "Cream Bun", "Khari Biscuit", "Plum Cake Slice"
        ]},
        {"section":"Snacks / Fast Food", "items":[
            "Masala Sandwich", "Veg Burger", "Chicken Burger",
            "Maggi Masala", "French Fries", "Samosa (2pc)", "Cutlet", "Paneer Roll"
        ]},
        {"section":"Beverages", "items":[
            "Tea", "Coffee", "Badam Milk", "Lassi", "Cold Coffee", "Fresh Lime Soda"
        ]}
    ],
    "mhp": {
        "about": "MHP (Most Happening Place) – restaurant & events hub on N-Block ground floor",
        "food_menu": [
            {"section":"Biryanis", "items":["Veg Biryani","Chicken Biryani","Mutton Biryani","Egg Biryani"]},
            {"section":"Tandoor / Naans", "items":["Butter Naan","Garlic Naan","Tandoori Roti","Paneer Tikka","Chicken Tikka"]},
            {"section":"Fast Food", "items":["Veg Manchurian","Gobi 65","Chicken 65","Fried Rice","Hakka Noodles"]}
        ],
        "events_today": [
            {"time":"12:30", "title":"Open Mic – Music"},
            {"time":"17:00", "title":"Quiz League"},
            {"time":"19:30", "title":"Stand-up Night"}
        ]
    },
    "departments": {
        "A-Block": ["Science & Humanities", "Exam Cell (G-Floor)", "Finance Office (1st Floor)"],
        "H-Block": ["ECE","EEE","Chemical Engineering","Bio-Technology","Bio-Informatics","Agriculture","Food Tech"],
        "N-Block": ["CSE","ACSE","MHP (Ground Floor)"],
        "Pharmacy Block": ["Pharmacy"],
        "U-Block": ["Academic / Labs & Classrooms"],
        "Boys Hostel": ["Hostel & Amenities"],
        "Main Ground": ["Sports & Events"],
    }
}

def _hours_for(key):
    h = CAMPUS["hours"].get(key, {})
    day = WEEKDAY.lower()
    # merge keys that match (mon_fri, mon_sun, sat, sun)
    merged = []
    for label, ranges in h.items():
        if label=="mon_sun":
            merged += ranges
        elif label=="mon_fri" and day in ["monday","tuesday","wednesday","thursday","friday"]:
            merged += ranges
        elif label=="sat" and day=="saturday":
            merged += ranges
        elif label=="sun" and day=="sunday":
            merged += ranges
    return merged

def is_open(key):
    return schedule_open([(a,b,c,d) for a,b,c,d in _hours_for(key)])

# ----------------------------
# Simple retrieval (keyword cosine over bag-of-words, no deps)
# ----------------------------
import math, re
FACTS = []
def add_fact(text, payload):
    FACTS.append({"text": text.lower(), "payload": payload})

# Facts corpus
add_fact("Library is on the left after Main Gate - 1; click to see books and timings.",
         {"kind":"tip","where":"Library"})
add_fact("A-Block is on the right after Main Gate - 1; ground floor Exam Cell; first floor Finance Office.",
         {"kind":"tip","where":"A-Block"})
add_fact("H-Block is in front of A-Block; in front of H-Block there is the Main Ground; canteen is to the left of this ground.",
         {"kind":"tip","where":"H-Block"})
add_fact("N-Block is ahead on the left side; its ground floor has MHP, a restaurant and events venue.",
         {"kind":"tip","where":"N-Block"})
add_fact("Boys Hostel is ahead; the road splits there – right to Pharmacy Block and left to U-Block.",
         {"kind":"tip","where":"Boys Hostel"})
add_fact("Departments in H-Block: ECE, EEE, Chemical Engineering, Bio-Technology, Bio-Informatics, Agriculture, Food Tech.",
         {"kind":"dept","where":"H-Block"})
add_fact("Departments in N-Block: CSE and ACSE; MHP is on the ground floor.",
         {"kind":"dept","where":"N-Block"})
add_fact("A-Block contains Science and Humanities department.",
         {"kind":"dept","where":"A-Block"})
add_fact("Pharmacy Block contains Pharmacy department only.",
         {"kind":"dept","where":"Pharmacy Block"})
add_fact("Is the Exam Cell open? It follows weekday office hours.",
         {"kind":"hours","where":"A-Block"})
add_fact("Canteen menu includes Indian bakery snacks, fast food and beverages.",
         {"kind":"menu","where":"Canteen"})
add_fact("MHP menu includes Biryanis, Naans, and Fast Food; it hosts daily events.",
         {"kind":"menu","where":"MHP"})

def tokenize(s):
    return re.findall(r"[a-z0-9]+", s.lower())

def bow_vec(tokens, vocab):
    counts = {w:0 for w in vocab}
    for t in tokens:
        if t in counts: counts[t] += 1
    # normalize
    norm = math.sqrt(sum(v*v for v in counts.values())) or 1.0
    return {k:v/norm for k,v in counts.items()}

VOCAB = set()
for f in FACTS:
    for t in tokenize(f["text"]):
        VOCAB.add(t)
VOCAB = sorted(VOCAB)

def similarity(q, ftext):
    qv = bow_vec(tokenize(q), VOCAB)
    fv = bow_vec(tokenize(ftext), VOCAB)
    return sum(qv[w]*fv[w] for w in VOCAB)

def answer_query(q):
    best = None
    best_score = 0.0
    for f in FACTS:
        s = similarity(q, f["text"])
        if s > best_score:
            best, best_score = f, s
    if not best:
        return {"answer":"Sorry, I couldn't find that. Try asking about blocks, departments, or timings."}
    payload = best["payload"]
    where = payload.get("where")
    # generate natural response
    if "dept" == payload.get("kind"):
        deps = CAMPUS["departments"].get(where, [])
        return {"answer": f"{where} has: " + ", ".join(deps)}
    if where == "A-Block" and ("exam" in q.lower() or "finance" in q.lower() or payload.get("kind")=="hours"):
        return {"answer": f"Exam Cell is {'OPEN' if is_open('exam_cell') else 'CLOSED'}; "
                          f"Finance Office is {'OPEN' if is_open('finance_office') else 'CLOSED'}."}
    if where == "Canteen":
        return {"answer":"Canteen is " + ("OPEN" if is_open("canteen") else "CLOSED") +
                          ". Tap Canteen on the map to see the full menu."}
    if where == "MHP":
        return {"answer":"MHP is " + ("OPEN" if is_open("mhp") else "CLOSED") +
                          "; it serves Biryanis, Naans, Fast Food and hosts events today. Tap N-Block → MHP for details."}
    if where == "Library":
        return {"answer":"Library is " + ("OPEN" if is_open("library") else "CLOSED") +
                          "; click Library to see available and unavailable books."}
    return {"answer": best["text"].capitalize()}

# ----------------------------
# API Endpoints
# ----------------------------
@app.get("/api/status")
def api_status():
    """
    Returns open/closed for key facilities.
    """
    data = {
        "now": now_time().strftime("%Y-%m-%d %H:%M"),
        "library_open": is_open("library"),
        "exam_cell_open": is_open("exam_cell"),
        "finance_open": is_open("finance_office"),
        "canteen_open": is_open("canteen"),
        "mhp_open": is_open("mhp"),
        "pharmacy_open": is_open("pharmacy"),
    }
    return jsonify(data)

@app.get("/api/library")
def api_library():
    return jsonify({
        "open": is_open("library"),
        "available": CAMPUS["library"]["available_books"],
        "unavailable": CAMPUS["library"]["unavailable_books"]
    })

@app.get("/api/a_block")
def api_a_block():
    return jsonify({
        "exam_cell_open": is_open("exam_cell"),
        "finance_open": is_open("finance_office"),
        "departments": CAMPUS["departments"]["A-Block"]
    })

@app.get("/api/canteen")
def api_canteen():
    return jsonify({
        "open": is_open("canteen"),
        "menu": CAMPUS["canteen_menu"]
    })

@app.get("/api/mhp")
def api_mhp():
    return jsonify({
        "open": is_open("mhp"),
        "about": CAMPUS["mhp"]["about"],
        "menu": CAMPUS["mhp"]["food_menu"],
        "events": CAMPUS["mhp"]["events_today"]
    })

@app.get("/api/departments/<block>")
def api_departments(block):
    return jsonify({"block": block, "departments": CAMPUS["departments"].get(block, [])})

@app.post("/api/ask")
def api_ask():
    q = (request.json or {}).get("q","").strip()
    if not q:
        return jsonify({"answer":"Ask me something about blocks, departments, or timings."})
    return jsonify(answer_query(q))

# ----------------------------
# UI (served as a single HTML page string)
# ----------------------------
HTML = r"""
<!doctype html>
<html>
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Vignan University – Campus Guide</title>
<style>
:root{
  --bg:#0b1220; --card:#111a2b; --ink:#e8eefc; --accent:#5aa8ff; --ok:#2ecc71; --no:#ff5a67; --gold:#ffcf40;
}
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,"Helvetica Neue",Arial;
     background:linear-gradient(180deg,#0b1220 0%,#0e1730 100%); color:var(--ink);}
.header{padding:14px 18px; display:flex; gap:12px; align-items:center; justify-content:space-between; border-bottom:1px solid #203255}
.badge{background:#14213c; border:1px solid #223659; padding:6px 10px; border-radius:999px; font-weight:600; letter-spacing:.2px}
.container{display:grid; grid-template-columns: 1fr 380px; gap:16px; padding:16px; min-height:calc(100vh - 58px)}
.card{background:var(--card); border:1px solid #1d2b4a; border-radius:18px; box-shadow:0 10px 25px rgba(0,0,0,.35)}
.map{position:relative; padding:16px;}
.panel{padding:16px; display:flex; flex-direction:column; gap:12px}
h2,h3{margin:0 0 8px}
small{opacity:.8}
.grid{
  position:relative; height: calc(100vh - 120px);
  min-height:560px; border-radius:14px; border:1px dashed #28406e; padding:6px; overflow:hidden;
  background:
    radial-gradient(1000px 300px at 60% 6%, rgba(90,168,255,.12), transparent 35%),
    radial-gradient(800px 300px at 35% 80%, rgba(255,207,64,.08), transparent 40%);
}
.block{
  position:absolute; border:1px solid #32538b; border-radius:12px; padding:8px 10px;
  background:rgba(17,26,43,.85); backdrop-filter: blur(3px);
  cursor:pointer; transition:.15s transform ease, .2s box-shadow ease;
}
.block:hover{transform:translateY(-2px); box-shadow:0 6px 18px rgba(0,0,0,.35)}
.block h4{margin:0 0 4px; font-size:14px}
.row{display:flex; gap:6px; flex-wrap:wrap}
.k{padding:6px 8px; border-radius:10px; border:1px solid #27416c; background:#0f1a30; font-size:12px}
.status{font-weight:700}
.status.ok{color:var(--ok)} .status.no{color:var(--no)}
.pill{display:inline-block; padding:4px 8px; border-radius:999px; border:1px solid #335593; background:#0d1830; font-size:12px}
hr{border:none;border-top:1px solid #223a66}
.btn{border:none; background:#1b2b4a; border:1px solid #2b4f8e; color:#eaf2ff; padding:8px 12px; border-radius:12px; cursor:pointer}
.btn:hover{background:#223a66}
.list{display:grid; gap:6px}
.item{padding:8px; border:1px solid #27416c; border-radius:10px; background:#0f1a30}
.two{display:grid; grid-template-columns:1fr 1fr; gap:8px}
.small{font-size:13px; opacity:.9}
.search{display:flex; gap:8px}
input[type="text"]{flex:1; padding:10px 12px; border-radius:12px; border:1px solid #2b4f8e; background:#0f1a30; color:#eaf2ff}
footer{padding:8px 16px; opacity:.7; text-align:center}
.tooltip{position:absolute; top:-9999px; left:-9999px; z-index:1000}
.dialog{position:fixed; inset:0; display:none; align-items:center; justify-content:center; z-index:2000}
.dialog.show{display:flex}
.modal{width:min(780px,92vw); max-height:80vh; overflow:auto}
.tag{background:#162646; border:1px solid #2b4f8e; padding:4px 8px; border-radius:999px; font-size:12px}
.legend{position:absolute; right:12px; top:12px; display:flex; gap:6px; flex-wrap:wrap}
</style>
</head>
<body>
  <div class="header">
    <div class="badge">Vignan University – Campus Guide</div>
    <div class="row">
      <span class="pill">Main Gate-1 → Library (Left), A-Block (Right)</span>
      <span class="pill">Ahead: H-Block ⬆ | Ground ⬆ | Canteen ⬅</span>
      <span class="pill">Further: N-Block ⬅ | Boys Hostel ⬆ | Pharmacy ➜ | U-Block ⬅</span>
    </div>
  </div>

  <div class="container">
    <div class="card map">
      <div class="grid" id="grid">
        <div class="legend">
          <span class="tag">Click any block</span>
          <span class="tag" id="clock"></span>
        </div>

        <!-- Layout approximates the hand sketch -->

        <!-- Main Gate - 1 -->
        <div class="block" style="left:46%; bottom:8px; width:120px; text-align:center;">
          <h4>Main Gate-1</h4>
          <div class="small">Start here</div>
        </div>

        <!-- Library (left) -->
        <div class="block" data-type="library" style="left:6%; bottom:80px; width:150px; height:120px;">
          <h4>Library</h4>
          <div class="small">Left of main road</div>
          <div class="status" id="libStatus">...</div>
        </div>

        <!-- A-Block (right) -->
        <div class="block" data-type="ablock" style="right:6%; bottom:80px; width:150px; height:120px;">
          <h4>A-Block</h4>
          <div class="small">Exam Cell (G), Finance (1F)</div>
          <div class="status" id="aStatus">...</div>
        </div>

        <!-- H-Block (in front of A) -->
        <div class="block" data-type="hblock" style="right:8%; bottom:230px; width:150px; height:120px;">
          <h4>H-Block</h4>
          <div class="small">ECE, EEE, Chem, BioTech...</div>
        </div>

        <!-- Ground in front of H -->
        <div class="block" data-type="ground" style="right:24%; bottom:230px; width:130px; height:90px;">
          <h4>Ground</h4>
          <div class="small">Events & Sports</div>
        </div>

        <!-- Canteen (left of that ground) -->
        <div class="block" data-type="canteen" style="right:40%; bottom:230px; width:120px; height:100px;">
          <h4>Canteen</h4>
          <div class="status" id="canteenStatus">...</div>
        </div>

        <!-- N-Block (ahead left) -->
        <div class="block" data-type="nblock" style="left:20%; bottom:230px; width:200px; height:200px;">
          <h4>N-Block</h4>
          <div class="small">CSE, ACSE, MHP (G)</div>
        </div>

        <!-- Boys Hostel -->
        <div class="block" data-type="boys" style="right:18%; bottom:360px; width:140px; height:120px;">
          <h4>Boys Hostel</h4>
        </div>

        <!-- Pharmacy (right after split) -->
        <div class="block" data-type="pharmacy" style="right:2%; bottom:360px; width:140px; height:140px;">
          <h4>Pharmacy Block</h4>
          <div class="status" id="pharmStatus">...</div>
        </div>

        <!-- U-Block (left after split) -->
        <div class="block" data-type="ublock" style="left:6%; bottom:360px; width:140px; height:140px;">
          <h4>U-Block</h4>
        </div>

        <!-- Main Ground (top) -->
        <div class="block" data-type="main_ground" style="left:26%; top:14px; width:42%; height:110px; border-style:solid; border-radius:60px;">
          <h4 style="text-align:center">Main Ground</h4>
        </div>

        <!-- Main Gate - 2 near girls hostel (marker only) -->
        <div class="block" style="left:2%; top:16px; width:120px; text-align:center;">
          <h4>Main Gate-2</h4>
          <div class="small">Near Girls Hostel</div>
        </div>

      </div>
    </div>

    <div class="card panel">
      <h2>Ask Campus Guide</h2>
      <div class="search">
        <input id="q" type="text" placeholder="Try: Is Exam Cell open?  Where is ACSE?  Show H-Block departments..."/>
        <button class="btn" onclick="ask()">Ask</button>
      </div>
      <div id="ans" class="item small">Tip: Click blocks on the map for details.</div>
      <hr/>
      <h3>Quick Info</h3>
      <div id="quick" class="list"></div>
      <div class="row">
        <span class="k">Library: <span id="k_lib">...</span></span>
        <span class="k">Canteen: <span id="k_cant">...</span></span>
        <span class="k">MHP: <span id="k_mhp">...</span></span>
        <span class="k">Pharmacy: <span id="k_ph">...</span></span>
      </div>
      <footer>Prototype UI • No external services • Times are demo schedules</footer>
    </div>
  </div>

  <!-- Dialog -->
  <div class="dialog" id="dlg">
    <div class="card modal">
      <div style="display:flex; align-items:center; justify-content:space-between; padding:12px 16px; border-bottom:1px solid #223a66">
        <h3 id="dlgTitle">Details</h3>
        <button class="btn" onclick="hideDlg()">Close</button>
      </div>
      <div style="padding:14px 16px" id="dlgBody"></div>
    </div>
  </div>

<script>
const $ = (q)=>document.querySelector(q);
const clock = ()=>{$("#clock").textContent = new Date().toLocaleString();}; clock(); setInterval(clock,1000);

async function loadStatus(){
  const res = await fetch('/api/status'); const d = await res.json();
  const yes = s=> `<span class="status ok">OPEN</span>`;
  const no  = s=> `<span class="status no">CLOSED</span>`;
  $('#libStatus').innerHTML = d.library_open? yes(): no();
  $('#aStatus').innerHTML   = (d.exam_cell_open||d.finance_open) ? yes(): no();
  $('#canteenStatus').innerHTML = d.canteen_open? yes(): no();
  $('#pharmStatus').innerHTML = d.pharmacy_open? yes(): no();
  $('#k_lib').textContent = d.library_open?'OPEN':'CLOSED';
  $('#k_cant').textContent = d.canteen_open?'OPEN':'CLOSED';
  $('#k_mhp').textContent = d.mhp_open?'OPEN':'CLOSED';
  $('#k_ph').textContent  = d.pharmacy_open?'OPEN':'CLOSED';
  $('#quick').innerHTML =
    `<div class="item">Now: <b>${d.now}</b></div>
     <div class="two">
       <div class="item small">Exam Cell: <b>${d.exam_cell_open?'OPEN':'CLOSED'}</b></div>
       <div class="item small">Finance Office: <b>${d.finance_open?'OPEN':'CLOSED'}</b></div>
     </div>`;
}
loadStatus(); setInterval(loadStatus, 60000);

function showDlg(title, html){ $('#dlgTitle').textContent = title; $('#dlgBody').innerHTML = html; $('#dlg').classList.add('show'); }
function hideDlg(){ $('#dlg').classList.remove('show'); }

async function onBlockClick(type){
  if(type==='library'){
    const d = await (await fetch('/api/library')).json();
    showDlg('Library', `
      <div class="row"><span class="pill">Status: <b>${d.open?'OPEN':'CLOSED'}</b></span></div>
      <h3>Available Books</h3>
      <div class="list">${d.available.map(x=>`<div class="item">${x}</div>`).join('')}</div>
      <h3 style="margin-top:12px">Checked-out / Not Available</h3>
      <div class="list">${d.unavailable.map(x=>`<div class="item">${x}</div>`).join('')}</div>
    `);
  }
  else if(type==='ablock'){
    const d = await (await fetch('/api/a_block')).json();
    showDlg('A-Block', `
      <div class="row">
        <span class="pill">Exam Cell: <b>${d.exam_cell_open?'OPEN':'CLOSED'}</b></span>
        <span class="pill">Finance Office: <b>${d.finance_open?'OPEN':'CLOSED'}</b></span>
      </div>
      <h3>Departments</h3>
      <div class="list">${d.departments.map(x=>`<div class="item">${x}</div>`).join('')}</div>
    `);
  }
  else if(type==='hblock'){
    const d = await (await fetch('/api/departments/H-Block')).json();
    showDlg('H-Block – Departments', `<div class="list">${d.departments.map(x=>`<div class="item">${x}</div>`).join('')}</div>`);
  }
  else if(type==='ground'){
    showDlg('Ground', `
      <div class="list">
        <div class="item small">Practice & matches are held here. Check Main Ground for large events.</div>
      </div>
    `);
  }
  else if(type==='canteen'){
    const d = await (await fetch('/api/canteen')).json();
    showDlg('Canteen – Menu Card', `
      <div class="row"><span class="pill">Status: <b>${d.open?'OPEN':'CLOSED'}</b></span></div>
      ${d.menu.map(sec=>`
        <h3>${sec.section}</h3>
        <div class="two">${sec.items.map(i=>`<div class="item">${i}</div>`).join('')}</div>
      `).join('')}
    `);
  }
  else if(type==='nblock'){
    const d = await (await fetch('/api/departments/N-Block')).json();
    const mhp = await (await fetch('/api/mhp')).json();
    showDlg('N-Block (CSE, ACSE) + MHP', `
      <h3>Departments</h3>
      <div class="list">${d.departments.map(x=>`<div class="item">${x}</div>`).join('')}</div>
      <hr/>
      <div class="row"><span class="pill">MHP: <b>${mhp.open?'OPEN':'CLOSED'}</b></span></div>
      <div class="small">${mhp.about}</div>
      ${mhp.menu.map(sec=>`
        <h3>${sec.section}</h3>
        <div class="two">${sec.items.map(i=>`<div class="item">${i}</div>`).join('')}</div>
      `).join('')}
      <h3 style="margin-top:10px">Today's Events</h3>
      <div class="two">${mhp.events.map(e=>`<div class="item"><b>${e.time}</b> — ${e.title}</div>`).join('')}</div>
    `);
  }
  else if(type==='boys'){
    const d = await (await fetch('/api/departments/Boys Hostel')).json();
    showDlg('Boys Hostel', `<div class="list">${d.departments.map(x=>`<div class="item">${x}</div>`).join('')}
      <div class="item small">Road splits here: ➜ Pharmacy Block | ⬅ U-Block</div></div>`);
  }
  else if(type==='pharmacy'){
    const d = await (await fetch('/api/departments/Pharmacy Block')).json();
    const s = await (await fetch('/api/status')).json();
    showDlg('Pharmacy Block', `
      <div class="row"><span class="pill">Status: <b>${s.pharmacy_open?'OPEN':'CLOSED'}</b></span></div>
      <h3>Departments</h3>
      <div class="list">${d.departments.map(x=>`<div class="item">${x}</div>`).join('')}</div>
    `);
  }
  else if(type==='ublock'){
    const d = await (await fetch('/api/departments/U-Block')).json();
    showDlg('U-Block', `<div class="list">${d.departments.map(x=>`<div class="item">${x}</div>`).join('')}</div>`);
  }
  else if(type==='main_ground'){
    const d = await (await fetch('/api/departments/Main Ground')).json();
    showDlg('Main Ground', `<div class="list">${d.departments.map(x=>`<div class="item">${x}</div>`).join('')}
      <div class="item small">Large fests and sports events are hosted here.</div></div>`);
  }
}

document.querySelectorAll('.block[data-type]').forEach(el=>{
  el.addEventListener('click', ()=> onBlockClick(el.dataset.type));
});

async function ask(){
  const q = $('#q').value.trim(); if(!q){return;}
  const res = await fetch('/api/ask',{method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({q})});
  const d = await res.json();
  $('#ans').innerHTML = d.answer;
}
</script>
</body>
</html>
"""

@app.get("/")
def index():
    resp = make_response(HTML)
    resp.headers["Content-Type"] = "text/html; charset=utf-8"
    return resp

# ----------------------------
# Run
# ----------------------------
def open_browser(port):
    webbrowser.open_new(f"http://127.0.0.1:{port}/")

if __name__ == "__main__":
    port = int(os.environ.get("PORT","5000"))
    threading.Timer(0.8, lambda: open_browser(port)).start()
    app.run(host="127.0.0.1", port=port, debug=False)
