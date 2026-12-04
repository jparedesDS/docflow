"""Ayuda contextual por sección — «?» en la cabecera y tecla F1.

Cada entrada explica, en lenguaje llano y en tres bloques, lo que un usuario
nuevo necesita para usar la sección sin leer ningún manual:
  · qué es (una frase)
  · cómo se usa (3-4 pasos)
  · atajos y trucos
"""

from __future__ import annotations

import customtkinter as ctk

from gui import theme

HELP: dict[str, dict] = {
    "home": {
        "titulo": "Inicio",
        "que": "Tu panel del día: los tres números que importan, qué hacer ahora y accesos directos.",
        "pasos": [
            "«Hoy»: urgente (críticos +15 días), por responder (devoluciones) y pendientes. Clic en una tarjeta abre Documentos ya filtrado.",
            "«Qué hacer ahora»: cada línea es una acción concreta con su botón (Reclamar, Ver, Agenda…).",
            "«Accesos rápidos»: pulsa cualquier tarjeta para ir a esa sección. Los números se actualizan solos."
        ],
        "atajos": ["Ctrl+K · buscar un pedido, documento o sección"],
    },
    "documentos": {
        "titulo": "Documentos",
        "que": "Todos los documentos de todos los pedidos, con su estado actual frente al cliente.",
        "pasos": [
            "Escribe en «Buscar» un Nº de documento, título o cliente.",
            "Escribe un tag (1234-FE-0567, da igual con espacios o sin guiones) y sale su ficha: "
            "de qué pedido es y en qué documentos aparece, con la página y un botón para abrir "
            "el PDF. La primera vez lee los PDF enviados del pedido y tarda un poco; después es "
            "inmediato. Los PDF que son imagen no se pueden leer.",
            "Pulsa una tarjeta de arriba (Aprobados, Devoluciones, Críticos…) para filtrar por estado; vuelve a pulsarla para quitar el filtro.",
            "Doble clic en una fila abre la ficha: revisiones, fechas y acciones.",
            "Botón «Filtros» para acotar por pedido, cliente o responsable."
        ],
        "atajos": [
            "Ctrl+K · saltar a un documento por su número",
            "↻ · traer los documentos del ERP y recargar",
        ],
    },
    "pedidos": {
        "titulo": "Pedidos",
        "que": "El estado de un pedido de un vistazo: documentación, fabricación, equipos y qué requiere acción.",
        "pasos": [
            "Escribe el Nº de pedido o el cliente y elígelo en la lista.",
            "«Estado del pedido»: veredicto, avance documental, fabricación (fases y órdenes de trabajo) y plazo.",
            "«Equipos & Tags»: cada equipo con su plano, su cálculo y su estado de fabricación; doble clic abre la ficha.",
            "«Informe del pedido →» genera un informe web completo para compartir.",
            "«⤓ Comentados del cliente» baja del portal el PDF comentado de cada documento "
            "cerrado (DOC. STATUS: Final). De momento solo Técnicas Reunidas; se puede parar "
            "y seguir otro día, porque lo que ya está en la carpeta no se vuelve a pedir."
        ],
        "atajos": [
            "Ctrl+K · escribe P-26/023 y Enter",
            "Las revisiones superadas están ocultas: marca «Incluir superados» si las necesitas",
        ],
    },
    "produccion": {
        "titulo": "Producción",
        "que": "Qué hay en el taller ahora mismo y cuántas horas lleva cada pedido.",
        "pasos": [
            "«En taller»: pedidos abiertos con su % de taller y montaje; los retrasados, arriba y en rojo.",
            "Los pedidos que arrastran más de año y medio quedaron sin cerrar en el ERP: se ocultan salvo que marques la casilla.",
            "«Horas de taller»: en qué operaciones se van las horas y cuántas lleva cada pedido.",
            "Doble clic en un pedido lo abre en Pedidos.",
            "«Volcado al ERP»: pulsa Calcular y luego «Generar EXPSEM.txt»; después, «Importar tiempos» en el "
            "ERP. No hace falta corregir nada en SCPWIN.",
            "DocFlow arregla solo los fichajes mal hechos, como se hacía a mano (sin tocar SCPWIN): OT y operación "
            "intercambiadas, OT mal tecleada, operación que no existe, una OT que se dejó abierta al empezar otra "
            "(se cierra a esa hora), un fin sin inicio o un inicio repetido. Salen en «Arreglado solo».",
            "La última OT del día sin cerrar se cierra a la hora de «Cierre» (L–J y viernes), o a la salida del "
            "reloj si se fue antes o se quedó una hora larga más, redondeada a la media hora. Las máquinas "
            "(1079–1088) no fichan en el reloj: se cierran cuando se va el taller ese día (la salida habitual "
            "del personal de producción), y su horario ya descuenta el bocadillo y la comida.",
            "Lo que no tiene un arreglo seguro (una OT que no se parece a ninguna, un festivo sin reloj…) sale "
            "en «Dudosos» y ese trozo no va al TXT; el resto del día sí. Si alguien lo corrige en SCPWIN, entra "
            "en el volcado siguiente, sin repetir lo que ya está en el ERP.",
            "En azul, dos OT abiertas a la vez: va al TXT repartido, como lo exporta SCPWIN.",
            "Tras la última salida del reloj no se cuenta tiempo, y quien abre una OT al volver de comer sin "
            "fichar la entrada cuenta desde ese inicio, igual que SCPWIN.",
            "«Cierres para SCPWIN» (opcional) saca a Excel las OT cerradas solas, por si se quiere que SCPWIN "
            "cuadre con el ERP fichándolas allí a mano."
        ],
        "atajos": [
            "Las horas salen del parte de taller (imputación por OT); arriba se indica hasta qué fecha hay datos",
        ],
    },
    "plazos": {
        "titulo": "Plazos",
        "que": "Cuánto tarda cada paso desde que entra el correo de la oferta hasta que los planos se pasan a "
               "fábrica, quién lo hace y qué pedido va primero.",
        "pasos": [
            "Los pasos: oferta recibida → contestada (comercial), contestada → PO del cliente (tiempo del cliente, "
            "no es nuestro) y activación. Desde la activación, a la vez: el material (el técnico pasa la orden de "
            "compra a Compras, Compras la pide al proveedor y el proveedor la entrega) y los planos (el técnico "
            "los manda a fábrica). La fábrica puede empezar cuando tiene las dos cosas.",
            "De dónde sale cada fecha: del ERP, y de los correos guardados en la carpeta del pedido: "
            "1-Comercial (la PO y la ACTIVACIÓN), 3-Fabricacion\\Orden de compra y 3-Fabricacion\\Envíos "
            "(los planos a fábrica). Quien manda cada correo es la persona de ese paso.",
            "«Pedidos»: los días de cada paso. «—» si falta el dato o el correo guardado es posterior al paso "
            "siguiente (no se cuenta).",
            "«Cola»: pedidos activados que aún no están en fábrica. Arriba, en rojo, los que ya tienen el material "
            "y esperan los planos.",
            "Margen = entrega − hoy − lo que suelen tardar desde los planos hasta el envío los pedidos del mismo "
            "tipo. Es una horquilla: «−5 a 30 d» significa que puede ir 5 días tarde o sobrar 30.",
            "«Por persona»: el típico de cada uno con cuántos pedidos lo dicen; con pocos pedidos, la cifra dice poco.",
            "Doble clic abre la carpeta Envíos del pedido (o el pedido, si no la hay).",
            "«Excel a fábrica»: solo de la activación a los planos en fábrica, en días naturales y laborables "
            "(sin fines de semana, festivos ni agosto). Quita los suministros «R» y los anulados; en verde, los "
            "que faltan por pasar a fábrica.",
        ],
        "atajos": [
            "↻ vuelve a leer también los buzones de Ofertas",
            "El informe web semanal se programa en Centro de Reportes ▸ Programados",
        ],
    },
    "administracion": {
        "titulo": "Administración",
        "que": "Facturas emitidas sin cobrar y avales bancarios con su vencimiento.",
        "pasos": [
            "«Facturas pendientes»: de la más antigua a la más reciente. Ámbar a partir de 90 días, rojo pasado el año.",
            "«Avales»: los que vencen antes, primero. En rojo los que ya pasaron de fecha (siguen generando comisiones).",
            "Doble clic abre el pedido en Pedidos; con el botón derecho copias el nº de factura o la referencia del aval."
        ],
        "atajos": ["Una factura cuenta como cobrada cuando el ERP le pone fecha de cobro"],
    },
    "compras": {
        "titulo": "Compras",
        "que": "Material pedido a proveedor que todavía no ha llegado, y a qué pedido afecta.",
        "pasos": [
            "La lista sale ordenada por retraso: primero lo que ya debería estar aquí.",
            "Rojo = la fecha prometida ya pasó. Ámbar = llega en los próximos 30 días.",
            "Doble clic abre el pedido afectado en Pedidos; con el botón derecho copias proveedor o material.",
            "«Solo lo que va con retraso» deja únicamente lo que hay que reclamar."
        ],
        "atajos": ["El enlace con nuestro pedido lo pone Compras en las notas del pedido a proveedor"],
    },
    "calidad": {
        "titulo": "Calidad",
        "que": "No conformidades del ERP y equipos de medida con su calibración.",
        "pasos": [
            "«No conformidades»: doble clic abre la ficha completa con descripción, causa y acción correctiva.",
            "Ámbar = sin acción correctiva cerrada. Rojo = además la detectó el cliente.",
            "«Equipos de medida»: calibres, máquinas y manómetros; los vencidos salen arriba en rojo.",
            "Los equipos dados de baja se muestran en gris y no cuentan como vencidos."
        ],
        "atajos": ["Desde una NC puedes saltar a su pedido en Pedidos"],
    },
    "almacen": {
        "titulo": "Almacén",
        "que": "Cuánto espera el material terminado, desde que se avisa al cliente hasta que sale.",
        "pasos": [
            "«En almacén ahora»: lo avisado y aún sin enviar, lo más viejo arriba. Es la lista a la que reclamar.",
            "Verde hasta 7 días, ámbar hasta 30, rojo por encima.",
            "«Histórico de envíos»: cuánto tardó en salir lo ya enviado y el reparto de tiempos.",
            "Doble clic en un pedido lo abre en Pedidos; «⤓ Excel» exporta la pestaña activa."
        ],
        "atajos": [
            "Las fechas salen del ERP: «Aviso de entrega» y «Fecha de envío» del pedido",
            "Solo hay datos desde 2025, que es cuando se empezó a rellenar el aviso",
        ],
    },
    "portadas": {
        "titulo": "Generar portadas",
        "que": "Genera la portada de cada documento rellenando la plantilla que manda el cliente "
               "(Word o Excel) con los datos del ERP.",
        "pasos": [
            "Elige el pedido: salen sus documentos con la carpeta env. donde irá cada portada.",
            "«Plantillas…» (solo la primera vez de cada cliente): elige el Word o el Excel del cliente. "
            "Si la portada son varias hojas, marca todas: se encadenan en un solo PDF.",
            "«Campos…»: viene con lo que la plantilla ya trae escrito, y propone el campo del ERP "
            "en los huecos que cambian de un documento a otro. Arrastra para cambiar cualquiera, "
            "encadena varios y escribe texto fijo detrás; la ✕ vacía el hueco.",
            "Detrás de una barra va lo que se pone si ese campo está vacío: «{Tag|ALL TAGS}» "
            "escribe el tag en los cálculos y los planos, y «ALL TAGS» en los demás documentos.",
            "Marca los documentos y pulsa «Generar portadas».",
            "Cada portada se guarda en la carpeta env. de su documento como «PORTADA <nº del cliente>.pdf».",
        ],
        "atajos": [
            "Las plantillas y el emparejamiento se guardan por cliente: el siguiente pedido sale solo",
            "En Excel solo valen los marcadores {{…}}: escríbelos una vez en la plantilla",
            "Una portada ya existente no se pisa nunca: la nueva se guarda al lado",
        ],
    },
    "vpr": {
        "titulo": "VPR",
        "que": "El informe mensual de avance del pedido (Vendor Progress Report) relleno con lo "
               "que dice el ERP, sobre la plantilla del propio cliente.",
        "pasos": [
            "Elige el pedido: la pantalla mide su avance — equipos agrupados por familia, "
            "documentos aprobados, subpedidos recibidos, fabricación e inspección.",
            "«Plantilla…» (solo la primera vez de cada cliente): el Word que manda el cliente. "
            "Queda guardado y el mes siguiente sale solo.",
            "Repasa lo editable: nº de informe, fechas, % planificado y los cuatro apartados en "
            "texto, que llegan escritos con lo que dice el ERP.",
            "«Generar VPR»: el informe se guarda en 2-Tecnico del pedido con el nº que le hayas "
            "puesto, y se abre la carpeta.",
        ],
        "atajos": [
            "El % real lo mide el ERP y no se toca; el planificado sale de las fechas y se corrige",
            "Si alguna fecha prevista cae después de la entrega del pedido, avisa antes de generar",
            "Un informe ya existente no se pisa nunca: el nuevo se guarda al lado",
        ],
    },
    "devoluciones": {
        "titulo": "Devoluciones",
        "que": "Correos en los que el cliente devuelve documentación revisada (TR, GAIA, ACONEX, SENDOC, AYESA, SACYR…).",
        "pasos": [
            "«Recargar» trae los correos del buzón.",
            "Doble clic en un correo: la app lo interpreta y muestra los documentos y su estado.",
            "Revisa, corrige un estado si hace falta y pulsa «Enviar notificación».",
            "«+ Devolución manual» si el correo no es de un portal reconocido: escribe el pedido y se autocompleta.",
            "«⇄ Pendiente en el ERP»: lo archivado que el ERP aún no dice, por pedido y en el orden en que se mete "
            "en la línea: fecha, estado y, si es la primera devolución, el 1er envío (la fecha de la rev 0, que la "
            "app guarda mientras el ERP aún dice «Enviado»). La revisión no se toca: se enseña para reconocer el "
            "documento. Cada fila desaparece sola cuando el ERP cuadra.",
            "La columna «ERP» dice, por correo, si sus documentos ya están en el ERP: «✓ hecho», «falta» "
            "(clic derecho ▸ Ver qué falta) o «—» si la app no archivó sus documentos (portal sin descarga, "
            "o el fichero no lleva el Nº del cliente).",
            "«⤓ Descargar devolución» (Técnicas Reunidas y AYESA): baja el zip del portal y lo guarda con el "
            "correo en 00 TRANS Y RES \\ NNN (fecha) del pedido; además copia cada PDF devuelto a su carpeta "
            "2-Tecnico \\ dev. <Tipo> \\ rev <nuestra>-<cliente> AP|COM|com (la crea si no existe). Con la descarga automática activa se hace solo.",
            "La carpeta lleva las dos revisiones, la nuestra primero: «rev 2-C COM» es nuestra rev 2, que el cliente "
            "llama C (las dos siempre: «rev 0-0 com»). La nuestra la cuenta la app, no el ERP: la primera devolución del "
            "documento es la 0 y la siguiente, la de su última carpeta de devolución más uno. Si el cliente devuelve "
            "otra vez una revisión que ya está archivada, es esa misma y va al lado con la fecha («rev 2-C COM 22-10-2026»). "
            "Si esa revisión ya tiene carpeta, aunque sea con el nombre de antes, se sigue usando.",
            "Hay devoluciones que no traen paquete —Wood avisa de documentos «2I - FOR INFORMATION ONLY» sin enlace—: entonces se archiva el correo, tanto en 00 TRANS Y RES como en la carpeta dev. del documento, que se crea igual. Si te falta esa carpeta en una devolución antigua, el botón «🗂 Archivar en 2-Tecnico» la abre.",
            "La columna «Descarga» marca «✓ guardada» cuando la devolución ya está en su carpeta; en la preview el botón "
            "pasa a «📂 Abrir carpetas» (abre 00 TRANS Y RES \\ NNN y las dev. donde quedaron los PDF) para comprobarla "
            "antes de enviar la notificación (que indica dónde está guardada).",
            "En un pedido con varios suministros (S00, S02R, S10…): el paquete y el correo van siempre al "
            "pedido base (00 TRANS Y RES del S00) y los PDF a las carpetas dev. del suministro al que "
            "pertenecen, que sale del «Supp.» del ERP o del código EIPSA del documento (26-001-S10-ESP-0005).",
            "Si la descarga dejó los documentos sin colocar en sus carpetas dev., el botón pasa a "
            "«🗂 Archivar en 2-Tecnico»: reparte el zip que ya está guardado sin volver a pedírselo al portal "
            "(nunca pisa nada de lo ya archivado) y apunta las carpetas para que la notificación las enlace.",
            "La columna «Enviado» marca «✓ enviado» cuando ya se mandó la notificación al responsable, "
            "y «✉ pendiente» mientras no se haya hecho.",
            "SACYR (Proarc) no dice en el correo si el documento va aprobado o con comentarios: eso está en el "
            "enlace de SharePoint del apartado «Comments». El Estado sale vacío y se pone a mano en la preview, "
            "igual que en Document Space.",
            "Solo se listan transmittals de verdad: respuestas (RE:/FW:), acuses de lectura y avisos de los portales quedan fuera."
        ],
        "atajos": [
            "El pedido, cliente y PO se completan solos desde el ERP",
            "El acceso a eGesDoc y la descarga automática se configuran en Ajustes ▸ Portales",
        ],
    },
    "reclamaciones": {
        "titulo": "Reclamaciones",
        "que": "Documentos enviados al cliente hace más de 15 días sin respuesta: los que toca reclamar.",
        "pasos": [
            "La lista se calcula sola al abrir; ajusta los días mínimos si quieres ser más o menos estricto.",
            "Marca los pedidos y pulsa «Enviar seleccionadas» (o «Preview» para ver el correo antes).",
            "Los destinatarios salen de la Comm. Matrix del pedido; edítala con el botón «Comm. Matrix»."
        ],
        "atajos": ["Desde la ficha de un documento también puedes generar su reclamación"],
    },
    "inbox": {
        "titulo": "Correo",
        "que": "El buzón de documentación, con análisis por IA del correo que abras si está configurada.",
        "pasos": [
            "«Recargar» lee los correos recientes.",
            "Selecciona uno para leerlo (queda como leído); puedes volver a marcarlo como no leído.",
            "Con la clave de IA en Ajustes ▸ IA, «🤖 Análisis IA» resume el correo, qué piden, "
            "a qué pedidos o documentos se refiere y el siguiente paso. Solo al pulsarlo: "
            "entonces el correo se manda a Anthropic (Claude) y cuesta una fracción de céntimo."
        ],
        "atajos": [],
    },
    "ofertas": {
        "titulo": "Ofertas",
        "que": "Ofertas recibidas en los buzones comerciales y control de su entrada por portal.",
        "pasos": [
            "Elige el rango de días y pulsa «Actualizar».",
            "Abre una oferta para ver el correo, marcarla como leída o registrar su gestión.",
            "«Excel» exporta la lista para el seguimiento comercial."
        ],
        "atajos": ["Los buzones y el seguimiento de comerciales se configuran en Ajustes ▸ Ofertas"],
    },
    "docusign": {
        "titulo": "DocuSign",
        "que": "Sobres de firma electrónica: quién ha firmado, qué falta y descarga del PDF firmado.",
        "pasos": [
            "«Actualizar» trae los sobres de tu cuenta.",
            "Selecciona un sobre para ver firmantes y estado.",
            "«Descargar PDF» guarda el documento firmado."
        ],
        "atajos": ["Las credenciales de DocuSign se guardan en Ajustes ▸ DocuSign"],
    },
    "apertura": {
        "titulo": "Nuevo pedido",
        "que": "Crea en un clic la estructura de carpetas de un pedido nuevo: plantilla, Planning y VDDL.",
        "pasos": [
            "Escribe el Nº de pedido (P-26/023, o PA-26/125 si es de Almacén): cliente y material "
            "se completan solos desde el ERP.",
            "«Localizar pedido» comprueba si ya existe la carpeta.",
            "«Procesar pedido» crea las carpetas y documentos; «Abrir carpeta» para verlo.",
            "Arriba, «Activaciones pendientes»: los correos «ACTIVACIÓN P-26/…» de Comercial. "
            "Pulsa una y el formulario se rellena con el pedido, el suministro, la PO y la "
            "fecha de entrega; al procesarlo, su tarea de la Agenda se cierra sola."
        ],
        "atajos": [],
    },
    "agenda": {
        "titulo": "Agenda",
        "que": "Tus tareas, notas y reuniones, en un solo sitio.",
        "pasos": [
            "«+ Nueva tarea» crea una tarea; márcala con el check cuando esté hecha.",
            "«Sincronizar con Documentos» crea tareas a partir de los documentos pendientes.",
            "Cuando Técnico manda «P-26/123 - Cálculos realizados», la app lo ve sola (cada 5 min) "
            "y crea la tarea «Subir cálculos» con la carpeta (📁), la revisión y sus notas. "
            "Lo mismo con los planos: la respuesta «Ya están hechos los planos…» crea "
            "«Subir planos» con la carpeta y la revisión de los cálculos. "
            "Las activaciones de Comercial («ACTIVACIÓN P-26/…») crean «Abrir pedido …»: "
            "✚ la lleva a Nuevo pedido con todo relleno. "
            "«Buscar avisos» lo mira ahora mismo.",
            "Si hay avisos que solo te llegan a ti, pon tu buzón en Ajustes ▸ Correo ▸ "
            "Buzón personal (solo lectura).",
            "Las respuestas a ese correo se añaden a la tarea; y la tarea se cierra sola cuando el "
            "seguimiento de documentos muestra los cálculos enviados al cliente.",
            "Las notas y reuniones van a la derecha."
        ],
        "atajos": [
            "Se activa o desactiva en Ajustes ▸ General ▸ Avisos de cálculos",
            "Si borras una tarea de aviso no vuelve a aparecer",
        ],
    },
    "informes": {
        "titulo": "Analítica",
        "que": "Cómo va la empresa con los datos del ERP: documentación, clientes, ofertas y operaciones.",
        "pasos": [
            "«Pulso»: el estado de toda la casa en una pantalla — cartera, ventas mes a mes, "
            "actividad documental y un semáforo por área.",
            "«Documentación»: cuánto tarda el cliente en contestar, cuántos documentos se aprueban "
            "a la primera y la actividad mes a mes.",
            "«Clientes»: el cuadrante de quién contesta rápido y quién hace repetir el trabajo, "
            "el scorecard y el peso de cada uno en la cartera.",
            "«Comercial»: ofertas ganadas y perdidas, tasa de adjudicación e importes de pedido.",
            "«Operaciones»: taller, compras, calidad y almacén.",
            "«Equipo»: carga y ritmo de cada responsable."
        ],
        "atajos": [
            "La tasa de adjudicación solo cuenta las ofertas resueltas: las que siguen vivas van aparte",
            "El mes en curso sale incompleto en los gráficos mensuales",
            "Para un informe compartible usa Centro de Reportes ▸ Informe interactivo",
        ],
    },
    "reportes": {
        "titulo": "Centro de Reportes",
        "que": "Genera Excels e informes web, envía resúmenes por email o Teams y programa envíos automáticos.",
        "pasos": [
            "«Informes»: descarga el Monitoring Report en Excel o genera el informe web (semanal, mensual, ejecutivo o por pedido, con botón para PDF).",
            "«Resúmenes por email»: envía ahora el resumen ejecutivo o el personal, por email o Teams.",
            "«Programados»: deja los envíos automáticos (día, hora y destinatarios)."
        ],
        "atajos": ["Los Excel y la conexión al ERP se gestionan en Ajustes ▸ Fuentes de datos"],
    },
    "ajustes": {
        "titulo": "Ajustes",
        "que": "Conexiones, fuentes de datos, credenciales y las cuentas con sus permisos. Solo administradores.",
        "pasos": [
            "Cada pestaña tiene su botón «Guardar»; los cambios de conexión se aplican al reiniciar.",
            "Las contraseñas se guardan cifradas (nunca en texto plano).",
            "«Fuentes de datos»: de dónde se leen los Excel y el botón para regenerar documentos y pedidos desde el ERP.",
            "«Organización»: los datos de tu empresa, que no están en el código porque el repositorio es "
            "público: el equipo (iniciales, nombre y correo), qué cliente hay detrás de cada PO, quién "
            "lleva cada pedido, lo que manda cada portal y a quién se escribe. Se guarda en tu máquina "
            "(state/organizacion.json).",
            "«Portales»: usuario y contraseña de eGesDoc (Técnicas Reunidas) y la descarga automática de "
            "devoluciones (eGesDoc y AYESA).",
            "«Usuarios y permisos»: elige una cuenta y, en cada sección del menú, «Sin acceso» (no le sale), "
            "«Ver» (entra y consulta) o «Gestionar» (además envía, procesa y modifica). Se puede cambiar un "
            "departamento entero, todas a la vez o copiar los permisos de otra cuenta; nada se guarda hasta "
            "«Guardar cambios» y la persona ve su menú nuevo la próxima vez que entra.",
        ],
        "atajos": ["«↻ Reiniciar app» aplica los cambios de conexión",
                   "Una cuenta nueva empieza sin acceso a nada; una sección nueva del programa llega "
                   "cerrada a las cuentas que ya existen"],
    },
}


