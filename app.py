"""
Compatibilidad Espacial - Terra-Analog Explorer (versión Flask)
NASA Space Apps Challenge 2026
Reto: "Identify Earth Locations that Analog the Permanent Moon Base Locations and Mars"

Backend: toda la lógica de cálculo y las consultas a APIs públicas.
Frontend: templates/index.html + static/style.css + static/app.js (consumen la API JSON de este archivo).

Ejecutar:
    pip install -r requirements.txt
    python app.py
    -> abrir http://127.0.0.1:5000
"""
import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import wraps

import requests
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

# ============================================================== Base de datos

DESTINOS = {
    "Luna": dict(
        lat=0.67, lon=23.47,
        temp=-23,        # 250 K, media ecuatorial (LRO Diviner)
        rango_t=295,     # 95 a 390 K (NASA Moon Fact Sheet / Diviner)
        presion=3e-13,   # kPa, 3e-15 bar nocturno (NASA Moon Fact Sheet)
        dosis=1.369,     # mSv/día (Chang'E-4 LND, Zhang et al. 2020)
        gravedad=1.62,
        relieve_ideal=(150, 1500),
    ),
    "Marte": dict(
        lat=-4.59, lon=137.44,
        temp=-59,        # ~214 K, media global (NASA Mars Fact Sheet)
        rango_t=80,      # amplitud diaria en Gale (REMS)
        presion=0.61,    # kPa, 610 Pa media global
        dosis=0.67,      # mSv/día (Curiosity RAD, Hassler et al. 2014)
        gravedad=3.73,
        relieve_ideal=(150, 1500),
    ),
}

T_BAS = "Basalto volcánico / lava"
T_DES = "Desierto árido / roca expuesta"
T_MON = "Montaña / roca alpina"
T_GLA = "Glaciar / hielo / permafrost"
T_SED = "Suelo sedimentario / vegetación"
T_COS = "Costa / humedal"
T_ACI = "Ácido / rico en hierro (sulfatos, hematita)"
T_CRA = "Cráter de impacto / roca fracturada"

GEOLOGIAS = [T_BAS, T_DES, T_MON, T_GLA, T_SED, T_COS, T_ACI, T_CRA]

GEO_MATRIZ = {
    T_BAS: {"Luna": 100, "Marte": 100},
    T_DES: {"Luna": 55,  "Marte": 85},
    T_MON: {"Luna": 70,  "Marte": 70},
    T_GLA: {"Luna": 40,  "Marte": 50},
    T_SED: {"Luna": 15,  "Marte": 30},
    T_COS: {"Luna": 5,   "Marte": 10},
    T_ACI: {"Luna": 15,  "Marte": 95},
    T_CRA: {"Luna": 90,  "Marte": 80},
}

REFERENCIAS = {
    "Desierto de Arizona": dict(  # Cinder Lake, Flagstaff
        lat=35.32, lon=-111.52, en_vivo=True,
        temp=8.2, rango_t=16.6,   # NOAA 1991-2020, Flagstaff
        elev=2100, presion=78.5, dosis=0.0019, precip=1.4,
        uv=None, agua=None, relieve=None,
        geologia=T_BAS,
        nota="Clima NOAA; relieve, UV y agua en vivo.",
    ),
    "LUNA (ESA-DLR)": dict(
        lat=50.85, lon=7.14,
        temp=20, rango_t=2, elev=60, presion=100.6, dosis=0.0007, uv=0, precip=0.0,
        agua=False, relieve=0, gravedad=1.62,
        geologia=T_BAS,
        nota="Publicados: simulante y gravedad. Supuestos: temperatura, presión, radiación.",
    ),
    "Habitat Marte": dict(  # supuesto: MDRS, Utah
        lat=38.41, lon=-110.79, en_vivo=True,
        temp=12, rango_t=20, elev=1400, presion=85.6, dosis=0.0013, precip=0.38,
        uv=None, agua=None, relieve=None,
        geologia=T_DES,
        nota="MDRS, Hanksville, Utah.",
    ),
}

AMBOS = ("Luna", "Marte")
SOLO_MARTE = ("Marte",)

