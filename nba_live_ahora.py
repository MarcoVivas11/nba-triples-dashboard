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
MAX_NEW_GAMES_PER_RUN = 25

BASE_FILE = "nba_base.json"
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
    "CHA": ("#1D1160", "#00788C", "Charlotte Hornets"),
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
    "POR": ("#E03A3E", "#9CA3AF", "Portland Trail Blazers"),
    "SAC": ("#5A2D81", "#63727A", "Sacramento Kings"),
    "SAS": ("#1F2937", "#C4CED4", "San Antonio Spurs"),
    "TOR": ("#CE1141", "#A1A1A4", "Toronto Raptors"),
    "UTA": ("#002B5C", "#F9A01B", "Utah Jazz"),
    "WAS": ("#002B5C", "#E31837", "Washington Wizards"),
}

ALIASES_EQUIPO = {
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


def norm_eq(tri):
    t = str(tri or "").strip().upper()
    t = ALIASES_EQUIPO.get(t, t)
    return t if t in TEAM_COLORS else ""


def cargar_base_nueva():
    default_base = {
        "season": SEASON,
        "games_ids": [],
        "equipos": {
            eq: {"juegos": []} for eq in sorted(TEAM_COLORS.keys())
        },
        "jugadores": {},
    }
    if not os.path.exists(BASE_FILE):
        return default_base
    try:
        with open(BASE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return default_base
        data.setdefault("season", SEASON)
        data.setdefault("games_ids", [])
        data.setdefault("equipos", {})
        data.setdefault("jugadores", {})
        for eq in TEAM_COLORS:
            data["equipos"].setdefault(eq, {"juegos": []})
        return data
    except Exception:
        return default_base


def guardar_json(ruta, payload):
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)


def fecha_mas_reciente(f1, f2):
    if not f2:
        return f1
    if not f1:
        return f2
    try:
        d1 = datetime.strptime(f1, "%d/%m/%Y").date()
        d2 = datetime.strptime(f2, "%d/%m/%Y").date()
        return f2 if d2 >= d1 else f1
    except Exception:
        return f2


def parsear_par(val):
    s = str(val or "").strip()
    if "-" in s:
        p = s.split("-", 1)
        try:
            return int(p[0].strip()), int(p[1].strip())
        except Exception:
            return 0, 0
    try:
        return int(float(s)), 0
    except Exception:
        return 0, 0


def parsear_minutos(min_str):
    s = str(min_str or "").strip()
    if not s or s.upper() in ("0", "00", "DNP", "--"):
        return 0.0
    if ":" in s:
        partes = s.split(":")
        try:
            return float(partes[0]) + (float(partes[1]) / 60.0 if len(partes) > 1 else 0.0)
        except Exception:
            return 0.0
    m = re.search(r"(\d+(?:\.\d+)?)", s)
    return float(m.group(1)) if m else 0.0


def obtener_scoreboard_espn(fecha_yyyymmdd):
    url = f"https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={fecha_yyyymmdd}"
    partidos_hoy = []
    equipos_hoy = set()
    partidos_estado = []
    finalizados = []
    try:
        resp = requests.get(url, headers=HEADERS_ESPN, timeout=15)
        if resp.status_code != 200:
            return partidos_hoy, equipos_hoy, partidos_estado, finalizados
        data = resp.json()
        for ev in data.get("events") or []:
            ev_id = str(ev.get("id") or "").strip()
            comp = (ev.get("competitions") or [{}])[0]
            comps = comp.get("competitors") or []
            st_obj = ((comp.get("status") or {}).get("type")) or {}
            status_text = str(st_obj.get("shortDetail") or st_obj.get("description") or "").strip()
            state = str(st_obj.get("state") or "").lower()
            completed = bool(st_obj.get("completed"))
            es_live = state == "in"

            away = ""
            home = ""
            pts_away = None
            pts_home = None
            for c in comps:
                tri = norm_eq(((c.get("team") or {}).get("abbreviation")) or "")
                sc_raw = c.get("score")
                sc_val = None
                if sc_raw is not None and str(sc_raw).strip() != "":
                    try:
                        sc_val = int(float(sc_raw))
                    except Exception:
                        sc_val = None
                if c.get("homeAway") == "away":
                    away = tri
                    pts_away = sc_val
                elif c.get("homeAway") == "home":
                    home = tri
                    pts_home = sc_val

            if away and home:
                matchup = f"{away} @ {home}"
                partidos_hoy.append(matchup)
                equipos_hoy.add(away)
                equipos_hoy.add(home)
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
        print(f"Aviso scoreboard ESPN ({fecha_yyyymmdd}): {e}")
    return partidos_hoy, equipos_hoy, partidos_estado, finalizados


def ingestar_juego_oficial(base, ev, fecha_txt):
    ev_id = str(ev.get("event_id") or "").strip()
    away = norm_eq(ev.get("away"))
    home = norm_eq(ev.get("home"))
    if not ev_id or not away or not home:
        return False

    gid = f"ESPN_{ev_id}"
    games_set = set(base.get("games_ids") or [])
    if gid in games_set:
        return False

    url = f"https://site.web.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={ev_id}"
    resp = requests.get(url, headers=HEADERS_ESPN, timeout=15)
    if resp.status_code != 200:
        return False

    data = resp.json()
    groups = ((data.get("boxscore") or {}).get("players")) or []
    if not groups:
        return False

    totales_pts_box = {}
    registros_jugadores = []

    for grp in groups:
        tri = norm_eq(((grp.get("team") or {}).get("abbreviation")) or "")
        if not tri:
            continue
        blocks = grp.get("statistics") or []
        if not blocks:
            continue
        block = blocks[0]
        labels = [str(x).upper() for x in (block.get("labels") or [])]
        athletes = block.get("athletes") or []

        def col(name, default_idx):
            return labels.index(name) if name in labels else default_idx

        i_min = col("MIN", 0)
        i_fg = col("FG", 1)
        i_3pt = col("3PT", 2)
        i_reb = labels.index("REB") if "REB" in labels else -1
        i_ast = labels.index("AST") if "AST" in labels else -1
        i_pts = labels.index("PTS") if "PTS" in labels else -1

        pts_eq_calc = 0

        for item in athletes:
            if item.get("didNotPlay"):
                continue
            ath = item.get("athlete") or {}
            pid_raw = ath.get("id")
            nombre = str(ath.get("displayName") or "").strip()
            foto = str(((ath.get("headshot") or {}).get("href")) or "").strip()
            stats = item.get("stats") or []
            if not pid_raw or not nombre or not stats:
                continue

            mins = parsear_minutos(stats[i_min] if i_min < len(stats) else "")
            if mins <= 0.0:
                continue

            fgm, fga = parsear_par(stats[i_fg] if i_fg < len(stats) else "0-0")
            tpm, tpa = parsear_par(stats[i_3pt] if i_3pt < len(stats) else "0-0")
            reb, _ = parsear_par(stats[i_reb] if (0 <= i_reb < len(stats)) else "0")
            ast, _ = parsear_par(stats[i_ast] if (0 <= i_ast < len(stats)) else "0")
            pts, _ = parsear_par(stats[i_pts] if (0 <= i_pts < len(stats)) else "0")

            pts_eq_calc += pts
            registros_jugadores.append({
                "pid": str(int(pid_raw)),
                "jugador": nombre,
                "equipo": tri,
                "foto": foto,
                "juego": {
                    "game_id": gid,
                    "fecha": fecha_txt,
                    "min": round(mins, 1),
                    "pts": pts,
                    "fgm": fgm,
                    "fga": fga,
                    "tpm": tpm,
                    "tpa": tpa,
                    "ast": ast,
                    "reb": reb,
                },
            })

        totales_pts_box[tri] = pts_eq_calc

    final_away = ev.get("pts_away") if ev.get("pts_away") is not None else totales_pts_box.get(away)
    final_home = ev.get("pts_home") if ev.get("pts_home") is not None else totales_pts_box.get(home)
    if final_away is None or final_home is None:
        return False

    for eq_tri, p_for, p_ag, rival, es_loc in (
        (away, int(final_away), int(final_home), home, False),
        (home, int(final_home), int(final_away), away, True),
    ):
        j_eq = base["equipos"].setdefault(eq_tri, {"juegos": []}).setdefault("juegos", [])
        if not any(x.get("game_id") == gid for x in j_eq):
            j_eq.append({
                "game_id": gid,
                "fecha": fecha_txt,
                "pts_for": p_for,
                "pts_against": p_ag,
                "rival": rival,
                "es_local": es_loc,
            })

    for reg in registros_jugadores:
        p_key = reg["pid"]
        entry = base["jugadores"].setdefault(p_key, {
            "jugador": reg["jugador"],
            "equipo": reg["equipo"],
            "foto": reg["foto"],
            "ultimo_partido": fecha_txt,
            "juegos": [],
        })
        entry["jugador"] = reg["jugador"]
        entry["equipo"] = reg["equipo"]
        if reg["foto"]:
            entry["foto"] = reg["foto"]
        entry["ultimo_partido"] = fecha_mas_reciente(entry.get("ultimo_partido", ""), fecha_txt)
        if not any(x.get("game_id") == gid for x in entry["juegos"]):
            entry["juegos"].append(reg["juego"])

    games_set.add(gid)
    base["games_ids"] = sorted(games_set)
    return True


def sincronizar_base_desde_cero(base, hoy_local):
    nuevos = 0
    cursor = hoy_local
    while cursor >= SEASON_START_DATE and nuevos < MAX_NEW_GAMES_PER_RUN:
        fecha_yyyymmdd = cursor.strftime("%Y%m%d")
        fecha_txt = cursor.strftime("%d/%m/%Y")
        _, _, _, finalizados = obtener_scoreboard_espn(fecha_yyyymmdd)
        for ev in finalizados:
            if nuevos >= MAX_NEW_GAMES_PER_RUN:
                break
            ev_id = str(ev.get("event_id") or "").strip()
            if not ev_id or f"ESPN_{ev_id}" in set(base.get("games_ids") or []):
                continue
            try:
                if ingestar_juego_oficial(base, ev, fecha_txt):
                    nuevos += 1
                    time.sleep(0.1)
            except Exception as e:
                print(f"Aviso al ingestar {ev_id}: {e}")
        cursor -= timedelta(days=1)
    return nuevos


def construir_resumen_equipos(base):
    resumen = {}
    for eq, cp_cs_en in sorted(TEAM_COLORS.items()):
        cp, cs, en = cp_cs_en
        juegos = ((base.get("equipos") or {}).get(eq) or {}).get("juegos") or []
        pj = len(juegos)
        if pj > 0:
            pts_for = sum(int(x.get("pts_for", 0) or 0) for x in juegos)
            pts_ag = sum(int(x.get("pts_against", 0) or 0) for x in juegos)
            ppg = round(pts_for / pj, 1)
            opp = round(pts_ag / pj, 1)
            diff = round(ppg - opp, 1)
        else:
            ppg = 0.0
            opp = 0.0
            diff = 0.0
        resumen[eq] = {
            "equipo": eq,
            "equipo_nombre": en,
            "color_prim": cp,
            "color_sec": cs,
            "pj_equipo": pj,
            "juegos_con_marcador": pj,
            "pts_pg_equipo": ppg,
            "pts_contra_pg": opp,
            "diff_pg": diff,
        }
    return resumen


def serie_ponderada(valores, decay=0.88):
    if not valores:
        return 0.0
    n = len(valores)
    num = 0.0
    den = 0.0
    for i, v in enumerate(valores):
        w = decay ** ((n - 1) - i)
        num += float(v) * w
        den += w
    return (num / den) if den > 0 else 0.0


def construir_proyecciones(partidos_estado, base):
    proyecciones = []
    liga_base = 113.5
    equipos_hist = base.get("equipos") or {}

    for p in partidos_estado:
        away = norm_eq(p.get("away"))
        home = norm_eq(p.get("home"))
        if not away or not home:
            continue

        j_away = (equipos_hist.get(away) or {}).get("juegos") or []
        j_home = (equipos_hist.get(home) or {}).get("juegos") or []

        st_away_for = serie_ponderada([x.get("pts_for", liga_base) for x in j_away]) or liga_base
        st_away_ag = serie_ponderada([x.get("pts_against", liga_base) for x in j_away]) or liga_base
        st_home_for = serie_ponderada([x.get("pts_for", liga_base) for x in j_home]) or liga_base
        st_home_ag = serie_ponderada([x.get("pts_against", liga_base) for x in j_home]) or liga_base

        cruces = []
        for x in j_away:
            if x.get("rival") == home:
                if x.get("es_local") is False:
                    cruces.append((int(x.get("pts_for", 0)), int(x.get("pts_against", 0))))
                elif x.get("es_local") is True:
                    cruces.append((int(x.get("pts_against", 0)), int(x.get("pts_for", 0))))
        cruces = cruces[-10:]
        h2h_away = serie_ponderada([c[0] for c in cruces], decay=0.92) if cruces else st_away_for
        h2h_home = serie_ponderada([c[1] for c in cruces], decay=0.92) if cruces else st_home_for

        vis_vals = [x.get("pts_for", st_away_for) for x in j_away if x.get("es_local") is False]
        loc_vals = [x.get("pts_for", st_home_for) for x in j_home if x.get("es_local") is True]
        f_vis = ((sum(vis_vals) / len(vis_vals)) - st_away_for) if vis_vals else -1.2
        f_loc = ((sum(loc_vals) / len(loc_vals)) - st_home_for) if loc_vals else 1.8

        aj_away = (3 - DIVISION_RANK.get(away, 3)) * 0.75
        aj_home = (3 - DIVISION_RANK.get(home, 3)) * 0.75

        base_away = (st_away_for + st_home_ag) / 2.0
        base_home = (st_home_for + st_away_ag) / 2.0

        proy_away = round(0.55 * base_away + 0.25 * h2h_away + 0.20 * (st_away_for + f_vis) + aj_away, 1)
        proy_home = round(0.55 * base_home + 0.25 * h2h_home + 0.20 * (st_home_for + f_loc) + aj_home, 1)

        proyecciones.append({
            "game_id": p.get("game_id", ""),
            "matchup": f"{away} @ {home}",
            "away": away,
            "home": home,
            "pts_away": p.get("pts_away"),
            "pts_home": p.get("pts_home"),
            "division_away": DIVISION_MAP.get(away, ""),
            "division_home": DIVISION_MAP.get(home, ""),
            "rk_div_away": DIVISION_RANK.get(away, 3),
            "rk_div_home": DIVISION_RANK.get(home, 3),
            "h2h_muestra": len(cruces),
            "h2h_pts_away": round(h2h_away, 1),
            "h2h_pts_home": round(h2h_home, 1),
            "pts_proy_away": proy_away,
            "pts_proy_home": proy_home,
            "total_proy": round(proy_away + proy_home, 1),
            "status_text": p.get("status_text", ""),
            "es_live": bool(p.get("es_live")),
        })
    return proyecciones


def _juegos_unicos_jugador(info):
    vistos = set()
    salida = []
    for j in (info or {}).get("juegos") or []:
        if not isinstance(j, dict):
            continue
        gid = str(j.get("game_id") or "").strip()
        fecha = str(j.get("fecha") or "").strip()
        clave = gid if gid else f"{fecha}_{len(salida)}"
        if clave in vistos:
            continue
        vistos.add(clave)
        salida.append(j)
    return salida


def armar_puntos(base, equipos_hoy, resumen_equipos):
    elegibles = []
    hoy_set = set(equipos_hoy)
    for pid_str, info in (base.get("jugadores") or {}).items():
        eq = norm_eq(info.get("equipo"))
        juegos = _juegos_unicos_jugador(info)
        tpj = resumen_equipos.get(eq, {}).get("pj_equipo", 0)
        pj = len(juegos)
        if not eq or pj <= 0 or tpj <= 0:
            continue
        pct_pj = round((pj / tpj) * 100.0, 1)
        if pct_pj < 80.0:
            continue
        fga_tot = sum(int(x.get("fga", 0) or 0) for x in juegos)
        if fga_tot <= 0:
            continue
        fgm_tot = sum(int(x.get("fgm", 0) or 0) for x in juegos)
        fg_pct = round((fgm_tot / fga_tot) * 100.0, 1)
        if fg_pct <= 40.0:
            continue
        pts_list = [int(x.get("pts", 0) or 0) for x in juegos]
        ppg = round(sum(pts_list) / pj, 1)
        if ppg < 14.0:
            continue

        ult_pj = info.get("ultimo_partido", "")
        for j in juegos:
            ult_pj = fecha_mas_reciente(ult_pj, j.get("fecha", ""))

        c_bajo = sum(1 for v in pts_list if v <= 14)
        c_med = sum(1 for v in pts_list if 15 <= v <= 24)
        c_alt = sum(1 for v in pts_list if v >= 25)
        cp, cs, en = TEAM_COLORS[eq]
        eq_info = resumen_equipos.get(eq, {})

        elegibles.append({
            "player_id": int(pid_str),
            "foto": info.get("foto") or f"https://cdn.nba.com/headshots/nba/latest/1040x760/{pid_str}.png",
            "jugador": info.get("jugador", ""),
            "equipo": eq,
            "equipo_nombre": en,
            "color_prim": cp,
            "color_sec": cs,
            "juega_hoy": eq in hoy_set,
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
                "15-24": {"juegos": c_med, "pct": round((c_med / pj) * 100.0, 1)},
                "25+": {"juegos": c_alt, "pct": round((c_alt / pj) * 100.0, 1)},
            },
        })
    elegibles.sort(key=lambda x: (-x["ppg"], -x["intervalos"]["25+"]["pct"], -x["max_pts"], x["jugador"]))
    return elegibles


