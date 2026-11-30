# -*- coding: utf-8 -*-
"""Volcado de horas de SCPWIN al TXT del ERP: emparejar fichajes, cortar por la
presencia, repartir OT simultáneas, horas netas por franjas, qué se queda
fuera del TXT y que nunca se pisa un EXPSEM.txt pendiente.

Datos inventados (operarios 901–903, OT 999xxx).

    .venv\\Scripts\\python.exe tests\\test_volcado_scpwin.py
"""
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.services import scpwin as s  # noqa: E402
from core.utils import paradox  # noqa: E402

fallos = 0


def ok(cond, msg):
    global fallos
    if not cond:
        fallos += 1
        print("  FALLO:", str(msg).encode("cp1252", "replace").decode("cp1252"))


def m(hhmm: str) -> int:
    h, mi = hhmm.split(":")
    return int(h) * 60 + int(mi)


def F(hhmm, fin, ot, op="002", seg=0):
    return s.Fichaje(m(hhmm), seg, fin, ot, op)


GENERAL = [(m("08:00"), m("10:30")), (m("10:45"), m("13:45")), (m("14:45"), m("17:30"))]

# ── Números Paradox ───────────────────────────────────────────────────────────
ok(paradox.decode("short", bytes([0x82, 0x2B])) == 555, "short positivo (09:15 = 555)")
ok(paradox.decode("short", bytes([0x00, 0x00])) is None, "todo ceros = vacío")
ok(paradox.decode("long", bytes([0x7F, 0xFF, 0xFF, 0xFF])) == -1, "long negativo")
ok(paradox.decode("alpha", b"009328\0\0\0") == "009328", "texto hasta el nulo")
ok(s.franjas_de(b"".join(v.to_bytes(4, "little") + b"\0" * 4 for v in (480, 630, 645, 825, 9999, 0)))
   == [(480, 630), (645, 825)], "franjas hasta la marca 9999")
ok(s._str_pascal(b"\x016\x00\x0214\x019\x00") == ["6", "14", "9"], "calendario: clave por día")

# ── Emparejar ─────────────────────────────────────────────────────────────────
tr, inc = s.emparejar([F("07:38", False, "999001"), F("11:18", True, "999001")])
ok(tr == [("999001", "002", m("07:38"), m("11:18"))] and not inc, "inicio y fin de la misma OT")

tr, inc = s.emparejar([F("08:00", False, "999001"), F("09:00", True, "999002")])
ok(not tr, "un fin de otra OT no cierra la abierta")
ok({i["tipo"] for i in inc} == {"fin_sin_inicio", "sin_fin"}, inc)

tr, inc = s.emparejar([F("08:00", False, "999001"), F("09:00", False, "999001"), F("10:00", True, "999001")])
ok(tr == [("999001", "002", m("08:00"), m("10:00"))], "el inicio repetido no abre otro tramo")
ok([i["tipo"] for i in inc] == ["inicio_repetido"], inc)

tr, _ = s.emparejar([F("09:09", True, "999001", seg=24), F("09:09", False, "999001", seg=32),
                     F("08:44", False, "999001"), F("10:54", True, "999001")])
ok(len(tr) == 2, "cerrar y reabrir la misma OT son dos trabajos")

# ── Tramos de un día ──────────────────────────────────────────────────────────
t = s.tramos_dia([("999001", "002", m("07:38"), m("11:18"))], [], GENERAL)
ok(len(t) == 1 and t[0]["total"] == 220, "total 3:40")
ok(t[0]["neto"] == m("10:30") - m("08:00") + m("11:18") - m("10:45"), "neto: sin antes de 08:00 ni el bocadillo")

pres = [m("06:55"), m("13:46"), m("14:45"), m("18:03")]
t = s.tramos_dia([("999001", "002", m("12:52"), m("17:53"))], pres, GENERAL)
ok([(x["ini"], x["fin"]) for x in t] == [(m("12:52"), m("13:46")), (m("14:45"), m("17:53"))],
   "la salida a comer del reloj parte el tramo en dos")