# Lugares del escaneo. Coordenadas aproximadas.
# "analogo": lugar conocido como análogo (para los destinos indicados).
# "control": lugar que NO es análogo; sirve para comprobar que el índice discrimina.
CANDIDATOS = [
    dict(nombre="Cráter Haughton (Isla Devon), Canadá", lat=75.37,  lon=-89.68,  geologia=T_CRA, tipo="analogo", destinos=SOLO_MARTE),
    dict(nombre="Meteor Crater, Arizona",               lat=35.03,  lon=-111.02, geologia=T_CRA, tipo="analogo", destinos=AMBOS),
    dict(nombre="Valle de la Muerte, EE. UU.",          lat=36.46,  lon=-116.87, geologia=T_DES, tipo="analogo", destinos=AMBOS),
    dict(nombre="Craters of the Moon, Idaho",           lat=43.42,  lon=-113.52, geologia=T_BAS, tipo="analogo", destinos=AMBOS),
    dict(nombre="Timanfaya (Lanzarote), España",        lat=29.00,  lon=-13.75,  geologia=T_BAS, tipo="analogo", destinos=AMBOS),
    dict(nombre="Krafla, Islandia",                     lat=65.71,  lon=-16.78,  geologia=T_BAS, tipo="analogo", destinos=AMBOS),
    dict(nombre="Dallol (Danakil), Etiopía",            lat=14.24,  lon=40.30,   geologia=T_ACI, tipo="analogo", destinos=SOLO_MARTE),
    dict(nombre="Río Tinto (Huelva), España",           lat=37.70,  lon=-6.57,   geologia=T_ACI, tipo="analogo", destinos=SOLO_MARTE),
    dict(nombre="Salar de Uyuni, Bolivia",              lat=-20.13, lon=-67.49,  geologia=T_DES, tipo="analogo", destinos=SOLO_MARTE),
    dict(nombre="Wadi Rum, Jordania",                   lat=29.57,  lon=35.42,   geologia=T_DES, tipo="analogo", destinos=SOLO_MARTE),
    dict(nombre="Londres, Reino Unido",                 lat=51.51,  lon=-0.13,   geologia=T_SED, tipo="control", destinos=()),
    dict(nombre="Manaos (Amazonas), Brasil",            lat=-3.12,  lon=-60.02,  geologia=T_SED, tipo="control", destinos=()),
    dict(nombre="Valdivia, Chile",                      lat=-39.81, lon=-73.25,  geologia=T_SED, tipo="control", destinos=()),
    dict(nombre="Punta Arenas, Chile",                  lat=-53.16, lon=-70.91,  geologia=T_SED, tipo="control", destinos=()),
]

CATEGORIAS = [
    "Temperatura", "Amplitud térmica", "Presión", "Radiación",
    "Gravedad", "Aridez/Agua", "Relieve", "Geología",
]
# Gravedad y presión terrestres no se pueden replicar en ningún sitio real: se muestran, pero no pesan en el índice.
PESOS = {
    "Temperatura": 0.5, "Amplitud térmica": 0.5, "Presión": 0.0, "Radiación": 1.0,
    "Gravedad": 0.0, "Aridez/Agua": 1.5, "Relieve": 1.0, "Geología": 2.0,
}
CATS_INDICE = [c for c in CATEGORIAS if PESOS[c] > 0]

# Si el valor del destino no existe en la Tierra, se compara con el valor terrestre más cercano.
ALCANCE_TERRESTRE = {
    "temp": (-55, 45),
    "rango_t": (0, 30),
    "dosis": (0.0007, 0.04),
}

ANIO_FIN = 2025            # último año completo
ANIO_INI = ANIO_FIN - 19   # 20 años: 2006-2025
VARS_SERIE = ("T2M", "T2M_RANGE", "PRECTOTCORR")


# ============================================================== Caché sencilla
# Como st.cache_data, pero no guarda los fallos (así un error de red no se queda "pegado").

def _vacio(r):
    if r is None or r == []:
        return True
    return isinstance(r, tuple) and all(x is None for x in r)


def cache_ok(fn):
    store = {}

    @wraps(fn)
    def wrapper(*args):
        if args in store:
            return store[args]
        r = fn(*args)
        if not _vacio(r):
            store[args] = r
        return r

    return wrapper


# ============================================================== APIs públicas

@cache_ok
def buscar_lugares(nombre):
    try:
        r = requests.get(
            "https://geocoding-api.open-meteo.com/v1/search",
            params={"name": nombre, "count": 5, "language": "es", "format": "json"}, timeout=8,
        ).json()
        return [
            dict(etiqueta=f"{x['name']}, {x.get('admin1', '')} ({x.get('country', '')})",
                 nombre=x["name"], lat=x["latitude"], lon=x["longitude"])
            for x in r.get("results", [])
        ]
    except Exception:
        return []


