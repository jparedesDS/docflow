# Historia de DocFlow

Lo que ha ido entrando, por meses. Los detalles finos están en los mensajes de
los commits; aquí queda lo que cambió la forma de trabajar.

## Octubre y noviembre 2026

- **Volcado de horas al ERP** (Producción ▸ Volcado al ERP): sustituye el
  informe que se sacaba a mano en SCPWIN. Lee sus fichajes (Paradox, solo
  lectura), calcula las líneas como SCPWIN —cortes por la salida del reloj,
  OT simultáneas repartidas, horas netas por las franjas del horario— y deja
  `EXPSEM.txt` para «Importar tiempos». Señala los fichajes por corregir con
  un arreglo propuesto y deja fuera esos días y los que ya están en el ERP,
  para no duplicar horas. Contrastado con las exportaciones de 2026.
  La última OT del día que se quedó abierta se cierra sola, como se hacía a
  mano: a fin de jornada (17:00 de lunes a jueves, 13:30 el viernes,
  ajustable) o, si el reloj dice que se fue antes o se quedó una hora larga
  más (banco de horas, recuperación), a su salida redondeada a la media hora.
  Festivos solo con reloj; días de ausencia, nunca. Contra las correcciones
  manuales de 2025-2026: 73 % a la misma hora o a menos de 15 minutos.
  «Cierres para SCPWIN» los saca a Excel para ficharlos allí a mano y que
  SCPWIN y el ERP cuadren: SCPWIN no deja importar un fin de OT.
  Verificado contra todo lo importado a mano en 2026 (deshaciendo sus
  correcciones en SCPWIN): con los horarios de entonces, los días
  sin cierre automático salen idénticos (98 %), y DocFlow pide corregir justo los
  días que se corrigieron a mano. De ahí salieron cuatro reglas de SCPWIN: el reloj no
  cuenta tras la última salida, un inicio de OT cuenta como vuelta de comer,
  un doble toque del reloj es uno solo, y las máquinas no se cierran solas.
  Avisa también de OT inexistentes y de dos OT abiertas a la vez.
  En diciembre pasa a ser automático (cero intervención): DocFlow arregla en
  su cálculo, sin tocar SCPWIN, lo que se corregía a mano —OT y
  operación intercambiadas, OT mal tecleada, operación inexistente, OT
  olvidada al abrir otra, fin sin inicio, inicio repetido— y cierra las
  máquinas cuando se va el taller (mediana de la salida del reloj de
  producción). Lo dudoso que queda (unos 17 trozos en 2026) no va al TXT,
  solo ese trozo. Contra lo mandado a mano en 2026: 1.453 días idénticos
  y 268 a menos de 15 minutos con las mismas OT; +76 h sobre 9.066 (0,8 %).
- **Expediente de cliente** (fase 1, todavía sin pantalla): cuando un cliente
  retiene pagos «por la documentación», junta PO a PO lo que falta y de qué
  lado está, las facturas sin cobrar (últimos 3 años) y los avales vivos, lo
  reclamado y quién ha contestado, y escribe `Estado documentación.xlsx` con
  las 5 hojas que JP validó a mano. Lee el buzón con caché por Message-ID y
  guarda el texto que escriba JP por cliente. Todo en solo lectura.
- **Plazos** (Departamentos ▸ ⏱): del correo de la oferta a la fábrica,
  pedido a pedido. Cada paso con sus días y quién lo hizo: oferta recibida →
  contestada (comercial; la hora sale del correo si se enlaza con la oferta
  del ERP), contestada → pedido (tiempo del cliente, aparte y en gris),
  activación, y a la vez compras del material y planos a fábrica (fecha, hora
  y remitente del primer correo de `3-Fabricacion\Envíos`), hasta la 1.ª OT, el
  primer fichaje y el envío. La **cola** pone arriba los pedidos con el
  material listo que esperan planos, con un margen en horquilla (entrega −
  hoy − lo que suelen tardar los del mismo tipo desde los planos al envío).
  Sale también en Excel y en un informe web semanal por correo (Centro de
  Reportes ▸ Programados, desactivado hasta poner destinatarios). Todo en
  solo lectura.
- **Activaciones de pedidos**: los correos «ACTIVACIÓN P-26/…» de Comercial
  (al buzón compartido o al personal, una vez aunque lleguen a los dos) crean
  «Abrir pedido …» en la Agenda con la PO, la entrega, el plazo y lo que piden
  de documentación. En «Nuevo pedido» salen arriba: pulsar una rellena el
  formulario (pedido, suministro, S.REF, fechas) y localiza la carpeta de ese
  suministro. Se cierran solas al procesar el pedido o cuando su
  00 DOCUMENTACIÓN ya tiene un Planning o un VDDL de después del correo.
- **Pendiente en el ERP** (Devoluciones ▸ ⇄): cada devolución que la app
  archiva se apunta con lo que hay que poner en la línea del documento, en
  ese orden: fecha del correo, estado con su nombre del ERP y, en la primera
  devolución, el 1er envío (la fecha de la rev 0, que se guarda mientras el
  ERP aún dice «Enviado»). La revisión no se toca al recibir: la nuestra y la
  del cliente solo se enseñan. Se cruza con el ERP en solo lectura y se
  exporta a Excel. La lista de Devoluciones tiene columna **ERP** («✓ hecho»
  / «falta») por correo, y lo archivado antes del registro se recupera de las
  carpetas `dev.` y el zip de cada descarga, sin tocar nada.
