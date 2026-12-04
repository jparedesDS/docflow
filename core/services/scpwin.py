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
     salida a comer, sale un tramo antes y otro después. El hueco acaba en la
     siguiente entrada del reloj o en el siguiente inicio de OT, lo que llegue
     antes; y un fichaje de reloj repetido (dos toques seguidos) cuenta uno.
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
# Lo que se enseña para revisar pero no saca el día del TXT: a veces es
# correcto (dos OT a la vez de verdad) y SCPWIN lo exporta tal cual.
REVISAR = "revisar"
# Lo que en automático no tiene arreglo seguro: ese trozo no va al TXT, el
# resto del día sí.
TROZO = "trozo"

REPETIDO_RELOJ = 60   # s: dos fichajes de reloj más juntos son un toque doble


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
    automatico: bool = False                             # con arreglos y cierres automáticos
    erp_tramos: dict = field(default_factory=dict)       # {(codigo, fecha): [(ini, fin)]} importados

    @property
    def dias_con_problemas(self) -> set:
        """Los días que no van al TXT hasta corregirlos (lo «a revisar» sí va, y de
        un día con un trozo dudoso va el resto)."""
        return {(p.codigo, p.fecha) for p in self.problemas if p.gravedad not in (REVISAR, TROZO)}

    @property
    def por_corregir(self) -> list[Problema]:
        return [p for p in self.problemas if p.gravedad != REVISAR]

    @property
    def nuevos(self) -> list[Tramo]:
        """Lo que va al TXT: ni lo que ya está en el ERP ni los días por corregir.

        Un día con un fichaje mal hecho se queda entero fuera: si se volcara a
        medias, al corregirlo ya figuraría como importado y lo que faltaba no
        llegaría nunca al ERP.
        """
        fuera = self.dias_con_problemas
        out = []
        for t in self.tramos:
            k = (t.codigo, t.fecha)
            if k in fuera:
                continue
            if k in self.ya_en_erp:
                # En automático, de un día ya importado solo va lo que no pisa nada
                # de lo que hay: el trozo dudoso que alguien ha corregido después.
                if not self.automatico or any(_pisa(t.ini, t.fin, a, b) for a, b in self.erp_tramos.get(k, [])):
                    continue
            out.append(t)
        return out

    @property
    def bloqueantes(self) -> list[Problema]:
        return [p for p in self.problemas if p.gravedad == BLOQUEA]


def _pisa(a1: int, b1: int, a2, b2) -> bool:
    """¿Se tocan los dos tramos (también si uno es de cero minutos dentro del otro)?"""
    if a2 is None or b2 is None:
        return True
    if (a1, b1) == (a2, b2):
        return True
    if a1 == b1:
        return a2 < a1 < b2
    if a2 == b2:
        return a1 < a2 < b1
    return min(b1, b2) > max(a1, a2)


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


DIAS_RECIENTES = 120   # días hacia atrás para saber qué OT y operación suele fichar cada uno
QUEDARSE = 60      # min por encima del fin de jornada para tomar la salida del reloj
REDONDEO = 30      # la salida del reloj se redondea hacia abajo a la media hora


def es_maquina(presencia: list[int]) -> bool:
    """Las «máquinas» (operarios ficticios de los centros de mecanizado) llevan
    una presencia generada de 00:01 a 23:59 que no dice nada de la jornada."""
    return bool(presencia) and (min(presencia) <= 5 or max(presencia) >= 23 * 60 + 55)


def salida_reloj(presencia: list[int]) -> int | None:
    """Última salida del reloj, si es de verdad (no la de una máquina)."""
    p = sorted(presencia)
    if len(p) < 2 or len(p) % 2 or es_maquina(p):
        return None
    return p[-1]


