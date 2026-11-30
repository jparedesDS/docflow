"""Volcado de horas de taller: de los fichajes de SCPWIN al TXT que importa el ERP.

Hasta ahora se hacía a mano en SCPWIN (Informes de producción ▸ Personal ▸
Exportar «desglose de trabajos») y el TXT resultante (`EXPSEM.txt`) lo cargaba
el botón «Importar tiempos» del ERP en `fabrication.imp_ot`. Aquí se calcula
lo mismo leyendo directamente las tablas de SCPWIN, en solo lectura:

  · `MarcProd`  fichajes de producción: inicio/fin de cada OT y operación.
  · `Marcajes`  fichajes de presencia (reloj de entrada).
  · `Personal`, `Departam`, `Ordenes`, `Operacio`  nombres y departamento.
  · `Horarios`  (`FranjasProd`) y `DiasCale` (horario de cada día del año).

Cómo calcula SCPWIN cada línea, comprobado contra sus exportaciones de 2026
(cuadran las que no se tocaron después en SCPWIN):

  1. Cada inicio se empareja con el siguiente fin de la misma OT y operación.
  2. El tramo se corta por los huecos de presencia: si el operario ficha la
     salida a comer, sale un tramo antes y otro después.
  3. Si hay varias OT abiertas a la vez, el tiempo se reparte entre ellas
     (columna 6 = cuántas había) y los minutos sobrantes van a las primeras.
  4. Las horas netas son las que caen dentro de las franjas de producción del
     horario de ese día (descuentan el bocadillo y la comida).

Lo que NO se hace, a propósito:
  · Escribir en SCPWIN ni en el ERP. Los fichajes mal hechos se señalan con
    un arreglo propuesto y se corrigen en SCPWIN, como siempre.
  · Volver a exportar un día de un operario que ya tiene horas en el ERP:
    reimportar es lo que ha llenado `imp_ot` de duplicados. Se avisa si SCPWIN
    ha cambiado desde entonces, para revisarlo a mano.
"""

from __future__ import annotations

import logging
import os
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from core import preferences
from core.utils.paradox import ParadoxError, Tabla

logger = logging.getLogger(__name__)

PREF_DATOS = "scpwin_datos"        # carpeta Datos de SCPWIN (tablas .DB)
PREF_TIEMPOS = "scpwin_tiempos"    # carpeta Tiempos del ERP (EXPSEM.txt)
PREF_CIERRE = "scpwin_cierre"     # {"lj": "17:00", "v": "13:00"}: fin de jornada
NOMBRE_TXT = "EXPSEM.txt"
FIN_LISTA = 9999                   # marca de fin en las franjas de un horario

# Hora a la que se cierra sola la última OT del día si el operario no la
# cerró: lo que hacía a mano quien llevaba el volcado (fin de jornada de lunes
# a jueves y del viernes). Cambia con la jornada (intensiva, horas extra), por
# eso se puede ajustar en la pestaña.
CIERRE_DEFECTO = {"lj": "17:00", "v": "13:30"}

# Gravedad de cada problema: lo que bloquea hace fallar la importación del
# ERP entera; lo demás solo deja horas sin contar.
BLOQUEA, AVISO = "bloquea", "aviso"


# ── Modelo ────────────────────────────────────────────────────────────────────

@dataclass
class Fichaje:
    hora: int            # minutos desde medianoche
    segundos: int
    fin: bool            # False = inicio, True = fin
    ot: str
    op: str


@dataclass
class Tramo:
    codigo: int
    fecha: date
    ini: int
    fin: int
    simultaneas: int
    total: int           # minutos
    neto: int            # minutos dentro de las franjas de producción
    ot: str
    op: str
    nombre: str = ""


@dataclass
class Problema:
    codigo: int
    fecha: date
    tipo: str
    detalle: str
    propuesta: str
    gravedad: str = AVISO
    nombre: str = ""
    cierre: dict | None = None  # en las «Cerrada sola»: ot, op, ini, fin, motivo


