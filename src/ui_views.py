"""Panel ejecutivo y pantallas de consulta del portal."""

import asyncio
from datetime import datetime, timedelta
import os

import altair as alt
import httpx
import pandas as pd
import streamlit as st

from mcp_server.client import session
from src.ui_api import APIError, local_url
from src.ui_common import BOGOTA, cop, pager, table, today


def chart(rows, category, metric, color, *, order=None):
    data = pd.DataFrame(rows)
    plot = (
        alt.Chart(data).mark_bar(color=color, cornerRadiusEnd=5)
        .encode(
            y=alt.Y(f"{category}:N", title=None, sort=order),
            x=alt.X(f"{metric}:Q", title=metric, axis=alt.Axis(tickMinStep=1)),
            tooltip=[category, metric],
        ).properties(height=188).configure_view(stroke=None)
    )
    st.altair_chart(plot, width="stretch", theme="streamlit")


def dashboard(api, user):
    st.title("Panel ejecutivo")
    st.write("Sigue las facturas por revisar y prioriza los próximos vencimientos.")
    d = today()
    window = st.selectbox("Actividad operativa", ("Histórico", "Últimos 7 días", "Últimos 30 días"))
    start = {"Histórico": None, "Últimos 7 días": d - timedelta(days=6),
             "Últimos 30 días": d - timedelta(days=29)}[window]
    summary = api.get("/indicadores", desde=start, hasta=d if start else None)
    pending = summary["pendientes"]
    future, overdue = summary["proximas"], summary["vencidas"]
    duplicates = summary["duplicados_binarios"] + summary["duplicados_empresariales"]
    tiles = st.columns(4)
    tiles[0].metric("En revisión", pending.get("pendiente de revisión", 0), border=True)
    tiles[1].metric("Duplicados detectados", duplicates, border=True)
    tiles[2].metric("Cuentas próximas", cop(future["importe_centavos"]), border=True)
    tiles[3].metric("Cuentas vencidas", cop(overdue["importe_centavos"]), border=True)
    left, right = st.columns([1.1, 1])
    with left:
        with st.container(border=True):
            st.subheader("Cola de documentos")
            labels = {"recibido": "Recibidos", "extraído": "Extraídos", "pendiente de revisión": "En revisión",
                      "aprobado": "Por registrar"}
            chart([{"Estado": label, "Documentos": pending.get(key, 0)} for key, label in labels.items()],
                  "Estado", "Documentos", "#286E99", order=list(labels.values()))
    with right:
        with st.container(border=True):
            st.subheader("Vencimientos de cartera")
            chart([{"Tramo": "Vencidas", "COP": overdue["importe_centavos"] / 100},
                   {"Tramo": "Próximos 7 días", "COP": future["importe_centavos"] / 100}],
                  "Tramo", "COP", "#376887", order=["Vencidas", "Próximos 7 días"])
    st.caption("La cola y los vencimientos reflejan el estado actual en Bogotá.")
    st.subheader("Calidad del proceso")
    a, b, c = st.columns(3)
    a.metric("Documentos con bloqueos", summary["documentos_con_bloqueos"], border=True)
    b.metric("Errores técnicos", summary["documentos_con_errores_tecnicos"], border=True)
    minutes = summary["minutos_mediana"]
    c.metric("Mediana de registro", f"{minutes:.2f} min" if minutes is not None else "Sin registros", border=True)


def catalogs(api, user):
    st.title("Proveedores y productos")
    st.write("Consulta catálogos ficticios y el registro de compras autorizado.")
    suppliers, products, invoices = st.tabs(("Proveedores", "Productos", "Facturas registradas"))
    with suppliers:
        table(api.get("/proveedores", **pager("proveedores")),
              {"id": "ID", "nit": "NIT ficticio", "razon_social": "Razón social", "direccion": "Dirección", "activo": "Activo"})
    with products:
        table(api.get("/productos", **pager("productos")),
              {"sku": "SKU", "nombre": "Producto", "categoria": "Categoría", "unidad": "Unidad",
               "precio_referencia_centavos": "Precio ref. COP", "activo": "Activo"},
              money_fields=("precio_referencia_centavos",))
    with invoices:
        results = api.get("/facturas", **pager("facturas"))
        table(results, {"id": "ID", "numero": "Número", "proveedor_id": "Proveedor", "emision": "Emisión",
                        "vencimiento": "Vencimiento", "total_centavos": "Total COP"},
              money_fields=("total_centavos",), date_fields=("emision", "vencimiento"))
        selected = st.number_input("ID de factura registrada", value=None, min_value=1, max_value=2147483647)
        if selected:
            invoice = api.get(f"/facturas/{selected}")
            table(invoice["detalles"], {"linea": "Línea", "sku": "SKU", "cantidad": "Cantidad",
                                       "precio_unitario_centavos": "Precio COP", "total_centavos": "Total COP"},
                  money_fields=("precio_unitario_centavos", "total_centavos"))


