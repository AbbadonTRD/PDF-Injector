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
    return jsonify({"summary": summarise(events), "events": events[:2000]})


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
  @import url("https://unpkg.com/leaflet@1.9.4/dist/leaflet.css");
  :root{
    --bg:#0a0d13; --panel:#10141d; --panel-2:#161b27; --line:#232a39;
    --text:#e6e9ef; --muted:#8b93a7; --accent:#2dd4bf; --accent-soft:rgba(45,212,191,.14);
    --good:#4ade80; --warn:#fbbf24;
  }
  *{box-sizing:border-box}
  html,body{height:100%}
  body{margin:0;background:var(--bg);color:var(--text);overflow:hidden;
       font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
  .app{display:flex;flex-direction:column;height:100vh}
  .topbar{display:flex;align-items:center;gap:16px;padding:0 18px;height:56px;flex:0 0 auto;z-index:600;
          background:var(--panel);border-bottom:1px solid var(--line)}
  .brand{display:flex;align-items:center;gap:10px;font-weight:650}
  .brand .dot{width:9px;height:9px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 4px var(--accent-soft)}
  .brand .name{font-size:15px;letter-spacing:.2px}
  .seg{display:flex;background:var(--panel-2);border:1px solid var(--line);border-radius:10px;padding:3px}
  .seg button{background:none;border:0;color:var(--muted);font:inherit;font-size:13px;
              padding:5px 12px;border-radius:7px;cursor:pointer;line-height:1}
  .seg button.on{background:var(--accent-soft);color:var(--accent)}
  .spacer{flex:1}
  .counts{display:flex;align-items:center;gap:16px;color:var(--muted);font-size:13px}
  .counts b{color:var(--text);font-weight:650}
  .live{display:flex;align-items:center;gap:7px;color:var(--muted);font-size:13px}
  .live .dot{width:7px;height:7px;border-radius:50%;background:var(--good)}
  .live.off .dot{background:var(--warn)}
  .body{display:flex;flex:1;min-height:0;position:relative}
  #map{flex:1;min-width:0;background:#0a0d13}
  .side{width:340px;flex:0 0 340px;background:var(--panel);border-left:1px solid var(--line);
        display:flex;flex-direction:column;min-height:0}
  .side .head{display:flex;align-items:center;justify-content:space-between;padding:16px 18px 12px}
  .side .head .title{font-size:12px;text-transform:uppercase;letter-spacing:.8px;color:var(--muted);font-weight:650}
  .tabs{display:flex;gap:4px}
  .tabs button{background:none;border:0;color:var(--muted);font:inherit;font-size:12px;
               padding:4px 9px;border-radius:7px;cursor:pointer}
  .tabs button.on{background:var(--panel-2);color:var(--text)}
  .list{overflow-y:auto;flex:1;padding:4px 10px 14px}
  .loc{display:flex;align-items:center;gap:12px;padding:10px;border-radius:10px;cursor:pointer}
  .loc:hover{background:var(--panel-2)}
  .loc .rank{width:20px;text-align:center;color:var(--muted);font-size:13px;font-variant-numeric:tabular-nums}
  .loc .meta{flex:1;min-width:0}
  .loc .nm{font-weight:600;font-size:14px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .loc .sub{color:var(--muted);font-size:12px;margin-top:1px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .loc .cnt{color:var(--text);font-weight:650;font-variant-numeric:tabular-nums}
  .loc .gps{display:inline-block;margin-left:6px;font-size:10px;letter-spacing:.4px;color:var(--good);
            border:1px solid rgba(74,222,128,.3);background:rgba(74,222,128,.12);border-radius:999px;padding:0 6px}
  .loc.nopos{cursor:default}
  .loc.nopos:hover{background:none}
  .act{padding:11px 10px;border-radius:10px}
  .act:hover{background:var(--panel-2)}
  .act .ln{display:flex;justify-content:space-between;gap:8px}
  .act .doc{font-weight:600;font-size:13px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .act .t{color:var(--muted);font-size:12px;flex:0 0 auto}
  .act .sub{color:var(--muted);font-size:12px;margin-top:2px}
  .pill{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11px;margin-left:6px;
        background:var(--accent-soft);color:var(--accent);border:1px solid rgba(45,212,191,.25)}
  .pill.close{background:rgba(251,191,36,.12);color:var(--warn);border-color:rgba(251,191,36,.25)}
  .pill.gps{background:rgba(74,222,128,.14);color:var(--good);border-color:rgba(74,222,128,.3)}
  .empty{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;z-index:450;pointer-events:none}
  .empty .box{background:rgba(16,20,29,.92);border:1px solid var(--line);border-radius:14px;pointer-events:auto;
              padding:22px 26px;max-width:420px;text-align:center;color:var(--muted);font-size:13px}
  .empty code{background:var(--panel-2);border:1px solid var(--line);border-radius:6px;padding:2px 7px;color:var(--text)}
  .maplink{color:var(--accent);text-decoration:none}
  .maplink:hover{text-decoration:underline}
  .leaflet-container{background:#0a0d13;font-family:inherit}
  .leaflet-popup-content-wrapper,.leaflet-popup-tip{background:var(--panel);color:var(--text);
        border:1px solid var(--line);box-shadow:0 10px 30px rgba(0,0,0,.5)}
  .leaflet-popup-content{margin:12px 14px;font-size:13px;line-height:1.55}
  .leaflet-container a.leaflet-popup-close-button{color:var(--muted)}
  .leaflet-control-zoom a{background:var(--panel);color:var(--text);border-color:var(--line)}
  .leaflet-control-zoom a:hover{background:var(--panel-2)}
  .leaflet-control-attribution{background:rgba(10,13,19,.7)!important;color:var(--muted)!important}
  .leaflet-control-attribution a{color:var(--muted)!important}
  .city-label{background:none;border:0;box-shadow:none;color:#cdeee8;font-weight:650;font-size:12px;
              text-shadow:0 1px 4px rgba(0,0,0,.95);letter-spacing:.3px}
  @media(max-width:860px){.side{width:280px;flex-basis:280px}}
</style>
</head>
<body>
<div class="app">
  <div class="topbar">
    <div class="brand"><span class="dot"></span><span class="name">PDF Injector</span></div>
    <div class="seg" id="range">
      <button data-d="7">7d</button>
      <button data-d="30" class="on">30d</button>
      <button data-d="365">1y</button>
      <button data-d="0">All</button>
    </div>
    <div class="seg" id="mode">
      <button data-m="circles" class="on">Circles</button>
      <button data-m="heat">Heatmap</button>
    </div>
    <div class="spacer"></div>
    <div class="counts">
      <span><b id="c-opens">0</b> opens</span>
      <span><b id="c-locs">0</b> locations</span>
    </div>
    <div class="live" id="live"><span class="dot"></span><span id="live-t">Live</span></div>
  </div>
  <div class="body">
    <div id="map"></div>
    <div class="empty" id="empty">
      <div class="box">No opens in this range yet. Start the server, make a tracked file with
      <code>pdf_to_html_tracker.py</code>, and share it. Opens appear here on the map.</div>
    </div>
    <aside class="side">
      <div class="head">
        <span class="title" id="side-title">Locations</span>
        <div class="tabs" id="tabs">
          <button data-t="locations" class="on">Locations</button>
          <button data-t="activity">Activity</button>
        </div>
      </div>
      <div class="list" id="list"></div>
    </aside>
  </div>
</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script src="https://unpkg.com/leaflet.heat@0.2.0/dist/leaflet-heat.js"></script>
<script>
var state={days:30, mode:"circles", tab:"locations"};
var data={summary:{}, events:[]};
var map, layer, heat, firstFit=true;

function esc(v){return (v==null?"":String(v)).replace(/[&<>"]/g,function(c){
  return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function ago(iso){
  if(!iso) return "never";
  var s=Math.floor((Date.now()-new Date(iso).getTime())/1000);
  if(s<5) return "just now";
  if(s<60) return s+"s ago";
  if(s<3600) return Math.floor(s/60)+"m ago";
  if(s<86400) return Math.floor(s/3600)+"h ago";
  return Math.floor(s/86400)+"d ago";
}
function validPt(e){
  if(e.lat==null||e.lon==null) return false;
  var la=+e.lat, lo=+e.lon;
  if(isNaN(la)||isNaN(lo)) return false;
  if(la<-90||la>90||lo<-180||lo>180) return false;
  if(Math.abs(la)<0.01 && Math.abs(lo)<0.01) return false;
  return true;
}
function inRange(e){
  if(!state.days) return true;
  var t=new Date(e.ts).getTime();
  if(isNaN(t)) return true;
  return (Date.now()-t) <= state.days*86400000;
}
function filtered(){return (data.events||[]).filter(inRange);}

function aggregate(evs){
  var groups={}, order=[], nopos={count:0};
  for(var i=0;i<evs.length;i++){
    var e=evs[i];
    if(!validPt(e)){ nopos.count++; continue; }
    var city=(e.city && e.city!=="Unknown")?e.city:null;
    var key=city?(city+"|"+(e.country||"")):("@"+(+e.lat).toFixed(2)+","+(+e.lon).toFixed(2));
    var g=groups[key];
    if(!g){
      g={name:city||"Unknown area",
         region:(e.region && e.region!=="Unknown")?e.region:"",
         country:(e.country && e.country!=="Unknown")?e.country:"",
         count:0, precise:0, sumLat:0, sumLon:0, pts:[]};
      groups[key]=g; order.push(key);
    }
    g.count++; g.sumLat+=(+e.lat); g.sumLon+=(+e.lon);
    if(e.precise){ g.precise++; g.pts.push([+e.lat,+e.lon,e.accuracy,e.doc]); }
  }
  var arr=order.map(function(k){var g=groups[k]; g.lat=g.sumLat/g.count; g.lon=g.sumLon/g.count; return g;});
  arr.sort(function(a,b){return b.count-a.count;});
  return {groups:arr, nopos:nopos};
}

function radiusFor(count){ return Math.min(9+Math.sqrt(count)*6, 46); }

function drawMap(agg){
  layer.clearLayers();
  if(heat){ map.removeLayer(heat); heat=null; }
  var allPts=[];
  if(state.mode==="heat"){
    var hp=[];
    agg.groups.forEach(function(g){ hp.push([g.lat,g.lon,Math.min(1,0.35+g.count/20)]); allPts.push([g.lat,g.lon]); });
    if(hp.length && L.heatLayer){
      heat=L.heatLayer(hp,{radius:28,blur:20,maxZoom:12,minOpacity:.35,
        gradient:{0.0:"#0f766e",0.5:"#2dd4bf",1.0:"#99f6e4"}}).addTo(map);
    }
  }else{
    var maxCount=agg.groups.length?agg.groups[0].count:1;
    agg.groups.forEach(function(g){
      allPts.push([g.lat,g.lon]);
      var c=L.circleMarker([g.lat,g.lon],{radius:radiusFor(g.count),color:"#2dd4bf",weight:1.5,
        opacity:.9,fillColor:"#2dd4bf",fillOpacity:.22});
      var sub=[g.region,g.country].filter(Boolean).join(", ");
      var pop="<b>"+esc(g.name)+"</b>"+(sub?"<br><span style='color:#8b93a7'>"+esc(sub)+"</span>":"")+
              "<br>"+g.count+" open"+(g.count===1?"":"s");
      if(g.precise){ pop+="<br><span style='color:#4ade80'>"+g.precise+" precise (GPS)</span>"; }
      c.bindPopup(pop);
      c.on("click",(function(gg){return function(){ map.flyTo([gg.lat,gg.lon],Math.max(map.getZoom(),11),{duration:.6}); };})(g));
      c.addTo(layer);
      if(g.count>=Math.max(2,maxCount*0.25)){
        c.bindTooltip(esc(g.name),{permanent:true,direction:"center",className:"city-label"});
      }
      g.pts.forEach(function(p){
        var pin=L.circleMarker([p[0],p[1]],{radius:5,color:"#4ade80",weight:2,fillColor:"#0a0d13",fillOpacity:1});
        var acc=(p[2]!=null)?" ±"+Math.round(p[2])+"m":"";
        var u="https://www.openstreetmap.org/?mlat="+p[0]+"&mlon="+p[1]+"#map=16/"+p[0]+"/"+p[1];
        pin.bindPopup("<b>Precise fix</b>"+acc+(p[3]?"<br><span style='color:#8b93a7'>"+esc(p[3])+"</span>":"")+
          "<br><a class='maplink' target='_blank' rel='noopener' href='"+u+"'>Open in map</a>");
        pin.addTo(layer);
      });
    });
  }
  if(firstFit && allPts.length){
    try{ map.fitBounds(allPts,{padding:[60,60],maxZoom:11}); }catch(err){}
    firstFit=false;
  }
}

function drawSide(agg){
  var list=document.getElementById("list");
  var title=document.getElementById("side-title");
  if(state.tab==="activity"){
    title.textContent="Activity";
    var evs=filtered();
    if(!evs.length){ list.innerHTML="<div style='padding:24px 10px;color:#8b93a7;font-size:13px'>No activity in this range.</div>"; return; }
    var h="";
    for(var i=0;i<Math.min(evs.length,120);i++){
      var e=evs[i];
      var loc=[e.city,e.country].filter(function(x){return x && x!=="Unknown";}).join(", ")||"Local Network";
      var dev=[e.device,e.os,e.browser].filter(function(x){return x && x!=="Unknown";}).join(" · ")||"Unknown device";
      var ev=e.event||"open";
      var label=ev==="geo"?"location":(ev==="geo_denied"?"declined":ev);
      var cls="pill"; if(/close|hidden|denied/.test(ev)) cls="pill close"; if(ev==="geo") cls="pill gps";
      h+="<div class='act'><div class='ln'><span class='doc'>"+esc(e.doc||"(unnamed)")+
         "<span class='"+cls+"'>"+esc(label)+"</span></span><span class='t'>"+ago(e.ts)+"</span></div>"+
         "<div class='sub'>"+esc(loc)+" · "+esc(dev)+"</div></div>";
    }
    list.innerHTML=h;
    return;
  }
  title.textContent="Locations";
  if(!agg.groups.length && !agg.nopos.count){
    list.innerHTML="<div style='padding:24px 10px;color:#8b93a7;font-size:13px'>No locations yet.</div>";
    return;
  }
  var html="";
  agg.groups.forEach(function(g,i){
    var sub=[g.region,g.country].filter(Boolean).join(", ")||"Unknown";
    var gps=g.precise?"<span class='gps'>GPS</span>":"";
    html+="<div class='loc' data-lat='"+g.lat+"' data-lon='"+g.lon+"'>"+
      "<span class='rank'>"+(i+1)+"</span>"+
      "<span class='meta'><span class='nm'>"+esc(g.name)+gps+"</span>"+
      "<span class='sub'>"+esc(sub)+"</span></span>"+
      "<span class='cnt'>"+g.count+"</span></div>";
  });
  if(agg.nopos.count){
    html+="<div class='loc nopos'>"+
      "<span class='rank'>&middot;</span>"+
      "<span class='meta'><span class='nm'>Local Network</span>"+
      "<span class='sub'>No map position</span></span>"+
      "<span class='cnt'>"+agg.nopos.count+"</span></div>";
  }
  list.innerHTML=html;
  Array.prototype.forEach.call(list.querySelectorAll(".loc[data-lat]"),function(el){
    el.addEventListener("click",function(){
      var la=+el.getAttribute("data-lat"), lo=+el.getAttribute("data-lon");
      map.flyTo([la,lo],Math.max(map.getZoom(),11),{duration:.6});
    });
  });
}

function render(){
  var evs=filtered();
  var agg=aggregate(evs);
  document.getElementById("c-opens").textContent=evs.length;
  document.getElementById("c-locs").textContent=agg.groups.length+(agg.nopos.count?1:0);
  document.getElementById("empty").style.display=evs.length?"none":"flex";
  drawMap(agg);
  drawSide(agg);
}

function initMap(){
  map=L.map("map",{zoomControl:true,attributionControl:true,worldCopyJump:true}).setView([47.37,8.54],7);
  L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",{
    maxZoom:16, attribution:"Tiles &copy; Esri"}).addTo(map);
  layer=L.layerGroup().addTo(map);
  setTimeout(function(){ map.invalidateSize(); },200);
}

function segWire(id,set){
  document.getElementById(id).addEventListener("click",function(ev){
    var b=ev.target.closest("button"); if(!b) return;
    Array.prototype.forEach.call(this.children,function(c){c.classList.remove("on");});
    b.classList.add("on"); set(b); render();
  });
}
function wire(){
  segWire("range",function(b){ state.days=+b.getAttribute("data-d"); firstFit=true; });
  segWire("mode",function(b){ state.mode=b.getAttribute("data-m"); });
  segWire("tabs",function(b){ state.tab=b.getAttribute("data-t"); });
}

function tick(){
  fetch("/api/events").then(function(r){return r.json();}).then(function(d){
    data=d;
    document.getElementById("live").classList.remove("off");
    document.getElementById("live-t").textContent="Live";
    render();
  }).catch(function(){
    document.getElementById("live").classList.add("off");
    document.getElementById("live-t").textContent="Offline";
  });
}

initMap(); wire(); tick();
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