@dataclass
class Resultado:
    desde: date
    hasta: date
    tramos: list[Tramo] = field(default_factory=list)
    problemas: list[Problema] = field(default_factory=list)
    automaticos: list[Problema] = field(default_factory=list)  # OT cerradas solas
    ya_en_erp: set = field(default_factory=set)          # {(codigo, fecha)}
    cambiados: list[tuple] = field(default_factory=list)  # [(codigo, nombre, fecha)]
    descarga: datetime | None = None                     # última escritura de MarcProd
    erp: bool = False                                    # se pudo consultar el ERP

    @property
    def dias_con_problemas(self) -> set:
        return {(p.codigo, p.fecha) for p in self.problemas}

    @property
    def nuevos(self) -> list[Tramo]:
        """Lo que va al TXT: ni lo que ya está en el ERP ni los días por corregir.

        Un día con un fichaje mal hecho se queda entero fuera: si se volcara a
        medias, al corregirlo ya figuraría como importado y lo que faltaba no
        llegaría nunca al ERP.
        """
        fuera = self.ya_en_erp | self.dias_con_problemas
        return [t for t in self.tramos if (t.codigo, t.fecha) not in fuera]

    @property
    def bloqueantes(self) -> list[Problema]:
        return [p for p in self.problemas if p.gravedad == BLOQUEA]


def hm(minutos: int) -> str:
    return f"{minutos // 60:02d}:{minutos % 60:02d}"


# ── Cálculo de un día (funciones puras) ───────────────────────────────────────

def emparejar(fichajes: list[Fichaje]) -> tuple[list[tuple], list[dict]]:
    """[(ot, op, ini, fin)] y las incidencias del emparejamiento de un día.

    Un fin sin su inicio no se empareja con otra OT: se señala, porque elegir
    a ciegas imputaría horas al pedido equivocado.
    """
    abiertos: dict[tuple, int] = {}
    trabajos, incidencias = [], []
    # A la misma hora exacta, primero el fin: cerrar y volver a abrir.
    for f in sorted(fichajes, key=lambda f: (f.hora, f.segundos, not f.fin)):
        k = (f.ot, f.op)
        if not f.fin:
            if k in abiertos:
                incidencias.append({"tipo": "inicio_repetido", "ot": f.ot, "op": f.op, "hora": f.hora,
                                    "desde": abiertos[k]})
            else:
                abiertos[k] = f.hora
        elif k in abiertos:
            trabajos.append((f.ot, f.op, abiertos.pop(k), f.hora))
        else:
            incidencias.append({"tipo": "fin_sin_inicio", "ot": f.ot, "op": f.op, "hora": f.hora,
                                "abiertos": sorted(abiertos)})
    for (ot, op), h in abiertos.items():
        incidencias.append({"tipo": "sin_fin", "ot": ot, "op": op, "hora": h})
    return trabajos, incidencias


def minutos(hhmm: str) -> int | None:
    try:
        h, m = str(hhmm).strip().split(":")
        v = int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return None
    return v if 0 <= v < 24 * 60 else None


def hora_cierre(fecha: date, cierre: dict | None) -> int | None:
    """Fin de jornada de ese día (lunes a jueves o viernes); fin de semana, ninguna.
    Los festivos entre semana los descarta quien llama (`DatosScpwin.festivo`)."""
    if not cierre or fecha.weekday() > 4:
        return None
    return minutos(cierre.get("v" if fecha.weekday() == 4 else "lj"))


QUEDARSE = 60      # min por encima del fin de jornada para tomar la salida del reloj
REDONDEO = 30      # la salida del reloj se redondea hacia abajo a la media hora


def salida_reloj(presencia: list[int]) -> int | None:
    """Última salida del reloj, si es de verdad.

    Las «máquinas» (operarios ficticios de los centros de mecanizado) llevan
    una presencia automática de 00:01 a 23:59 que no dice nada de la jornada.
    """
    p = sorted(presencia)
    if len(p) < 2 or len(p) % 2:
        return None
    if p[0] <= 5 or p[-1] >= 23 * 60 + 55:
        return None
    return p[-1]


