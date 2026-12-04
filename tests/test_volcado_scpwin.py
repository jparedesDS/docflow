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

ok(s.limpiar_reloj([7 * 3600 + 21 * 60, 13 * 3600 + 46 * 60, 14 * 3600 + 45 * 60 + 7,
                    14 * 3600 + 45 * 60 + 9, 17 * 3600 + 5 * 60]) == [m("07:21"), m("13:46"), m("14:45"), m("17:05")],
   "reloj: un toque doble (2 s) cuenta como un fichaje")
t = s.tramos_dia([("999001", "002", m("09:00"), m("17:00"))], [m("07:00"), m("16:34")], GENERAL)
ok(t[-1]["fin"] == m("16:34"), "tras la última salida del reloj no cuenta: la línea acaba a las 16:34")
t = s.tramos_dia([("999001", "002", m("07:32"), m("15:48")), ("999001", "010", m("15:48"), m("16:48"))],
                 [m("07:26"), m("13:45"), m("17:04")], GENERAL)
ok([(x["ini"], x["fin"], x["op"]) for x in t] == [(m("07:32"), m("13:45"), "002"), (m("15:48"), m("16:48"), "010")],
   f"sin entrada al volver de comer: cuenta desde el siguiente inicio de OT: {t}")
t = s.tramos_dia([("999001", "002", m("12:00"), m("16:00"))], [m("07:00"), m("13:45"), m("14:45"), m("17:00")],
                 GENERAL)
ok([(x["ini"], x["fin"]) for x in t] == [(m("12:00"), m("13:45")), (m("14:45"), m("16:00"))],
   "la comida fichada sigue partiendo el tramo")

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
ok(s.cerrar_ultima(dia, [m("00:01"), m("23:59")], m("17:00"))[1] == [],
   "máquinas (reloj generado de 00:01 a 23:59): no se cierran solas")
_, inc = s.emparejar(dia)
p = s.problemas_dia(901, MARTES, inc, [m("00:01"), m("23:59")], GENERAL, dia)
ok(p and "máquina" in p[0].propuesta, f"a la máquina se le pregunta la hora a la que paró: {p}")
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
        presencia={}, ordenes={"999001": "999001", "999002": "999002"}, operaciones={"002": "002 TORNO", "077": "077 RARA"},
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
ok(not res_f.automaticos and any(p.codigo == 902 and p.gravedad == s.TROZO for p in res_f.problemas),
   "festivo sin reloj: no se cierra solo, queda dudosa")
ok([(t.ini, t.fin) for t in res_f.nuevos if t.codigo == 902] == [(m("08:00"), m("09:00"))],
   "pero el resto de ese día sí va al TXT")

ok(s.ot_parecida("9990012", {"999001", "999050"}) == "999001", "OT con una cifra de más: propone la buena")
ok(s.ot_parecida("123456", {"999001"}) is None, "si no se parece a ninguna, no inventa")
fich_ot = {(901, D1): [F("08:00", False, "999001"), F("10:00", True, "999001")],
           (901, D2): [F("08:00", False, "9990012"), F("10:00", True, "9990012")]}
res_ot = s.calcular(datos(fich_ot), D1, D2, erp)
p = [x for x in res_ot.problemas if x.tipo == "OT que no existe"]
ok(p and "999001" in p[0].propuesta and (901, D2) in res_ot.dias_con_problemas,
   f"OT mal tecleada: no va al TXT y propone la buena: {p}")

fich_sol = {(901, D2): [F("08:00", False, "999001"), F("09:00", False, "999002"),
                        F("10:00", True, "999002"), F("12:00", True, "999001")]}
res_sol = s.calcular(datos(fich_sol), D2, D2, erp)
p = [x for x in res_sol.problemas if x.tipo == "Dos OT a la vez"]
ok(p and p[0].gravedad == s.REVISAR and "09:00" in p[0].propuesta, f"dos OT a la vez: a revisar: {p}")
ok(res_sol.nuevos and not res_sol.dias_con_problemas and not res_sol.por_corregir,
   "lo que es solo «a revisar» sí va al TXT (SCPWIN lo exporta así)")

dd_aus = datos(fich)
dd_aus.agenda = {902: [(D2, D2)]}
res_a = s.calcular(dd_aus, D1, D2, erp, CIERRE)
ok(not res_a.automaticos and any(p.tipo == "Ficha estando ausente" for p in res_a.problemas),
   "fichajes en un día de vacaciones o baja: a revisar, sin cerrar nada")

# ── Arreglos automáticos (como se hacían a mano) ──────────────────────────────
ORD = {"999001": "", "999002": "", "999347": "", "999342": "", "006981": ""}
ok(s.ot_corregida("6981", ORD) == "006981", "faltan los ceros de delante")
ok(s.ot_corregida("9993472", ORD, {"999347"}) == "999347", "una cifra de más al final")
ok(s.ot_corregida("999341", ORD, {"999347", "999342"}) is None, "si se parece a dos, no elige")
ok(s.ot_corregida("999012", ORD, {"999002"}) == "999002", "una cifra cambiada, entre las suyas")
ok(s.ot_corregida("001", ORD, set(ORD)) is None, "«001» no se parece a ninguna")


def arregla(fs, pres=(), maquina=False, **kw):
    return s.autocorregir(fs, list(pres), maquina, ORD, set(range(1, 14)), **kw)