@cache_ok
def obtener_clima(lat, lon):
    try:
        r = requests.get(
            "https://power.larc.nasa.gov/api/temporal/climatology/point",
            params={"parameters": "T2M,T2M_RANGE,PRECTOTCORR", "community": "RE",
                    "longitude": lon, "latitude": lat, "format": "JSON"}, timeout=20,
        ).json()["properties"]["parameter"]
        return tuple(None if r[k]["ANN"] == -999 else r[k]["ANN"] for k in ["T2M", "T2M_RANGE", "PRECTOTCORR"])
    except Exception:
        return None, None, None


@cache_ok
def obtener_elevacion(lat, lon):
    # Primero Open-Meteo (sin límite estricto) y, si falla, OpenTopoData (SRTM).
    try:
        r = requests.get("https://api.open-meteo.com/v1/elevation",
                         params={"latitude": lat, "longitude": lon}, timeout=8).json()
        if r.get("elevation") and r["elevation"][0] is not None:
            return r["elevation"][0]
    except Exception:
        pass
    try:
        r = requests.get(f"https://api.opentopodata.org/v1/srtm90m?locations={lat},{lon}", timeout=8).json()
        return r["results"][0]["elevation"]
    except Exception:
        return None


@cache_ok
def obtener_relieve(lat, lon):
    if abs(lat) > 59:      # SRTM no cubre latitudes altas
        return None
    try:
        time.sleep(1.1)    # OpenTopoData público: ~1 consulta por segundo
        paso = 0.045
        pts = [f"{lat + i * paso},{lon + j * paso}" for i in (-1, 0, 1) for j in (-1, 0, 1)]
        r = requests.get("https://api.opentopodata.org/v1/srtm90m",
                         params={"locations": "|".join(pts)}, timeout=12).json()
        alts = [x["elevation"] for x in r["results"] if x["elevation"] is not None]
        if len(alts) >= 5:
            return max(alts) - min(alts)
    except Exception:
        pass
    return None


@cache_ok
def obtener_uv(lat, lon):
    try:
        r = requests.get(
            "https://api.open-meteo.com/v1/forecast",
            params={"latitude": lat, "longitude": lon, "daily": "uv_index_clear_sky_max",
                    "timezone": "auto", "forecast_days": 7}, timeout=8,
        ).json()
        vals = [v for v in r["daily"]["uv_index_clear_sky_max"] if v is not None]
        return max(vals) if vals else None
    except Exception:
        return None


@cache_ok
def buscar_agua(lat, lon):
    try:
        q = (f'[out:json][timeout:10];(way["natural"="water"](around:10000,{lat},{lon});'
             f'way["natural"="coastline"](around:10000,{lat},{lon}););out count;')
        r = requests.post("https://overpass-api.de/api/interpreter", data={"data": q}, timeout=14).json()
        return int(r["elements"][0]["tags"]["total"]) > 0
    except Exception:
        return None


@cache_ok
def buscar_datasets_cmr(lat, lon):
    """Busca datasets de la NASA que cubren un punto."""
    try:
        r = requests.get("https://cmr.earthdata.nasa.gov/search/collections.json",
                         params={"point": f"{lon},{lat}", "page_size": 5, "sort_key": "-score"}, timeout=10)
        if r.status_code == 200:
            items = r.json().get("feed", {}).get("entry", [])
            return [i.get("title", "Dataset sin título") for i in items]
    except Exception:
        pass
    return []


@cache_ok
def obtener_serie_anual(lat, lon, ini=ANIO_INI, fin=ANIO_FIN):
    """Serie anual de NASA POWER (datos mensuales promediados por año)."""
    try:
        r = requests.get(
            "https://power.larc.nasa.gov/api/temporal/monthly/point",
            params={"parameters": ",".join(VARS_SERIE), "community": "RE",
                    "longitude": lon, "latitude": lat, "start": ini, "end": fin, "format": "JSON"},
            timeout=30,
        ).json()["properties"]["parameter"]
    except Exception:
        return None
    anios = list(range(ini, fin + 1))
    out = {"anios": anios}
    for var in VARS_SERIE:
        vals = []
        for anio in anios:
            meses = [r[var].get(f"{anio}{m:02d}") for m in range(1, 13)]
            meses = [v for v in meses if v is not None and v != -999]
            vals.append(sum(meses) / len(meses) if len(meses) >= 6 else None)
        out[var] = vals
    return out if any(v is not None for var in VARS_SERIE for v in out[var]) else None