t = s.tramos_dia([("999001", "003", m("09:53"), m("10:21")), ("999002", "003", m("09:53"), m("10:21"))],
                 [], GENERAL)
ok([(x["simultaneas"], x["total"]) for x in t] == [(2, 14), (2, 14)], "dos OT a la vez: mitad cada una")
t = s.tramos_dia([("999001", "006", m("09:41"), m("09:56")), ("999002", "006", m("09:41"), m("09:56"))],
                 [], GENERAL)
ok(sorted(x["total"] for x in t) == [7, 8] and sum(x["total"] for x in t) == 15, "el minuto impar no se pierde")

t = s.tramos_dia([("999001", "002", m("08:44"), m("09:09")), ("999001", "002", m("09:09"), m("10:54"))],
                 [], GENERAL)
ok(len(t) == 2, "un fin y un inicio en el mismo minuto siguen siendo dos líneas")
t = s.tramos_dia([("999001", "006", m("09:47"), m("09:47"))], [], GENERAL)
ok(len(t) == 1 and t[0]["total"] == 0, "un trabajo de 0 minutos también sale, como en SCPWIN")

# ── Problemas y arreglos propuestos ───────────────────────────────────────────
fich = [F("15:00", False, "999001")]
_, inc = s.emparejar(fich)
p = s.problemas_dia(901, date(2026, 3, 3), inc, [m("07:30"), m("17:02")], GENERAL, fich)
ok(p and p[0].tipo == "Falta el fin" and "17:02" in p[0].propuesta, "cita la salida del reloj")
fich = [F("08:00", False, "999001"), F("10:00", False, "999002"), F("12:00", True, "999002")]
_, inc = s.emparejar(fich)
p = s.problemas_dia(901, date(2026, 3, 3), inc, [], GENERAL, fich)
ok("10:00" in p[0].propuesta, "si abrió otra después, dice a qué hora")
fich = [F("08:00", False, "999001"), F("09:00", True, "999002")]
_, inc = s.emparejar(fich)
p = s.problemas_dia(901, date(2026, 3, 3), inc, [], GENERAL, fich)
ok(any("999001" in x.propuesta for x in p if x.tipo == "Fin sin inicio"), "propone la OT que tenía abierta")

# ── Cierre automático de la última OT del día ─────────────────────────────────
CIERRE = dict(s.CIERRE_DEFECTO)
MARTES, VIERNES, SABADO = date(2026, 3, 3), date(2026, 3, 6), date(2026, 3, 7)
ok(s.hora_cierre(MARTES, CIERRE) == m("17:00") and s.hora_cierre(VIERNES, CIERRE) == m("13:30"),
   "17:00 de lunes a jueves, 13:30 el viernes")
ok(s.hora_cierre(SABADO, CIERRE) is None, "en fin de semana no hay hora fija")

dia = [F("07:30", False, "999001"), F("11:00", True, "999001"), F("11:05", False, "999002")]
nuevos, hechos = s.cerrar_ultima(dia, [m("07:20"), m("17:40")], m("17:00"))
ok(hechos and hechos[0]["fin"] == m("17:00") and hechos[0]["ot"] == "999002",
   "sale a su hora (17:40, menos de una hora más): a las 17:00")