def cerrar_ultima(fichajes: list[Fichaje], presencia: list[int],
                  cierre: int | None, maquina: bool = False) -> tuple[list[Fichaje], list[dict]]:
    """Cierra la última OT del día si el operario no la cerró.

    Es el arreglo que se hacía a mano, contrastado con sus correcciones de
    2025-2026: el fin de jornada (`cierre`); pero si el reloj dice que se fue
    antes, o que se quedó una hora larga más (banco de horas, recuperación),
    su salida redondeada a la media hora. En festivos y fines de semana
    (`cierre` None) solo con el reloj. Solo cuando esa OT es lo último que
    fichó: si después abrió otras, a qué hora dejó la primera es cosa del
    encargado y se queda como problema.

    Las máquinas no tienen reloj de verdad: con `maquina`, `presencia` es la
    entrada y la salida habituales del taller ese día (`salidas_taller`), que
    es como se cerraban a mano (17:00, 14:30 en intensiva, 19:00 con banco de
    horas…). Su horario ya descuenta el bocadillo y la comida.
    """
    _tr, incid = emparejar(fichajes)
    abiertas = [i for i in incid if i["tipo"] == "sin_fin"]
    if not abiertas or any(i["tipo"] != "sin_fin" for i in incid) or es_maquina(presencia):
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
        if hora <= ini and salida is not None and salida > ini:
            hora = salida     # la abrió pasado el fin de jornada: hasta que se fue
            motivo = f"la abrió después del fin de jornada; salió a las {hm(salida)}"
        if maquina and salida is not None:
            motivo = f"máquina: cuando se fue el taller (salida habitual del reloj, {hm(salida)})"
        if hora <= ini:
            continue
        nuevos.append(Fichaje(hora, 0, True, ot, op))
        hechos.append({"ot": ot, "op": op, "ini": ini, "fin": hora, "motivo": motivo})
    return nuevos, hechos


def ausencias(presencia: list[int], inicios=()) -> list[tuple[int, int]]:
    """Huecos entre una salida del reloj y la vuelta.

    La vuelta es la siguiente entrada o, si llega antes, el siguiente inicio de
    OT: así lo cuenta SCPWIN (quien abre una OT está trabajando aunque no haya
    fichado la entrada al volver de comer).
    """
    p = sorted(presencia)
    out = []
    for i in range(1, len(p) - 1, 2):
        vuelta = min([p[i + 1]] + [h for h in inicios if h > p[i]])
        out.append((p[i], vuelta))
    # Tras la última salida tampoco cuenta (salvo que abra otra OT): un fin de
    # OT puesto a las 17:00 a quien se fue a las 16:34 da una línea hasta 16:34.
    if p and len(p) % 2 == 0:
        out.append((p[-1], min([24 * 60] + [h for h in inicios if h > p[-1]])))
    return out