# ============================================================== Construcción de sitios

def _seguro(futuro, defecto):
    try:
        return futuro.result()
    except Exception:
        return defecto


def construir_sitio(lugar, geologia):
    lat, lon = lugar["lat"], lugar["lon"]
    # Las 5 consultas son independientes: se lanzan en paralelo.
    with ThreadPoolExecutor(max_workers=5) as ex:
        f_clima = ex.submit(obtener_clima, lat, lon)
        f_elev = ex.submit(obtener_elevacion, lat, lon)
        f_uv = ex.submit(obtener_uv, lat, lon)
        f_agua = ex.submit(buscar_agua, lat, lon)
        f_rel = ex.submit(obtener_relieve, lat, lon)
        temp, rango_t, precip = _seguro(f_clima, (None, None, None))
        elev = _seguro(f_elev, None)
        uv = _seguro(f_uv, None)
        agua = _seguro(f_agua, None)
        relieve = _seguro(f_rel, None)

    presion = dosis = None
    if elev is not None:
        h = max(elev, 0)
        presion = 101.325 * (1 - 2.25577e-5 * h) ** 5.25588
        dosis = 0.0007 * 2 ** (h / 1500)

    sitio = dict(
        nombre=lugar["nombre"], lat=lat, lon=lon, temp=temp, rango_t=rango_t, precip=precip,
        elev=elev, presion=presion, dosis=dosis, uv=uv, agua=agua, relieve=relieve, geologia=geologia,
    )
    relieve_txt = "relieve (SRTM no cubre latitudes sobre 60°)" if abs(lat) > 59 else "relieve (OpenTopoData)"
    sitio["fallos"] = [txt for txt, ok in [
        ("clima (NASA POWER)", temp is not None or precip is not None),
        ("elevación", elev is not None),
        (relieve_txt, relieve is not None),
        ("UV (Open-Meteo)", uv is not None),
        ("agua (OpenStreetMap)", agua is not None),
    ] if not ok]
    return sitio


@cache_ok
def referencia_en_vivo(nombre, lat, lon, geologia):
    return construir_sitio(dict(nombre=nombre, lat=lat, lon=lon), geologia)


def cargar_referencias():
    out = {}
    for n, r in REFERENCIAS.items():
        r2 = dict(r)
        if r.get("en_vivo"):
            vivo = referencia_en_vivo(n, r["lat"], r["lon"], r["geologia"])
            for k in ("temp", "rango_t", "precip", "elev", "presion", "dosis", "uv", "agua", "relieve"):
                if vivo.get(k) is not None:
                    r2[k] = vivo[k]
        out[n] = r2
    return out


_REFS = None
_REFS_LOCK = threading.Lock()


def get_refs():
    """Referencias con datos en vivo; se cargan una sola vez."""
    global _REFS
    with _REFS_LOCK:
        if _REFS is None:
            _REFS = cargar_referencias()
        return _REFS


# ============================================================== Puntajes

def lineal(a, b, tol):
    if a is None or b is None:
        return None
    return max(0.0, 100 * (1 - abs(a - b) / tol))


def logaritmico(a, b, decadas, piso):
    if a is None or b is None:
        return None
    return max(0.0, 100 * (1 - abs(math.log10(max(a, piso)) - math.log10(max(b, piso))) / decadas))


def objetivo_terrestre(valor, clave):
    lo, hi = ALCANCE_TERRESTRE[clave]
    return min(max(valor, lo), hi)


def puntuar(s, destino):
    t = DESTINOS[destino]
    sc = {
        "Temperatura": lineal(s.get("temp"), objetivo_terrestre(t["temp"], "temp"), 90),
        "Amplitud térmica": lineal(s.get("rango_t"), objetivo_terrestre(t["rango_t"], "rango_t"), 40),
        "Presión": logaritmico(s.get("presion"), t["presion"], 2.5, 1e-6),
        "Gravedad": lineal(s.get("gravedad", 9.81), t["gravedad"], 9.81),
        "Geología": GEO_MATRIZ.get(s.get("geologia"), {}).get(destino),
    }
    sc["Radiación"] = logaritmico(s.get("dosis"), objetivo_terrestre(t["dosis"], "dosis"), 3, 1e-4)

    if s.get("precip") is not None:
        aridez = max(0.0, 100 - s["precip"] * 60)
        sc["Aridez/Agua"] = aridez * 0.75 if s.get("agua") else aridez
    else:
        sc["Aridez/Agua"] = None

    r = s.get("relieve")
    if r is None:
        sc["Relieve"] = None
    else:
        lo, hi = t["relieve_ideal"]
        if r < lo:
            sc["Relieve"] = 100 * r / lo
        elif r > hi:
            sc["Relieve"] = max(0.0, 100 * (1 - (r - hi) / hi))
        else:
            sc["Relieve"] = 100.0
    return sc