def inventory(api, user):
    st.title("Inventario")
    st.write("Consulta existencias iniciales, entradas autorizadas y saldo por producto.")
    stock, moves = st.tabs(("Existencias", "Movimientos"))
    with stock:
        a, b = st.columns([1, 1])
        sku = a.text_input("Filtrar existencias por SKU", max_chars=32).strip().upper()
        low = b.checkbox("Mostrar solo existencias bajas")
        threshold = b.number_input("Umbral de existencias", min_value=0, max_value=100000,
                                   value=10, disabled=not low)
        items = api.get("/inventario", sku=sku or None, existencia_maxima=threshold if low else None,
                        **pager("existencias"))
        table(items, {"sku": "SKU", "nombre": "Producto", "unidad": "Unidad", "existencia_inicial": "Inicial",
                      "entradas": "Entradas", "existencia": "Saldo"})
    with moves:
        sku = st.text_input("Filtrar movimientos por SKU", max_chars=32).strip().upper()
        a, b = st.columns(2)
        start = a.date_input("Movimientos desde", value=None)
        end = b.date_input("Movimientos hasta", value=None)
        if start and end and start > end:
            st.warning("La fecha inicial debe ser anterior o igual a la final.")
            return
        items = api.get("/inventario/movimientos", sku=sku or None, desde=start, hasta=end, **pager("movimientos"))
        table(items, {"id": "ID", "factura_id": "Factura", "sku": "SKU", "tipo": "Clase", "cantidad": "Cantidad",
                      "unidad": "Unidad", "fecha": "Fecha Bogotá"}, date_fields=("fecha",))


def accounts(api, user):
    st.title("Cuentas por pagar")
    st.write("Consulta el saldo abierto y sus fechas de vencimiento. Los importes son simulados.")
    mode = st.radio("Vencimiento", ("Todas", "Vencidas", "Próximos 7 días", "Rango de fechas"), horizontal=True)
    d = today()
    start = d if mode == "Próximos 7 días" else None
    end = d - timedelta(days=1) if mode == "Vencidas" else d + timedelta(days=7) if start else None
    if mode == "Rango de fechas":
        a, b = st.columns(2)
        start, end = a.date_input("Vencimiento desde", value=None), b.date_input("Vencimiento hasta", value=None)
        if start and end and start > end:
            st.warning("La fecha inicial debe ser anterior o igual a la final.")
            return
    rows = api.get("/cuentas-por-pagar", desde=start, hasta=end, **pager("cartera"))
    st.metric("Importe de la página", cop(sum(item["importe_centavos"] for item in rows)), border=True)
    table(rows, {"id": "Cuenta", "factura_id": "Factura", "proveedor_id": "Proveedor", "vencimiento": "Vencimiento",
                 "estado": "Estado", "importe_centavos": "Saldo COP"},
          money_fields=("importe_centavos",), date_fields=("vencimiento",))


def audit(api, user):
    st.title("Auditoría")
    st.write("Consulta las acciones, las decisiones y sus referencias de solicitud.")
    doc_id = st.number_input("Documento para auditar", min_value=1, max_value=2147483647, value=None, step=1)
    paging = pager("auditoria")
    if doc_id:
        rows = api.get(f"/documentos/{doc_id}/auditoria", **paging)
        table(rows, {"id": "ID", "evento": "Evento", "usuario_id": "Identidad",
                     "propuesta_id": "Propuesta", "fecha": "Fecha Bogotá", "solicitud_id": "Solicitud",
                     "resultado": "Resultado"}, date_fields=("fecha",))


async def mcp_check(token, url):
    async with session(token, url) as (client, info):
        tools = await client.list_tools()
        result = await client.call_tool("consultar_indicadores_operativos", {})
        if result.is_error or not result.structured_content:
            return "Sin acceso a la consulta", "La sesión stdio inició. Revisa el alcance del token MCP."
        return "Disponible", f"Protocolo {info.protocol_version}, {len(tools.tools)} herramientas y lectura REST verificada."


def integrations(api, user):
    st.title("Integraciones")
    st.write("Comprueba la disponibilidad local sin enviar facturas ni iniciar automatizaciones.")
    if st.button("Comprobar servicios", type="primary") or "checks" not in st.session_state:
        checks = {}
        try:
            api.get("/salud")
            checks["FastAPI"] = ("Disponible", "Respuesta de salud verificada en la API configurada.")
        except APIError:
            checks["FastAPI"] = ("Sin respuesta", "La comprobación de salud no terminó correctamente.")
        n8n = os.getenv("UI_N8N_HEALTH_URL", "")
        checks["n8n"] = ("Configuración prevista", "Sin dirección local configurada.")
        if n8n:
            try:
                url = local_url(n8n, "/healthz/readiness")
                with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
                    response = client.get(url)
                    ready = response.status_code == 200 and response.json().get("status") == "ok"
                checks["n8n"] = ("Disponible", "Endpoint de preparación verificado. No se ejecutó un webhook.") if ready else (
                    "Sin respuesta válida", "El servicio no confirmó que estuviera preparado.")
            except (APIError, httpx.HTTPError, ValueError):
                checks["n8n"] = ("Sin respuesta válida", "No fue posible confirmar disponibilidad en la dirección local.")
        token = os.getenv("MCP_API_TOKEN", "")
        checks["MCP"] = ("Configuración prevista", "Sin credencial de consulta configurada para la comprobación.")
        if token:
            try:
                checks["MCP"] = asyncio.run(asyncio.wait_for(mcp_check(token, api.base), timeout=12))
            except (ExceptionGroup, TimeoutError, OSError):
                checks["MCP"] = ("Sin respuesta válida", "No se pudo verificar la sesión MCP local.")
        st.session_state["checks"] = checks
        st.session_state["checked_at"] = datetime.now(BOGOTA).strftime("%d/%m/%Y %H:%M:%S")
    st.caption(f"Última comprobación en Bogotá: {st.session_state['checked_at']}")
    for name, (state, detail) in st.session_state["checks"].items():
        with st.container(border=True):
            st.subheader(name)
            st.write(state)
            st.caption(detail)