def armar_triples(base, equipos_hoy, resumen_equipos):
    elegibles = []
    hoy_set = set(equipos_hoy)
    for pid_str, info in (base.get("jugadores") or {}).items():
        eq = norm_eq(info.get("equipo"))
        juegos = _juegos_unicos_jugador(info)
        tpj = resumen_equipos.get(eq, {}).get("pj_equipo", 0)
        pj = len(juegos)
        if not eq or pj <= 0 or tpj <= 0:
            continue
        pct_pj = round((pj / tpj) * 100.0, 1)
        if pct_pj < 80.0:
            continue
        tpa_list = [int(x.get("tpa", 0) or 0) for x in juegos]
        tpa_pj = round(sum(tpa_list) / pj, 1)
        if tpa_pj < 5.0:
            continue
        tpm_list = [int(x.get("tpm", 0) or 0) for x in juegos]
        tpm_pj = round(sum(tpm_list) / pj, 1)
        tpa_tot = sum(tpa_list)
        pct_3p = round((sum(tpm_list) / tpa_tot) * 100.0, 1) if tpa_tot > 0 else 0.0

        ult_pj = info.get("ultimo_partido", "")
        for j in juegos:
            ult_pj = fecha_mas_reciente(ult_pj, j.get("fecha", ""))

        max_t = max(tpm_list)
        freq = {str(k): sum(1 for v in tpm_list if v == k) for k in range(max_t + 1)}
        cp, cs, en = TEAM_COLORS[eq]
        eq_info = resumen_equipos.get(eq, {})

        elegibles.append({
            "foto": info.get("foto") or f"https://cdn.nba.com/headshots/nba/latest/1040x760/{pid_str}.png",
            "equipo": eq,
            "equipo_nombre": en,
            "juega_hoy": eq in hoy_set,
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
            "prob_1": round((sum(1 for v in tpm_list if v >= 1) / pj) * 100.0, 1),
            "prob_2": round((sum(1 for v in tpm_list if v >= 2) / pj) * 100.0, 1),
            "prob_3": round((sum(1 for v in tpm_list if v >= 3) / pj) * 100.0, 1),
            "max_3pm": max_t,
            "freq": freq,
        })
    elegibles.sort(key=lambda x: (-x["prob_1"], -x["prob_2"], -x["prob_3"], -x["tpm_pj"], x["jugador"]))
    return elegibles