def puntaje_global(sc):
    num = sum(PESOS[c] * v for c, v in sc.items() if v is not None)
    den = sum(PESOS[c] for c, v in sc.items() if v is not None)
    return num / den if den else 0.0


def clave_nivel(g):
    if g >= 60:
        return "ALTO"
    if g >= 40:
        return "MODERADO"
    if g >= 20:
        return "BAJO"
    return "MUY BAJO"


def nivel(g):
    clave = clave_nivel(g)
    return dict(clave=clave, etiqueta=f"Análogo {clave}")


def similitud_perfiles(sc_a, sc_b):
    """100 = mismo patrón de puntajes en las variables del índice (usa los mismos pesos)."""
    num = den = 0.0
    for c in CATS_INDICE:
        a, b = sc_a.get(c), sc_b.get(c)
        if a is None or b is None:
            continue
        num += PESOS[c] * abs(a - b)
        den += PESOS[c]
    return None if den == 0 else 100 - num / den


def etiqueta_tipo(s, destino):
    if s["tipo"] == "control":
        return "Control"
    if destino in s["destinos"]:
        return "Análogo conocido"
    return "Análogo de " + " y ".join(s["destinos"])


def calcular_escaneo(sitios, destino):
    filas = []
    for s in sitios:
        sc = puntuar(s, destino)
        filas.append(dict(s=s, sc=sc, g=puntaje_global(sc),
                          datos=sum(1 for c in CATS_INDICE if sc[c] is not None)))
    filas.sort(key=lambda f: -f["g"])
    an = [f for f in filas if f["s"]["tipo"] == "analogo" and destino in f["s"]["destinos"]]
    co = [f for f in filas if f["s"]["tipo"] == "control"]
    prom = lambda lista: sum(f["g"] for f in lista) / len(lista) if lista else None
    return dict(
        filas=filas, prom_analogos=prom(an), prom_controles=prom(co),
        n_analogos=len(an), altos_analogos=sum(1 for f in an if f["g"] >= 60),
        n_controles=len(co), bajos_controles=sum(1 for f in co if f["g"] < 40),
    )


# ============================================================== Textos

def fmt(d, k, f):
    v = d.get(k)
    return "s/d" if v is None else f.format(v)


def archivo_seguro(texto):
    return re.sub(r"[^\w\-]+", "_", texto).strip("_") or "lugar"


def generar_veredicto(sitio, destino, sc, glob, ranking):
    """Devuelve el veredicto estructurado; el HTML lo arma el frontend."""
    fuertes = sorted([(c, v) for c, v in sc.items() if v is not None and PESOS[c] > 0 and v >= 60], key=lambda x: -x[1])
    debiles = sorted([(c, v) for c, v in sc.items() if v is not None and PESOS[c] > 0 and v <= 30], key=lambda x: x[1])
    otros = [(n, v) for n, v in ranking if n != sitio["nombre"]]
    mejor = max(otros, key=lambda x: x[1]) if otros else None
    return dict(
        sitio=sitio["nombre"], destino=destino,
        fuertes=[[c, v] for c, v in fuertes[:3]],
        debiles=[[c, v] for c, v in debiles[:4]],
        supera=[n for n, v in otros if v < glob],
        mejor=dict(nombre=mejor[0], valor=mejor[1]) if mejor else None,
        sin_dato=[c for c, v in sc.items() if v is None],
        fallos=sitio.get("fallos", []),
    )


