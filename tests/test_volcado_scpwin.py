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
ok(p and p[0].tipo == "Falta el fin" and "17:02" in p[0].propuesta, "cerrar a la última salida del reloj")
p = s.problemas_dia(901, date(2026, 3, 3), inc, [], GENERAL, fich)
ok("17:30" in p[0].propuesta, "sin reloj: cerrar al fin del horario")
fich = [F("08:00", False, "999001"), F("09:00", True, "999002")]
_, inc = s.emparejar(fich)
p = s.problemas_dia(901, date(2026, 3, 3), inc, [], GENERAL, fich)
ok(any("999001" in x.propuesta for x in p if x.tipo == "Fin sin inicio"), "propone la OT que tenía abierta")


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