def armar_asistencias(base, equipos_hoy, resumen_equipos):
    elegibles = []
    hoy_set = set(equipos_hoy)
    for pid_str, info in (base.get("jugadores") or {}).items():
        eq = norm_eq(info.get("equipo"))
        juegos = _juegos_unicos_jugador(info)
        tpj = resumen_equipos.get(eq, {}).get("pj_equipo", 0)
        pj = len(juegos)
        if not eq or pj <= 0 or tpj <= 0:
            continue
        pct_pj = round((pj / tpj) * 100.0, 1)
        if pct_pj <= 80.0:
            continue
        ast_list = [int(x.get("ast", 0) or 0) for x in juegos]
        apg = round(sum(ast_list) / pj, 1)
        if apg < 5.0:
            continue

        ult_pj = info.get("ultimo_partido", "")
        for j in juegos:
            ult_pj = fecha_mas_reciente(ult_pj, j.get("fecha", ""))

        max_a = max(ast_list)
        freq = {}
        bajo = sum(1 for v in ast_list if v < 5)
        if bajo > 0:
            freq["<5"] = bajo
        for k in range(5, max(5, max_a) + 1):
            freq[str(k)] = sum(1 for v in ast_list if v == k)

        cp, cs, en = TEAM_COLORS[eq]
        eq_info = resumen_equipos.get(eq, {})

        elegibles.append({
            "player_id": int(pid_str),
            "foto": info.get("foto") or f"https://cdn.nba.com/headshots/nba/latest/1040x760/{pid_str}.png",
            "jugador": info.get("jugador", ""),
            "equipo": eq,
            "equipo_nombre": en,
            "color_prim": cp,
            "color_sec": cs,
            "juega_hoy": eq in hoy_set,
            "pj": pj,
            "team_pj": tpj,
            "pj_str": f"{pj}/{tpj}",
            "pct_pj": pct_pj,
            "apg": apg,
            "pts_pg_equipo": eq_info.get("pts_pg_equipo", 0.0),
            "prob_5": round((sum(1 for v in ast_list if v >= 5) / pj) * 100.0, 1),
            "prob_6": round((sum(1 for v in ast_list if v >= 6) / pj) * 100.0, 1),
            "prob_7": round((sum(1 for v in ast_list if v >= 7) / pj) * 100.0, 1),
            "max_ast": max_a,
            "freq": freq,
        })
    elegibles.sort(key=lambda x: (-x["apg"], -x["prob_6"], -x["prob_5"], x["jugador"]))
    return elegibles