def generar_informe(sitio, destino, sc, glob):
    etiqueta = nivel(glob)["etiqueta"]
    fuertes = [c for c, v in sc.items() if v is not None and PESOS[c] > 0 and v >= 60]
    debiles = [c for c, v in sc.items() if v is not None and PESOS[c] > 0 and v <= 30]
    sin_dato = [c for c, v in sc.items() if v is None]

    t = ["Informe de compatibilidad espacial (generado automáticamente)", "=" * 64,
         f"Lugar evaluado:    {sitio['nombre']} ({sitio['lat']:.2f}, {sitio['lon']:.2f})",
         f"Destino:           {destino}",
         f"Terreno declarado: {sitio['geologia']}",
         f"Índice:            {glob:.0f}% ({etiqueta})", ""]
    if fuertes:
        t.append("Coincide en (puntaje >= 60):    " + ", ".join(fuertes))
    if debiles:
        t.append("No coincide en (puntaje <= 30): " + ", ".join(debiles))
    if sin_dato:
        t.append("Sin datos para:                 " + ", ".join(sin_dato))
    if sitio.get("fallos"):
        t.append("Fuentes sin respuesta:          " + ", ".join(sitio["fallos"]))
    t += ["", "LECTURA DEL RESULTADO"]
    if glob >= 60:
        t.append(f"La similitud ambiental con {destino} es alta según las variables del índice. "
                 "Es un candidato razonable para evaluarlo con datos de campo.")
    elif glob >= 40:
        t.append(f"La similitud ambiental con {destino} es moderada: el lugar coincide en algunas variables y no en otras. "
                 "Podría servir para pruebas que dependan solo de las variables en que coincide.")
    else:
        t.append(f"La similitud ambiental con {destino} es baja según las variables del índice. "
                 "No es un candidato prioritario con la información disponible.")
    t += ["", "LIMITACIONES",
          "- El índice mide similitud ambiental; no mide mineralogía ni química (salvo por el terreno elegido).",
          "- La gravedad y la presión terrestres no pueden replicarse y no entran en el índice.",
          "- La radiación se estima solo por altitud. Los valores de la Luna y de Marte son aproximados.",
          "- Pesos y umbrales son decisiones de diseño; este informe no es una validación científica independiente.",
          "", "Fuentes de datos: NASA POWER, SRTM (vía OpenTopoData), Open-Meteo, OpenStreetMap."]
    return "\n".join(t)


# ============================================================== Escaneo en segundo plano
# El escaneo tarda (límites de las APIs públicas), así que corre en un hilo y el frontend consulta el progreso.

ESCANEO = dict(estado="inactivo", hecho=0, total=len(CANDIDATOS), actual="", sitios=[])
ESC_LOCK = threading.Lock()


def _trabajo_escaneo():
    sitios = []
    for i, c in enumerate(CANDIDATOS):
        with ESC_LOCK:
            ESCANEO["actual"] = c["nombre"]
            ESCANEO["hecho"] = i
        try:
            s = construir_sitio(dict(nombre=c["nombre"], lat=c["lat"], lon=c["lon"]), c["geologia"])
        except Exception:
            s = dict(nombre=c["nombre"], lat=c["lat"], lon=c["lon"], geologia=c["geologia"], fallos=["todas las fuentes"])
        s["tipo"], s["destinos"] = c["tipo"], list(c["destinos"])
        sitios.append(s)
    with ESC_LOCK:
        ESCANEO.update(estado="listo", hecho=len(CANDIDATOS), actual="", sitios=sitios)


def _sitios_escaneo():
    with ESC_LOCK:
        return list(ESCANEO["sitios"]) if ESCANEO["estado"] == "listo" else []


# ============================================================== Utilidades de entrada

def _num(v):
    try:
        x = float(v)
        return None if math.isnan(x) or math.isinf(x) else x
    except (TypeError, ValueError):
        return None


def limpiar_sitio(d):
    """El cliente devuelve el sitio para evaluarlo contra otro destino: se valida antes de usarlo."""
    s = {k: _num(d.get(k)) for k in ("lat", "lon", "temp", "rango_t", "precip", "elev", "presion", "dosis", "uv", "relieve")}
    s["agua"] = d.get("agua") if isinstance(d.get("agua"), bool) else None
    s["nombre"] = str(d.get("nombre", "Lugar"))[:120]
    s["geologia"] = d.get("geologia") if d.get("geologia") in GEOLOGIAS else T_DES
    s["fallos"] = [str(x)[:80] for x in (d.get("fallos") or [])][:10]
    return s


# ============================================================== Rutas

@app.get("/")
def index():
    config = dict(
        destinos={n: {k: v for k, v in d.items() if k != "relieve_ideal"} for n, d in DESTINOS.items()},
        refs={n: dict(lat=r["lat"], lon=r["lon"]) for n, r in REFERENCIAS.items()},
        anioIni=ANIO_INI, anioFin=ANIO_FIN, nCats=len(CATS_INDICE), nCandidatos=len(CANDIDATOS),
    )
    return render_template(
        "index.html", config=config, geologias=GEOLOGIAS, geo_default=T_DES,
        destinos=DESTINOS, referencias=list(REFERENCIAS.keys()), n_candidatos=len(CANDIDATOS),
    )


