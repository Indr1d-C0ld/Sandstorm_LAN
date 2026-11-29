"""Applicazione aiohttp: pagine, API pubbliche e admin, WebSocket."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import os
import secrets
import socket
import time

from aiohttp import web

from .config import SERVER_DIR, VERSION
from .core import Controller, PanelError
from .library import Library

log = logging.getLogger("sandlan.app")

STATIC_DIR = os.path.join(SERVER_DIR, "static")
PAGES = {"/": "index.html", "/admin": "admin.html", "/battaglie": "battaglie.html",
         "/statistiche": "statistiche.html", "/guida": "guida.html"}
COOKIE = "sandlan_admin"
SESSION_TTL = 7 * 86400

routes = web.RouteTableDef()


def J(data, status=200):
    return web.json_response(data, status=status, dumps=lambda o: json.dumps(o, default=str))


def ctl_of(request) -> Controller:
    return request.app["ctl"]


@web.middleware
async def error_mw(request, handler):
    try:
        return await handler(request)
    except web.HTTPException:
        raise
    except PanelError as e:
        return J({"ok": False, "error": str(e)}, e.status)
    except ValueError as e:
        return J({"ok": False, "error": str(e)}, 400)
    except json.JSONDecodeError:
        return J({"ok": False, "error": "JSON non valido"}, 400)
    except Exception as e:
        log.exception("errore in %s", request.path)
        return J({"ok": False, "error": f"errore interno: {e}"}, 500)


@web.middleware
async def headers_mw(request, handler):
    resp = await handler(request)
    if request.path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    elif request.path.startswith("/static/") or request.path in PAGES:
        resp.headers.setdefault("Cache-Control", "no-cache")
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    return resp


async def body(request) -> dict:
    if not request.can_read_body:
        return {}
    data = await request.json()
    if not isinstance(data, dict):
        raise PanelError("richiesta non valida")
    return data


# ------------------------------------------------------------------ sessioni admin
def _sessions_path(app) -> str:
    return os.path.join(app["ctl"].cfg.data_dir, "admin_sessions.json")


def _save_sessions(app):
    now = time.time()
    app["sessions"] = {k: v for k, v in app["sessions"].items() if v > now}
    path = _sessions_path(app)
    with open(path, "w") as f:
        json.dump(app["sessions"], f)
    os.chmod(path, 0o600)


def _load_sessions(app):
    try:
        with open(_sessions_path(app)) as f:
            app["sessions"] = {k: v for k, v in json.load(f).items() if v > time.time()}
    except (OSError, ValueError):
        app["sessions"] = {}


def _hash(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def is_admin(request) -> bool:
    tok = request.cookies.get(COOKIE, "")
    exp = request.app["sessions"].get(_hash(tok)) if tok else None
    return bool(exp and exp > time.time())


def require_admin(request):
    if not is_admin(request):
        raise web.HTTPUnauthorized(text=json.dumps({"ok": False, "error": "accesso admin richiesto"}),
                                   content_type="application/json")
    # le richieste che modificano devono venire dalle pagine del pannello (niente CSRF da altri siti)
    if request.method != "GET":
        origin = request.headers.get("Origin")
        if origin and origin.split("://", 1)[-1] != request.host:
            raise web.HTTPForbidden(text=json.dumps({"ok": False, "error": "origine non ammessa"}),
                                    content_type="application/json")


# ------------------------------------------------------------------ pagine
async def page(request):
    name = PAGES.get(request.path.rstrip("/") or "/")
    if not name:
        raise web.HTTPNotFound()
    return web.FileResponse(os.path.join(STATIC_DIR, name))


def lan_ip() -> str | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


def public_host(request) -> str:
    h = (ctl_of(request).cfg.get("public_host") or "").strip()
    if h:
        return h
    host = (request.host or "").rsplit(":", 1)[0].strip("[]")
    if host in ("", "localhost", "127.0.0.1", "::1"):
        return lan_ip() or "127.0.0.1"
    return host


# ------------------------------------------------------------------ API pubbliche
@routes.get("/api/info")
async def api_info(request):
    ctl = ctl_of(request)
    return J({"name": ctl.cfg["server_name"], "version": VERSION, "host": public_host(request),
              "game_port": int(ctl.gcfg["port"]), "status": ctl.status()})


@routes.get("/api/sonda")
async def api_sonda(request):
    """Per la spia della landing di Balthasar: 200 se il server di gioco gira; altrimenti 503 con
    X-Balthasar-Interruttore («in pausa»). Il server si accende solo a richiesta: spento e' normale."""
    st = ctl_of(request).status()
    h = {"Cache-Control": "no-store"}
    if st.get("running"):
        return web.Response(text="acceso\n", headers=h)
    stato = str(st.get("state") or "spento")
    h["X-Balthasar-Interruttore"] = "sandlan-" + stato
    h["Retry-After"] = "3600"
    return web.Response(status=503, text=stato + "\n", headers=h)


