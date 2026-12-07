from datetime import datetime, timedelta
import json
import os
import re
import time
from zoneinfo import ZoneInfo

from nba_api.live.nba.endpoints import boxscore, scoreboard
import requests

TZ_LOCAL = ZoneInfo("America/Caracas")
SEASON = "2026-27"
SEASON_START_DATE = datetime(2026, 10, 20, tzinfo=TZ_LOCAL).date()
MAX_ESPN_GAMES_PER_RUN = 150

PUNTOS_FILE = "nba_puntos.json"
TRIPLES_FILE = "nba_triples.json"
ASISTENCIAS_FILE = "nba_asistencias.json"
REBOTES_FILE = "nba_rebotes.json"
LIVE_FILE = "nba_live.json"

HEADERS_ESPN = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}

TEAM_COLORS = {
    "ATL": ("#E03A3E", "#C1D32F", "Atlanta Hawks"),
    "BOS": ("#007A33", "#BA9653", "Boston Celtics"),
    "BKN": ("#111827", "#9CA3AF", "Brooklyn Nets"),
    "BRK": ("#111827", "#9CA3AF", "Brooklyn Nets"),
    "CHA": ("#1D1160", "#00788C", "Charlotte Hornets"),
    "CHO": ("#1D1160", "#00788C", "Charlotte Hornets"),
    "CHI": ("#CE1141", "#1F2937", "Chicago Bulls"),
    "CLE": ("#860038", "#FDBB30", "Cleveland Cavaliers"),
    "DAL": ("#00538C", "#B8C4CA", "Dallas Mavericks"),
    "DEN": ("#0E2240", "#FEC524", "Denver Nuggets"),
    "DET": ("#C8102E", "#1D42BA", "Detroit Pistons"),
    "GSW": ("#1D428A", "#FFC72C", "Golden State Warriors"),
    "HOU": ("#CE1141", "#9CA3AF", "Houston Rockets"),
    "IND": ("#002D62", "#FDBB30", "Indiana Pacers"),
    "LAC": ("#C8102E", "#1D42BA", "LA Clippers"),
    "LAL": ("#552583", "#FDB927", "Los Angeles Lakers"),
    "MEM": ("#5D76A9", "#12173F", "Memphis Grizzlies"),
    "MIA": ("#98002E", "#F9A01B", "Miami Heat"),
    "MIL": ("#00471B", "#EEE1C6", "Milwaukee Bucks"),
    "MIN": ("#0C2340", "#78BE20", "Minnesota Timberwolves"),
    "NOP": ("#0C2340", "#C8102E", "New Orleans Pelicans"),
    "NYK": ("#006BB6", "#F58426", "New York Knicks"),
    "OKC": ("#007AC1", "#EF3B24", "Oklahoma City Thunder"),
    "ORL": ("#0077C0", "#C4CED4", "Orlando Magic"),
    "PHI": ("#006BB6", "#ED174C", "Philadelphia 76ers"),
    "PHX": ("#1D1160", "#E56020", "Phoenix Suns"),
    "PHO": ("#1D1160", "#E56020", "Phoenix Suns"),
    "POR": ("#E03A3E", "#9CA3AF", "Portland Trail Blazers"),
    "SAC": ("#5A2D81", "#63727A", "Sacramento Kings"),
    "SAS": ("#1F2937", "#C4CED4", "San Antonio Spurs"),
    "TOR": ("#CE1141", "#A1A1A4", "Toronto Raptors"),
    "UTA": ("#002B5C", "#F9A01B", "Utah Jazz"),
    "WAS": ("#002B5C", "#E31837", "Washington Wizards"),
}

BREF_TO_NBA = {
    "BRK": "BKN",
    "CHO": "CHA",
    "PHO": "PHX",
    "WSH": "WAS",
    "NO": "NOP",
    "GS": "GSW",
    "NY": "NYK",
    "SA": "SAS",
    "UTAH": "UTA",
}

DIVISION_MAP = {
    "BOS": "Atlantic", "BKN": "Atlantic", "NYK": "Atlantic", "PHI": "Atlantic", "TOR": "Atlantic",
    "CHI": "Central", "CLE": "Central", "DET": "Central", "IND": "Central", "MIL": "Central",
    "ATL": "Southeast", "CHA": "Southeast", "MIA": "Southeast", "ORL": "Southeast", "WAS": "Southeast",
    "DEN": "Northwest", "MIN": "Northwest", "OKC": "Northwest", "POR": "Northwest", "UTA": "Northwest",
    "GSW": "Southwest", "LAC": "Southwest", "LAL": "Southwest", "PHX": "Southwest", "SAC": "Southwest",
}

DIVISION_RANK = {
    "BOS": 2, "BKN": 5, "NYK": 3, "PHI": 1, "TOR": 4,
    "CHI": 4, "CLE": 3, "DET": 1, "IND": 5, "MIL": 2,
    "ATL": 2, "CHA": 5, "MIA": 1, "ORL": 3, "WAS": 4,
    "DEN": 3, "MIN": 2, "OKC": 1, "POR": 4, "UTA": 5,
    "GSW": 3, "LAC": 5, "LAL": 2, "PHX": 4, "SAC": 1,
}


def normalizar_equipo(tri):
    t = str(tri or "").strip().upper()
    return BREF_TO_NBA.get(t, t)


def cargar_json_seguro(ruta, por_defecto):
    if not os.path.exists(ruta):
        return json.loads(json.dumps(por_defecto))
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return json.loads(json.dumps(por_defecto))
        for k, v in por_defecto.items():
            data.setdefault(k, json.loads(json.dumps(v)))
        return data
    except Exception:
        return json.loads(json.dumps(por_defecto))


def fecha_mas_reciente(actual_str, candidata_str):
    if not candidata_str:
        return actual_str
    if not actual_str:
        return candidata_str
    try:
        d_act = datetime.strptime(actual_str, "%d/%m/%Y").date()
        d_cand = datetime.strptime(candidata_str, "%d/%m/%Y").date()
        return candidata_str if d_cand >= d_act else actual_str
    except Exception:
        return candidata_str


def parsear_hecho_o_intentado(val):
    s = str(val or "").strip()
    if "-" in s:
        partes = s.split("-", 1)
        try:
            return int(partes[0].strip()), int(partes[1].strip())
        except Exception:
            return 0, 0
    try:
        return int(float(s)), 0
    except Exception:
        return 0, 0


def minutos_jugados_espn(min_str):
    s = str(min_str or "").strip()
    if not s or s.upper() in ("0", "00", "DNP", "--"):
        return 0.0
    if ":" in s:
        partes = s.split(":")
        try:
            m = float(partes[0])
            sec = float(partes[1]) if len(partes) > 1 else 0.0
            return m + (sec / 60.0)
        except Exception:
            return 0.0
    m_match = re.search(r"(\d+(?:\.\d+)?)", s)
    return float(m_match.group(1)) if m_match else 0.0