def cerrar_ultima(fichajes: list[Fichaje], presencia: list[int],
                  cierre: int | None) -> tuple[list[Fichaje], list[dict]]:
    """Cierra la última OT del día si el operario no la cerró.

    Es el arreglo que se hacía a mano, contrastado con sus correcciones de
    2025-2026: el fin de jornada (`cierre`); pero si el reloj dice que se fue
    antes, o que se quedó una hora larga más (banco de horas, recuperación),
    su salida redondeada a la media hora. En festivos y fines de semana
    (`cierre` None) solo con el reloj. Solo cuando esa OT es lo último que
    fichó: si después abrió otras, a qué hora dejó la primera es cosa del
    encargado y se queda como problema.
    """
    _tr, incid = emparejar(fichajes)
    abiertas = [i for i in incid if i["tipo"] == "sin_fin"]
    if not abiertas or any(i["tipo"] != "sin_fin" for i in incid):
        return fichajes, []
    salida = salida_reloj(presencia)
    if cierre is None and salida is None:
        return fichajes, []
    nuevos, hechos = list(fichajes), []
    for inc in abiertas:
        ot, op, ini = inc["ot"], inc["op"], inc["hora"]
        if any(f.hora > ini and (f.ot, f.op) != (ot, op) for f in fichajes):
            continue
        if salida is None:
            hora, motivo = cierre, "fin de jornada"
        elif cierre is None or salida < cierre or salida - cierre >= QUEDARSE:
            hora = salida // REDONDEO * REDONDEO
            if hora <= ini:
                hora = salida
            motivo = (f"salió del reloj a las {hm(salida)}" if cierre is None or salida < cierre
                      else f"se quedó hasta las {hm(salida)} según el reloj")
        else:
            hora, motivo = cierre, "fin de jornada"
        if hora <= ini:
            continue
        nuevos.append(Fichaje(hora, 0, True, ot, op))
        hechos.append({"ot": ot, "op": op, "ini": ini, "fin": hora, "motivo": motivo})
    return nuevos, hechos


def ausencias(presencia: list[int]) -> list[tuple[int, int]]:
    """Huecos entre una salida y la siguiente entrada del reloj de presencia."""
    p = sorted(presencia)
    return [(p[i], p[i + 1]) for i in range(1, len(p) - 1, 2)]


def repartir(total: int, n: int, i: int) -> int:
    return total // n + (1 if i < total % n else 0)


def tramos_dia(trabajos: list[tuple], presencia: list[int],
               franjas: list[tuple[int, int]]) -> list[dict]:
    """Líneas de un operario en un día, como las saca SCPWIN."""
    if not trabajos:
        return []
    huecos = ausencias(presencia)
    bordes = {t for tr in trabajos for t in tr[2:]}
    cortes = sorted(bordes | {t for h in huecos for t in h})
    piezas: list[list] = []
    for a, b in zip(cortes, cortes[1:]):
        if any(x <= a and b <= y for x, y in huecos):
            continue
        abiertas = tuple(sorted((t[0], t[1]) for t in trabajos if t[2] <= a and b <= t[3]))
        if not abiertas:
            continue
        # Se une con la pieza anterior si sigue el mismo trabajo y el corte no
        # es un fichaje (un fin y un nuevo inicio son dos líneas en SCPWIN).
        if piezas and piezas[-1][1] == a and piezas[-1][2] == abiertas and a not in bordes:
            piezas[-1][1] = b
        else:
            piezas.append([a, b, abiertas])
    # Un trabajo de cero minutos (inicio y fin en el mismo minuto) también sale.
    for ot, op, a, b in trabajos:
        if a == b:
            piezas.append([a, b, ((ot, op),)])
    out = []
    for a, b, abiertas in sorted(piezas, key=lambda p: (p[0], p[1])):
        n = len(abiertas)
        neto = sum(max(0, min(b, y) - max(a, x)) for x, y in franjas)
        for i, (ot, op) in enumerate(abiertas):
            out.append({"ini": a, "fin": b, "simultaneas": n, "total": repartir(b - a, n, i),
                        "neto": repartir(neto, n, i), "ot": ot, "op": op})
    return out