@routes.get("/api/state")
async def api_state(request):
    ctl = ctl_of(request)
    return J({"status": ctl.status(), "live": ctl.live_view(), "session": ctl.public_session(),
              "connect": f"{public_host(request)}:{ctl.gcfg['port']}", "server_name": ctl.cfg["server_name"],
              "admin": is_admin(request), "events": list(ctl.events)[-80:],
              "metrics": list(ctl.metrics)[-400:], "sys": ctl._last_sys})


@routes.get("/api/meta")
async def api_meta(request):
    ctl = ctl_of(request)
    bs = await asyncio.get_running_loop().run_in_executor(None, ctl.botskill_meta)
    return J({"game": ctl.gd.meta(), "ai": ctl.ai.meta(), "botskill": bs, "limits": ctl.cfg["limits"],
              "version": VERSION})


@routes.get("/api/history")
async def api_history(request):
    ctl = ctl_of(request)
    limit = max(1, min(200, int(request.query.get("limit", 50))))
    offset = max(0, int(request.query.get("offset", 0)))
    return J({"matches": ctl.hist.matches(limit, offset)})


@routes.get("/api/history/{id}")
async def api_match(request):
    m = ctl_of(request).hist.match(int(request.match_info["id"]))
    if not m:
        raise web.HTTPNotFound()
    return J(m)


@routes.get("/api/stats")
async def api_stats(request):
    return J(ctl_of(request).hist.stats())


@routes.get("/api/library")
async def api_library(request):
    return J({"battles": request.app["library"].all()})


# ------------------------------------------------------------------ login
@routes.post("/api/login")
async def api_login(request):
    data = await body(request)
    cfg = ctl_of(request).cfg
    if not cfg["admin_password"]:
        return J({"ok": False, "error": "password admin non impostata in config.json"}, 403)
    ok_user = hmac.compare_digest(str(data.get("user", "")).strip().lower(), str(cfg["admin_user"]).lower())
    ok_pw = hmac.compare_digest(str(data.get("password", "")), str(cfg["admin_password"]))
    if not (ok_user and ok_pw):
        await asyncio.sleep(1.0)
        log.warning("accesso admin fallito da %s", request.remote)
        return J({"ok": False, "error": "utente o password errati"}, 401)
    tok = secrets.token_urlsafe(32)
    request.app["sessions"][_hash(tok)] = time.time() + SESSION_TTL
    _save_sessions(request.app)
    resp = J({"ok": True})
    resp.set_cookie(COOKIE, tok, max_age=SESSION_TTL, httponly=True, samesite="Strict")
    return resp


@routes.post("/api/logout")
async def api_logout(request):
    request.app["sessions"].pop(_hash(request.cookies.get(COOKIE, "")), None)
    _save_sessions(request.app)
    resp = J({"ok": True})
    resp.del_cookie(COOKIE)
    return resp


@routes.get("/api/whoami")
async def api_whoami(request):
    return J({"admin": is_admin(request), "user": ctl_of(request).cfg["admin_user"] if is_admin(request) else None})


@routes.post("/api/admin/password")
async def api_password(request):
    require_admin(request)
    d = await body(request)
    cfg = ctl_of(request).cfg
    if not hmac.compare_digest(str(d.get("old", "")), str(cfg["admin_password"])):
        raise PanelError("password attuale errata", 403)
    new = str(d.get("new", ""))
    if len(new) < 6:
        raise PanelError("la nuova password deve avere almeno 6 caratteri")
    cfg.update({"admin_password": new})
    tok = request.cookies.get(COOKIE, "")      # chiude le altre sessioni
    keep = _hash(tok)
    request.app["sessions"] = {k: v for k, v in request.app["sessions"].items() if k == keep}
    _save_sessions(request.app)
    return J({"ok": True})


# ------------------------------------------------------------------ admin: impostazioni
@routes.get("/api/admin/settings")
async def api_get_settings(request):
    require_admin(request)
    ctl = ctl_of(request)
    g = ctl.gcfg
    return J({"session": ctl.session, "bots_estimate": ctl.estimate_bots(ctl.session),
              "server": {"server_name": ctl.cfg["server_name"], "public_host": ctl.cfg.get("public_host", ""),
                         "port": g["port"], "query_port": g["query_port"], "rcon_port": g["rcon_port"],
                         "nice": g["nice"], "tick_rate": g["tick_rate"], "log_filters": g["log_filters"],
                         "root": ctl.cfg.game_root, "wineprefix": g["wineprefix"], "autostart": ctl.cfg.get("autostart"),
                         "limits": ctl.cfg["limits"], "admin_user": ctl.cfg["admin_user"],
                         "http_port": ctl.cfg["http_port"]},
              "preview": ctl.preview()})