def obtener_partidos_fecha_espn(fecha_yyyymmdd):
    url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={fecha_yyyymmdd}"
    partidos = []
    equipos = set()
    partidos_estado = []
    finalizados = []
    try:
        resp = requests.get(url, headers=HEADERS_ESPN, timeout=15)
        if resp.status_code != 200:
            return partidos, equipos, partidos_estado, finalizados
        data = resp.json()
        for ev in data.get("events") or []:
            ev_id = str(ev.get("id") or "")
            comp = (ev.get("competitions") or [{}])[0]
            comps = comp.get("competitors") or []
            status_obj = ((comp.get("status") or {}).get("type")) or {}
            status_text = str(status_obj.get("shortDetail") or status_obj.get("description") or "").strip()
            state = str(status_obj.get("state") or "").lower()
            completed = bool(status_obj.get("completed"))
            es_live = state == "in"

            home = ""
            away = ""
            pts_home = None
            pts_away = None
            for c in comps:
                tri = normalizar_equipo(((c.get("team") or {}).get("abbreviation")) or "")
                sc_raw = c.get("score")
                sc_val = None
                if sc_raw is not None and str(sc_raw).strip() != "":
                    try:
                        sc_val = int(float(sc_raw))
                    except Exception:
                        sc_val = None
                if c.get("homeAway") == "home":
                    home = tri
                    pts_home = sc_val
                elif c.get("homeAway") == "away":
                    away = tri
                    pts_away = sc_val
            if away and home:
                matchup = f"{away} @ {home}"
                partidos.append(matchup)
                equipos.add(away)
                equipos.add(home)
                partidos_estado.append({
                    "game_id": ev_id,
                    "matchup": matchup,
                    "away": away,
                    "home": home,
                    "pts_away": pts_away,
                    "pts_home": pts_home,
                    "status_text": status_text,
                    "es_live": es_live,
                })
                if completed or state == "post":
                    finalizados.append({
                        "event_id": ev_id,
                        "away": away,
                        "home": home,
                        "pts_away": pts_away,
                        "pts_home": pts_home,
                    })
    except Exception as e:
        print(f"Aviso calendario ESPN ({fecha_yyyymmdd}): {e}")
    return partidos, equipos, partidos_estado, finalizados


def registrar_puntos_equipo_juego(team_pts_hist, gid, fecha_txt, tri, pts_anotados, pts_recibidos, rival="", es_local=None):
    if not tri or pts_anotados is None or pts_recibidos is None:
        return False
    entry = team_pts_hist.setdefault(tri, {"juegos": []})
    juegos = entry.setdefault("juegos", [])
    existente = next((j for j in juegos if j.get("game_id") == gid), None)
    if existente:
        if rival and not existente.get("rival"):
            existente["rival"] = rival
        if es_local is not None and existente.get("es_local") is None:
            existente["es_local"] = es_local
        return False
    juegos.append({
        "game_id": gid,
        "fecha": fecha_txt,
        "pts_for": int(pts_anotados),
        "pts_against": int(pts_recibidos),
        "rival": rival,
        "es_local": es_local,
    })
    return True


def _sincronizar_ast_reb_en_juego_pts(e_pts, gid, fecha_txt, ast, reb):
    juegos_pts = e_pts.setdefault("juegos", [])
    juego_existente = next((j for j in juegos_pts if j.get("game_id") == gid), None)
    if juego_existente is not None:
        modificado = False
        if juego_existente.get("ast") is None:
            juego_existente["ast"] = int(ast)
            modificado = True
        if juego_existente.get("reb") is None:
            juego_existente["reb"] = int(reb)
            modificado = True
        return modificado
    juegos_pts.append({
        "game_id": gid,
        "fecha": fecha_txt,
        "ast": int(ast),
        "reb": int(reb),
    })
    return True


