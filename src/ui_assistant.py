"""Pantalla Streamlit para consultas respaldadas por MCP."""

import asyncio
import os

import streamlit as st

from src.ai_assistant import ask


def assistant(api, user):
    st.title("Asistente de consultas")
    st.write("Pregunta por existencias, inventario o vencimientos. Las consultas disponibles dependen de tu rol.")
    if os.getenv("LLM_PROVIDER") != "ollama" or not os.getenv("MCP_API_TOKEN"):
        st.info("Para usar el asistente, habilita Ollama local y la identidad de consulta MCP.")
        return
    st.caption("Ollama selecciona la consulta. La respuesta se construye con los datos devueltos por MCP.")
    with st.form("consulta_ollama"):
        question = st.text_area("Pregunta", max_chars=500, placeholder="¿Cuál es la existencia del SKU FER-001?")
        submit = st.form_submit_button("Consultar al asistente", type="primary")
    if submit:
        with st.spinner("Consultando las herramientas autorizadas…"):
            result = asyncio.run(ask(question, user["rol"], api.base))
        st.session_state["ultima_consulta_ollama"] = result
    result = st.session_state.get("ultima_consulta_ollama")
    if not result:
        return
    if result.status != "consulta_real":
        st.warning(result.text)
        return
    st.subheader("Respuesta respaldada por MCP")
    st.text(result.text)
    st.caption(f"Herramienta: {result.tool} · {result.elapsed_ms:.0f} ms")
    with st.expander("Ver parámetros y evidencia"):
        st.json({"parametros": result.arguments, "datos": result.data}, expanded=False)