ok(not s.emparejar(nuevos)[1], "con el fin añadido el día queda limpio")
_, hechos = s.cerrar_ultima(dia, [m("07:20"), m("19:02")], m("17:00"))
ok(hechos[0]["fin"] == m("19:00"), "banco de horas / recuperación: a su salida, a la media hora")
_, hechos = s.cerrar_ultima(dia, [m("07:20"), m("14:33")], m("17:00"))
ok(hechos[0]["fin"] == m("14:30"), "se fue antes (intensiva): 14:33 → 14:30")
_, hechos = s.cerrar_ultima(dia, [m("07:20"), m("11:12")], m("17:00"))
ok(hechos[0]["fin"] == m("11:12"), "si redondear la deja antes del inicio, la salida exacta")
_, hechos = s.cerrar_ultima(dia, [], m("17:00"))
ok(hechos[0]["fin"] == m("17:00"), "sin reloj, a fin de jornada")
_, hechos = s.cerrar_ultima(dia, [m("00:01"), m("23:59")], m("17:00"))
ok(hechos[0]["fin"] == m("17:00"), "máquinas: su reloj de 00:01 a 23:59 no cuenta")
_, hechos = s.cerrar_ultima(dia, [m("07:00"), m("13:47")], None)
ok(hechos[0]["fin"] == m("13:30"), "sábado o festivo con reloj: a su salida")
ok(s.cerrar_ultima(dia, [], None)[1] == [], "sábado o festivo sin reloj: no se adivina")

dia = [F("08:00", False, "999001"), F("10:00", False, "999002"), F("12:00", True, "999002")]
ok(s.cerrar_ultima(dia, [], m("17:00"))[1] == [], "si después abrió otra OT, no se adivina")
dia = [F("08:00", False, "999001"), F("09:00", True, "999009")]
ok(s.cerrar_ultima(dia, [], m("17:00"))[1] == [], "con otro fallo en el día, no se toca")
dia = [F("17:30", False, "999001")]
ok(s.cerrar_ultima(dia, [], m("17:00"))[1] == [], "abierta después del cierre: se queda para revisar")


# ── Periodo completo ──────────────────────────────────────────────────────────
def datos(fichajes):
    return s.DatosScpwin(
        personas={901: {"nombre": "OPERARIO UNO", "calen": 1, "produccion": True},
                  902: {"nombre": "OPERARIO DOS", "calen": 1, "produccion": True},
                  903: {"nombre": "OFICINA", "calen": 1, "produccion": False}},
        horarios={"1": GENERAL}, calendarios={(1, 2026): ["1"] * 365}, fichajes=fichajes,
        presencia={}, ordenes={"999001": "999001"}, operaciones={"002": "002 TORNO", "077": "077 RARA"},
        descarga=None)


D1, D2 = date(2026, 3, 2), date(2026, 3, 3)
fich = {
    (901, D1): [F("08:00", False, "999001"), F("10:00", True, "999001")],      # ya en el ERP
    (901, D2): [F("08:00", False, "999001"), F("10:00", True, "999001")],      # nuevo
    (902, D2): [F("08:00", False, "999001"), F("09:00", True, "999001"),       # día con un fallo
                F("09:00", False, "999001")],
    (903, D2): [F("08:00", False, "999001"), F("10:00", True, "999001")],      # oficina: fuera
}
erp = {"por_dia": {(901, D1): {(m("08:00"), m("10:00"), "999001", 2)}}, "operaciones": set(range(1, 14)),
       "personal": {901, 902}}
dd = datos(fich)
res = s.calcular(dd, D1, D2, erp)
ok({(t.codigo, t.fecha) for t in res.nuevos} == {(901, D2)},
   f"al TXT solo lo nuevo y limpio: {[(t.codigo, t.fecha) for t in res.nuevos]}")
ok(not any(t.codigo == 903 for t in res.tramos), "solo el departamento de producción")
ok((902, D2) in res.dias_con_problemas, "el día con un fichaje abierto queda pendiente")
ok(not res.cambiados, "lo importado coincide")

erp2 = dict(erp, por_dia={(901, D1): {(m("08:00"), m("09:30"), "999001", 2)}})
ok(s.calcular(dd, D1, D2, erp2).cambiados == [(901, "OPERARIO UNO", D1)], "avisa si SCPWIN cambió tras importar")

fich_op = {(901, D2): [F("08:00", False, "999001", "077"), F("10:00", True, "999001", "077")]}
res_op = s.calcular(datos(fich_op), D2, D2, erp)
ok(res_op.bloqueantes and not res_op.nuevos, "una operación que el ERP no tiene no va al TXT")