def procesar_evento_espn(
    ev_id,
    away,
    home,
    fecha_txt,
    games_pts,
    games_3p,
    games_ast,
    games_reb,
    hist_pts,
    hist_3p,
    hist_ast,
    hist_reb,
    tg_pts,
    tg_3p,
    tg_ast,
    tg_reb,
    team_pts_hist,
    pts_away=None,
    pts_home=None,
    solo_fotos=False,
    forzar_stats_pts=False,
):
    gid = f"ESPN_{ev_id}"
    falta_pts = gid not in games_pts
    falta_3p = gid not in games_3p
    falta_ast = gid not in games_ast
    falta_reb = gid not in games_reb

    if not solo_fotos and not forzar_stats_pts and not (falta_pts or falta_3p or falta_ast or falta_reb):
        return False, False, False, False

    url = f"https://site.web.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={ev_id}"
    resp = requests.get(url, headers=HEADERS_ESPN, timeout=15)
    if resp.status_code != 200:
        return False, False, False, False

    data = resp.json()
    box = data.get("boxscore") or {}
    players_groups = box.get("players") or []
    if not players_groups:
        return False, False, False, False

    cambio_pts = False
    cambio_3p = False
    cambio_ast = False
    cambio_reb = False
    totales_por_equipo = {}

    for grp in players_groups:
        team_info = grp.get("team") or {}
        tri = normalizar_equipo(team_info.get("abbreviation") or "")
        if tri not in TEAM_COLORS:
            continue

        stat_blocks = grp.get("statistics") or []
        if not stat_blocks:
            continue

        block = stat_blocks[0]
        labels = [str(x).upper() for x in (block.get("labels") or [])]
        athletes = block.get("athletes") or []

        def idx_col(col_name, fallback):
            if col_name in labels:
                return labels.index(col_name)
            return fallback

        i_min = idx_col("MIN", 0)
        i_fg = idx_col("FG", 1)
        i_3pt = idx_col("3PT", 2)
        i_reb = labels.index("REB") if "REB" in labels else -1
        i_ast = labels.index("AST") if "AST" in labels else -1
        i_pts = labels.index("PTS") if "PTS" in labels else -1

        suma_pts_equipo = 0

        for ath_entry in athletes:
            ath = ath_entry.get("athlete") or {}
            pid_raw = ath.get("id")
            nombre = str(ath.get("displayName") or "").strip()
            headshot_url = str(((ath.get("headshot") or {}).get("href")) or "").strip()
            stats_arr = ath_entry.get("stats") or []

            if i_pts >= 0 and i_pts < len(stats_arr) and not ath_entry.get("didNotPlay"):
                p_tmp, _ = parsear_hecho_o_intentado(stats_arr[i_pts])
                suma_pts_equipo += p_tmp

            if ath_entry.get("didNotPlay") or not pid_raw or not nombre or not stats_arr:
                continue

            try:
                pid = int(pid_raw)
            except Exception:
                continue
            p_key = str(pid)

            if headshot_url:
                for store, flag_name in (
                    (hist_pts, "pts"),
                    (hist_3p, "3p"),
                    (hist_ast, "ast"),
                    (hist_reb, "reb"),
                ):
                    if p_key in store and store[p_key].get("foto") != headshot_url:
                        store[p_key]["foto"] = headshot_url
                        if flag_name == "pts":
                            cambio_pts = True
                        elif flag_name == "3p":
                            cambio_3p = True
                        elif flag_name == "ast":
                            cambio_ast = True
                        elif flag_name == "reb":
                            cambio_reb = True

            if solo_fotos:
                continue

            min_val = stats_arr[i_min] if i_min < len(stats_arr) else ""
            if minutos_jugados_espn(min_val) <= 0.0:
                continue

            fg_str = stats_arr[i_fg] if i_fg < len(stats_arr) else "0-0"
            t3_str = stats_arr[i_3pt] if i_3pt < len(stats_arr) else "0-0"
            reb_str = stats_arr[i_reb] if (0 <= i_reb < len(stats_arr)) else "0"
            ast_str = stats_arr[i_ast] if (0 <= i_ast < len(stats_arr)) else "0"
            pts_str = stats_arr[i_pts] if (0 <= i_pts < len(stats_arr)) else "0"

            fgm, fga = parsear_hecho_o_intentado(fg_str)
            tpm, tpa = parsear_hecho_o_intentado(t3_str)
            reb, _ = parsear_hecho_o_intentado(reb_str)
            ast, _ = parsear_hecho_o_intentado(ast_str)
            pts, _ = parsear_hecho_o_intentado(pts_str)

            e_pts = hist_pts.setdefault(
                p_key,
                {"jugador": nombre, "equipo": tri, "foto": headshot_url, "ultimo_partido": fecha_txt, "juegos": []},
            )
            e_pts["jugador"] = nombre
            e_pts["equipo"] = tri
            if headshot_url:
                e_pts["foto"] = headshot_url
            e_pts["ultimo_partido"] = fecha_mas_reciente(e_pts.get("ultimo_partido", ""), fecha_txt)

            juego_pts = next((j for j in e_pts["juegos"] if j.get("game_id") == gid), None)
            if juego_pts is None:
                e_pts["juegos"].append({
                    "game_id": gid,
                    "fecha": fecha_txt,
                    "pts": pts,
                    "fgm": fgm,
                    "fga": fga,
                    "ast": ast,
                    "reb": reb,
                })
                cambio_pts = True
            else:
                if _sincronizar_ast_reb_en_juego_pts(e_pts, gid, fecha_txt, ast, reb):
                    cambio_pts = True

            if falta_3p:
                e_3p = hist_3p.setdefault(
                    p_key,
                    {"jugador": nombre, "equipo": tri, "foto": headshot_url, "ultimo_partido": fecha_txt, "juegos": []},
                )
                e_3p["jugador"] = nombre
                e_3p["equipo"] = tri
                if headshot_url:
                    e_3p["foto"] = headshot_url
                e_3p["ultimo_partido"] = fecha_mas_reciente(e_3p.get("ultimo_partido", ""), fecha_txt)
                if not any(j.get("game_id") == gid for j in e_3p["juegos"]):
                    e_3p["juegos"].append({
                        "game_id": gid,
                        "fecha": fecha_txt,
                        "tpm": tpm,
                        "tpa": tpa,
                    })
                    cambio_3p = True

            if falta_ast:
                e_ast = hist_ast.setdefault(
                    p_key,
                    {"jugador": nombre, "equipo": tri, "foto": headshot_url, "ultimo_partido": fecha_txt, "juegos": []},
                )
                e_ast["jugador"] = nombre
                e_ast["equipo"] = tri
                if headshot_url:
                    e_ast["foto"] = headshot_url
                e_ast["ultimo_partido"] = fecha_mas_reciente(e_ast.get("ultimo_partido", ""), fecha_txt)
                if not any(j.get("game_id") == gid for j in e_ast["juegos"]):
                    e_ast["juegos"].append({
                        "game_id": gid,
                        "fecha": fecha_txt,
                        "ast": ast,
                    })
                    cambio_ast = True

            if falta_reb:
                e_reb = hist_reb.setdefault(
                    p_key,
                    {"jugador": nombre, "equipo": tri, "foto": headshot_url, "ultimo_partido": fecha_txt, "juegos": []},
                )
                e_reb["jugador"] = nombre
                e_reb["equipo"] = tri
                if headshot_url:
                    e_reb["foto"] = headshot_url
                e_reb["ultimo_partido"] = fecha_mas_reciente(e_reb.get("ultimo_partido", ""), fecha_txt)
                if not any(j.get("game_id") == gid for j in e_reb["juegos"]):
                    e_reb["juegos"].append({
                        "game_id": gid,
                        "fecha": fecha_txt,
                        "reb": reb,
                    })
                    cambio_reb = True

        totales_por_equipo[tri] = suma_pts_equipo

    if not solo_fotos:
        final_away = pts_away if pts_away is not None else totales_por_equipo.get(away)
        final_home = pts_home if pts_home is not None else totales_por_equipo.get(home)
        if away and home and final_away is not None and final_home is not None:
            if registrar_puntos_equipo_juego(team_pts_hist, gid, fecha_txt, away, final_away, final_home, rival=home, es_local=False):
                cambio_pts = True
            if registrar_puntos_equipo_juego(team_pts_hist, gid, fecha_txt, home, final_home, final_away, rival=away, es_local=True):
                cambio_pts = True

        if falta_pts:
            for t in (away, home):
                if t:
                    tg_pts[t] = int(tg_pts.get(t, 0) or 0) + 1
            games_pts.add(gid)
            cambio_pts = True

        if falta_3p:
            for t in (away, home):
                if t:
                    tg_3p[t] = int(tg_3p.get(t, 0) or 0) + 1
            games_3p.add(gid)
            cambio_3p = True

        if falta_ast:
            for t in (away, home):
                if t:
                    tg_ast[t] = int(tg_ast.get(t, 0) or 0) + 1
            games_ast.add(gid)
            cambio_ast = True

        if falta_reb:
            for t in (away, home):
                if t:
                    tg_reb[t] = int(tg_reb.get(t, 0) or 0) + 1
            games_reb.add(gid)
            cambio_reb = True

    return cambio_pts, cambio_3p, cambio_ast, cambio_reb


def _juego_pts_sin_ast_reb(hist_pts, gid):
    for info in (hist_pts or {}).values():
        for j in (info or {}).get("juegos") or []:
            if isinstance(j, dict) and j.get("game_id") == gid:
                if j.get("ast") is None or j.get("reb") is None:
                    return True
    return False