def proponer_fin(hora_ini: int, presencia: list[int], franjas: list[tuple[int, int]],
                 siguiente: int | None = None) -> str:
    """Arreglo para una OT sin cerrar que no se cierra sola (ver `cerrar_ultima`)."""
    if siguiente is not None:
        return (f"después abrió otra OT a las {hm(siguiente)}: añadir el fin a la hora "
                "en que la dejó (si no se sabe, pregunta al encargado)")
    salidas = [h for h in sorted(presencia)[1::2] if h > hora_ini]
    if salidas:
        return f"añadir el fin; salió del reloj a las {hm(salidas[-1])}"
    return "añadir el fin a la hora que diga el encargado"


def problemas_dia(codigo: int, fecha: date, incidencias: list[dict], presencia: list[int],
                  franjas: list[tuple[int, int]], fichajes: list[Fichaje]) -> list[Problema]:
    out = []
    previos = sorted(f.hora for f in fichajes)
    for inc in incidencias:
        que = f"OT {inc['ot']} op. {inc['op']}"
        if inc["tipo"] == "sin_fin":
            out.append(Problema(codigo, fecha, "Falta el fin",
                                f"{que} abierta a las {hm(inc['hora'])} y nunca se cierra",
                                proponer_fin(inc["hora"], presencia, franjas,
                                             next((f.hora for f in sorted(fichajes, key=lambda f: f.hora)
                                                   if f.hora > inc["hora"] and (f.ot, f.op) != (inc["ot"], inc["op"])),
                                                  None))))
        elif inc["tipo"] == "fin_sin_inicio":
            abiertos = inc["abiertos"]
            if len(abiertos) == 1:
                ot, op = abiertos[0]
                prop = f"si era la OT {ot} op. {op} (la que tenía abierta), corregir el fin"
            else:
                antes = [h for h in previos if h < inc["hora"]]
                prop = (f"añadir el inicio, por ejemplo a las {hm(antes[-1])} (fichaje anterior)"
                        if antes else "añadir el inicio a la hora de entrada")
            out.append(Problema(codigo, fecha, "Fin sin inicio",
                                f"{que} cerrada a las {hm(inc['hora'])} sin haberla abierto", prop))
        elif inc["tipo"] == "inicio_repetido":
            out.append(Problema(codigo, fecha, "Inicio repetido",
                                f"{que} se abre otra vez a las {hm(inc['hora'])} "
                                f"(ya estaba abierta desde las {hm(inc['desde'])})",
                                "borrar el inicio que sobra"))
    return out


# ── Lectura de SCPWIN ─────────────────────────────────────────────────────────

def carpeta_datos() -> Path | None:
    v = preferences.get(PREF_DATOS)
    return Path(v) if v else None


def carpeta_tiempos() -> Path | None:
    v = preferences.get(PREF_TIEMPOS)
    return Path(v) if v else None


def _str_pascal(datos: bytes) -> list[str]:
    """`DiasCale.Dias`: un día cada 3 bytes, longitud + clave del horario."""
    out = []
    for i in range(0, len(datos) - 2, 3):
        n = min(datos[i], 2)
        out.append(datos[i + 1:i + 1 + n].decode("latin-1"))
    return out


def franjas_de(blob: bytes) -> list[tuple[int, int]]:
    """`Horarios.FranjasProd`: minutos (int32 cada 8 bytes) por pares, 9999 = fin."""
    import struct
    vals = [struct.unpack_from("<i", blob, i)[0] for i in range(0, len(blob) - 3, 8)]
    out = []
    for i in range(0, len(vals) - 1, 2):
        if vals[i] == FIN_LISTA or vals[i + 1] == FIN_LISTA:
            break
        out.append((vals[i], vals[i + 1]))
    return out


