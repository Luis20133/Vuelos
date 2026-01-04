from fastapi import FastAPI, Query, Form
from fastapi.responses import HTMLResponse, RedirectResponse, Response
import sqlite3
from pathlib import Path
import os

app = FastAPI(title="Vuelos Dashboard")

# Permite elegir ubicación de la BD por variable de entorno:
# - local: data/vuelos.db
# - cloud con volumen: /data/vuelos.db (por ejemplo en Railway con Volume montado en /data)
db_file = os.getenv("VUELOS_DB_FILE", str(Path("data") / "vuelos.db"))
db_path = Path(db_file)


def conn_db():
    # Crea carpeta si hace falta (útil para /data en volúmenes)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(db_path)


def fetch_all(query, params=()):
    conn = conn_db()
    cur = conn.cursor()
    cur.execute(query, params)
    rows = cur.fetchall()
    conn.close()
    return rows


def fetch_one(query, params=()):
    conn = conn_db()
    cur = conn.cursor()
    cur.execute(query, params)
    row = cur.fetchone()
    conn.close()
    return row


def execute(query, params=()):
    conn = conn_db()
    cur = conn.cursor()
    cur.execute(query, params)
    conn.commit()
    conn.close()


def ensure_flight_fk_columns():
    conn = conn_db()
    cur = conn.cursor()
    cur.execute("PRAGMA table_info(flights)")
    cols = {r[1] for r in cur.fetchall()}
    if "dron_id" not in cols:
        cur.execute("ALTER TABLE flights ADD COLUMN dron_id INTEGER")
    if "piloto_id" not in cols:
        cur.execute("ALTER TABLE flights ADD COLUMN piloto_id INTEGER")
    conn.commit()
    conn.close()


def get_drones():
    return fetch_all("SELECT id, nombre FROM drones ORDER BY nombre")


def get_pilotos():
    return fetch_all("SELECT id, nombre FROM pilotos ORDER BY nombre")


def get_vuelos(dron_id=None, piloto_id=None):
    ensure_flight_fk_columns()
    q = """
    SELECT
        f.id,
        f.fecha,
        f.duracion_min,
        COALESCE(d.nombre, f.dron),
        COALESCE(p.nombre, f.piloto),
        f.ubicacion,
        f.altitud_max_m,
        f.bateria_min_pct
    FROM flights f
    LEFT JOIN drones d ON f.dron_id = d.id
    LEFT JOIN pilotos p ON f.piloto_id = p.id
    WHERE 1=1
    """
    params = []
    if dron_id:
        q += " AND f.dron_id = ?"
        params.append(dron_id)
    if piloto_id:
        q += " AND f.piloto_id = ?"
        params.append(piloto_id)

    q += " ORDER BY f.fecha DESC"
    return fetch_all(q, params)


@app.get("/healthz")
def healthz():
    # Si la BD no existe o no tiene tablas, esto fallará; útil para debug en cloud
    try:
        fetch_one("SELECT 1")
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