def limpiar_reloj(segundos: list[int]) -> list[int]:
    """Minutos del reloj sin los toques dobles (a menos de `REPETIDO_RELOJ` s)."""
    out = []
    for x in sorted(segundos):
        if out and x - out[-1] < REPETIDO_RELOJ:
            continue
        out.append(x)
    return [x // 60 for x in out]


def repartir(total: int, n: int, i: int) -> int:
    return total // n + (1 if i < total % n else 0)


def tramos_dia(trabajos: list[tuple], presencia: list[int],
               franjas: list[tuple[int, int]]) -> list[dict]:
    """Líneas de un operario en un día, como las saca SCPWIN."""
    if not trabajos:
        return []
    huecos = ausencias(presencia, sorted({t[2] for t in trabajos}))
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
    if es_maquina(presencia):
        return "es una máquina: añadir el fin a la hora a la que paró (pregunta a su operario)"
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


def solapes(trabajos: list[tuple]) -> list[tuple[tuple, tuple]]:
    """Pares de trabajos (ot, op, ini, fin) distintos abiertos a la vez algún minuto."""
    out = []
    ts = sorted(trabajos, key=lambda t: (t[2], t[3]))
    for i, a in enumerate(ts):
        for b in ts[i + 1:]:
            if b[2] >= a[3]:
                break
            if (a[0], a[1]) != (b[0], b[1]) and min(a[3], b[3]) > max(a[2], b[2]):
                out.append((a, b))
    return out


def _distancia_1(a: str, b: str) -> bool:
    """¿Se pasa de una a otra cambiando, quitando o poniendo una sola cifra?"""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    corta, larga = sorted((a, b), key=len)
    return any(larga[:i] + larga[i + 1:] == corta for i in range(len(larga)))


def ot_parecida(ot: str, validas) -> str | None:
    """La OT buena que seguramente quiso fichar (una cifra de diferencia), si es única."""
    cand = sorted(v for v in validas if _distancia_1(ot, v))
    return cand[0] if len(cand) == 1 else None


def ot_corregida(ot: str, ordenes, *grupos) -> str | None:
    """La OT que existe y que seguramente quiso fichar, si no hay duda.

    Ceros que faltan («6981» → 006981), una cifra de más al final o al
    principio («0083472» → 008347) o una cifra cambiada, quitada o puesta: en
    este último caso se busca entre las OT que ya ha fichado él y, si no, entre
    las que se fichan estos días, y solo si sale una.
    """
    ot = (ot or "").strip()
    if not ot.isdigit():
        return None
    if 4 <= len(ot) < 6 and ot.zfill(6) in ordenes:
        return ot.zfill(6)
    for grupo in grupos:
        if len(ot) == 7:
            cortas = {x for x in (ot[:6], ot[1:]) if x in ordenes and x in grupo}
            if len(cortas) == 1:
                return cortas.pop()
        buena = ot_parecida(ot, [v for v in grupo if v in ordenes])
        if buena:
            return buena
    return None


def _orden(fs: list[Fichaje]) -> list[Fichaje]:
    return sorted(fs, key=lambda f: (f.hora, f.segundos, not f.fin))


def _pendientes(fs: list[Fichaje]) -> list[dict]:
    """Incidencias que se pueden arreglar con lo que fichó después (no la última OT
    abierta del día: esa la cierra `cerrar_ultima`)."""
    orden = _orden(fs)
    out = []
    for i in emparejar(fs)[1]:
        if i["tipo"] == "sin_fin":
            sg = max(f.segundos for f in fs if not f.fin and (f.ot, f.op) == (i["ot"], i["op"])
                     and f.hora == i["hora"])
            sig = [f for f in orden if (f.hora, f.segundos) > (i["hora"], sg)
                   and (f.ot, f.op) != (i["ot"], i["op"])]
            if not sig:
                continue
            i["sig"] = sig[0]
        out.append(i)
    return out


def _arreglo(fs: list[Fichaje], i: dict, presencia: list[int], maquina: bool,
             op_en_fin: bool = False) -> str | None:
    """Aplica en `fs` el arreglo de una incidencia, como se hacía a mano. Devuelve
    qué se ha hecho, o None si no hay arreglo seguro."""
    que = f"OT {i['ot']} op. {i['op']}"
    if i["tipo"] == "inicio_repetido":
        x = next(f for f in fs if not f.fin and (f.ot, f.op) == (i["ot"], i["op"]) and f.hora == i["hora"])
        if maquina:
            # la máquina vuelve a arrancar la misma OT: la anterior paró antes
            fs.append(Fichaje(x.hora, x.segundos - 1, True, x.ot, x.op))
            return f"{que} vuelve a arrancar a las {hm(x.hora)}: se cierra la anterior justo antes"
        fs.remove(x)
        return f"{que} se abre otra vez a las {hm(x.hora)} sin cerrarla: se ignora ese inicio"
    if i["tipo"] == "fin_sin_inicio":
        fin = next(f for f in fs if f.fin and (f.ot, f.op) == (i["ot"], i["op"]) and f.hora == i["hora"])
        misma = [k for k in i["abiertos"] if k[0] == i["ot"]]
        parecida = [k for k in i["abiertos"] if _distancia_1(k[0], i["ot"])]
        if not misma and len(i["abiertos"]) == 1 and parecida:
            # abrió la 009151 y cerró la 009159: es la misma, mal tecleada en el fin
            fin.ot, fin.op = parecida[0]
            return (f"abrió la OT {parecida[0][0]} y cerró la {i['ot']} (una cifra de diferencia): "
                    f"se toma la {parecida[0][0]}")
        if misma:
            ini = max((f for f in fs if not f.fin and (f.ot, f.op) == misma[0] and f.hora <= fin.hora),
                      key=lambda f: (f.hora, f.segundos), default=None)
            if ini is None:
                return None
            if op_en_fin:
                fin.op = misma[0][1]
                return (f"OT {i['ot']}: abierta con op. {misma[0][1]} y cerrada con op. {i['op']}: "
                        f"se cierra con la {misma[0][1]}")
            ini.op = i["op"]
            return (f"OT {i['ot']}: abierta con op. {misma[0][1]} y cerrada con op. {i['op']}: "
                    f"se toma la {i['op']}")
        antes = [f for f in _orden(fs) if (f.hora, f.segundos) < (fin.hora, fin.segundos)]
        if antes:
            h, sg = antes[-1].hora, antes[-1].segundos + 1
            por = "justo después del fichaje anterior"
        elif presencia and min(presencia) < fin.hora:
            h, sg, por = min(presencia), 0, ("cuando entró el taller" if maquina else "a la entrada del reloj")
        else:
            return None
        if h == fin.hora:
            sg = min(sg, fin.segundos - 1)
        fs.append(Fichaje(h, sg, False, i["ot"], i["op"]))
        return f"{que} cerrada a las {hm(fin.hora)} sin abrirla: se abre a las {hm(h)} ({por})"
    g = i["sig"]   # sin_fin y después fichó otra cosa: se le olvidó cerrarla
    fs.append(Fichaje(g.hora, g.segundos, True, i["ot"], i["op"]))
    return (f"{que} abierta a las {hm(i['hora'])} sin cerrar; a las {hm(g.hora)} fichó "
            f"la OT {g.ot}: se cierra entonces")


def autocorregir(fichajes: list[Fichaje], presencia: list[int], maquina: bool, ordenes,
                 ops_ok=None, propias=(), recientes=(), habitual: str | None = None
                 ) -> tuple[list[Fichaje], list[str]]:
    """Arregla los fichajes mal hechos de un operario en un día, como lo hacía
    quien llevaba el volcado (contrastado con sus correcciones de 2026). No
    toca SCPWIN: es una copia para el cálculo. Lo que no tiene un arreglo seguro
    se queda como está y sale como problema.

    `ops_ok`: operaciones que acepta el ERP (ids); `propias`/`recientes`: OT
    que ha fichado él / que se fichan estos días; `habitual`: su operación más
    frecuente.
    """
    fs = [Fichaje(f.hora, f.segundos, f.fin, f.ot, f.op) for f in fichajes]
    hechos: list[str] = []

    def apunta(txt):
        if txt not in hechos:
            hechos.append(txt)

    if ordenes:
        for f in fs:
            if f.ot in ordenes:
                continue
            if f.op in ordenes:
                # lo más común: la OT tecleada en la operación y la operación en la OT
                vieja = f.ot.strip()
                f.ot, f.op = f.op, (vieja.zfill(3)[-3:] if vieja.isdigit() else "")
                apunta(f"OT y operación intercambiadas («{vieja or '—'}» y «{f.ot}»): OT {f.ot}"
                       + (f" op. {f.op}" if f.op else ""))
                continue
            buena = ot_corregida(f.ot, ordenes, propias, recientes)
            if buena:
                apunta(f"OT «{f.ot}», que no existe: se toma la {buena}")
                f.ot = buena
    if ops_ok:
        for f in fs:
            if _op_id(f.op) in ops_ok:
                continue
            nueva = next((g.op for g in fs if g.ot == f.ot and _op_id(g.op) in ops_ok), None) or habitual
            if nueva and _op_id(nueva) in ops_ok:
                apunta(f"OT {f.ot} con operación «{f.op or '—'}», que no existe: se toma la {nueva}")
                f.op = nueva
    orden = _orden(fs)
    if (len(orden) > 1 and orden[0].fin and presencia and not maquina
            and orden[0].hora < min(presencia) - 30):
        fs.remove(orden[0])
        apunta(f"fin suelto de la OT {orden[0].ot} a las {hm(orden[0].hora)}, antes de entrar: se ignora")
    saltar = set()
    for _ in range(4 * len(fs) + 10):
        pend = [i for i in _pendientes(fs) if (i["tipo"], i["ot"], i["op"], i["hora"]) not in saltar]
        if not pend:
            break
        i, antes = pend[0], len(_pendientes(fs))
        arreglado = False
        # Con la misma OT y otra operación, mejor ponerle al inicio la del fin;
        # si así no queda bien, al fin la del inicio.
        for op_en_fin in ((False, True) if i["tipo"] == "fin_sin_inicio" else (False,)):
            prueba = [Fichaje(f.hora, f.segundos, f.fin, f.ot, f.op) for f in fs]
            hecho = _arreglo(prueba, dict(i), presencia, maquina, op_en_fin)
            # solo si deja el día mejor: un arreglo no debe abrir otro problema
            if hecho and len(_pendientes(prueba)) < antes:
                fs, arreglado = prueba, True
                apunta(hecho)
                break
        if not arreglado:
            saltar.add((i["tipo"], i["ot"], i["op"], i["hora"]))
    return fs, hechos


def salidas_taller(datos: "DatosScpwin") -> dict:
    """{fecha: [entrada, salida]} habituales del personal de producción según el
    reloj (la mediana): a esa hora se cierran las máquinas que quedan abiertas."""
    import statistics
    ent, sal = defaultdict(list), defaultdict(list)
    for (cod, f), pres in datos.presencia.items():
        if (datos.personas.get(cod, {}).get("produccion") and len(pres) >= 2
                and len(pres) % 2 == 0 and not es_maquina(pres)):
            ent[f].append(min(pres))
            sal[f].append(max(pres))
    return {f: [int(statistics.median(ent[f])), int(statistics.median(sal[f]))] for f in sal}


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
    # Para adivinar una OT o una operación mal tecleadas: lo fichado los últimos meses.
    recientes: dict = field(default_factory=dict)   # {codigo: {ot}} OT buenas que ha fichado
    habitual: dict = field(default_factory=dict)    # {codigo: op} su operación más frecuente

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
    ots_de, ops_de = defaultdict(set), defaultdict(lambda: defaultdict(int))
    antes = desde - timedelta(days=DIAS_RECIENTES)
    tp = t("MarcProd")
    for r in tp.filas():
        f = r["Fecha"]
        if not f or not antes <= f <= hasta:
            continue
        ots_de[r["Codigo"]].add(r["Orden"] or "")
        ops_de[r["Codigo"]][r["Operacion"] or ""] += 1
        if desde <= f:
            fichajes[(r["Codigo"], f)].append(Fichaje(r["Hora"] or 0, r["Segundos"] or 0,
                                                      r["IniFin"] == 1, r["Orden"] or "",
                                                      r["Operacion"] or ""))
    reloj = defaultdict(list)
    for r in t("Marcajes").filas():
        f = r["Fecha"]
        if f and desde <= f <= hasta:
            reloj[(r["Codigo"], f)].append((r["Hora"] or 0) * 60 + (r["Segundos"] or 0))
    presencia = {k: limpiar_reloj(v) for k, v in reloj.items()}
    ordenes = {r["Codigo"]: r["Nombre"] or r["Codigo"] for r in t("Ordenes").filas() if r["Codigo"]}
    operaciones = {r["Codigo"]: r["Nombre"] or r["Codigo"] for r in t("Operacio").filas() if r["Codigo"]}
    descarga = datetime.fromtimestamp(os.path.getmtime(tp.path))
    recientes = {c: {ot for ot in v if ot in ordenes} for c, v in ots_de.items()}
    habitual = {c: max((op for op in v if op in operaciones), key=v.get, default=None)
                for c, v in ops_de.items()}
    return DatosScpwin(personas, horarios, calendarios, dict(fichajes), dict(presencia),
                       ordenes, operaciones, descarga, festivos, dict(agenda), recientes, habitual)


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
    """Calcula las líneas del periodo.

    Con `cierre` ({"lj": "17:00", "v": "13:30"}) va en automático, como lo
    hacía a mano quien llevaba el volcado: arregla los fichajes mal hechos
    (`autocorregir`), cierra la última OT abierta del día (`cerrar_ultima`) y
    lo que aun así queda dudoso no va al TXT, pero solo ese trozo: el resto
    del día sí va. Sin `cierre` no se toca nada y un día con un fichaje mal
    hecho se queda entero fuera hasta corregirlo en SCPWIN.
    """
    auto = cierre is not None
    res = Resultado(desde, hasta, descarga=datos.descarga, erp=erp is not None, automatico=auto)
    hoy = date.today()
    ops_ok = erp["operaciones"] if erp else None
    # OT que se fichan estos días: de ahí sale la que quiso teclear.
    del_periodo = {f.ot for fs in datos.fichajes.values() for f in fs if f.ot in datos.ordenes}
    validas_de = defaultdict(set)
    for (cod, _f), fs in datos.fichajes.items():
        validas_de[cod].update(f.ot for f in fs if f.ot in datos.ordenes)
    for cod, ots in datos.recientes.items():
        validas_de[cod].update(ots)
    taller = salidas_taller(datos) if auto else {}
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
        maquina = es_maquina(presencia)
        problemas: list[Problema] = []
        if auto:
            # a una máquina le vale como reloj la entrada y la salida del taller
            reloj = taller.get(fecha, []) if maquina else presencia
            fichajes, arreglos = autocorregir(
                fichajes, reloj, maquina, datos.ordenes, ops_ok, validas_de[codigo], del_periodo,
                datos.habitual.get(codigo))
            for a in arreglos:
                res.automaticos.append(Problema(codigo, fecha, "Corregido solo", a,
                                                "si no fue así, corregir en SCPWIN", AVISO, nombre))
            if not ausente:
                fijo = None if datos.festivo(codigo, fecha) else hora_cierre(fecha, cierre)
                fichajes, cerradas = cerrar_ultima(fichajes, reloj, fijo, maquina)
                for c in cerradas:
                    res.automaticos.append(Problema(
                        codigo, fecha, "Cerrada sola",
                        f"OT {c['ot']} op. {c['op']} abierta a las {hm(c['ini'])} sin cerrar",
                        f"cerrada a las {hm(c['fin'])} ({c['motivo']}); si no fue así, corregir en SCPWIN",
                        AVISO, nombre, cierre=c))
        trabajos, incid = emparejar(fichajes)
        # Lo que queda mal: en automático solo se deja fuera ese trozo. Un inicio o
        # un fin sin pareja ya no da línea; un inicio repetido deja dudosa la que
        # lo contiene, y una OT o una operación que no existen, las suyas.
        dudosos = set()
        repetidos = [(i["ot"], i["op"], i["hora"]) for i in incid if i["tipo"] == "inicio_repetido"]
        grav = TROZO if auto else AVISO
        for p in problemas_dia(codigo, fecha, incid, presencia, franjas, fichajes):
            p.gravedad = grav
            problemas.append(p)
        if datos.ordenes:
            for ot in sorted({f.ot for f in fichajes if f.ot not in datos.ordenes}):
                buena = ot_parecida(ot, validas_de[codigo])
                dudosos |= {(f.ot, f.op) for f in fichajes if f.ot == ot}
                problemas.append(Problema(
                    codigo, fecha, "OT que no existe",
                    f"fichó la OT «{ot}», que no está en las órdenes de SCPWIN (número mal tecleado)",
                    f"¿era la {buena}? Corregir el número de OT en SCPWIN" if buena
                    else "corregir el número de OT en SCPWIN (o borrar el fichaje si sobra)", grav))
        for a, b in solapes(trabajos):
            problemas.append(Problema(
                codigo, fecha, "Dos OT a la vez",
                f"OT {a[0]} op. {a[1]} ({hm(a[2])}–{hm(a[3])}) y OT {b[0]} op. {b[1]} "
                f"({hm(b[2])}–{hm(b[3])}) abiertas a la vez: el tiempo se reparte entre las dos",
                f"si no fue así, cerrar la primera a las {hm(b[2])}, cuando abrió la segunda; "
                "si trabajó en las dos a la vez, se deja (va al TXT igual)", REVISAR))
        if ausente:
            problemas.append(Problema(codigo, fecha, "Ficha estando ausente",
                                      "tiene fichajes de OT un día con ausencia en la agenda de SCPWIN "
                                      "(vacaciones, baja…)",
                                      "comprobar el operario y la fecha; si trabajó, quitar la ausencia",
                                      REVISAR if auto else AVISO))
        if fecha > hoy:
            problemas.append(Problema(codigo, fecha, "Fecha futura", "fichajes con fecha posterior a hoy",
                                      "corregir la fecha en SCPWIN", BLOQUEA))
        for ot, op in sorted({(f.ot, f.op) for f in fichajes}):
            if erp and _op_id(op) not in erp["operaciones"]:
                dudosos.add((ot, op))
                problemas.append(Problema(codigo, fecha, "Operación desconocida",
                                          f"OT {ot} con operación «{op}», que el ERP no tiene",
                                          "poner la operación buena (001–013)", TROZO if auto else BLOQUEA))
        if erp and codigo not in erp["personal"]:
            problemas.append(Problema(codigo, fecha, "Operario no está en el ERP",
                                      f"el código {codigo} no existe en el personal del ERP",
                                      "darlo de alta en el ERP antes de importar", BLOQUEA))
        for p in problemas:
            p.nombre = nombre
        res.problemas.extend(problemas)
        if auto:
            trabajos = [t for t in trabajos if (t[0], t[1]) not in dudosos
                        and not any((t[0], t[1]) == (o, p) and t[2] <= h <= t[3] for o, p, h in repetidos)]
        lineas = [Tramo(codigo, fecha, nombre=nombre, **t) for t in tramos_dia(trabajos, presencia, franjas)]
        res.tramos.extend(lineas)
        if erp and (codigo, fecha) in erp["por_dia"]:
            res.ya_en_erp.add((codigo, fecha))
            importado = erp["por_dia"][(codigo, fecha)]
            res.erp_tramos[(codigo, fecha)] = [(a, b) for a, b, _ot, _op in importado]
            ahora = {(t.ini, t.fin, t.ot, _op_id(t.op)) for t in lineas}
            if not importado <= ahora:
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
    for p in sorted((p for p in res.automaticos if p.cierre), key=lambda p: (p.fecha, p.nombre)):
        c = p.cierre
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