@dataclass
class DatosScpwin:
    personas: dict              # {codigo: {"nombre", "calen", "produccion"}}
    horarios: dict              # {clave: [(ini, fin)]}
    calendarios: dict           # {(calen, año): [clave por día]}
    fichajes: dict              # {(codigo, fecha): [Fichaje]}
    presencia: dict             # {(codigo, fecha): [minutos]}
    ordenes: dict               # {ot: nombre}
    operaciones: dict           # {op: nombre}
    descarga: datetime | None
    festivos: set = field(default_factory=set)      # claves de horario «Festivos»
    agenda: dict = field(default_factory=dict)      # {codigo: [(desde, hasta)]} ausencias

    def clave(self, codigo: int, fecha: date) -> str:
        calen = self.personas.get(codigo, {}).get("calen")
        dias = self.calendarios.get((calen, fecha.year), [])
        i = fecha.timetuple().tm_yday - 1
        return dias[i] if i < len(dias) else ""

    def franjas(self, codigo: int, fecha: date) -> list[tuple[int, int]]:
        return self.horarios.get(self.clave(codigo, fecha), [])

    def festivo(self, codigo: int, fecha: date) -> bool:
        """Fin de semana o festivo en el calendario del operario."""
        return fecha.weekday() > 4 or self.clave(codigo, fecha) in self.festivos

    def ausente(self, codigo: int, fecha: date) -> bool:
        """Tiene una ausencia en la agenda de SCPWIN (vacaciones, baja…)."""
        return any(a <= fecha <= b for a, b in self.agenda.get(codigo, []))


def leer(carpeta: Path, desde: date, hasta: date) -> DatosScpwin:
    """Lee de SCPWIN lo necesario para el periodo. Solo lectura."""
    t = lambda nombre: Tabla(carpeta / f"{nombre}.DB")  # noqa: E731
    deps = {r["Codigo"] for r in t("Departam").filas()
            if "PRODUC" in (r.get("Departamento") or "").upper()}
    personas = {r["Codigo"]: {"nombre": r["Nombre"] or "", "calen": r["Calen"],
                              "produccion": r["Dep"] in deps}
                for r in t("Personal").filas()}
    th = t("Horarios")
    filas_h = list(th.filas())
    horarios = {r["Clave"]: franjas_de(th.blob(r["FranjasProd"])) for r in filas_h}
    festivos = {r["Clave"] for r in filas_h if "FESTIV" in (r["Nombre"] or "").upper()}
    agenda = defaultdict(list)
    for anyo in range(desde.year, hasta.year + 1):
        if (carpeta / f"AG{anyo}.DB").exists():
            for r in t(f"AG{anyo}").filas():
                if r["Codigo"] and r["FechaDesde"]:
                    agenda[r["Codigo"]].append((r["FechaDesde"], r["FechaHasta"] or r["FechaDesde"]))
    tc = t("DiasCale")
    calendarios = {(r["Codigo"], r["Ano"]): _str_pascal(tc.blob(r["Dias"])) for r in tc.filas()
                   if r["Ano"] and desde.year <= r["Ano"] <= hasta.year}
    fichajes = defaultdict(list)
    tp = t("MarcProd")
    for r in tp.filas():
        f = r["Fecha"]
        if f and desde <= f <= hasta:
            fichajes[(r["Codigo"], f)].append(Fichaje(r["Hora"] or 0, r["Segundos"] or 0,
                                                      r["IniFin"] == 1, r["Orden"] or "",
                                                      r["Operacion"] or ""))
    presencia = defaultdict(list)
    for r in t("Marcajes").filas():
        f = r["Fecha"]
        if f and desde <= f <= hasta:
            presencia[(r["Codigo"], f)].append(r["Hora"] or 0)
    ordenes = {r["Codigo"]: r["Nombre"] or r["Codigo"] for r in t("Ordenes").filas() if r["Codigo"]}
    operaciones = {r["Codigo"]: r["Nombre"] or r["Codigo"] for r in t("Operacio").filas() if r["Codigo"]}
    descarga = datetime.fromtimestamp(os.path.getmtime(tp.path))
    return DatosScpwin(personas, horarios, calendarios, dict(fichajes), dict(presencia),
                       ordenes, operaciones, descarga, festivos, dict(agenda))