def armar_rebotes(base, equipos_hoy, resumen_equipos):
    elegibles = []
    hoy_set = set(equipos_hoy)
    for pid_str, info in (base.get("jugadores") or {}).items():
        eq = norm_eq(info.get("equipo"))
        juegos = _juegos_unicos_jugador(info)
        tpj = resumen_equipos.get(eq, {}).get("pj_equipo", 0)
        pj = len(juegos)
        if not eq or pj <= 0 or tpj <= 0:
            continue
        pct_pj = round((pj / tpj) * 100.0, 1)
        if pct_pj < 80.0:
            continue
        reb_list = [int(x.get("reb", 0) or 0) for x in juegos]
        rpg = round(sum(reb_list) / pj, 1)
        if rpg < 7.0:
            continue

        ult_pj = info.get("ultimo_partido", "")
        for j in juegos:
            ult_pj = fecha_mas_reciente(ult_pj, j.get("fecha", ""))

        max_r = max(reb_list)
        freq = {}
        bajo = sum(1 for v in reb_list if v < 7)
        if bajo > 0:
            freq["<7"] = bajo
        for k in range(7, max(7, max_r) + 1):
            freq[str(k)] = sum(1 for v in reb_list if v == k)

        cp, cs, en = TEAM_COLORS[eq]
        eq_info = resumen_equipos.get(eq, {})

        elegibles.append({
            "player_id": int(pid_str),
            "foto": info.get("foto") or f"https://cdn.nba.com/headshots/nba/latest/1040x760/{pid_str}.png",
            "jugador": info.get("jugador", ""),
            "equipo": eq,
            "equipo_nombre": en,
            "color_prim": cp,
            "color_sec": cs,
            "juega_hoy": eq in hoy_set,
            "pj": pj,
            "team_pj": tpj,
            "pj_str": f"{pj}/{tpj}",
            "pct_pj": pct_pj,
            "rpg": rpg,
            "pts_pg_equipo": eq_info.get("pts_pg_equipo", 0.0),
            "prob_7": round((sum(1 for v in reb_list if v >= 7) / pj) * 100.0, 1),
            "prob_8": round((sum(1 for v in reb_list if v >= 8) / pj) * 100.0, 1),
            "prob_9": round((sum(1 for v in reb_list if v >= 9) / pj) * 100.0, 1),
            "max_reb": max_r,
            "freq": freq,
        })
    elegibles.sort(key=lambda x: (-x["rpg"], -x["prob_8"], -x["prob_7"], x["jugador"]))
    return elegibles