fs, hechos = arregla([F("08:00", False, "002", "999001"), F("10:00", True, "002", "999001")])
ok([(f.ot, f.op) for f in fs] == [("999001", "002")] * 2 and "intercambiadas" in hechos[0],
   f"OT y operación intercambiadas: se les da la vuelta: {hechos}")
fs, hechos = arregla([F("08:00", False, "999001", "077"), F("10:00", True, "999001", "002")])
ok(all(f.op == "002" for f in fs), f"operación que no existe: la del fin de esa OT: {hechos}")
fs, hechos = arregla([F("08:00", False, "999001", "077"), F("10:00", True, "999001", "077")], habitual="006")
ok(all(f.op == "006" for f in fs), "y si no hay otra, la que suele fichar")
fs, hechos = arregla([F("08:00", False, "999001"), F("10:00", False, "999002"), F("12:00", True, "999002")])
ok(not s.emparejar(fs)[1] and any(f.fin and f.ot == "999001" and f.hora == m("10:00") for f in fs),
   f"abrió otra OT sin cerrar la primera: se cierra cuando abre la nueva: {hechos}")
fs, hechos = arregla([F("08:00", False, "999001", "006"), F("10:00", True, "999001", "008")])
ok(not s.emparejar(fs)[1] and all(f.op == "008" for f in fs),
   f"misma OT abierta con una operación y cerrada con otra: la del fin: {hechos}")
fs, hechos = arregla([F("08:00", False, "999001"), F("09:00", True, "999001"), F("11:00", True, "999002")])
ok(not s.emparejar(fs)[1] and any(not f.fin and f.ot == "999002" and f.hora == m("09:00") for f in fs),
   f"fin sin inicio: se abre justo después del fichaje anterior: {hechos}")
fs, hechos = arregla([F("08:00", False, "999001"), F("09:00", False, "999001"), F("10:00", True, "999001")])
ok(s.emparejar(fs)[0] == [("999001", "002", m("08:00"), m("10:00"))] and not s.emparejar(fs)[1],
   "persona: un inicio repetido se ignora")
fs, hechos = arregla([F("08:00", False, "999001"), F("09:00", False, "999001", seg=30),
                      F("10:00", True, "999001")], maquina=True)
ok([t[2:] for t in s.emparejar(fs)[0]] == [(m("08:00"), m("09:00")), (m("09:00"), m("10:00"))],
   f"máquina que vuelve a arrancar la misma OT: la anterior se cierra justo antes: {hechos}")
fs, hechos = arregla([F("01:00", True, "999002"), F("08:00", False, "999001"), F("10:00", True, "999001")],
                     pres=[m("07:30"), m("17:00")])
ok(len(fs) == 2 and not s.emparejar(fs)[1], f"un fin suelto de madrugada, antes de entrar, sobra: {hechos}")
fs, hechos = arregla([F("08:00", False, "999001"), F("10:00", True, "999001")])
ok(not hechos, "lo que está bien no se toca")

dd_t = datos({})
dd_t.presencia = {(901, D2): [m("06:55"), m("19:02")], (902, D2): [m("07:00"), m("19:05")],
                  (903, D2): [m("08:00"), m("15:00")]}
ok(s.salidas_taller(dd_t) == {D2: [m("06:57"), m("19:03")]}, "salida del taller: la mediana de producción")

# Periodo en automático: máquina, trozo dudoso y lo ya importado
MAQUINA = [m("00:01"), m("23:59")]
dd_m = datos({(904, D2): [F("09:50", False, "999001")],
              (901, D2): [F("08:00", False, "999001"), F("10:00", True, "999001"),
                          F("10:00", False, "001", "006"), F("11:00", True, "001", "006")],
              (902, D2): [F("07:30", False, "999002"), F("18:30", True, "999002")]})
dd_m.personas[904] = {"nombre": "X MAQUINA", "calen": 1, "produccion": True}
dd_m.presencia = {(904, D2): MAQUINA, (901, D2): [m("07:00"), m("19:00")], (902, D2): [m("07:10"), m("19:04")]}
erp_m = dict(erp, personal={901, 902, 904})
res_m = s.calcular(dd_m, D2, D2, erp_m, CIERRE)
maq = [p for p in res_m.automaticos if p.codigo == 904]
ok(maq and maq[0].cierre["fin"] == m("19:00") and "taller" in maq[0].cierre["motivo"],
   f"la máquina se cierra cuando se va el taller (banco de horas: 19:00): {maq}")
ok({(t.codigo, t.ot) for t in res_m.nuevos} == {(904, "999001"), (901, "999001"), (902, "999002")},
   f"la OT «001» sin arreglo se queda fuera; el resto del día va: {[(t.codigo, t.ot) for t in res_m.nuevos]}")
ok(any(p.tipo == "OT que no existe" and p.gravedad == s.TROZO for p in res_m.problemas),
   "y sale en la lista de dudosos")

erp_ya = dict(erp_m, por_dia={(901, D2): {(m("08:00"), m("10:00"), "999001", 2)}})
dd_m.fichajes[(901, D2)][2:] = [F("10:00", False, "999002", "006"), F("11:00", True, "999002", "006")]
res_ya = s.calcular(dd_m, D2, D2, erp_ya, CIERRE)
ok([(t.ini, t.ot) for t in res_ya.nuevos if t.codigo == 901] == [(m("10:00"), "999002")],
   "día ya importado: solo va el trozo que faltaba, nunca lo que ya está")
ok(all(t.codigo != 901 for t in s.calcular(dd_m, D2, D2, erp_ya).nuevos),
   "sin automático, un día importado no se toca")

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