# ── ERP (solo lectura) ────────────────────────────────────────────────────────

_SQL_IMPORTADO = """
    SELECT personal_id, date_ot, start_hour, end_hour, trim(number_ot) AS ot, operations_id
    FROM fabrication.imp_ot WHERE date_ot BETWEEN %s AND %s
"""


def leer_erp(desde: date, hasta: date) -> dict | None:
    """Lo que ya hay en el ERP y lo que acepta. None si no responde."""
    from core.services import erp_common
    if not erp_common.available():
        return None
    try:
        filas = erp_common.query(_SQL_IMPORTADO, (desde, hasta))
        ops = {int(r["id"]) for r in erp_common.query("SELECT id FROM fabrication.operations")}
        pers = {int(r["code"]) for r in erp_common.query("SELECT code FROM fabrication.personal")}
    except Exception:  # noqa: BLE001
        logger.exception("SCPWIN: no se pudo consultar el ERP")
        return None
    por_dia = defaultdict(set)
    for r in filas:
        if r["personal_id"] is None or r["date_ot"] is None:
            continue
        ini, fin = r["start_hour"], r["end_hour"]
        por_dia[(int(r["personal_id"]), r["date_ot"])].add(
            (ini.hour * 60 + ini.minute if ini else None, fin.hour * 60 + fin.minute if fin else None,
             (r["ot"] or "").strip(), r["operations_id"]))
    return {"por_dia": dict(por_dia), "operaciones": ops, "personal": pers}


def ultimo_dia_erp() -> date | None:
    from core.services import erp_common
    filas = erp_common.safe_query("SELECT max(date_ot) AS d FROM fabrication.imp_ot", label="imp_ot")
    return filas[0]["d"] if filas else None


def _op_id(op: str) -> int | None:
    try:
        return int(op)
    except (TypeError, ValueError):
        return None


# ── Cálculo del periodo ───────────────────────────────────────────────────────