async def _apply(ctl: Controller, mode: str) -> str:
    """Applica la sessione salvata al server acceso: travel (subito, senza riavvio) o riavvio."""
    if not ctl.sup.running or mode == "none":
        return "salvato"
    # le proprietà delle modalità si leggono da Game.ini all'avvio (l'URL ne applica solo poche):
    # se cambiano le regole si riavvia, se cambia solo lo scenario basta il travel
    if mode == "restart" or ctl.state != "running" or ctl.restart_needed():
        await ctl.restart()
        return "server riavviato con le regole nuove"
    s = ctl.session
    await ctl.travel({"scenario": s["scenario"], "lighting": s["lighting"], "hardcore": s["hardcore"]})
    return "applicato con cambio di scenario"


@routes.post("/api/admin/settings")
async def api_set_settings(request):
    require_admin(request)
    ctl = ctl_of(request)
    data = await body(request)
    s = ctl.save_session(data.get("session") or {})
    how = await _apply(ctl, str(data.get("apply") or "none"))
    return J({"ok": True, "session": s, "result": how, "bots_estimate": ctl.estimate_bots(s), "preview": ctl.preview()})


@routes.post("/api/admin/preset")
async def api_preset(request):
    require_admin(request)
    ctl = ctl_of(request)
    d = await body(request)
    name = str(d.get("preset", ""))
    if name not in ctl.ai.presets:
        raise PanelError("preset sconosciuto")
    s = ctl.save_session(ctl.ai.apply_preset(ctl.session, name))
    how = await _apply(ctl, str(d.get("apply") or "none"))
    return J({"ok": True, "session": s, "result": how, "preview": ctl.preview()})


@routes.post("/api/admin/server-settings")
async def api_server_settings(request):
    require_admin(request)
    ctl = ctl_of(request)
    d = await body(request)
    patch, game, limits = {}, {}, {}
    if "server_name" in d:
        name = str(d["server_name"]).strip()[:60]
        if not name or any(c in name for c in "\"\\\r\n"):
            raise PanelError("nome del server non valido")
        patch["server_name"] = name
    if "public_host" in d:
        patch["public_host"] = str(d["public_host"]).strip()[:100]
    if "autostart" in d:
        patch["autostart"] = bool(d["autostart"])
    if "nice" in d:
        game["nice"] = max(0, min(19, int(d["nice"])))
    if "tick_rate" in d:
        tr = int(d["tick_rate"] or 0)
        if tr and not 10 <= tr <= 120:
            raise PanelError("tick rate: 0 (predefinito) oppure 10-120")
        game["tick_rate"] = tr
    if "log_filters" in d:
        lf = str(d["log_filters"]).strip()[:300]
        if any(c in lf for c in "\"\r\n"):
            raise PanelError("filtri del log non validi")
        game["log_filters"] = lf
    for k in ("bots_recommended", "bots_max"):
        if k in d:
            limits[k] = max(2, min(200, int(d[k])))
    if game:
        patch["game"] = game
    if limits:
        patch["limits"] = limits
    ctl.cfg.update(patch)
    return J({"ok": True})


@routes.get("/api/admin/preview")
async def api_preview(request):
    require_admin(request)
    return J(ctl_of(request).preview())


# ------------------------------------------------------------------ admin: server e comandi
@routes.post("/api/admin/start")
async def api_start(request):
    require_admin(request)
    await ctl_of(request).start()
    return J({"ok": True})


@routes.post("/api/admin/stop")
async def api_stop(request):
    require_admin(request)
    await ctl_of(request).stop()
    return J({"ok": True})


@routes.post("/api/admin/restart")
async def api_restart(request):
    require_admin(request)
    await ctl_of(request).restart()
    return J({"ok": True})


@routes.post("/api/admin/travel")
async def api_travel(request):
    require_admin(request)
    d = await body(request)
    ctl = ctl_of(request)
    if d.get("save"):
        ctl.save_session({k: d[k] for k in ("scenario", "lighting", "hardcore") if k in d})
    await ctl.travel(d)
    return J({"ok": True})


@routes.post("/api/admin/next")
async def api_next(request):
    require_admin(request)
    await ctl_of(request).next_scenario()
    return J({"ok": True})