def sincronizar_historial_espn(
    hoy_local,
    games_pts,
    games_3p,
    games_ast,
    games_reb,
    hist_pts,
    hist_3p,
    hist_ast,
    hist_reb,
    tg_pts,
    tg_3p,
    tg_ast,
    tg_reb,
    team_pts_hist,
):
    procesados = 0
    faltan_fotos = (
        any(not v.get("foto") for v in hist_3p.values())
        or any(not v.get("foto") for v in hist_pts.values())
        or any(not v.get("foto") for v in hist_ast.values())
        or any(not v.get("foto") for v in hist_reb.values())
    )

    cursor = hoy_local
    while cursor >= SEASON_START_DATE:
        fecha_yyyymmdd = cursor.strftime("%Y%m%d")
        fecha_txt = cursor.strftime("%d/%m/%Y")
        _, _, _, finalizados = obtener_partidos_fecha_espn(fecha_yyyymmdd)

        for ev in finalizados:
            ev_id = ev.get("event_id")
            if not ev_id:
                continue
            gid = f"ESPN_{ev_id}"
            away = normalizar_equipo(ev.get("away"))
            home = normalizar_equipo(ev.get("home"))
            pts_away = ev.get("pts_away")
            pts_home = ev.get("pts_home")

            if away and home and pts_away is not None and pts_home is not None:
                tiene_away = any(j.get("game_id") == gid for j in ((team_pts_hist.get(away) or {}).get("juegos") or []))
                tiene_home = any(j.get("game_id") == gid for j in ((team_pts_hist.get(home) or {}).get("juegos") or []))
                if not tiene_away:
                    registrar_puntos_equipo_juego(team_pts_hist, gid, fecha_txt, away, pts_away, pts_home, rival=home, es_local=False)
                if not tiene_home:
                    registrar_puntos_equipo_juego(team_pts_hist, gid, fecha_txt, home, pts_home, pts_away, rival=away, es_local=True)

            if procesados >= MAX_ESPN_GAMES_PER_RUN:
                continue

            falta_ast_reb_en_pts = _juego_pts_sin_ast_reb(hist_pts, gid)
            ya_procesado = (
                gid in games_pts
                and gid in games_3p
                and gid in games_ast
                and gid in games_reb
                and not falta_ast_reb_en_pts
            )
            if ya_procesado and not faltan_fotos:
                continue
            try:
                procesar_evento_espn(
                    ev_id=ev_id,
                    away=away,
                    home=home,
                    fecha_txt=fecha_txt,
                    games_pts=games_pts,
                    games_3p=games_3p,
                    games_ast=games_ast,
                    games_reb=games_reb,
                    hist_pts=hist_pts,
                    hist_3p=hist_3p,
                    hist_ast=hist_ast,
                    hist_reb=hist_reb,
                    tg_pts=tg_pts,
                    tg_3p=tg_3p,
                    tg_ast=tg_ast,
                    tg_reb=tg_reb,
                    team_pts_hist=team_pts_hist,
                    pts_away=pts_away,
                    pts_home=pts_home,
                    solo_fotos=ya_procesado and faltan_fotos,
                    forzar_stats_pts=falta_ast_reb_en_pts,
                )
                procesados += 1
                time.sleep(0.2)
            except Exception as e:
                print(f"Aviso evento ESPN {ev_id}: {e}")

        cursor -= timedelta(days=1)


def calcular_resumen_puntos_equipos(team_pts_hist, tg_pts):
    resumen = {}
    equipos_todos = set(TEAM_COLORS.keys()) | set(team_pts_hist.keys()) | set(tg_pts.keys())
    for eq in sorted(equipos_todos):
        if eq not in TEAM_COLORS:
            continue
        juegos = [
            j for j in ((team_pts_hist.get(eq) or {}).get("juegos") or [])
            if isinstance(j, dict) and j.get("pts_for") is not None and j.get("pts_against") is not None
        ]
        pj_hist = len(juegos)
        pj_tg = int(tg_pts.get(eq, 0) or 0)
        pj_eq = max(pj_hist, pj_tg)

        if pj_hist > 0:
            pts_for_tot = sum(int(x.get("pts_for", 0) or 0) for x in juegos)
            pts_ag_tot = sum(int(x.get("pts_against", 0) or 0) for x in juegos)
            ppg_eq = round(pts_for_tot / pj_hist, 1)
            opp_ppg = round(pts_ag_tot / pj_hist, 1)
            diff_pg = round(ppg_eq - opp_ppg, 1)
        else:
            ppg_eq = 0.0
            opp_ppg = 0.0
            diff_pg = 0.0

        cp, cs, en = TEAM_COLORS.get(eq, ("#38bdf8", "#94a3b8", eq))
        resumen[eq] = {
            "equipo": eq,
            "equipo_nombre": en,
            "color_prim": cp,
            "color_sec": cs,
            "pj_equipo": pj_eq,
            "juegos_con_marcador": pj_hist,
            "pts_pg_equipo": ppg_eq,
            "pts_contra_pg": opp_ppg,
            "diff_pg": diff_pg,
        }
    return resumen


def serie_tiempo_ponderada(valores, decay=0.88):
    if not valores:
        return 0.0
    n = len(valores)
    num = 0.0
    den = 0.0
    for idx, val in enumerate(valores):
        edad = (n - 1) - idx
        peso = decay ** edad
        num += float(val) * peso
        den += peso
    return (num / den) if den > 0 else 0.0


def obtener_h2h_min_10(away, home, team_pts_hist, hoy_local):
    cruces = []
    seen_ids = set()
    juegos_away = (team_pts_hist.get(away) or {}).get("juegos") or []
    for j in juegos_away:
        gid = j.get("game_id")
        if gid and gid not in seen_ids and j.get("rival") == home:
            seen_ids.add(gid)
            es_loc = j.get("es_local")
            if es_loc is False:
                p_aw, p_hm = j.get("pts_for", 0), j.get("pts_against", 0)
            elif es_loc is True:
                p_aw, p_hm = j.get("pts_against", 0), j.get("pts_for", 0)
            else:
                p_aw, p_hm = j.get("pts_for", 0), j.get("pts_against", 0)
            cruces.append({
                "fecha": j.get("fecha", ""),
                "pts_away": int(p_aw or 0),
                "pts_home": int(p_hm or 0),
            })

    cursor = hoy_local
    pasos = 0
    while len(cruces) < 10 and cursor >= SEASON_START_DATE and pasos < 90:
        _, _, _, finalizados = obtener_partidos_fecha_espn(cursor.strftime("%Y%m%d"))
        for ev in finalizados:
            ev_id = f"ESPN_{ev.get('event_id')}"
            if ev_id in seen_ids:
                continue
            ev_away = ev.get("away")
            ev_home = ev.get("home")
            if {ev_away, ev_home} == {away, home} and ev.get("pts_away") is not None and ev.get("pts_home") is not None:
                seen_ids.add(ev_id)
                if ev_away == away and ev_home == home:
                    p_aw, p_hm = int(ev["pts_away"]), int(ev["pts_home"])
                else:
                    p_aw, p_hm = int(ev["pts_home"]), int(ev["pts_away"])
                cruces.append({
                    "fecha": cursor.strftime("%d/%m/%Y"),
                    "pts_away": p_aw,
                    "pts_home": p_hm,
                })
                if len(cruces) >= 10:
                    break
        cursor -= timedelta(days=1)
        pasos += 1

    return cruces[-10:]