def calcular(datos: DatosScpwin, desde: date, hasta: date, erp: dict | None,
             cierre: dict | None = None) -> Resultado:
    """`cierre` = {"lj": "17:00", "v": "13:30"} para cerrar solas las OT que
    quedaron abiertas al final del día; None, para no tocar nada."""
    res = Resultado(desde, hasta, descarga=datos.descarga, erp=erp is not None)
    hoy = date.today()
    for (codigo, fecha), fichajes in sorted(datos.fichajes.items(), key=lambda x: (x[0][1], x[0][0])):
        if not desde <= fecha <= hasta:
            continue
        persona = datos.personas.get(codigo, {})
        if persona and not persona.get("produccion"):
            continue
        nombre = persona.get("nombre", "") or f"Código {codigo}"
        presencia = datos.presencia.get((codigo, fecha), [])
        franjas = datos.franjas(codigo, fecha)
        ausente = datos.ausente(codigo, fecha)
        cerradas = []
        if cierre and not ausente:
            fijo = None if datos.festivo(codigo, fecha) else hora_cierre(fecha, cierre)
            fichajes, cerradas = cerrar_ultima(fichajes, presencia, fijo)
        for c in cerradas:
            res.automaticos.append(Problema(
                codigo, fecha, "Cerrada sola",
                f"OT {c['ot']} op. {c['op']} abierta a las {hm(c['ini'])} sin cerrar",
                f"cerrada a las {hm(c['fin'])} ({c['motivo']}); si no fue así, corregir en SCPWIN",
                AVISO, nombre, cierre=c))
        trabajos, incid = emparejar(fichajes)
        problemas = problemas_dia(codigo, fecha, incid, presencia, franjas, fichajes)
        if ausente:
            problemas.append(Problema(codigo, fecha, "Ficha estando ausente",
                                      "tiene fichajes de OT un día con ausencia en la agenda de SCPWIN "
                                      "(vacaciones, baja…)",
                                      "comprobar el operario y la fecha; si trabajó, quitar la ausencia"))
        if fecha > hoy:
            problemas.append(Problema(codigo, fecha, "Fecha futura", "fichajes con fecha posterior a hoy",
                                      "corregir la fecha en SCPWIN", BLOQUEA))
        for ot, op in sorted({(f.ot, f.op) for f in fichajes}):
            if erp and _op_id(op) not in erp["operaciones"]:
                problemas.append(Problema(codigo, fecha, "Operación desconocida",
                                          f"OT {ot} con operación «{op}», que el ERP no tiene",
                                          "poner la operación buena (001–013)", BLOQUEA))
        if erp and codigo not in erp["personal"]:
            problemas.append(Problema(codigo, fecha, "Operario no está en el ERP",
                                      f"el código {codigo} no existe en el personal del ERP",
                                      "darlo de alta en el ERP antes de importar", BLOQUEA))
        for p in problemas:
            p.nombre = nombre
        res.problemas.extend(problemas)
        lineas = [Tramo(codigo, fecha, nombre=nombre, **t) for t in tramos_dia(trabajos, presencia, franjas)]
        res.tramos.extend(lineas)
        if erp and (codigo, fecha) in erp["por_dia"]:
            res.ya_en_erp.add((codigo, fecha))
            ahora = {(t.ini, t.fin, t.ot, _op_id(t.op)) for t in lineas}
            if ahora != erp["por_dia"][(codigo, fecha)]:
                res.cambiados.append((codigo, nombre, fecha))
    # Lo que ya está en el ERP no se vuelve a exportar: sus problemas sobran.
    res.problemas = [p for p in res.problemas if (p.codigo, p.fecha) not in res.ya_en_erp]
    res.automaticos = [p for p in res.automaticos if (p.codigo, p.fecha) not in res.ya_en_erp]
    return res


# ── TXT ───────────────────────────────────────────────────────────────────────

def linea(t: Tramo, ordenes: dict, operaciones: dict) -> str:
    """Una línea con el mismo formato que la exportación de SCPWIN."""
    return "|".join([
        f"{t.codigo:06d}", f"{t.nombre[:30]:<30}", t.fecha.strftime("%d/%m/%Y"), hm(t.ini), hm(t.fin),
        str(t.simultaneas), hm(t.total), hm(t.neto), f"{t.ot:<20}",
        f"{str(ordenes.get(t.ot, t.ot))[:25]:<25}", f"{t.op:<20}",
        f"{str(operaciones.get(t.op, t.op))[:25]:<25}", "0",
    ])


def texto(res: Resultado, datos: DatosScpwin) -> str:
    return "".join(linea(t, datos.ordenes, datos.operaciones) + "\r\n" for t in res.nuevos)


def _libre(ruta: Path) -> Path:
    if not ruta.exists():
        return ruta
    for i in range(2, 100):
        otra = ruta.with_name(f"{ruta.stem} ({i}){ruta.suffix}")
        if not otra.exists():
            return otra
    raise FileExistsError(ruta)