res_c = s.calcular(dd, D1, D2, erp, CIERRE)
ok((902, D2) not in res_c.dias_con_problemas and len(res_c.automaticos) == 1,
   "con cierre automático, la OT abierta al final no deja el día fuera")
ok(any(t.codigo == 902 and t.fin == m("17:00") for t in res_c.nuevos), "y va al TXT cerrada a las 17:00")
filas_c = s.filas_cierres(res_c, dd)
ok(len(filas_c) == 1 and filas_c[0]["Código"] == 902 and filas_c[0]["OT"] == "999001"
   and filas_c[0]["Operación"] == "002" and filas_c[0]["Nombre operación"] == "002 TORNO"
   and filas_c[0]["Abierta a las"] == "09:00" and filas_c[0]["Fichar FIN a las"] == "17:00",
   f"la chuleta de cierres para SCPWIN: {filas_c}")
with tempfile.TemporaryDirectory() as tmp:
    xlsx = Path(tmp) / "cierres.xlsx"
    ok(s.exportar_cierres(res_c, dd, xlsx) == 1 and xlsx.stat().st_size > 0, "los cierres salen a Excel")
    try:
        s.exportar_cierres(res, dd, xlsx)
        ok(False, "sin cierres no hay Excel")
    except ValueError:
        pass

dd_fest = datos(fich)
dd_fest.calendarios = {(1, 2026): ["1"] * 61 + ["6"] + ["1"] * 303}   # 3 de marzo, festivo
dd_fest.festivos = {"6"}
res_f = s.calcular(dd_fest, D1, D2, erp, CIERRE)
ok(not res_f.automaticos and (902, D2) in res_f.dias_con_problemas, "festivo sin reloj: no se cierra solo")

dd_aus = datos(fich)
dd_aus.agenda = {902: [(D2, D2)]}
res_a = s.calcular(dd_aus, D1, D2, erp, CIERRE)
ok(not res_a.automaticos and any(p.tipo == "Ficha estando ausente" for p in res_a.problemas),
   "fichajes en un día de vacaciones o baja: a revisar, sin cerrar nada")

# ── Línea del TXT ─────────────────────────────────────────────────────────────
t = s.Tramo(901, date(2026, 11, 12), m("09:33"), m("10:07"), 1, 34, 34, "999193", "007", "OPERARIO PRUEBA")
linea = s.linea(t, {"999193": "999193"}, {"007": "007 PIROMETRIA"})
ok(linea == "000901|OPERARIO PRUEBA               |12/11/2026|09:33|10:07|1|00:34|00:34|999193              "
           "|999193                   |007                 |007 PIROMETRIA           |0", repr(linea))
ok(len(linea.split("|")) == 13, "13 columnas, como SCPWIN")

# ── Guardar ───────────────────────────────────────────────────────────────────
with tempfile.TemporaryDirectory() as tmp:
    carpeta = Path(tmp)
    (carpeta / "consolida").mkdir()
    info = s.guardar(res, dd, carpeta)
    txt = (carpeta / "EXPSEM.txt").read_bytes()
    ok(info["lineas"] == 1 and txt.endswith(b"\r\n"), "EXPSEM.txt con fin de línea de Windows")
    ok((carpeta / "consolida" / "consolidar 260302 260303.txt").read_bytes() == txt, "copia en consolida")
    try:
        s.guardar(res, dd, carpeta)
        ok(False, "no debe pisar un EXPSEM.txt pendiente de importar")
    except FileExistsError:
        pass
    ok((carpeta / "EXPSEM.txt").read_bytes() == txt, "el pendiente sigue intacto")
    sin_erp = s.calcular(dd, D1, D2, None)
    try:
        s.guardar(sin_erp, dd, carpeta)
        ok(False, "sin ERP no se genera")
    except ValueError:
        pass

print(f"FALLOS: {fallos}")
sys.exit(1 if fallos else 0)