- **Nuevo pedido abre también los de Almacén (PA)**: su carpeta en
  «Pedidos Almacen», sin suministro, y el VDDL numerado como el ERP
  (`PA-26-125-CAL-0001`). Y un suministro con carpeta propia (S04) se procesa
  en la suya: antes podía caer en la de S00.
- **Carpetas de devolución**: nuestra revisión ya no se lee del ERP (se rellena
  a mano y se salta revisiones) sino de lo archivado: `rev<nuestra>-<cliente>`,
  con el formato de las carpetas hermanas y en la carpeta `dev.` donde ya están
  las devoluciones anteriores. Un documento anulado (VOID) va a la revisión que
  anula. Las descargas de los portales van de una en una, aunque haya dos
  DocFlow abiertos.
- **Agenda y avisos**: los correos «Cálculos realizados» y «planos hechos» de
  Técnico crean su tarea con carpeta, revisión y notas, y se cierran solas
  cuando el seguimiento muestra el documento enviado. La sincronización con
  Documentos respeta las tareas completadas o borradas a mano.
- **Correo**: el buzón solo se lee (EXAMINE); solo Correo y Devoluciones
  marcan como leído, y Ofertas ya no escribe en los buzones de comercial. La
  lista carga en una petición (2 s → 0,2 s) y, con la clave de IA, «Análisis
  IA» resume el correo abierto.
- **IA opcional con Claude Haiku 5.5**: los párrafos de los informes y el
  análisis de Correo, en `core/services/ia.py`. Sin clave no se llama a nada.
- **Más rápido por escritorio remoto**: volver a una sección ya no vuelve a
  medir cada celda de sus tablas (Calidad 400 → 80 ms), y DocuSign y las
  subcarpetas de «Nuevo pedido» se dibujan en un solo lienzo (DocuSign
  600 → 80 ms). Las ventanas encajan a cualquier escala de Windows (125 %).
- **Limpieza**: fuera ~625 líneas de código muerto, datos inventados en las
  pruebas (nada de clientes reales en el repositorio público), y los Excel
  temporales y las copias del ERP ya no se acumulan en `data/`.

## Septiembre 2026

- **Ni un dato de la empresa en el código**: equipo, clientes, libro de pedidos,
  servidores y buzones salen del repositorio (que es público) a
  `state/organizacion.json`, y se rellenan desde **Ajustes ▸ Organización**.
  Una instalación nueva arranca en blanco y funciona igual.
- **Devoluciones sin paquete**: los transmittals «for information» de Wood no
  traen enlace de descarga, pero la devolución existe: ahora se le abre su
  carpeta `dev. <Tipo>\rev<N> AP` y el correo queda dentro, como el resto.
- **Documentos cerrados de un pedido**: botón «⤓ Comentados del cliente» en
  Pedidos (y `tools/finales_egesdoc.py` para la línea de comandos) que baja de
  eGesDoc el PDF comentado de todos los documentos en Final de un PO —los 345
  de un pedido son 345 clics—. Se puede parar y seguir: lo que ya está en la
  carpeta no se vuelve a pedir. Solo Técnicas Reunidas por ahora.
- **VPR**: el informe mensual de avance para el cliente, con los datos del ERP y
  sobre su propia plantilla de Word.
- **Portadas**: se rellena la plantilla del cliente (Word o Excel) con los datos
  de cada documento; los campos se emparejan **arrastrándolos** y el
  emparejamiento queda guardado por cliente.
- **Devoluciones de los portales, de punta a punta**: descarga automática cada
  diez minutos de eGesDoc, AYESA, SACYR, PRODOC y Document Space, y archivado de
  cada PDF en su carpeta `dev.` del pedido, con el sufijo del estado.
- **Nunca se sobrescribe un documento archivado**: se compara tamaño y CRC, y lo
  que no cabe va a la carpeta siguiente o al lado.
- **La app se organiza por departamentos** y estrena Compras, Producción,
  Calidad, Administración y Almacén, además de la trazabilidad de documentos.
- **Los datos salen del ERP** (PostgreSQL, solo lectura): documentos, equipos,
  órdenes de fabricación, compras y cabecera de pedido.
- **Interfaz**: paleta de comandos `Ctrl+K`, ayuda contextual con `F1`, Inicio
  centrado en «lo de hoy» y menú lateral con scroll.

## Julio 2026

- El pedido, la PO y el nº de documento propio se resuelven contra el ERP a
  partir del número que usa el cliente.

## Junio 2026

- **Apertura de pedidos**: carpetas, Planning con macros e índice de documentos.
- **Informes web interactivos** (semanal, mensual, ejecutivo y por pedido), con
  tablas filtrables y descarga en PDF.
- **Avisos a Teams** y subida de informes a **Nextcloud**.
- **Envíos programados** de pendientes por persona.
- Secciones de **Pedidos, Ofertas, DocuSign y Ajustes** con permisos por usuario.
- Parser del portal **AYESA**.

## Mayo 2026

- Primer arranque: **devoluciones** de los portales de correo, con notificación
  al responsable, y **devolución manual** con la misma plantilla.
- Login con iniciales y contraseña local (PBKDF2-SHA256).
- Communication Matrix y gestor de la fuente de datos.