def guardar(res: Resultado, datos: DatosScpwin, carpeta: Path) -> dict:
    """Deja `EXPSEM.txt` para el botón del ERP y una copia en `consolida`.

    Nunca pisa un EXPSEM.txt que ya esté: sería uno pendiente de importar.
    Sin el ERP no se genera: no se podría saber qué está ya importado.
    """
    if not res.erp:
        raise ValueError("El ERP no responde: sin él no se sabe qué horas están ya importadas.")
    if not res.nuevos:
        raise ValueError("No hay horas nuevas que volcar en ese periodo.")
    contenido = texto(res, datos).encode("latin-1", "replace")
    destino = carpeta / NOMBRE_TXT
    try:
        with open(destino, "xb") as fh:
            fh.write(contenido)
    except FileExistsError:
        raise FileExistsError(
            f"Ya hay un {NOMBRE_TXT} en {carpeta} sin importar. Impórtalo en el ERP "
            "(o revísalo) antes de generar otro.") from None
    copia = None
    consolida = carpeta / "consolida"
    if consolida.is_dir():
        copia = _libre(consolida / f"consolidar {res.desde:%y%m%d} {res.hasta:%y%m%d}.txt")
        with open(copia, "xb") as fh:
            fh.write(contenido)
    return {"txt": destino, "copia": copia, "lineas": len(res.nuevos),
            "horas": sum(t.neto for t in res.nuevos) / 60}


# ── Cierres para SCPWIN ───────────────────────────────────────────────────────
# SCPWIN no deja importar un fin de OT (su importación de producción, formato
# TR-4000, mete siempre un inicio y solo admite OT de 4 cifras), así que los
# cierres se teclean allí a mano. Esta lista es la chuleta para hacerlo.

def filas_cierres(res: Resultado, datos: DatosScpwin) -> list[dict]:
    filas = []
    for p in sorted(res.automaticos, key=lambda p: (p.fecha, p.nombre)):
        c = p.cierre or {}
        filas.append({
            "Fecha": p.fecha.strftime("%d-%m-%Y"), "Código": p.codigo, "Operario": p.nombre,
            "OT": c.get("ot", ""),
            "Operación": c.get("op", ""), "Nombre operación": str(datos.operaciones.get(c.get("op"), "")),
            "Abierta a las": hm(c["ini"]) if "ini" in c else "",
            "Fichar FIN a las": hm(c["fin"]) if "fin" in c else "",
            "Por qué esa hora": c.get("motivo", ""), "Hecho en SCPWIN": "",
        })
    return filas


def exportar_cierres(res: Resultado, datos: DatosScpwin, ruta) -> int:
    """Excel con los fines de OT que hay que fichar a mano en SCPWIN."""
    import pandas as pd

    filas = filas_cierres(res, datos)
    if not filas:
        raise ValueError("No hay OT cerradas solas en este periodo.")
    pd.DataFrame(filas).to_excel(ruta, index=False, engine="openpyxl")
    return len(filas)


# ── Punto de entrada ──────────────────────────────────────────────────────────

def preparar(desde: date, hasta: date) -> tuple[Resultado, DatosScpwin]:
    """Lee SCPWIN y el ERP y calcula el volcado del periodo."""
    carpeta = carpeta_datos()
    if not carpeta or not (carpeta / "MarcProd.DB").exists():
        raise ParadoxError("Indica la carpeta Datos de SCPWIN (la que tiene MarcProd.DB).")
    datos = leer(carpeta, desde, hasta)
    erp = leer_erp(desde, hasta)
    return calcular(datos, desde, hasta, erp, cierre_configurado()), datos


def cierre_configurado() -> dict:
    guardado = preferences.get(PREF_CIERRE) or {}
    return {k: guardado.get(k) or v for k, v in CIERRE_DEFECTO.items()}


def guardar_cierre(lj: str, v: str) -> None:
    if minutos(lj) is None or minutos(v) is None:
        raise ValueError("Las horas de cierre van como hh:mm, por ejemplo 17:00.")
    preferences.set_value(PREF_CIERRE, {"lj": lj.strip(), "v": v.strip()})


def periodo_sugerido() -> tuple[date, date]:
    """Del día siguiente al último importado hasta ayer."""
    ayer = date.today() - timedelta(days=1)
    ultimo = ultimo_dia_erp()
    desde = ultimo + timedelta(days=1) if ultimo else ayer - timedelta(days=6)
    return min(desde, ayer), ayer
