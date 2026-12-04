"""Carga, revisión y acciones de compra. FastAPI decide qué se puede escribir."""

import os

import pandas as pd
import streamlit as st

from src.models import InvoiceHeader, InvoiceLine, ProposalInput
from src.ui_common import jump, label_date, pager, table

STATES = ("pendiente de revisión", "recibido", "extraído", "aprobado", "rechazado", "registrado", "error")
FIELDS = {
    "nit": "NIT del proveedor", "prefijo": "Prefijo", "numero": "Número de factura",
    "referencia_compra": "Referencia de compra", "emision": "Fecha de emisión",
    "vencimiento": "Fecha de vencimiento", "moneda": "Moneda", "base_cop": "Base COP",
    "impuesto_cop": "Impuesto COP", "total_cop": "Total COP", "observaciones": "Observaciones",
}
LINE_FIELDS = {
    "linea": "Línea", "sku": "SKU", "descripcion": "Descripción", "unidad": "Unidad",
    "cantidad": "Cantidad", "precio_unitario_cop": "Precio unitario COP", "tasa_impuesto_pb": "Impuesto (pb)",
    "base_cop": "Base COP", "impuesto_cop": "Impuesto COP", "total_linea_cop": "Total línea COP",
}


def upload(api, user):
    st.title("Cargar factura")
    st.write("Sube una factura ficticia en PDF, CSV o XML. La carga y la extracción no registran una compra.")
    file = st.file_uploader("Archivo de factura · máximo 2 MiB", type=("pdf", "csv", "xml"), key="document_upload")
    if st.button("Cargar documento", type="primary", disabled=file is None):
        if file.size > 2 * 1024 * 1024:
            st.error("El archivo supera el límite de 2 MiB.")
            return
        result, status = api.upload(file.name, file.getvalue())
        st.session_state["selected_document"] = result["id"]
        text = "El archivo ya existe. Se abrió el documento original." if status == 200 else "Documento disponible para revisión."
        jump("Documentos y revisión", text)


def findings(items):
    if not items:
        st.success("FastAPI no indicó bloqueos ni advertencias en esta versión.")
        return
    blocks = sum(item["severidad"] == "bloqueo" for item in items)
    if blocks:
        st.error(f"{blocks} bloqueo(s). Corrige o rechaza la propuesta antes del registro.")
    if len(items) > blocks:
        st.warning(f"{len(items) - blocks} advertencia(s) para revisar.")
    table(items, {"severidad": "Tipo", "campo": "Campo", "detalle": "Detalle", "codigo": "Código"})


def extracted_report(proposal):
    from_auto = proposal["contenido"].get("extraccion")
    data = from_auto or proposal["contenido"]
    if from_auto:
        st.caption(f"Método: {data['metodo']} · Proveedor: {data['proveedor']} · {data['duracion_ms']:.2f} ms")
    else:
        st.caption("Versión revisada manualmente")
    left, right = st.columns([2, 1])
    with left:
        table([{"campo": FIELDS.get(key, key.replace("_", " ").capitalize()), "valor": value}
               for key, value in data["cabecera"].items() if value is not None],
              {"campo": "Campo", "valor": "Valor"})
    with right:
        st.metric("Líneas de factura", len(data["lineas"]), border=True)
        st.metric("Versión de propuesta", proposal["version"], border=True)
    table(data["lineas"], LINE_FIELDS)
    if from_auto:
        with st.expander("Evidencia de origen"):
            table([{"campo": field, **value} for field, value in data["evidencia"].items()],
                  {"campo": "Campo", "ubicacion": "Ubicación", "literal": "Texto encontrado"})
    else:
        st.caption("Evidencia del operador")
        st.text(data["evidencia"])


def text_cell(value):
    return "" if value is None or pd.isna(value) else str(value).strip()


def parse_lines(frame):
    items = []
    for row in frame.to_dict(orient="records"):
        clean = {key: text_cell(value) for key, value in row.items()}
        if not any(clean.values()):
            continue
        for field in ("linea", "cantidad", "tasa_impuesto_pb"):
            try:
                clean[field] = int(clean[field])
            except (TypeError, ValueError):
                raise ValueError(f"Escribe un entero en {LINE_FIELDS[field].lower()}.") from None
        items.append(clean)
    return items