def construir_proyecciones_jornada(partidos_estado, team_pts_hist, hoy_local):
    proyecciones = []
    liga_base = 113.5

    for p in partidos_estado:
        away = normalizar_equipo(p.get("away", ""))
        home = normalizar_equipo(p.get("home", ""))
        if not away or not home:
            continue

        j_away = (team_pts_hist.get(away) or {}).get("juegos") or []
        j_home = (team_pts_hist.get(home) or {}).get("juegos") or []

        st_away_for = serie_tiempo_ponderada([x.get("pts_for", liga_base) for x in j_away]) or liga_base
        st_away_ag = serie_tiempo_ponderada([x.get("pts_against", liga_base) for x in j_away]) or liga_base
        st_home_for = serie_tiempo_ponderada([x.get("pts_for", liga_base) for x in j_home]) or liga_base
        st_home_ag = serie_tiempo_ponderada([x.get("pts_against", liga_base) for x in j_home]) or liga_base

        vis_for = [x.get("pts_for", st_away_for) for x in j_away if x.get("es_local") is False]
        loc_for = [x.get("pts_for", st_home_for) for x in j_home if x.get("es_local") is True]
        factor_vis = ((sum(vis_for) / len(vis_for)) - st_away_for) if vis_for else -1.2
        factor_loc = ((sum(loc_for) / len(loc_for)) - st_home_for) if loc_for else 1.8

        rk_away = DIVISION_RANK.get(away, 3)
        rk_home = DIVISION_RANK.get(home, 3)
        ajuste_div_away = (3 - rk_away) * 0.75
        ajuste_div_home = (3 - rk_home) * 0.75

        h2h = obtener_h2h_min_10(away, home, team_pts_hist, hoy_local)
        if h2h:
            h2h_away_avg = serie_tiempo_ponderada([c["pts_away"] for c in h2h], decay=0.92)
            h2h_home_avg = serie_tiempo_ponderada([c["pts_home"] for c in h2h], decay=0.92)
        else:
            h2h_away_avg = st_away_for
            h2h_home_avg = st_home_for

        base_away = (st_away_for + st_home_ag) / 2.0
        base_home = (st_home_for + st_away_ag) / 2.0

        proy_away = round(
            0.55 * base_away + 0.25 * h2h_away_avg + 0.20 * (st_away_for + factor_vis) + ajuste_div_away,
            1,
        )
        proy_home = round(
            0.55 * base_home + 0.25 * h2h_home_avg + 0.20 * (st_home_for + factor_loc) + ajuste_div_home,
            1,
        )

        proyecciones.append({
            "game_id": p.get("game_id", ""),
            "matchup": f"{away} @ {home}",
            "away": away,
            "home": home,
            "pts_away": p.get("pts_away"),
            "pts_home": p.get("pts_home"),
            "division_away": DIVISION_MAP.get(away, ""),
            "division_home": DIVISION_MAP.get(home, ""),
            "rk_div_away": rk_away,
            "rk_div_home": rk_home,
            "h2h_muestra": len(h2h),
            "h2h_pts_away": round(h2h_away_avg, 1),
            "h2h_pts_home": round(h2h_home_avg, 1),
            "pts_proy_away": proy_away,
            "pts_proy_home": proy_home,
            "total_proy": round(proy_away + proy_home, 1),
            "status_text": p.get("status_text", ""),
            "es_live": bool(p.get("es_live")),
        })

    return proyecciones


def _juegos_oficiales_limpios(juegos, campo_stat=None):
    """Filtra registros oficiales únicos por game_id sin rellenar ni alterar valores."""
    vistos = set()
    limpios = []
    for j in (juegos or []):
        if not isinstance(j, dict):
            continue
        if campo_stat is not None and j.get(campo_stat) is None:
            continue
        gid = str(j.get("game_id") or "").strip()
        fecha = str(j.get("fecha") or "").strip()
        clave = gid if gid else f"{fecha}_{len(limpios)}"
        if clave in vistos:
            continue
        vistos.add(clave)
        limpios.append(dict(j))
    return limpios


def _juegos_desde_base_puntos(info_jugador, campo_stat):
    """Toma los juegos oficiales ya registrados en historial_jugadores sin rellenar faltantes."""
    vistos = set()
    juegos_stat = []
    for j in (info_jugador or {}).get("juegos") or []:
        if not isinstance(j, dict) or j.get(campo_stat) is None:
            continue
        gid = str(j.get("game_id") or "").strip()
        fecha = str(j.get("fecha") or "").strip()
        clave = gid if gid else f"{fecha}_{len(juegos_stat)}"
        if clave in vistos:
            continue
        vistos.add(clave)
        juegos_stat.append({
            "game_id": gid,
            "fecha": fecha,
            campo_stat: int(j.get(campo_stat)),
        })
    return juegos_stat


def recalcular_jugadores_puntos(base, equipos_hoy, resumen_equipos):
    team_games = base.get("team_games", {})
    historial = base.get("historial_jugadores", {})
    elegibles = []

    for pid_str, info in historial.items():
        pid = int(pid_str)
        eq = normalizar_equipo(info.get("equipo", ""))
        juegos = _juegos_oficiales_limpios(info.get("juegos", []), "pts")
        if not eq or not juegos:
            continue

        pj = len(juegos)
        tpj = int(team_games.get(eq, pj) or pj)
        if tpj <= 0 or pj <= 0:
            continue

        pct_pj = round((pj / tpj) * 100.0, 1)
        if pct_pj < 80.0:
            continue

        pts_list = [int(x.get("pts", 0)) for x in juegos]
        fgm_tot = sum(float(x.get("fgm", 0)) for x in juegos)
        fga_tot = sum(float(x.get("fga", 0)) for x in juegos)
        if fga_tot <= 0:
            continue

        fg_pct = round((fgm_tot / fga_tot) * 100.0, 1)
        if fg_pct <= 40.0:
            continue

        ppg = round(sum(pts_list) / pj, 1)
        if ppg < 14.0:
            continue

        fechas_j = [x.get("fecha", "") for x in juegos if x.get("fecha")]
        ult_pj = info.get("ultimo_partido", "")
        for f_c in fechas_j:
            ult_pj = fecha_mas_reciente(ult_pj, f_c)

        c_bajo = sum(1 for p in pts_list if p <= 14)
        c_medio = sum(1 for p in pts_list if 15 <= p <= 24)
        c_alto = sum(1 for p in pts_list if p >= 25)
        cp, cs, en = TEAM_COLORS.get(eq, ("#38bdf8", "#94a3b8", eq))
        foto_url = info.get("foto") or f"https://cdn.nba.com/headshots/nba/latest/1040x760/{pid}.png"
        eq_info = resumen_equipos.get(eq, {})

        elegibles.append({
            "player_id": pid,
            "foto": foto_url,
            "jugador": info.get("jugador", ""),
            "equipo": eq,
            "equipo_nombre": en,
            "color_prim": cp,
            "color_sec": cs,
            "juega_hoy": eq in set(equipos_hoy),
            "pj": pj,
            "team_pj": tpj,
            "pj_str": f"{pj}/{tpj}",
            "pct_pj": pct_pj,
            "fg_pct": fg_pct,
            "ppg": ppg,
            "pts_pg_equipo": eq_info.get("pts_pg_equipo", 0.0),
            "pts_contra_pg": eq_info.get("pts_contra_pg", 0.0),
            "max_pts": max(pts_list),
            "ultimo_partido": ult_pj,
            "intervalos": {
                "0-14": {"juegos": c_bajo, "pct": round((c_bajo / pj) * 100.0, 1)},
                "15-24": {"juegos": c_medio, "pct": round((c_medio / pj) * 100.0, 1)},
                "25+": {"juegos": c_alto, "pct": round((c_alto / pj) * 100.0, 1)},
            },
        })

    elegibles.sort(key=lambda x: (-x["ppg"], x["jugador"]))
    return elegibles