class HelpDialog(ctk.CTkToplevel):
    """Ventana de ayuda de una sección: qué es · cómo se usa · atajos."""

    def __init__(self, master, key: str):
        super().__init__(master, fg_color=theme.BG_CARD)
        info = HELP.get(key) or {"titulo": key.capitalize(), "que": "", "pasos": [], "atajos": []}
        self.title(f"Ayuda · {info['titulo']}")
        self.resizable(False, False)
        self.transient(master)
        self._build(info)
        self._center(master)
        self.bind("<Escape>", lambda _e: self.destroy())
        self.after(40, self.lift)
        try:
            self.grab_set()
        except Exception:  # noqa: BLE001
            pass

    def _build(self, info: dict) -> None:
        pad = theme.SPACE_5
        ctk.CTkLabel(self, text=info["titulo"], font=theme.FONT_HEADING, text_color=theme.TEXT_MAIN,
                     anchor="w").pack(anchor="w", padx=pad, pady=(pad, 0))
        if info.get("que"):
            ctk.CTkLabel(self, text=info["que"], font=theme.FONT_BODY, text_color=theme.TEXT_SUB,
                         anchor="w", justify="left", wraplength=520).pack(anchor="w", padx=pad, pady=(theme.SPACE_1, 0))

        if info.get("pasos"):
            self._section("Cómo se usa")
            for i, paso in enumerate(info["pasos"], 1):
                row = ctk.CTkFrame(self, fg_color="transparent")
                row.pack(fill="x", padx=pad, pady=1)
                ctk.CTkLabel(row, text=str(i), font=theme.FONT_SMALL_BOLD, text_color=theme.TEXT_ON_ACCENT,
                             fg_color=theme.ACCENT, corner_radius=10, width=20, height=20).pack(side="left", anchor="n", pady=2)
                ctk.CTkLabel(row, text=paso, font=theme.FONT_SMALL, text_color=theme.TEXT_MAIN,
                             anchor="w", justify="left", wraplength=480).pack(side="left", padx=(theme.SPACE_2, 0))

        if info.get("atajos"):
            self._section("Atajos y trucos")
            for a in info["atajos"]:
                ctk.CTkLabel(self, text=f"•  {a}", font=theme.FONT_SMALL, text_color=theme.TEXT_SUB,
                             anchor="w", justify="left", wraplength=500).pack(anchor="w", padx=pad + 4, pady=1)

        foot = ctk.CTkFrame(self, fg_color="transparent")
        foot.pack(fill="x", padx=pad, pady=(theme.SPACE_4, pad))
        ctk.CTkLabel(foot, text="F1 abre esta ayuda en cualquier sección", font=theme.FONT_TINY,
                     text_color=theme.TEXT_MUTED).pack(side="left")
        from gui.widgets import ui
        ui.button(foot, "Entendido", "primary", size="sm", command=self.destroy).pack(side="right")

    def _section(self, text: str) -> None:
        from gui.widgets import ui
        ui.section_header(self, text).pack(fill="x", padx=theme.SPACE_5, pady=(theme.SPACE_4, theme.SPACE_1))

    def _center(self, master) -> None:
        try:
            self.update_idletasks()
            w, h = max(self.winfo_reqwidth(), 560), self.winfo_reqheight()
            x = master.winfo_rootx() + (master.winfo_width() - w) // 2
            y = master.winfo_rooty() + 100
            self.geometry(f"{w}x{h}+{max(x, 0)}+{max(y, 0)}")
        except Exception:  # noqa: BLE001
            pass


def open_help(master, key: str) -> HelpDialog:
    return HelpDialog(master, key)