@routes.post("/api/admin/cmd")
async def api_cmd(request):
    require_admin(request)
    d = await body(request)
    ctl = ctl_of(request)
    cmd, arg = str(d.get("cmd", "")), str(d.get("arg", "")).strip()
    if any(c in arg for c in "\r\n"):
        raise PanelError("argomento non valido")
    if cmd == "say":
        if not arg:
            raise PanelError("messaggio vuoto")
        out = await ctl.command("say " + arg[:200])
    elif cmd in ("kick", "ban", "permban"):
        if not arg:
            raise PanelError("giocatore mancante")
        reason = str(d.get("reason", "")).strip()[:100]
        extra = ""
        if cmd == "ban":
            extra = " " + str(max(1, int(d.get("minutes") or 60)))
        out = await ctl.command(f"{cmd} {arg}{extra}" + (f" {reason}" if reason else ""))
        ctl.event("panel", f"{cmd} {arg}")
    elif cmd == "unban":
        out = await ctl.command("unban " + arg)
    elif cmd == "listbans":
        out = await ctl.command("listbans")
    elif cmd == "restartround":
        out = await ctl.command("restartround " + ("1" if arg == "1" else "0"))
        ctl.event("panel", "round ricominciato")
    elif cmd == "raw":
        if not arg:
            raise PanelError("comando vuoto")
        out = await ctl.command(arg[:500])
        ctl.event("panel", "console: " + arg[:80])
    else:
        raise PanelError("comando sconosciuto")
    return J({"ok": True, "output": out})


@routes.get("/api/admin/liveprops")
async def api_liveprops(request):
    require_admin(request)
    return J({"props": await ctl_of(request).live_properties(request.query.get("filter", ""))})


@routes.post("/api/admin/liveprop")
async def api_liveprop(request):
    require_admin(request)
    d = await body(request)
    out = await ctl_of(request).set_live_property(str(d.get("name", "")), str(d.get("value", "")))
    return J({"ok": True, "output": out})


@routes.get("/api/admin/log")
async def api_log(request):
    require_admin(request)
    n = max(10, min(4000, int(request.query.get("n", 1500))))
    return J({"lines": list(ctl_of(request).loglines)[-n:]})


@routes.get("/api/admin/logfile")
async def api_logfile(request):
    require_admin(request)
    p = ctl_of(request).log_path()
    if not os.path.isfile(p):
        raise web.HTTPNotFound()
    return web.FileResponse(p, headers={"Content-Disposition": 'attachment; filename="Insurgency.log"'})


@routes.delete("/api/admin/history/{id}")
async def api_del_match(request):
    require_admin(request)
    ctl_of(request).hist.delete(int(request.match_info["id"]))
    return J({"ok": True})


# ------------------------------------------------------------------ admin: battaglie
@routes.post("/api/admin/library/apply")
async def api_lib_apply(request):
    require_admin(request)
    d = await body(request)
    ctl, lib = ctl_of(request), request.app["library"]
    b = lib.get(str(d.get("id", "")))
    if not b:
        raise PanelError("battaglia non trovata", 404)
    s = ctl.save_session(Library.to_session(ctl.session, b, ctl.ai))
    action = str(d.get("action") or "load")
    result = "caricata"
    if action == "play":
        if ctl.sup.running:
            result = await _apply(ctl, "restart" if ctl.restart_needed() else "travel")
        else:
            await ctl.start()
            result = "server avviato"
    return J({"ok": True, "session": s, "result": result})


@routes.post("/api/admin/library/save")
async def api_lib_save(request):
    require_admin(request)
    d = await body(request)
    ctl = ctl_of(request)
    b = dict(d)
    if d.get("from_session"):
        s = ctl.session
        b.update({k: s.get(k) for k in ("scenario", "lighting", "hardcore", "mutators", "ai_preset", "overrides",
                                         "ai", "maxplayers")})
    if b.get("scenario") not in ctl.gd.scenarios:
        raise PanelError("scenario sconosciuto")
    return J({"ok": True, "battle": request.app["library"].save(b)})


@routes.delete("/api/admin/library/{id}")
async def api_lib_delete(request):
    require_admin(request)
    request.app["library"].delete(request.match_info["id"])
    return J({"ok": True})


# ------------------------------------------------------------------ WebSocket
@routes.get("/ws")
async def ws_handler(request):
    ws = web.WebSocketResponse(heartbeat=25)
    await ws.prepare(request)
    ws.sandlan_admin = is_admin(request)
    ctl = ctl_of(request)
    ctl.clients.add(ws)
    try:
        await ws.send_str(json.dumps({"t": "snapshot", "status": ctl.status(), "live": ctl.live_view(),
                                      "session": ctl.public_session()}, default=str))
        async for _ in ws:
            pass
    finally:
        ctl.clients.discard(ws)
    return ws


# ------------------------------------------------------------------ app
def create_app(cfg) -> web.Application:
    app = web.Application(middlewares=[error_mw, headers_mw], client_max_size=1 << 20)
    ctl = Controller(cfg)
    app["ctl"] = ctl
    app["library"] = Library(cfg.data_dir)
    _load_sessions(app)
    for path in PAGES:
        app.router.add_get(path, page)
    app.add_routes(routes)
    app.router.add_static("/static/", STATIC_DIR)

    async def on_startup(app):
        await ctl.startup()

    async def on_cleanup(app):
        await ctl.shutdown()

    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    return app