def recalcular_jugadores_triples(triples_base, equipos_hoy, resumen_equipos):
    team_games = triples_base.get("team_games", {})
    historial = triples_base.get("historial_triples", {})
    elegibles = []

    for pid_str, info in historial.items():
        pid = int(pid_str)
        eq = normalizar_equipo(info.get("equipo", ""))
        juegos = _juegos_oficiales_limpios(info.get("juegos", []), "tpm")
        if not eq or not juegos:
            continue

        pj = len(juegos)
        tpj = int(team_games.get(eq, pj) or pj)
        if tpj <= 0 or pj <= 0:
            continue

        pct_pj = round((pj / tpj) * 100.0, 1)
        if pct_pj < 80.0:
            continue

        tpm_list = [int(x.get("tpm", 0)) for x in juegos]
        tpa_list = [int(x.get("tpa", 0)) for x in juegos]
        tpa_pj = round(sum(tpa_list) / pj, 1)
        if tpa_pj < 5.0:
            continue

        tpm_pj = round(sum(tpm_list) / pj, 1)
        tpa_tot = sum(tpa_list)
        pct_3p = round((sum(tpm_list) / tpa_tot) * 100.0, 1) if tpa_tot > 0 else 0.0
        p1 = round((sum(1 for x in tpm_list if x >= 1) / pj) * 100.0, 1)
        p2 = round((sum(1 for x in tpm_list if x >= 2) / pj) * 100.0, 1)
        p3 = round((sum(1 for x in tpm_list if x >= 3) / pj) * 100.0, 1)

        fechas_j = [x.get("fecha", "") for x in juegos if x.get("fecha")]
        ult_pj = info.get("ultimo_partido", "")
        for f_c in fechas_j:
            ult_pj = fecha_mas_reciente(ult_pj, f_c)

        max_t = max(tpm_list)
        freq = {str(k): sum(1 for x in tpm_list if x == k) for k in range(max_t + 1)}
        cp, cs, en = TEAM_COLORS.get(eq, ("#38bdf8", "#94a3b8", eq))
        foto_url = info.get("foto") or f"https://cdn.nba.com/headshots/nba/latest/1040x760/{pid}.png"
        eq_info = resumen_equipos.get(eq, {})

        elegibles.append({
            "foto": foto_url,
            "equipo": eq,
            "equipo_nombre": en,
            "juega_hoy": eq in set(equipos_hoy),
            "color_prim": cp,
            "color_sec": cs,
            "jugador": info.get("jugador", ""),
            "ultimo_partido": ult_pj,
            "pj_str": f"{pj}/{tpj}",
            "pct_pj": pct_pj,
            "tpa_pj": tpa_pj,
            "tpm_pj": tpm_pj,
            "pct_3p": pct_3p,
            "pts_pg_equipo": eq_info.get("pts_pg_equipo", 0.0),
            "prob_1": p1,
            "prob_2": p2,
            "prob_3": p3,
            "max_3pm": max_t,
            "freq": freq,
        })

    elegibles.sort(key=lambda x: (-x["prob_2"], -x["prob_1"], x["jugador"]))
    return elegibles


def recalcular_jugadores_asistencias(base_pts, equipos_hoy, resumen_equipos):
    team_games = (base_pts or {}).get("team_games", {})
    historial = (base_pts or {}).get("historial_jugadores", {})
    elegibles = []

    for pid_str, info in historial.items():
        pid = int(pid_str)
        eq = normalizar_equipo(info.get("equipo", ""))
        juegos = _juegos_desde_base_puntos(info, "ast")
        if not eq or not juegos:
            continue

        pj = len(juegos)
        tpj = int(team_games.get(eq, pj) or pj)
        if tpj <= 0 or pj <= 0:
            continue

        pct_pj = round((pj / tpj) * 100.0, 1)
        if pct_pj <= 80.0:
            continue

        ast_list = [int(x.get("ast", 0)) for x in juegos]
        apg = round(sum(ast_list) / pj, 1)
        if apg < 5.0:
            continue

        p5 = round((sum(1 for x in ast_list if x >= 5) / pj) * 100.0, 1)
        p6 = round((sum(1 for x in ast_list if x >= 6) / pj) * 100.0, 1)
        p7 = round((sum(1 for x in ast_list if x >= 7) / pj) * 100.0, 1)

        max_a = max(ast_list)
        freq = {}
        bajo_umbral = sum(1 for x in ast_list if x < 5)
        if bajo_umbral > 0:
            freq["<5"] = bajo_umbral
        for k in range(5, max(5, max_a) + 1):
            freq[str(k)] = sum(1 for x in ast_list if x == k)

        fechas_j = [x.get("fecha", "") for x in juegos if x.get("fecha")]
        ult_pj = info.get("ultimo_partido", "")
        for f_c in fechas_j:
            ult_pj = fecha_mas_reciente(ult_pj, f_c)

        cp, cs, en = TEAM_COLORS.get(eq, ("#38bdf8", "#94a3b8", eq))
        foto_url = info.get("foto") or f"https://cdn.nba.com/headshots/nba/latest/1040x760/{pid}.png"
        eq_info = resumen_equipos.get(eq, {})

        elegibles.append({
            "player_id": pid,
            "foto": foto_url,
            "equipo": eq,
            "equipo_nombre": en,
            "juega_hoy": eq in set(equipos_hoy),
            "color_prim": cp,
            "color_sec": cs,
            "jugador": info.get("jugador", ""),
            "ultimo_partido": ult_pj,
            "pj": pj,
            "team_pj": tpj,
            "pj_str": f"{pj}/{tpj}",
            "pct_pj": pct_pj,
            "apg": apg,
            "pts_pg_equipo": eq_info.get("pts_pg_equipo", 0.0),
            "prob_5": p5,
            "prob_6": p6,
            "prob_7": p7,
            "max_ast": max_a,
            "freq": freq,
        })

    elegibles.sort(key=lambda x: (-x["prob_6"], -x["prob_5"], -x["apg"], x["jugador"]))
    return elegibles