@app.get("/api/buscar")
def api_buscar():
    q = request.args.get("q", "").strip()
    return jsonify(buscar_lugares(q) if q else [])


@app.post("/api/sitio")
def api_sitio():
    d = request.get_json(force=True, silent=True) or {}
    lug = d.get("lugar") or {}
    lat, lon = _num(lug.get("lat")), _num(lug.get("lon"))
    if lat is None or lon is None or abs(lat) > 90 or abs(lon) > 180:
        return jsonify(error="Coordenadas no válidas."), 400
    geologia = d.get("geologia")
    if geologia not in GEOLOGIAS:
        return jsonify(error="Terreno no válido."), 400
    return jsonify(construir_sitio(dict(nombre=str(lug.get("nombre", "Lugar"))[:120], lat=lat, lon=lon), geologia))


@app.post("/api/evaluar")
def api_evaluar():
    d = request.get_json(force=True, silent=True) or {}
    destino = d.get("destino")
    if destino not in DESTINOS:
        return jsonify(error="Destino no válido."), 400
    sitio = limpiar_sitio(d.get("sitio") or {})
    refs = get_refs()

    sc_sitio = puntuar(sitio, destino)
    glob = puntaje_global(sc_sitio)

    ranking = [(sitio["nombre"], glob)]
    sc_refs = {}
    for n, r in refs.items():
        sc_refs[n] = puntuar(r, destino)
        ranking.append((n, puntaje_global(sc_refs[n])))
    ranking.sort(key=lambda x: -x[1])

    aviso = None
    if sitio["geologia"] == T_DES and (sitio.get("precip") or 0) >= 1.5:
        aviso = (f"Elegiste terreno desértico, pero la precipitación de este lugar es {sitio['precip']:.1f} mm/día, "
                 "algo poco propio de un desierto. Revisa el terreno elegido: es la variable que más pesa en el índice.")

    # Perfiles más parecidos: referencias + análogos conocidos del escaneo (si ya se hizo)
    pool = {n: sc_refs[n] for n in refs}
    con_escaneo = False
    for s in _sitios_escaneo():
        if s["tipo"] == "analogo" and destino in s["destinos"] and s["nombre"] != sitio["nombre"]:
            pool[s["nombre"]] = puntuar(s, destino)
            con_escaneo = True
    afines = [(n, similitud_perfiles(sc_sitio, sc)) for n, sc in pool.items()]
    afines = sorted([(n, v) for n, v in afines if v is not None], key=lambda x: -x[1])[:3]

    # Tabla de datos medidos
    t = DESTINOS[destino]
    filas_def = [
        ("Temperatura media (°C)", "temp", "{:.1f}"), ("Amplitud térmica diaria (°C)", "rango_t", "{:.1f}"),
        ("Elevación (m)", "elev", "{:.0f}"), ("Presión (kPa)", "presion", "{:.3g}"),
        ("Dosis de radiación (mSv/día)", "dosis", "{:.3g}"), ("Índice UV máx.", "uv", "{:.1f}"),
        ("Precipitación (mm/día)", "precip", "{:.2f}"), ("Relieve en ~10 km (m)", "relieve", "{:.0f}"),
    ]
    si_no = {True: "Sí", False: "No", None: "s/d"}
    columnas = ["Variable", destino, sitio["nombre"]] + list(refs.keys())
    filas = [[et, fmt(t, k, f) if k in t else "—", fmt(sitio, k, f)] + [fmt(r, k, f) for r in refs.values()]
             for et, k, f in filas_def]
    filas.append(["Agua a 10 km", "Sí (polos/subsuelo)", si_no[sitio.get("agua")]] + [si_no[r.get("agua")] for r in refs.values()])
    filas.append(["Terreno", "—", sitio["geologia"]] + [r["geologia"] for r in refs.values()])

    return jsonify(
        destino=destino, sitio=sitio, cats=CATS_INDICE,
        puntajes=sc_sitio, indice=f"{glob:.0f}", global_=glob, nivel=nivel(glob),
        ranking=[dict(nombre=n, valor=v, propio=(n == sitio["nombre"])) for n, v in ranking],
        refs={n: dict(puntajes=sc_refs[n], global_=puntaje_global(sc_refs[n]), lat=refs[n]["lat"], lon=refs[n]["lon"])
              for n in refs},
        aviso=aviso,
        veredicto=generar_veredicto(sitio, destino, sc_sitio, glob, ranking),
        perfiles=dict(items=[dict(nombre=n, valor=v) for n, v in afines], con_escaneo=con_escaneo),
        tabla=dict(columnas=columnas, filas=filas),
        informe=generar_informe(sitio, destino, sc_sitio, glob),
        archivo=f"{archivo_seguro(sitio['nombre'])}_{destino}",
    )