@app.get("/", response_class=HTMLResponse)
def dashboard(
    dron_id: int | None = Query(default=None),
    piloto_id: int | None = Query(default=None),
):
    drones = get_drones()
    pilotos = get_pilotos()
    vuelos = get_vuelos(dron_id, piloto_id)

    html = """
    <html>
    <head>
        <title>Vuelos</title>
        <style>
            body { font-family: Arial; padding: 20px; }
            a { margin-right: 12px; }
            table { border-collapse: collapse; width: 100%; margin-top: 20px; }
            th, td { border: 1px solid #ccc; padding: 8px; text-align: center; }
            th { background-color: #f2f2f2; }
            .alerta { color: red; font-weight: bold; }
            .filtros { margin-bottom: 20px; }
            .topbar { margin-bottom: 10px; }
            .btn { padding: 4px 8px; border: 1px solid #888; border-radius: 4px; text-decoration: none; }
        </style>
    </head>
    <body>
        <div class="topbar">
            <a href="/">Dashboard</a>
            <a href="/admin">Admin</a>
            <a href="/stats">KPIs</a>
        </div>

        <h1>Dashboard Vuelos</h1>

        <form method="get" class="filtros">
            <label>Dron:</label>
            <select name="dron_id">
                <option value="">Todos</option>
    """

    for d in drones:
        sel = "selected" if dron_id == d[0] else ""
        html += f'<option value="{d[0]}" {sel}>{d[1]}</option>'

    html += """
            </select>

            <label>Piloto:</label>
            <select name="piloto_id">
                <option value="">Todos</option>
    """

    for p in pilotos:
        sel = "selected" if piloto_id == p[0] else ""
        html += f'<option value="{p[0]}" {sel}>{p[1]}</option>'

    html += """
            </select>

            <button type="submit">Filtrar</button>
        </form>

        <table>
            <tr>
                <th>Acción</th>
                <th>Fecha</th>
                <th>Duración (min)</th>
                <th>Dron</th>
                <th>Piloto</th>
                <th>Ubicación</th>
                <th>Altitud máx (m)</th>
                <th>Batería mín (%)</th>
            </tr>
    """

    for v in vuelos:
        vuelo_id, fecha, dur_min, dron, piloto, ubic, alt_max, bat_min = v
        alerta = "⚠️" if bat_min is not None and bat_min < 20 else ""
        html += f"""
        <tr>
            <td><a class="btn" href="/flights/{vuelo_id}/edit">Editar</a></td>
            <td>{fecha}</td>
            <td>{dur_min}</td>
            <td>{dron or ""}</td>
            <td>{piloto or ""}</td>
            <td>{ubic or ""}</td>
            <td>{alt_max if alt_max is not None else ""}</td>
            <td class="alerta">{(bat_min if bat_min is not None else "")} {alerta}</td>
        </tr>
        """

    html += """
        </table>
    </body>
    </html>
    """
    return html


@app.get("/flights/{flight_id}/edit", response_class=HTMLResponse)
def edit_flight(flight_id: int):
    ensure_flight_fk_columns()
    flight = fetch_one("""
        SELECT id, fecha, duracion_min, ubicacion, dron_id, piloto_id
        FROM flights
        WHERE id = ?
    """, (flight_id,))

    if not flight:
        return HTMLResponse("<h1>Vuelo no encontrado</h1><a href='/'>Volver</a>", status_code=404)

    drones = get_drones()
    pilotos = get_pilotos()

    _, fecha, duracion, ubicacion, dron_id, piloto_id = flight

    html = f"""
    <html><head><title>Editar vuelo</title>
    <style>
        body {{ font-family: Arial; padding: 20px; }}
        label {{ display:block; margin-top: 10px; }}
        select {{ padding: 6px; width: 360px; }}
        button {{ padding: 8px 12px; margin-top: 14px; }}
        .small {{ color:#666; }}
    </style>
    </head><body>
        <a href="/">← Volver</a>
        <h1>Editar vuelo #{flight_id}</h1>

        <div class="small">Fecha: {fecha} | Duración: {duracion} min | Ubicación: {ubicacion or ""}</div>

        <form method="post" action="/flights/{flight_id}/edit">
            <label>Dron</label>
            <select name="dron_id">
                <option value="">(sin asignar)</option>
    """

    for d in drones:
        sel = "selected" if dron_id == d[0] else ""
        html += f'<option value="{d[0]}" {sel}>{d[1]}</option>'

    html += """
            </select>

            <label>Piloto</label>
            <select name="piloto_id">
                <option value="">(sin asignar)</option>
    """

    for p in pilotos:
        sel = "selected" if piloto_id == p[0] else ""
        html += f'<option value="{p[0]}" {sel}>{p[1]}</option>'

    html += """
            </select>

            <button type="submit">Guardar</button>
        </form>
    </body></html>
    """
    return html


@app.post("/flights/{flight_id}/edit")
def update_flight(
    flight_id: int,
    dron_id: str = Form(""),
    piloto_id: str = Form(""),
):
    ensure_flight_fk_columns()
    dron_val = int(dron_id) if dron_id.strip() else None
    piloto_val = int(piloto_id) if piloto_id.strip() else None

    conn = conn_db()
    cur = conn.cursor()
    cur.execute("UPDATE flights SET dron_id = ?, piloto_id = ? WHERE id = ?", (dron_val, piloto_val, flight_id))
    conn.commit()
    conn.close()

    return RedirectResponse(url="/", status_code=303)


