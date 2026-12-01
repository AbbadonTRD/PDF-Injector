#!/usr/bin/env python3
"""
PDF Injector - tracking server with a live web dashboard.

Serves a transparent 1x1 beacon, resolves each hit to an approximate
location, records it as a structured event, and shows everything on a
clean dashboard at http://localhost:5000/.

For CTF and authorised security research only.
"""

import os
import io
import base64
import json
import logging
from datetime import datetime, timezone
from threading import Lock

import requests
from flask import Flask, Response, request, jsonify, redirect

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)

file_lock = Lock()

LOG_TXT = "logs.txt"
EVENTS_FILE = "events.jsonl"

# Transparent 1x1 PNG (smallest possible).
TRANSPARENT_PIXEL = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)


# --------------------------------------------------------------------------- #
# Request parsing
# --------------------------------------------------------------------------- #
def get_client_ip():
    """Return the real client IP, honouring common proxy headers."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.headers.get("X-Real-IP"):
        return request.headers.get("X-Real-IP")
    return request.remote_addr


def parse_user_agent(ua):
    """Best-effort browser / OS / device from a user-agent string."""
    ua = ua or ""
    low = ua.lower()

    if "edg/" in low or "edge" in low:
        browser = "Edge"
    elif "opr/" in low or "opera" in low:
        browser = "Opera"
    elif "chrome" in low and "chromium" not in low:
        browser = "Chrome"
    elif "firefox" in low:
        browser = "Firefox"
    elif "safari" in low:
        browser = "Safari"
    elif "curl" in low:
        browser = "curl"
    elif low.strip() == "" or low == "unknown":
        browser = "Unknown"
    else:
        browser = "Other"

    if "windows" in low:
        os_name = "Windows"
    elif "iphone" in low or "ipad" in low or "ios" in low:
        os_name = "iOS"
    elif "mac os" in low or "macintosh" in low:
        os_name = "macOS"
    elif "android" in low:
        os_name = "Android"
    elif "linux" in low:
        os_name = "Linux"
    else:
        os_name = "Unknown"

    is_mobile = any(k in low for k in ("iphone", "ipad", "android", "mobile"))
    device = "Mobile" if is_mobile else ("Desktop" if os_name != "Unknown" else "Unknown")

    return {"browser": browser, "os": os_name, "device": device}


def get_geo_data(ip_address):
    """Resolve an approximate location for an IP via ip-api.com (free tier)."""
    # Local / private addresses never resolve; skip the lookup.
    if not ip_address or ip_address.startswith(("127.", "10.", "192.168.", "172.")) or ip_address in ("::1", "localhost"):
        return None
    try:
        resp = requests.get(f"http://ip-api.com/json/{ip_address}", timeout=5)
        resp.raise_for_status()
        data = resp.json()
        if data.get("status") == "success":
            return {
                "country": data.get("country", "Unknown"),
                "region": data.get("regionName", "Unknown"),
                "city": data.get("city", "Unknown"),
                "latitude": data.get("lat", 0.0),
                "longitude": data.get("lon", 0.0),
                "isp": data.get("isp", "Unknown"),
                "timezone": data.get("timezone", "Unknown"),
                "zip_code": data.get("zip", "Unknown"),
            }
        logger.warning("Geo lookup failed for %s: %s", ip_address, data.get("message", "unknown"))
    except requests.exceptions.RequestException as exc:
        logger.error("Geo request error for %s: %s", ip_address, exc)
    except json.JSONDecodeError as exc:
        logger.error("Geo decode error for %s: %s", ip_address, exc)
    return None


# --------------------------------------------------------------------------- #
# Storage
# --------------------------------------------------------------------------- #
def record_event(ip, user_agent, geo, meta):
    """Append a structured event to events.jsonl and a readable line to logs.txt."""
    now = datetime.now(timezone.utc)
    ua_info = parse_user_agent(user_agent)

    event = {
        "ts": now.isoformat(),
        "ip": ip,
        "ua": user_agent,
        "doc": meta.get("doc") or meta.get("pdf") or "",
        "event": meta.get("event") or "open",
        "method": meta.get("method") or "pixel",
        "browser": ua_info["browser"],
        "os": ua_info["os"],
        "device": ua_info["device"],
        "country": geo["country"] if geo else "Unknown",
        "region": geo["region"] if geo else "Unknown",
        "city": geo["city"] if geo else "Unknown",
        "lat": geo["latitude"] if geo else None,
        "lon": geo["longitude"] if geo else None,
        "isp": geo["isp"] if geo else "Unknown",
        "precise": False,
        "accuracy": None,
    }

    # Precise browser geolocation (consent mode) overrides the IP-based coordinates.
    try:
        if meta.get("lat") not in (None, "") and meta.get("lon") not in (None, ""):
            event["lat"] = float(meta["lat"])
            event["lon"] = float(meta["lon"])
            event["precise"] = True
            if meta.get("acc") not in (None, ""):
                event["accuracy"] = float(meta["acc"])
    except (TypeError, ValueError):
        pass

    with file_lock:
        try:
            with open(EVENTS_FILE, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(event) + "\n")
        except Exception as exc:  # pragma: no cover - disk errors
            logger.error("Failed to write %s: %s", EVENTS_FILE, exc)

        local_time = now.astimezone().strftime("%Y-%m-%d %H:%M:%S")
        where = f"{event['city']}, {event['region']}, {event['country']}" if geo else "Location unknown"
        line = (
            f"{'='*80}\n"
            f"TIMESTAMP: {local_time}\n"
            f"IP ADDRESS: {ip}\n"
            f"DOCUMENT: {event['doc'] or '(unnamed)'}\n"
            f"EVENT: {event['event']}\n"
            f"DEVICE: {ua_info['device']} / {ua_info['os']} / {ua_info['browser']}\n"
            f"LOCATION: {where}\n"
            f"USER AGENT: {user_agent}\n"
            f"{'='*80}\n"
        )
        try:
            with open(LOG_TXT, "a", encoding="utf-8") as fh:
                fh.write(line)
        except Exception as exc:  # pragma: no cover
            logger.error("Failed to write %s: %s", LOG_TXT, exc)

    return event


def load_events():
    """Read all structured events, newest first."""
    if not os.path.exists(EVENTS_FILE):
        return []
    events = []
    with file_lock:
        try:
            with open(EVENTS_FILE, "r", encoding="utf-8") as fh:
                for raw in fh:
                    raw = raw.strip()
                    if raw:
                        try:
                            events.append(json.loads(raw))
                        except json.JSONDecodeError:
                            continue
        except Exception as exc:  # pragma: no cover
            logger.error("Failed to read %s: %s", EVENTS_FILE, exc)
    events.reverse()
    return events


def summarise(events):
    """Headline numbers for the dashboard cards."""
    ips = {e.get("ip") for e in events if e.get("ip")}
    countries = {e.get("country") for e in events if e.get("country") and e.get("country") != "Unknown"}
    docs = {e.get("doc") for e in events if e.get("doc")}
    return {
        "total_opens": len(events),
        "unique_visitors": len(ips),
        "countries": len(countries),
        "documents": len(docs),
        "last_seen": events[0]["ts"] if events else None,
    }


# --------------------------------------------------------------------------- #
# Beacon
# --------------------------------------------------------------------------- #
def _pixel_response():
    return Response(
        io.BytesIO(TRANSPARENT_PIXEL).getvalue(),
        mimetype="image/png",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Expires": "0",
            "Content-Length": str(len(TRANSPARENT_PIXEL)),
        },
    )


@app.route("/logger.png", methods=["GET"])
def pixel_logger():
    """Serve the transparent beacon and record the hit."""
    try:
        ip = get_client_ip()
        user_agent = request.headers.get("User-Agent", "Unknown")
        meta = {k: request.args.get(k) for k in ("doc", "pdf", "event", "method", "source", "time", "lat", "lon", "acc")}
        geo = get_geo_data(ip)
        event = record_event(ip, user_agent, geo, meta)
        logger.info("Beacon hit: %s | %s | %s", event["ip"], event["city"], event["doc"] or "(unnamed)")
    except Exception as exc:
        logger.error("pixel_logger error: %s", exc)
    return _pixel_response()


# --------------------------------------------------------------------------- #
# Dashboard + APIs
# --------------------------------------------------------------------------- #
@app.route("/", methods=["GET"])
def home():
    return redirect("/dashboard")


@app.route("/api/events", methods=["GET"])
def api_events():
    events = load_events()
    return jsonify({"summary": summarise(events), "events": events[:200]})


@app.route("/stats", methods=["GET"])
def get_stats():
    events = load_events()
    summary = summarise(events)
    summary["status"] = "active"
    return jsonify(summary)


@app.route("/health", methods=["GET"])
def health_check():
    return jsonify({
        "status": "healthy",
        "service": "PDF Injector tracker",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    })


@app.route("/dashboard", methods=["GET"])
def dashboard():
    return Response(DASHBOARD_HTML, mimetype="text/html")


@app.errorhandler(404)
def not_found(_error):
    return jsonify({"error": "Endpoint not found"}), 404


@app.errorhandler(500)
def internal_error(_error):
    return jsonify({"error": "Internal server error"}), 500


DASHBOARD_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDF Injector — Tracking Dashboard</title>
<style>
  :root{
    --bg:#0b0e14; --panel:#11151f; --panel-2:#161b27; --line:#232a39;
    --text:#e6e9ef; --muted:#8b93a7; --accent:#6ea8fe; --good:#4ade80; --warn:#fbbf24;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--text);
       font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  .wrap{max-width:1080px;margin:0 auto;padding:32px 20px 64px}
  header{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:28px;flex-wrap:wrap}
  .brand{display:flex;align-items:center;gap:12px}
  .dot{width:10px;height:10px;border-radius:50%;background:var(--good);box-shadow:0 0 0 4px rgba(74,222,128,.15)}
  h1{font-size:19px;margin:0;font-weight:650;letter-spacing:.2px}
  .sub{color:var(--muted);font-size:13px;margin-top:2px}
  .status{display:flex;align-items:center;gap:8px;color:var(--muted);font-size:13px}
  .cards{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:26px}
  .card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px 18px 16px}
  .card .label{color:var(--muted);font-size:12px;text-transform:uppercase;letter-spacing:.8px}
  .card .value{font-size:30px;font-weight:680;margin-top:8px;letter-spacing:.5px}
  .panel{background:var(--panel);border:1px solid var(--line);border-radius:14px;overflow:hidden}
  .panel h2{font-size:14px;margin:0;padding:16px 18px;border-bottom:1px solid var(--line);
            color:var(--muted);text-transform:uppercase;letter-spacing:.8px;font-weight:600}
  table{width:100%;border-collapse:collapse}
  th,td{text-align:left;padding:12px 16px;font-size:14px;border-bottom:1px solid var(--line);vertical-align:top}
  th{color:var(--muted);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.6px;background:var(--panel-2)}
  tr:last-child td{border-bottom:none}
  td.doc{color:var(--text)}
  .pill{display:inline-block;padding:2px 9px;border-radius:999px;font-size:12px;
        background:rgba(110,168,254,.12);color:var(--accent);border:1px solid rgba(110,168,254,.25)}
  .pill.close{background:rgba(251,191,36,.12);color:var(--warn);border-color:rgba(251,191,36,.25)}
  .pill.gps{background:rgba(74,222,128,.14);color:var(--good);border-color:rgba(74,222,128,.3)}
  .maplink{color:inherit;text-decoration:none}
  .maplink:hover{text-decoration:underline}
  .muted{color:var(--muted)}
  .empty{padding:48px 18px;text-align:center;color:var(--muted)}
  .empty code{background:var(--panel-2);border:1px solid var(--line);border-radius:6px;padding:2px 7px;color:var(--text)}
  footer{margin-top:22px;color:var(--muted);font-size:12px;text-align:center}
  @media(max-width:720px){.cards{grid-template-columns:repeat(2,1fr)}
    th.hide,td.hide{display:none}}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <span class="dot"></span>
      <div>
        <h1>PDF Injector</h1>
        <div class="sub">Document tracking dashboard</div>
      </div>
    </div>
    <div class="status"><span id="live">Live</span> · updated <span id="updated">just now</span></div>
  </header>

  <div class="cards">
    <div class="card"><div class="label">Total opens</div><div class="value" id="c-opens">0</div></div>
    <div class="card"><div class="label">Unique visitors</div><div class="value" id="c-visitors">0</div></div>
    <div class="card"><div class="label">Countries</div><div class="value" id="c-countries">0</div></div>
    <div class="card"><div class="label">Documents</div><div class="value" id="c-docs">0</div></div>
  </div>

  <div class="panel">
    <h2>Recent activity</h2>
    <div id="table-host">
      <div class="empty" id="empty">
        No opens yet. Start the server, create a tracked file with
        <code>pdf_to_html_tracker.py</code>, and share it — hits appear here.
      </div>
    </div>
  </div>

  <footer>PDF Injector · for authorised security research only</footer>
</div>

<script>
function ago(iso){
  if(!iso) return "never";
  var s=Math.floor((Date.now()-new Date(iso).getTime())/1000);
  if(s<5) return "just now";
  if(s<60) return s+"s ago";
  if(s<3600) return Math.floor(s/60)+"m ago";
  if(s<86400) return Math.floor(s/3600)+"h ago";
  return Math.floor(s/86400)+"d ago";
}
function esc(v){return (v==null?"":String(v)).replace(/[&<>"]/g,function(c){
  return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function row(e){
  var loc=[e.city,e.country].filter(function(x){return x && x!=="Unknown";}).join(", ")||"Unknown";
  var dev=[e.device,e.os,e.browser].filter(function(x){return x && x!=="Unknown";}).join(" · ")||"Unknown";
  var ev=(e.event||"open");
  var label=ev==="geo"?"location":(ev==="geo_denied"?"declined":ev);
  var cls="pill";
  if(/close|hidden|denied/.test(ev)) cls="pill close";
  if(ev==="geo") cls="pill gps";
  var locHtml=esc(loc);
  if(e.precise && e.lat!=null && e.lon!=null){
    var acc=e.accuracy!=null?" ±"+Math.round(e.accuracy)+"m":"";
    var u="https://www.openstreetmap.org/?mlat="+encodeURIComponent(e.lat)+"&mlon="+encodeURIComponent(e.lon)+"#map=16/"+encodeURIComponent(e.lat)+"/"+encodeURIComponent(e.lon);
    locHtml="<a class='maplink' target='_blank' rel='noopener' href='"+u+"'>"+esc(loc)+" <span class='pill gps'>GPS"+acc+"</span></a>";
  }
  return "<tr>"+
    "<td class='muted' title='"+esc(e.ts)+"'>"+ago(e.ts)+"</td>"+
    "<td class='doc'>"+esc(e.doc||"(unnamed)")+" <span class='"+cls+"'>"+esc(label)+"</span></td>"+
    "<td>"+locHtml+"</td>"+
    "<td class='hide muted'>"+esc(e.ip||"")+"</td>"+
    "<td class='hide muted'>"+esc(dev)+"</td>"+
    "</tr>";
}
function render(data){
  var s=data.summary||{};
  document.getElementById("c-opens").textContent=s.total_opens||0;
  document.getElementById("c-visitors").textContent=s.unique_visitors||0;
  document.getElementById("c-countries").textContent=s.countries||0;
  document.getElementById("c-docs").textContent=s.documents||0;
  document.getElementById("updated").textContent="just now";
  var host=document.getElementById("table-host");
  var ev=data.events||[];
  if(!ev.length){return;}
  var html="<table><thead><tr><th>When</th><th>Document</th><th>Location</th>"+
           "<th class='hide'>IP</th><th class='hide'>Device</th></tr></thead><tbody>";
  for(var i=0;i<ev.length;i++){html+=row(ev[i]);}
  html+="</tbody></table>";
  host.innerHTML=html;
}
function tick(){
  fetch("/api/events").then(function(r){return r.json();}).then(render).catch(function(){
    document.getElementById("live").textContent="Offline";
  });
}
tick();
setInterval(tick,5000);
</script>
</body>
</html>"""


def initialize_log_file():
    if not os.path.exists(LOG_TXT):
        try:
            with open(LOG_TXT, "w", encoding="utf-8") as fh:
                fh.write(f"PDF INJECTOR TRACKER LOG - CREATED {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
                fh.write("=" * 80 + "\n")
        except Exception as exc:  # pragma: no cover
            logger.error("Failed to create %s: %s", LOG_TXT, exc)


if __name__ == "__main__":
    initialize_log_file()
    print("=" * 60)
    print("  PDF Injector tracking server")
    print("=" * 60)
    print("  Dashboard : http://localhost:5000/")
    print("  Beacon    : http://localhost:5000/logger.png")
    print("  Stats API : http://localhost:5000/stats")
    print("  Health    : http://localhost:5000/health")
    print("=" * 60)
    print("  Open the dashboard in your browser to watch opens live.")
    print("  Press Ctrl+C to stop.\n")
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