@app.get("/api/serie")
def api_serie():
    lat, lon = _num(request.args.get("lat")), _num(request.args.get("lon"))
    if lat is None or lon is None:
        return jsonify(None), 400
    return jsonify(obtener_serie_anual(lat, lon))


@app.get("/api/cmr")
def api_cmr():
    lat, lon = _num(request.args.get("lat")), _num(request.args.get("lon"))
    if lat is None or lon is None:
        return jsonify([]), 400
    return jsonify(buscar_datasets_cmr(lat, lon))


@app.post("/api/escaneo/iniciar")
def api_escaneo_iniciar():
    with ESC_LOCK:
        if ESCANEO["estado"] != "corriendo":
            ESCANEO.update(estado="corriendo", hecho=0, actual="", sitios=[])
            threading.Thread(target=_trabajo_escaneo, daemon=True).start()
    return api_escaneo_estado()


@app.get("/api/escaneo/estado")
def api_escaneo_estado():
    with ESC_LOCK:
        return jsonify(estado=ESCANEO["estado"], hecho=ESCANEO["hecho"], total=ESCANEO["total"], actual=ESCANEO["actual"])


@app.get("/api/escaneo/resultado")
def api_escaneo_resultado():
    destino = request.args.get("destino")
    if destino not in DESTINOS:
        return jsonify(error="Destino no válido."), 400
    sitios = _sitios_escaneo()
    if not sitios:
        return jsonify(listo=False, destino=destino)
    r = calcular_escaneo(sitios, destino)
    n = len(CATS_INDICE)
    return jsonify(
        listo=True, destino=destino,
        prom_analogos=r["prom_analogos"], prom_controles=r["prom_controles"],
        n_analogos=r["n_analogos"], altos_analogos=r["altos_analogos"],
        n_controles=r["n_controles"], bajos_controles=r["bajos_controles"],
        n=len(sitios),
        filas=[dict(
            pos=i + 1, nombre=f["s"]["nombre"], lat=f["s"]["lat"], lon=f["s"]["lon"],
            tipo=etiqueta_tipo(f["s"], destino), terreno=f["s"]["geologia"],
            g=f["g"], indice=round(f["g"]), nivel=clave_nivel(f["g"]),
            datos=f"{f['datos']}/{n}", elev=fmt(f["s"], "elev", "{:.0f}"), precip=fmt(f["s"], "precip", "{:.2f}"),
        ) for i, f in enumerate(r["filas"])],
    )


@app.get("/api/base")
def api_base():
    refs = get_refs()
    g4 = lambda v: "—" if v is None else f"{v:.4g}"
    return jsonify(
        destinos=[dict(nombre=n, lat=g4(d["lat"]), lon=g4(d["lon"]), temp=g4(d["temp"]), rango_t=g4(d["rango_t"]),
                       presion=g4(d["presion"]), dosis=g4(d["dosis"]), gravedad=g4(d["gravedad"]))
                  for n, d in DESTINOS.items()],
        refs=[dict(nombre=n, lat=g4(r["lat"]), lon=g4(r["lon"]), temp=g4(r.get("temp")), rango_t=g4(r.get("rango_t")),
                   elev=g4(r.get("elev")), presion=g4(r.get("presion")), dosis=g4(r.get("dosis")),
                   precip=g4(r.get("precip")), geologia=r["geologia"], nota=r.get("nota", ""))
              for n, r in refs.items()],
        candidatos=[dict(nombre=c["nombre"], lat=c["lat"], lon=c["lon"], geologia=c["geologia"],
                         tipo="Análogo conocido" if c["tipo"] == "analogo" else "Control",
                         analogo_de=" y ".join(c["destinos"]) or "—") for c in CANDIDATOS],
    )


if __name__ == "__main__":
    # Calienta las referencias en vivo para que el primer análisis no espere.
    threading.Thread(target=get_refs, daemon=True).start()
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