def recalcular_jugadores_rebotes(base_pts, equipos_hoy, resumen_equipos):
    team_games = (base_pts or {}).get("team_games", {})
    historial = (base_pts or {}).get("historial_jugadores", {})
    elegibles = []

    for pid_str, info in historial.items():
        pid = int(pid_str)
        eq = normalizar_equipo(info.get("equipo", ""))
        juegos = _juegos_desde_base_puntos(info, "reb")
        if not eq or not juegos:
            continue

        pj = len(juegos)
        tpj = int(team_games.get(eq, pj) or pj)
        if tpj <= 0 or pj <= 0:
            continue

        pct_pj = round((pj / tpj) * 100.0, 1)
        if pct_pj < 80.0:
            continue

        reb_list = [int(x.get("reb", 0)) for x in juegos]
        rpg = round(sum(reb_list) / pj, 1)
        if rpg < 7.0:
            continue

        p7 = round((sum(1 for x in reb_list if x >= 7) / pj) * 100.0, 1)
        p8 = round((sum(1 for x in reb_list if x >= 8) / pj) * 100.0, 1)
        p9 = round((sum(1 for x in reb_list if x >= 9) / pj) * 100.0, 1)

        max_r = max(reb_list)
        freq = {}
        bajo_umbral = sum(1 for x in reb_list if x < 7)
        if bajo_umbral > 0:
            freq["<7"] = bajo_umbral
        for k in range(7, max(7, max_r) + 1):
            freq[str(k)] = sum(1 for x in reb_list if x == k)

        fechas_j = [x.get("fecha", "") for x in juegos if x.get("fecha")]
        ult_pj = info.get("ultimo_partido", "")
        for f_c in fechas_j:
            ult_pj = fecha_mas_reciente(ult_pj, f_c)

        cp, cs, en = TEAM_COLORS.get(eq, ("#38bdf8", "#94a3b8", eq))
        foto_url = info.get("foto") or f"https://cdn.nba.com/headshots/nba/latest/1040x760/{pid}.png"
        eq_info = resumen_equipos.get(eq, {})

        elegibles.append({
            "player_id": pid,
            "foto": foto_url,
            "equipo": eq,
            "equipo_nombre": en,
            "juega_hoy": eq in set(equipos_hoy),
            "color_prim": cp,
            "color_sec": cs,
            "jugador": info.get("jugador", ""),
            "ultimo_partido": ult_pj,
            "pj": pj,
            "team_pj": tpj,
            "pj_str": f"{pj}/{tpj}",
            "pct_pj": pct_pj,
            "rpg": rpg,
            "pts_pg_equipo": eq_info.get("pts_pg_equipo", 0.0),
            "prob_7": p7,
            "prob_8": p8,
            "prob_9": p9,
            "max_reb": max_r,
            "freq": freq,
        })

    elegibles.sort(key=lambda x: (-x["prob_8"], -x["prob_7"], -x["rpg"], x["jugador"]))
    return elegibles