@app.get("/admin", response_class=HTMLResponse)
def admin():
    drones = fetch_all("SELECT nombre, fabricante, modelo FROM drones ORDER BY nombre")
    pilotos = fetch_all("SELECT nombre FROM pilotos ORDER BY nombre")

    html = """
    <html><head><title>Admin</title>
    <style>
        body { font-family: Arial; padding: 20px; }
        input { padding: 6px; margin: 4px 0; width: 320px; }
        button { padding: 6px 10px; }
        .box { border: 1px solid #ccc; padding: 12px; margin: 12px 0; }
    </style>
    </head><body>
        <a href="/">← Volver</a>
        <h1>Admin</h1>

        <div class="box">
            <h2>Alta de drone</h2>
            <form method="post" action="/admin/drones">
                <div>Nombre (único)</div>
                <input name="nombre" required />
                <div>Fabricante</div>
                <input name="fabricante" />
                <div>Modelo</div>
                <input name="modelo" />
                <br/>
                <button type="submit">Crear drone</button>
            </form>
        </div>

        <div class="box">
            <h2>Alta de piloto</h2>
            <form method="post" action="/admin/pilotos">
                <div>Nombre (único)</div>
                <input name="nombre" required />
                <br/>
                <button type="submit">Crear piloto</button>
            </form>
        </div>

        <div class="box">
            <h2>Catálogo drones</h2>
            <ul>
    """

    for d in drones:
        html += f"<li>{d[0]} — {(d[1] or '').strip()} {(d[2] or '').strip()}</li>"

    html += """
            </ul>
        </div>

        <div class="box">
            <h2>Catálogo pilotos</h2>
            <ul>
    """

    for p in pilotos:
        html += f"<li>{p[0]}</li>"

    html += """
            </ul>
        </div>

    </body></html>
    """
    return html


@app.post("/admin/drones")
def crear_drone(
    nombre: str = Form(...),
    fabricante: str = Form(""),
    modelo: str = Form(""),
):
    execute(
        "INSERT OR IGNORE INTO drones (nombre, fabricante, modelo) VALUES (?, ?, ?)",
        (nombre.strip(), fabricante.strip(), modelo.strip()),
    )
    return RedirectResponse(url="/admin", status_code=303)


@app.post("/admin/pilotos")
def crear_piloto(nombre: str = Form(...)):
    execute("INSERT OR IGNORE INTO pilotos (nombre) VALUES (?)", (nombre.strip(),))
    return RedirectResponse(url="/admin", status_code=303)


@app.get("/stats", response_class=HTMLResponse)
def stats():
    ensure_flight_fk_columns()
    totals = fetch_all("""
        SELECT
            COUNT(*) as total_vuelos,
            COALESCE(SUM(duracion_min), 0) as minutos_totales,
            COALESCE(AVG(duracion_min), 0) as duracion_media,
            MAX(altitud_max_m) as altitud_max_global,
            SUM(CASE WHEN bateria_min_pct < 20 THEN 1 ELSE 0 END) as vuelos_bateria_baja,
            SUM(CASE WHEN dron_id IS NULL THEN 1 ELSE 0 END) as vuelos_sin_dron,
            SUM(CASE WHEN piloto_id IS NULL THEN 1 ELSE 0 END) as vuelos_sin_piloto
        FROM flights
    """)[0]

    html = f"""
    <html><head><title>KPIs</title>
    <style>
        body {{ font-family: Arial; padding: 20px; }}
        .kpi {{ border: 1px solid #ccc; padding: 12px; margin: 10px 0; }}
        .big {{ font-size: 22px; font-weight: bold; }}
    </style>
    </head><body>
        <a href="/">← Volver</a>
        <h1>KPIs</h1>

        <div class="kpi">Total vuelos: <span class="big">{totals[0]}</span></div>
        <div class="kpi">Minutos totales: <span class="big">{round(totals[1], 2)}</span></div>
        <div class="kpi">Duración media (min): <span class="big">{round(totals[2], 2)}</span></div>
        <div class="kpi">Altitud máx global (m): <span class="big">{totals[3] if totals[3] is not None else ""}</span></div>
        <div class="kpi">Vuelos con batería &lt; 20%: <span class="big">{totals[4]}</span></div>
        <div class="kpi">Vuelos sin dron asignado: <span class="big">{totals[5]}</span></div>
        <div class="kpi">Vuelos sin piloto asignado: <span class="big">{totals[6]}</span></div>
    </body></html>
    """
    return html