def edit(api, doc, proposal):
    content = proposal["contenido"] if proposal else {}
    source = content.get("extraccion", content)
    version = proposal["version"] if proposal else 0
    form_key = f"corregir_{doc['id']}_{version}"
    header = source.get("cabecera", {})
    defaults = source.get("lineas", []) or [{}]
    base_lines = pd.DataFrame(
        [{name: text_cell(line.get(name)) for name in InvoiceLine.model_fields} for line in defaults],
        columns=list(InvoiceLine.model_fields),
    )
    st.subheader("Revisar y confirmar recepción")
    st.caption("Compara estos datos con la factura y la mercancía recibida. Los importes se escriben con punto decimal.")
    with st.form(form_key):
        columns = st.columns(3)
        data = {}
        for index, field in enumerate(InvoiceHeader.model_fields):
            if field in ("observaciones", "moneda"):
                continue
            with columns[index % 3]:
                data[field] = st.text_input(FIELDS[field], text_cell(header.get(field)),
                                            key=f"{form_key}_{field}",
                                            placeholder="AAAA-MM-DD" if field in ("emision", "vencimiento") else None)
        data["observaciones"] = st.text_area("Observaciones", text_cell(header.get("observaciones")), max_chars=2000)
        data["moneda"] = st.text_input("Moneda", text_cell(header.get("moneda")) or "COP")
        st.write("Detalle editable")
        edited = st.data_editor(base_lines, num_rows="dynamic", hide_index=True, width="stretch",
                                key=f"{form_key}_detalle",
                                column_config={key: st.column_config.TextColumn(label) for key, label in LINE_FIELDS.items()})
        evidence = st.text_input("Evidencia de revisión", max_chars=500, placeholder="Referencia del cotejo físico")
        confirmed = st.checkbox("Confirmo que cotejé la recepción física y los datos de la factura.")
        submit = st.form_submit_button("Guardar versión revisada", type="primary")
    if submit:
        try:
            line_items = parse_lines(edited)
        except ValueError as error:
            st.error(str(error))
            return
        data["vencimiento"] = data["vencimiento"].strip() or None
        payload = ProposalInput(
            version_esperada=version, recepcion_confirmada=confirmed, evidencia=evidence, cabecera=data, lineas=line_items,
        ).model_dump(mode="json")
        new = api.post(f"/documentos/{doc['id']}/propuestas", payload)
        jump("Documentos y revisión", f"Versión {new['version']} guardada. Los hallazgos se actualizaron.")


def decide(api, user, doc, proposal):
    if user["id"] in (doc["operador_id"], proposal["autor_id"]):
        st.warning("La decisión corresponde a una identidad distinta de la que preparó la factura.")
        return
    if doc["estado"] == "pendiente de revisión" and doc["decision"] is None:
        blocked = any(item["severidad"] == "bloqueo" for item in proposal["validaciones"])
        if blocked:
            st.caption("La versión tiene bloqueos. Puedes rechazarla con un motivo o pedir una corrección.")
        with st.form(f"decision_{proposal['id']}"):
            choice = st.radio("Decisión", ("Rechazar",) if blocked else ("Aprobar", "Rechazar"), horizontal=True)
            reason = st.text_area("Motivo de la decisión", max_chars=500)
            confirmed = st.checkbox("Confirmo la decisión para esta versión exacta.")
            submitted = st.form_submit_button("Confirmar decisión", type="primary")
        if submitted:
            if not confirmed or (choice == "Rechazar" and not reason.strip()):
                st.error("Confirma la decisión y escribe un motivo si rechazas la propuesta.")
                return
            api.post(f"/propuestas/{proposal['id']}/decision", {
                "decision": "aprobar" if choice == "Aprobar" else "rechazar", "huella": proposal["huella"],
                "motivo": reason.strip() or None,
            })
            jump("Documentos y revisión", "Decisión registrada por FastAPI.")
    if doc["estado"] == "aprobado" or (doc["estado"] == "error" and doc["fase_error"] == "registro"):
        with st.form(f"registro_{proposal['id']}"):
            confirmed = st.checkbox("Confirmo el registro de la factura, sus entradas y la cuenta por pagar.")
            submitted = st.form_submit_button("Registrar compra", type="primary")
        if submitted:
            if not confirmed:
                st.error("Confirma los efectos del registro antes de continuar.")
                return
            result = api.post(f"/propuestas/{proposal['id']}/registro")
            jump("Documentos y revisión", f"Compra registrada. Factura #{result['factura_id']} · cuenta #{result['cuenta_id']}.")