def sincronizar_todo():
    vivo_jugadores = {}
    partidos_estado = []
    equipos_hoy = set()
    partidos_hoy = []

    base_pts = cargar_json_seguro(PUNTOS_FILE, {
        "season": SEASON,
        "corte": "",
        "fecha_hoy": "",
        "fecha_generacion": "",
        "generado": "",
        "equipos_hoy": [],
        "partidos_hoy": [],
        "games_procesados": [],
        "team_games": {},
        "team_pts_hist": {},
        "equipos_puntos": {},
        "proyecciones_jornada": [],
        "historial_jugadores": {},
        "jugadores": [],
    })
    base_3p = cargar_json_seguro(TRIPLES_FILE, {
        "season": SEASON,
        "corte": "",
        "fecha_hoy": "",
        "generado": "",
        "equipos_hoy": [],
        "partidos_hoy": [],
        "games_procesados": [],
        "team_games": {},
        "historial_triples": {},
        "jugadores": [],
    })
    base_ast = cargar_json_seguro(ASISTENCIAS_FILE, {
        "season": SEASON,
        "corte": "",
        "fecha_hoy": "",
        "generado": "",
        "equipos_hoy": [],
        "partidos_hoy": [],
        "games_procesados": [],
        "team_games": {},
        "historial_asistencias": {},
        "jugadores": [],
    })
    base_reb = cargar_json_seguro(REBOTES_FILE, {
        "season": SEASON,
        "corte": "",
        "fecha_hoy": "",
        "generado": "",
        "equipos_hoy": [],
        "partidos_hoy": [],
        "games_procesados": [],
        "team_games": {},
        "historial_rebotes": {},
        "jugadores": [],
    })

    games_pts = set(base_pts.get("games_procesados", []))
    games_3p = set(base_3p.get("games_procesados", []))
    games_ast = set(base_ast.get("games_procesados", []))
    games_reb = set(base_reb.get("games_procesados", []))

    hist_pts = base_pts.get("historial_jugadores", {})
    hist_3p = base_3p.get("historial_triples", {})
    hist_ast = base_ast.get("historial_asistencias", {})
    hist_reb = base_reb.get("historial_rebotes", {})

    tg_pts = base_pts.get("team_games", {})
    tg_3p = base_3p.get("team_games", {})
    tg_ast = base_ast.get("team_games", {})
    tg_reb = base_reb.get("team_games", {})
    team_pts_hist = base_pts.get("team_pts_hist", {})

    ahora = datetime.now(TZ_LOCAL)

    sincronizar_historial_espn(
        hoy_local=ahora.date(),
        games_pts=games_pts,
        games_3p=games_3p,
        games_ast=games_ast,
        games_reb=games_reb,
        hist_pts=hist_pts,
        hist_3p=hist_3p,
        hist_ast=hist_ast,
        hist_reb=hist_reb,
        tg_pts=tg_pts,
        tg_3p=tg_3p,
        tg_ast=tg_ast,
        tg_reb=tg_reb,
        team_pts_hist=team_pts_hist,
    )

    try:
        sb = scoreboard.ScoreBoard()
        games = sb.get_dict().get("scoreboard", {}).get("games", [])
        for g in games:
            gid = str(g.get("gameId") or "")
            status_text = str(g.get("gameStatusText", "")).strip()
            game_status = g.get("gameStatus")
            es_live = (game_status == 2) or (
                "LIVE" in status_text.upper()
                or ("Q" in status_text.upper() and "FINAL" not in status_text.upper())
            )
            away_obj = g.get("awayTeam", {})
            home_obj = g.get("homeTeam", {})
            away = normalizar_equipo(away_obj.get("teamTricode", ""))
            home = normalizar_equipo(home_obj.get("teamTricode", ""))
            pts_away = away_obj.get("score")
            pts_home = home_obj.get("score")
            if pts_away is not None:
                try:
                    pts_away = int(pts_away)
                except Exception:
                    pts_away = None
            if pts_home is not None:
                try:
                    pts_home = int(pts_home)
                except Exception:
                    pts_home = None

            if away:
                equipos_hoy.add(away)
            if home:
                equipos_hoy.add(home)
            if away and home:
                partidos_hoy.append(f"{away} @ {home}")

            partidos_estado.append({
                "game_id": gid,
                "matchup": f"{away} @ {home}",
                "away": away,
                "home": home,
                "pts_away": pts_away,
                "pts_home": pts_home,
                "status_text": status_text,
                "es_live": es_live,
            })

            if gid and game_status in (2, 3):
                try:
                    bs = boxscore.BoxScore(game_id=gid).get_dict().get("game", {})
                    for side, tri in (("homeTeam", home), ("awayTeam", away)):
                        for p in bs.get(side, {}).get("players", []):
                            nombre = p.get("name", "")
                            st = p.get("statistics", {})
                            tpm = int(st.get("threePointersMade", 0) or 0)
                            tpa = int(st.get("threePointersAttempted", 0) or 0)
                            pts = int(st.get("points", 0) or 0)
                            ast = int(st.get("assists", 0) or 0)
                            reb = int(st.get("reboundsTotal", 0) or 0)
                            mins = str(st.get("minutesCalculated") or "")

                            if nombre:
                                vivo_jugadores[nombre.lower()] = {
                                    "es_live": es_live,
                                    "equipo": tri,
                                    "rival": home if tri == away else away,
                                    "estado_juego": status_text,
                                    "3pm_live": tpm,
                                    "3pa_live": tpa,
                                    "pts_live": pts,
                                    "ast_live": ast,
                                    "reb_live": reb,
                                    "min_live": mins,
                                }
                    time.sleep(0.2)
                except Exception:
                    pass
    except Exception as e:
        print(f"Aviso en vivo: {e}")

    todos_finalizados = bool(partidos_estado) and all(
        not p["es_live"] and "FINAL" in str(p["status_text"]).upper()
        for p in partidos_estado
    )
    if (not partidos_hoy) or (todos_finalizados and ahora.hour < 17):
        partidos_espn, equipos_espn, estado_espn, _ = obtener_partidos_fecha_espn(ahora.strftime("%Y%m%d"))
        if partidos_espn:
            partidos_hoy = partidos_espn
            equipos_hoy = equipos_espn
            partidos_estado = estado_espn

    eq_sorted = sorted(equipos_hoy)
    resumen_equipos = calcular_resumen_puntos_equipos(team_pts_hist, tg_pts)
    proyecciones_jornada = construir_proyecciones_jornada(partidos_estado, team_pts_hist, ahora.date())

    live_payload = {
        "actualizado_en": ahora.strftime("%d/%m/%Y %I:%M:%S %p"),
        "equipos_hoy": eq_sorted,
        "partidos_hoy": partidos_hoy,
        "partidos": partidos_estado,
        "jugadores_live": vivo_jugadores,
        "equipos_puntos": resumen_equipos,
        "proyecciones_jornada": proyecciones_jornada,
    }
    with open(LIVE_FILE, "w", encoding="utf-8") as f:
        json.dump(live_payload, f, ensure_ascii=False)

    fechas_reales = []
    for store in (hist_pts, hist_3p, hist_ast, hist_reb):
        for info in store.values():
            if info.get("ultimo_partido"):
                fechas_reales.append(info["ultimo_partido"])
    corte_real = ""
    for f_txt in fechas_reales:
        corte_real = fecha_mas_reciente(corte_real, f_txt)

    base_pts["games_procesados"] = sorted(games_pts)
    base_pts["team_games"] = tg_pts
    base_pts["team_pts_hist"] = team_pts_hist
    base_pts["equipos_puntos"] = resumen_equipos
    base_pts["proyecciones_jornada"] = proyecciones_jornada
    base_pts["historial_jugadores"] = hist_pts
    base_pts["equipos_hoy"] = eq_sorted
    base_pts["partidos_hoy"] = partidos_hoy
    base_pts["fecha_hoy"] = ahora.strftime("%d/%m/%Y")
    base_pts["fecha_generacion"] = ahora.strftime("%Y-%m-%d")
    base_pts["generado"] = ahora.strftime("%d/%m/%Y %I:%M %p")
    if corte_real:
        base_pts["corte"] = corte_real
    base_pts["jugadores"] = recalcular_jugadores_puntos(base_pts, eq_sorted, resumen_equipos)
    with open(PUNTOS_FILE, "w", encoding="utf-8") as f:
        json.dump(base_pts, f, ensure_ascii=False)

    base_3p["games_procesados"] = sorted(games_3p)
    base_3p["team_games"] = tg_3p
    base_3p["historial_triples"] = hist_3p
    base_3p["equipos_hoy"] = eq_sorted
    base_3p["partidos_hoy"] = partidos_hoy
    base_3p["fecha_hoy"] = ahora.strftime("%d/%m/%Y")
    base_3p["generado"] = ahora.strftime("%d/%m/%Y %I:%M %p")
    if corte_real:
        base_3p["corte"] = corte_real
    base_3p["jugadores"] = recalcular_jugadores_triples(base_3p, eq_sorted, resumen_equipos)
    with open(TRIPLES_FILE, "w", encoding="utf-8") as f:
        json.dump(base_3p, f, ensure_ascii=False)

    base_ast["games_procesados"] = sorted(games_ast)
    base_ast["team_games"] = tg_ast
    base_ast["historial_asistencias"] = hist_ast
    base_ast["equipos_hoy"] = eq_sorted
    base_ast["partidos_hoy"] = partidos_hoy
    base_ast["fecha_hoy"] = ahora.strftime("%d/%m/%Y")
    base_ast["generado"] = ahora.strftime("%d/%m/%Y %I:%M %p")
    if corte_real:
        base_ast["corte"] = corte_real
    base_ast["jugadores"] = recalcular_jugadores_asistencias(base_pts, eq_sorted, resumen_equipos)
    with open(ASISTENCIAS_FILE, "w", encoding="utf-8") as f:
        json.dump(base_ast, f, ensure_ascii=False)

    base_reb["games_procesados"] = sorted(games_reb)
    base_reb["team_games"] = tg_reb
    base_reb["historial_rebotes"] = hist_reb
    base_reb["equipos_hoy"] = eq_sorted
    base_reb["partidos_hoy"] = partidos_hoy
    base_reb["fecha_hoy"] = ahora.strftime("%d/%m/%Y")
    base_reb["generado"] = ahora.strftime("%d/%m/%Y %I:%M %p")
    if corte_real:
        base_reb["corte"] = corte_real
    base_reb["jugadores"] = recalcular_jugadores_rebotes(base_pts, eq_sorted, resumen_equipos)
    with open(REBOTES_FILE, "w", encoding="utf-8") as f:
        json.dump(base_reb, f, ensure_ascii=False)

    n_live = sum(1 for x in partidos_estado if x["es_live"])
    print(
        f"Live actualizado ({live_payload['actualizado_en']}) | Juegos en vivo: {n_live} | "
        f"Partidos hoy: {len(partidos_hoy)} | Puntos: {len(base_pts.get('jugadores', []))} | "
        f"Triples: {len(base_3p.get('jugadores', []))} | Asistencias: {len(base_ast.get('jugadores', []))} | "
        f"Rebotes: {len(base_reb.get('jugadores', []))} | Proyecciones: {len(proyecciones_jornada)}"
    )


if __name__ == "__main__":
    sincronizar_todo()
