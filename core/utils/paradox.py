"""Lector mínimo de tablas Paradox (.DB + .MB), solo lectura.

SCPWIN guarda sus datos en tablas Paradox (Borland Database Engine). Aquí solo
se leen: el fichero se carga entero en memoria y no se abre nunca para
escritura, así que no hay forma de estropearle la base al programa que la usa.

Formato (Paradox 7):
  · Cabecera: tamaño de registro, de cabecera y de bloque, nº de campos, tipos
    y nombres.
  · Datos: bloques encadenados (siguiente, anterior, desplazamiento del último
    registro) con los registros seguidos.
  · Números en big-endian con el bit alto invertido (así se ordenan como
    bytes); todo ceros = vacío.
  · BLOB/Memo: los últimos 10 bytes del campo apuntan al fichero .MB.
"""

from __future__ import annotations

import datetime as _dt
import struct
from pathlib import Path

_TIPOS = {1: "alpha", 2: "date", 3: "short", 4: "long", 5: "money", 6: "number", 9: "logical",
          0x0C: "memo", 0x0D: "blob", 0x0E: "memo", 0x0F: "blob", 0x10: "blob",
          0x14: "time", 0x15: "timestamp", 0x16: "long", 0x17: "bcd", 0x18: "bytes"}

ENCODING = "cp1252"


class ParadoxError(Exception):
    pass


def _num(raw: bytes, fmt: str):
    """Enteros: solo el bit de signo va invertido. Decimales: los positivos
    llevan el bit alto encendido y los negativos, todos los bits invertidos."""
    if not any(raw):
        return None
    b = bytearray(raw)
    if fmt != "d":
        b[0] ^= 0x80
        return struct.unpack(">" + fmt, bytes(b))[0]
    if b[0] & 0x80:
        b[0] &= 0x7F
        return struct.unpack(">d", bytes(b))[0]
    return struct.unpack(">d", bytes(x ^ 0xFF for x in b))[0]


def decode(tipo: str, raw: bytes):
    """Valor Python de un campo (los BLOB se devuelven en crudo, ver `blob`)."""
    if tipo == "alpha":
        return raw.split(b"\0", 1)[0].decode(ENCODING, "replace").rstrip() or None
    if tipo == "short":
        return _num(raw, "h")
    if tipo == "long":
        return _num(raw, "i")
    if tipo in ("number", "money"):
        return _num(raw, "d")
    if tipo == "date":
        v = _num(raw, "i")
        return _dt.date.fromordinal(v) if v and v > 0 else None
    if tipo == "time":
        v = _num(raw, "i")
        return None if v is None else _dt.timedelta(milliseconds=v)
    if tipo == "logical":
        return None if raw[0] == 0 else bool(raw[0] & 0x7F)
    return bytes(raw)


def blob(mb: bytes, raw: bytes) -> bytes:
    """Contenido de un campo BLOB/Memo a partir de su puntero y del fichero .MB."""
    lead = len(raw) - 10
    off, length, _mod = struct.unpack_from("<IIH", raw, lead)
    if length == 0:
        return b""
    if length <= lead:
        return bytes(raw[:length])
    idx, base = off & 0xFF, off & ~0xFF
    if idx == 0xFF:                                   # bloque propio
        return mb[base + 9: base + 9 + length]
    entrada = base + 12 + idx * 5                     # bloque compartido
    inicio = mb[entrada] * 16
    return mb[base + inicio: base + inicio + length]


class Tabla:
    """Una tabla Paradox leída de disco. `filas()` devuelve dicts por campo."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        try:
            self._b = self.path.read_bytes()
        except OSError as exc:
            raise ParadoxError(f"No se puede leer {self.path.name}: {exc}") from exc
        mb = self.path.with_suffix(".MB")
        self._mb = mb.read_bytes() if mb.exists() else b""
        self._cabecera()

    def _cabecera(self) -> None:
        b = self._b
        if len(b) < 0x78:
            raise ParadoxError(f"{self.path.name}: no es una tabla Paradox")
        self.rec_size, self.hdr_size = struct.unpack_from("<HH", b, 0)
        ftype, blk_kb = b[4], b[5]
        self.blk = blk_kb * 1024
        self.n = struct.unpack_from("<I", b, 6)[0]
        self.first = struct.unpack_from("<H", b, 0x0E)[0]
        nfields = struct.unpack_from("<H", b, 0x21)[0]
        ver = b[0x39]
        off = 0x78 if (ver >= 5 and ftype in (0, 2)) else 0x58
        tipos = [(b[off + 2 * i], b[off + 2 * i + 1]) for i in range(nfields)]
        p = off + 2 * nfields + 4 + 4 * nfields + (261 if ver >= 12 else 79)
        nombres = []
        for _ in range(nfields):
            fin = b.index(b"\0", p)
            nombres.append(b[p:fin].decode(ENCODING, "replace"))
            p = fin + 1
        self.campos = [(n, _TIPOS.get(t, "bytes"), s) for n, (t, s) in zip(nombres, tipos)]
        if sum(s for *_x, s in self.campos) != self.rec_size:
            raise ParadoxError(f"{self.path.name}: cabecera no reconocida")

    def filas(self, crudo: tuple[str, ...] = ()):
        """Registros en orden de bloque. Los campos de `crudo` salen como bytes."""
        b, n, vistos = self._b, self.first, set()
        while n and n not in vistos:
            vistos.add(n)
            base = self.hdr_size + (n - 1) * self.blk
            if base + 6 > len(b):
                break
            nxt, _prev, add = struct.unpack_from("<HHh", b, base)
            for i in range(add // self.rec_size + 1 if add >= 0 else 0):
                o = base + 6 + i * self.rec_size
                fila = {}
                for nombre, tipo, size in self.campos:
                    raw = b[o:o + size]
                    fila[nombre] = raw if nombre in crudo else decode(tipo, raw)
                    o += size
                yield fila
            n = nxt

    def blob(self, raw: bytes) -> bytes:
        return blob(self._mb, raw)