def document_actions(api, user, doc, proposal):
    state, role = doc["estado"], user["rol"]
    recover = state == "error" and doc["fase_error"] == "extraccion"
    if role == "operador" and (state in ("recibido", "extraído", "pendiente de revisión") or recover):
        if not proposal and (state == "recibido" or recover) and doc["operador_id"] == user["id"]:
            label = "Reintentar extracción" if recover else "Extraer con Python"
            clicked = st.button(label, type="primary")
            model_clicked = os.getenv("LLM_PROVIDER") == "ollama" and st.button("Extraer con Ollama")
            if clicked or model_clicked:
                state_key = f"intentos_extraccion_{doc['id']}"
                if recover:
                    st.session_state[state_key] = st.session_state.get(state_key, 0) + 1
                method = "modelo" if model_clicked else "tradicional"
                api.post(f"/documentos/{doc['id']}/extraccion", {"metodo": method},
                         intent=st.session_state.get(state_key, 0))
                jump("Documentos y revisión", "Extracción lista. Revisa la propuesta y sus evidencias.")
        with st.expander("Editar datos de la factura", expanded=proposal is not None):
            edit(api, doc, proposal)
    if role == "aprobador" and proposal:
        decide(api, user, doc, proposal)


def documents(api, user):
    st.title("Documentos y revisión")
    st.write("Consulta la cola, coteja evidencias y avanza solo con las acciones de tu rol.")
    active = st.selectbox("Estado de la cola", (*STATES, "Todos"))
    visible = api.get("/documentos", estado=None if active == "Todos" else active, **pager("documentos"))
    table(visible, {"id": "ID", "nombre": "Documento", "estado": "Estado", "recibido_en": "Recepción"},
          date_fields=("recibido_en",))
    default = st.session_state.pop("selected_document", None)
    if default is not None:
        st.session_state["document_id"] = default
    doc_id = st.number_input("ID del documento para abrir", min_value=1,
                             value=visible[0]["id"] if visible and "document_id" not in st.session_state else None,
                             step=1, key="document_id")
    if not doc_id:
        return
    doc = api.get(f"/documentos/{doc_id}")
    st.subheader(f"Documento #{doc_id}")
    st.text(doc["nombre"])
    st.caption(f"Estado: {doc['estado']} · Recibido: {label_date(doc['recibido_en'])}")
    if doc["decision"]:
        st.text(f"Decisión: {doc['decision']['decision']} · {doc['decision']['motivo'] or 'Sin observación'}")
    if doc["factura_id"]:
        st.success(f"Factura registrada #{doc['factura_id']}.")
    proposal = doc["propuesta"]
    if proposal:
        findings(proposal["validaciones"])
        with st.expander("Datos de la propuesta", expanded=True):
            extracted_report(proposal)
        with st.expander("Historial de versiones y evidencias"):
            previous = api.get(f"/documentos/{doc_id}/propuestas", limite=100)
            st.caption("Se muestran las primeras 100 versiones desde la más reciente.")
            for version in previous:
                report = version["contenido"].get("extraccion")
                if report:
                    st.caption(f"Extracción original · versión {version['version']}")
                    table([{"campo": key, **value} for key, value in report["evidencia"].items()],
                          {"campo": "Campo", "ubicacion": "Ubicación", "literal": "Texto encontrado"})
            table(previous, {"version": "Versión", "autor_id": "Autor", "creada_en": "Creada", "huella": "Huella"},
                  date_fields=("creada_en",))
    document_actions(api, user, doc, proposal)
