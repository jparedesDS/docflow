"""Pestaña «Volcado al ERP» de Producción: de los fichajes de SCPWIN a EXPSEM.txt.

Sustituye el informe que se sacaba a mano en SCPWIN. Lo que hace el usuario:

  1. Calcular el periodo (por defecto, desde el último día importado hasta ayer).
  2. Generar el TXT y pulsar «Importar tiempos» en el ERP.

DocFlow arregla solo los fichajes mal hechos, como se hacía a mano, sin tocar
SCPWIN («Arreglado solo»). Lo que no tiene un arreglo seguro («Dudosos») no va
al TXT, solo ese trozo; si alguien lo corrige en SCPWIN, entra en el volcado
siguiente (ver `core.services.scpwin`).
"""

import logging
import threading
from datetime import date, datetime
from pathlib import Path

import customtkinter as ctk
from tkinter import filedialog, messagebox

from core import preferences
from core.services import scpwin
from gui import theme
from gui.widgets import ui
from gui.widgets.table import DataTable

logger = logging.getLogger(__name__)

PROBLEMAS_COLUMNS = ["Fecha", "Operario", "Problema", "Detalle", "Arreglo propuesto"]
LINEAS_COLUMNS = ["Fecha", "Operario", "Inicio", "Fin", "OT", "Operación", "Total", "Neto"]
VER_PROBLEMAS, VER_AUTO, VER_LINEAS, VER_CAMBIADOS = (
    "Dudosos", "Arreglado solo", "Líneas a volcar", "Cambiados tras importar")


def _fecha(texto: str) -> date | None:
    try:
        return datetime.strptime(texto.strip(), "%d-%m-%Y").date()
    except ValueError:
        return None