def sincronizar_todo():
    ahora = datetime.now(TZ_LOCAL)
    base = cargar_base_nueva()
    nuevos = sincronizar_base_desde_cero(base, ahora.date())

    partidos_hoy, equipos_hoy, partidos_estado, _ = obtener_scoreboard_espn(ahora.strftime("%Y%m%d"))
    vivo_jugadores = {}

    if ahora.hour < 12 or not partidos_hoy:
        try:
            sb = scoreboard.ScoreBoard()
            games = sb.get_dict().get("scoreboard", {}).get("games", [])
            if games:
                candidatos_hoy = []
                candidatos_equipos = set()
                candidatos_estado = []
                for g in games:
                    gid = str(g.get("gameId") or "")
                    status_text = str(g.get("gameStatusText", "")).strip()
                    game_status = g.get("gameStatus")
                    es_live = (game_status == 2) or (
                        "LIVE" in status_text.upper()
                        or ("Q" in status_text.upper() and "FINAL" not in status_text.upper())
                    )
                    away = norm_eq((g.get("awayTeam") or {}).get("teamTricode", ""))
                    home = norm_eq((g.get("homeTeam") or {}).get("teamTricode", ""))
                    pts_away = (g.get("awayTeam") or {}).get("score")
                    pts_home = (g.get("homeTeam") or {}).get("score")
                    pts_away = int(pts_away) if pts_away is not None else None
                    pts_home = int(pts_home) if pts_home is not None else None

                    if ahora.hour >= 12 and not es_live and "FINAL" in status_text.upper() and not partidos_hoy:
                        continue

                    if away:
                        candidatos_equipos.add(away)
                    if home:
                        candidatos_equipos.add(home)
                    if away and home:
                        candidatos_hoy.append(f"{away} @ {home}")

                    candidatos_estado.append({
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
                                    if nombre:
                                        vivo_jugadores[nombre.lower()] = {
                                            "es_live": es_live,
                                            "equipo": tri,
                                            "rival": home if tri == away else away,
                                            "estado_juego": status_text,
                                            "3pm_live": int(st.get("threePointersMade", 0) or 0),
                                            "3pa_live": int(st.get("threePointersAttempted", 0) or 0),
                                            "pts_live": int(st.get("points", 0) or 0),
                                            "ast_live": int(st.get("assists", 0) or 0),
                                            "reb_live": int(st.get("reboundsTotal", 0) or 0),
                                            "min_live": str(st.get("minutesCalculated") or ""),
                                        }
                            time.sleep(0.2)
                        except Exception:
                            pass

                if candidatos_hoy:
                    partidos_hoy = candidatos_hoy
                    equipos_hoy = candidatos_equipos
                    partidos_estado = candidatos_estado
        except Exception as e:
            print(f"Aviso en vivo: {e}")

    eq_sorted = sorted(equipos_hoy)
    resumen_equipos = construir_resumen_equipos(base)
    proyecciones = construir_proyecciones(partidos_estado, base)

    corte_real = ""
    for info in (base.get("jugadores") or {}).values():
        corte_real = fecha_mas_reciente(corte_real, info.get("ultimo_partido", ""))

    guardar_json(BASE_FILE, base)
    guardar_json(LIVE_FILE, {
        "actualizado_en": ahora.strftime("%d/%m/%Y %I:%M:%S %p"),
        "equipos_hoy": eq_sorted,
        "partidos_hoy": partidos_hoy,
        "partidos": partidos_estado,
        "jugadores_live": vivo_jugadores,
        "equipos_puntos": resumen_equipos,
        "proyecciones_jornada": proyecciones,
    })

    meta_comun = {
        "season": SEASON,
        "corte": corte_real,
        "fecha_hoy": ahora.strftime("%d/%m/%Y"),
        "fecha_generacion": ahora.strftime("%Y-%m-%d"),
        "generado": ahora.strftime("%d/%m/%Y %I:%M %p"),
        "equipos_hoy": eq_sorted,
        "partidos_hoy": partidos_hoy,
    }

    pts_out = dict(meta_comun)
    pts_out["team_games"] = {k: v["pj_equipo"] for k, v in resumen_equipos.items()}
    pts_out["team_pts_hist"] = base.get("equipos", {})
    pts_out["equipos_puntos"] = resumen_equipos
    pts_out["proyecciones_jornada"] = proyecciones
    pts_out["jugadores"] = armar_puntos(base, eq_sorted, resumen_equipos)
    guardar_json(PUNTOS_FILE, pts_out)

    t3_out = dict(meta_comun)
    t3_out["team_games"] = {k: v["pj_equipo"] for k, v in resumen_equipos.items()}
    t3_out["jugadores"] = armar_triples(base, eq_sorted, resumen_equipos)
    guardar_json(TRIPLES_FILE, t3_out)

    ast_out = dict(meta_comun)
    ast_out["team_games"] = {k: v["pj_equipo"] for k, v in resumen_equipos.items()}
    ast_out["jugadores"] = armar_asistencias(base, eq_sorted, resumen_equipos)
    guardar_json(ASISTENCIAS_FILE, ast_out)

    reb_out = dict(meta_comun)
    reb_out["team_games"] = {k: v["pj_equipo"] for k, v in resumen_equipos.items()}
    reb_out["jugadores"] = armar_rebotes(base, eq_sorted, resumen_equipos)
    guardar_json(REBOTES_FILE, reb_out)

    print(
        f"Base sync ({ahora.strftime('%d/%m/%Y %I:%M:%S %p')}) | Nuevos juegos ESPN: {nuevos} | "
        f"Total juegos base: {len(base.get('games_ids', []))} | "
        f"PTS: {len(pts_out['jugadores'])} | 3P: {len(t3_out['jugadores'])} | "
        f"AST: {len(ast_out['jugadores'])} | REB: {len(reb_out['jugadores'])}"
    )


if __name__ == "__main__":
    sincronizar_todo()