class VolcadoPanel(ctk.CTkFrame):
    def __init__(self, master, **kwargs):
        super().__init__(master, fg_color="transparent", **kwargs)
        self._res: scpwin.Resultado | None = None
        self._datos = None
        self._ocupado = False
        self._build()
        self._sugerir_periodo()

    # ── Construcción ──────────────────────────────────────────────────────────

    def _build(self) -> None:
        rutas = ctk.CTkFrame(self, fg_color="transparent")
        rutas.pack(fill="x", pady=(theme.SPACE_2, 0))
        self.lbl_datos = self._fila_ruta(rutas, 0, "Datos de SCPWIN", scpwin.PREF_DATOS,
                                         "Carpeta Datos de SCPWIN (la que tiene MarcProd.DB)")
        self.lbl_tiempos = self._fila_ruta(rutas, 1, "Carpeta Tiempos", scpwin.PREF_TIEMPOS,
                                           "Carpeta Tiempos del ERP (donde va EXPSEM.txt)")

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", pady=(theme.SPACE_2, 0))
        ctk.CTkLabel(bar, text="Desde", font=theme.FONT_SMALL, text_color=theme.TEXT_SUB).pack(side="left")
        self.ent_desde = ctk.CTkEntry(bar, width=110, placeholder_text="dd-mm-aaaa")
        self.ent_desde.pack(side="left", padx=(theme.SPACE_1, theme.SPACE_3))
        ctk.CTkLabel(bar, text="Hasta", font=theme.FONT_SMALL, text_color=theme.TEXT_SUB).pack(side="left")
        self.ent_hasta = ctk.CTkEntry(bar, width=110, placeholder_text="dd-mm-aaaa")
        self.ent_hasta.pack(side="left", padx=(theme.SPACE_1, theme.SPACE_3))
        cierre = scpwin.cierre_configurado()
        ctk.CTkLabel(bar, text="Cierre L–J", font=theme.FONT_SMALL, text_color=theme.TEXT_SUB).pack(side="left")
        self.ent_lj = ctk.CTkEntry(bar, width=60)
        self.ent_lj.insert(0, cierre["lj"])
        self.ent_lj.pack(side="left", padx=(theme.SPACE_1, theme.SPACE_2))
        ctk.CTkLabel(bar, text="V", font=theme.FONT_SMALL, text_color=theme.TEXT_SUB).pack(side="left")
        self.ent_v = ctk.CTkEntry(bar, width=60)
        self.ent_v.insert(0, cierre["v"])
        self.ent_v.pack(side="left", padx=(theme.SPACE_1, theme.SPACE_3))
        ui.tooltip(self.ent_lj, "Fin de jornada: a esta hora se cierra sola la última OT del día si el operario "
                                "no la cerró. Si el reloj dice que se fue antes o que se quedó una hora larga "
                                "más (banco de horas), se usa su salida redondeada a la media hora.")
        self.btn_calc = ui.button(bar, "Calcular", "outline", size="sm", width=100, command=self._calcular)
        self.btn_calc.pack(side="left")
        self.btn_gen = ui.button(bar, "⤓  Generar EXPSEM.txt", "primary", size="sm", width=180,
                                 command=self._generar)
        self.btn_gen.pack(side="right")
        self.btn_gen.configure(state="disabled")
        self.btn_cierres = ui.button(bar, "⤓  Cierres para SCPWIN", "outline", size="sm", width=170,
                                     command=self._exportar_cierres)
        self.btn_cierres.pack(side="right", padx=(0, theme.SPACE_2))
        self.btn_cierres.configure(state="disabled")
        ui.tooltip(self.btn_cierres, "Excel con las OT que se han cerrado solas: operario, día, OT, "
                                     "operación y la hora del fin, para ficharlas en SCPWIN y que cuadre "
                                     "con el ERP. Después, «Calcular» otra vez.")

        self.lbl_estado = ctk.CTkLabel(self, text="", font=theme.FONT_SMALL, text_color=theme.TEXT_MUTED,
                                       anchor="w", justify="left", wraplength=900)
        self.lbl_estado.pack(fill="x", pady=(theme.SPACE_2, 0))
        self.stats = ctk.CTkFrame(self, fg_color="transparent")
        self.stats.pack(fill="x")

        self.selector = ctk.CTkSegmentedButton(self, values=[VER_PROBLEMAS, VER_AUTO, VER_LINEAS, VER_CAMBIADOS],
                                               command=lambda _v: self._llenar())
        self.selector.set(VER_PROBLEMAS)
        self.selector.pack(anchor="w", pady=(theme.SPACE_2, theme.SPACE_1))
        self.table = DataTable(self, columns=PROBLEMAS_COLUMNS)
        self.table.pack(fill="both", expand=True)
        self.table.tree.tag_configure("bloquea", foreground=theme.RED)
        self.table.tree.tag_configure("aviso", foreground=theme.AMBER)

    def _fila_ruta(self, parent, fila: int, rotulo: str, clave: str, titulo: str):
        ctk.CTkLabel(parent, text=rotulo, font=theme.FONT_SMALL, text_color=theme.TEXT_SUB,
                     width=120, anchor="w").grid(row=fila, column=0, sticky="w")
        lbl = ctk.CTkLabel(parent, text=preferences.get(clave) or "— sin indicar —",
                           font=theme.FONT_SMALL, text_color=theme.TEXT_MAIN, anchor="w")
        lbl.grid(row=fila, column=1, sticky="w", padx=theme.SPACE_2)
        ui.button(parent, "Cambiar…", "outline", size="sm", width=80, text_color=theme.TEXT_SUB,
                  command=lambda: self._elegir(clave, titulo, lbl)).grid(row=fila, column=2, sticky="w")
        return lbl

    def _elegir(self, clave: str, titulo: str, lbl) -> None:
        actual = preferences.get(clave) or ""
        elegida = filedialog.askdirectory(parent=self, title=titulo, initialdir=actual or None)
        if not elegida:
            return
        preferences.set_value(clave, str(Path(elegida)))
        lbl.configure(text=str(Path(elegida)))

    # ── Cálculo ───────────────────────────────────────────────────────────────

    def _sugerir_periodo(self) -> None:
        def worker():
            try:
                desde, hasta = scpwin.periodo_sugerido()
            except Exception:  # noqa: BLE001
                logger.exception("SCPWIN: no se pudo sugerir el periodo")
                return
            ui.en_ui(self, lambda: self._poner_periodo(desde, hasta))

        threading.Thread(target=worker, daemon=True).start()

    def _poner_periodo(self, desde: date, hasta: date) -> None:
        for ent, d in ((self.ent_desde, desde), (self.ent_hasta, hasta)):
            if not ent.get().strip():
                ent.insert(0, d.strftime("%d-%m-%Y"))

    def _estado(self, texto: str, color=None) -> None:
        self.lbl_estado.configure(text=texto, text_color=color or theme.TEXT_MUTED)

    def _calcular(self) -> None:
        if self._ocupado:
            return
        desde, hasta = _fecha(self.ent_desde.get()), _fecha(self.ent_hasta.get())
        if not desde or not hasta or desde > hasta:
            self._estado("✗  Pon las fechas como dd-mm-aaaa, la primera antes que la segunda.", theme.RED)
            return
        try:
            scpwin.guardar_cierre(self.ent_lj.get(), self.ent_v.get())
        except ValueError as exc:
            self._estado(f"✗  {exc}", theme.RED)
            return
        self._ocupado = True
        self.btn_calc.configure(state="disabled")
        self.btn_gen.configure(state="disabled")
        self.btn_cierres.configure(state="disabled")
        self._estado("⏳  Leyendo SCPWIN y el ERP…")

        def worker():
            try:
                res, datos = scpwin.preparar(desde, hasta)
                ui.en_ui(self, lambda: self._mostrar(res, datos))
            except Exception as exc:  # noqa: BLE001
                logger.exception("SCPWIN: error calculando el volcado")
                msg = str(exc)
                ui.en_ui(self, lambda: self._fallo(msg))

        threading.Thread(target=worker, daemon=True).start()

    def _fallo(self, msg: str) -> None:
        self._ocupado = False
        self.btn_calc.configure(state="normal")
        self._estado(f"✗  {msg}", theme.RED)

    def _mostrar(self, res: scpwin.Resultado, datos) -> None:
        self._ocupado = False
        self._res, self._datos = res, datos
        self.btn_calc.configure(state="normal")
        nuevos = res.nuevos
        horas = sum(t.neto for t in nuevos) / 60
        pendientes = len(res.dias_con_problemas)
        revisar = len(res.problemas) - len(res.por_corregir)
        partes = []
        if res.descarga:
            partes.append(f"Fichajes bajados de los terminales el {res.descarga:%d-%m-%Y %H:%M} "
                          "(abre SCPWIN para traer los últimos).")
        if not res.erp:
            partes.append("El ERP no responde: se puede revisar, pero no generar el TXT.")
        if res.hasta >= date.today():
            partes.append("El periodo incluye hoy: la jornada aún no ha terminado.")
        self._estado("  ".join(partes), theme.AMBER if not res.erp else theme.TEXT_MUTED)

        for w in self.stats.winfo_children():
            w.destroy()
        ui.stat_strip(self.stats, [
            (len(nuevos), "Líneas a volcar", theme.ACCENT, f"{horas:.1f} h netas".replace(".", ",")),
            (len(res.por_corregir), "Dudosos", theme.AMBER if res.por_corregir else theme.GREEN,
             ("ese trozo no va al TXT" if res.automatico else "esos días no van al TXT")
             + (f"; {pendientes} día(s) enteros fuera" if pendientes and res.automatico else "")
             + (f"; {revisar} a revisar (en azul, sí van)" if revisar else "")),
            (len(res.automaticos), "Arreglado solo", theme.BLUE, "como se hacía a mano; no hay que tocar nada"),
            (len(res.ya_en_erp), "Ya en el ERP", theme.TEXT_SUB, "días de operario, no se repiten"),
            (len(res.cambiados), "Cambiados tras importar", theme.AMBER if res.cambiados else theme.TEXT_SUB,
             "revisar a mano"),
        ], pady=(theme.SPACE_2, 0))
        self.btn_gen.configure(state="normal" if (nuevos and res.erp) else "disabled")
        self.btn_cierres.configure(state="normal" if res.automaticos else "disabled")
        self.selector.set(VER_PROBLEMAS if res.problemas else VER_LINEAS)
        self._llenar()

    def _llenar(self) -> None:
        res, ver = self._res, self.selector.get()
        cols = LINEAS_COLUMNS if ver == VER_LINEAS else PROBLEMAS_COLUMNS
        self.table.destroy()
        self.table = DataTable(self, columns=cols)
        self.table.pack(fill="both", expand=True)
        self.table.tree.tag_configure("bloquea", foreground=theme.RED)
        self.table.tree.tag_configure("aviso", foreground=theme.AMBER)
        self.table.tree.tag_configure("revisar", foreground=theme.BLUE)
        self.table.tree.tag_configure(scpwin.TROZO, foreground=theme.AMBER)
        if not res:
            return
        if ver == VER_LINEAS:
            for i, t in enumerate(res.nuevos):
                self.table.add_row(values=[t.fecha.strftime("%d-%m-%Y"), t.nombre, scpwin.hm(t.ini),
                                           scpwin.hm(t.fin), t.ot, t.op, scpwin.hm(t.total),
                                           scpwin.hm(t.neto)], iid=str(i))
        elif ver == VER_CAMBIADOS:
            for i, (_cod, nombre, fecha) in enumerate(res.cambiados):
                self.table.add_row(values=[fecha.strftime("%d-%m-%Y"), nombre, "Cambiado tras importar",
                                           "SCPWIN ya no da las mismas líneas que el ERP para ese día",
                                           "comparar con el ERP; no se vuelve a volcar solo"],
                                   iid=str(i), tags=("aviso",))
        else:
            lista = res.automaticos if ver == VER_AUTO else res.problemas
            for i, p in enumerate(sorted(lista, key=lambda p: (p.fecha, p.nombre))):
                self.table.add_row(values=[p.fecha.strftime("%d-%m-%Y"), p.nombre, p.tipo, p.detalle,
                                           p.propuesta], iid=str(i), tags=(p.gravedad,))
        self.after(60, self.table.autofit_columns)

    # ── Cierres para SCPWIN ───────────────────────────────────────────────────

    def _exportar_cierres(self) -> None:
        res, datos = self._res, self._datos
        if not res or not datos or not res.automaticos:
            return
        ruta = filedialog.asksaveasfilename(
            parent=self, title="Cierres para fichar en SCPWIN", defaultextension=".xlsx",
            initialfile=f"cierres SCPWIN {res.desde:%y%m%d} {res.hasta:%y%m%d}.xlsx",
            filetypes=[("Excel", "*.xlsx")])
        if not ruta:
            return
        try:
            n = scpwin.exportar_cierres(res, datos, ruta)
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("Cierres para SCPWIN", f"No se pudo exportar:\n{exc}", parent=self)
            return
        ui.toast(self, "Cierres para SCPWIN",
                 f"{n} fin(es) de OT para fichar en SCPWIN. Luego, «Calcular» otra vez.", kind="success")

    # ── Generar ───────────────────────────────────────────────────────────────

    def _generar(self) -> None:
        res, datos = self._res, self._datos
        carpeta = scpwin.carpeta_tiempos()
        if not res or not datos:
            return
        if not carpeta or not carpeta.is_dir():
            messagebox.showwarning("Volcado", "Indica primero la carpeta Tiempos del ERP.", parent=self)
            return
        aviso = ""
        if res.automaticos:
            aviso += (f"\n\nDocFlow ha arreglado solo {len(res.automaticos)} fichaje(s) mal hechos "
                      "(en SCPWIN siguen como estaban).")
        if res.por_corregir:
            aviso += (f"\n\n{len(res.por_corregir)} trozo(s) dudoso(s) NO van en el TXT"
                      + (f" ({len(res.dias_con_problemas)} día(s) de operario enteros)"
                         if res.dias_con_problemas else "")
                      + ". Si alguien los corrige en SCPWIN, entrarán en el volcado siguiente.")
        if not ui.confirm(self, "Generar EXPSEM.txt",
                          f"Se van a dejar {len(res.nuevos)} líneas en\n{carpeta / scpwin.NOMBRE_TXT}{aviso}"
                          "\n\n¿Seguir?"):
            return
        try:
            info = scpwin.guardar(res, datos, carpeta)
        except (FileExistsError, ValueError, OSError) as exc:
            messagebox.showerror("Volcado", str(exc), parent=self)
            return
        self.btn_gen.configure(state="disabled")
        messagebox.showinfo(
            "Volcado",
            f"{info['lineas']} líneas ({info['horas']:.1f} h netas) en\n{info['txt']}\n\n"
            "Ahora pulsa «Importar tiempos» en el ERP.", parent=self)
