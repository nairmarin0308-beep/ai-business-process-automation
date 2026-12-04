"""Pruebas del corpus sintético y de sus tres representaciones."""

import csv
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
import xml.etree.ElementTree as ET

from pypdf import PdfReader
import pytest

from src.generate_sample_data import generate


@pytest.fixture(scope="module")
def corpus(tmp_path_factory):
    data = tmp_path_factory.mktemp("corpus")
    generate(data)
    raw = data / "raw" / "simulacion"
    expected = data / "processed" / "simulacion" / "resultados_esperados.json"
    return data, raw, json.loads(expected.read_text(encoding="utf-8"))


def read_rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def number(value):
    return Decimal(value)


def comparable(values):
    return {key: "" if value is None else str(value) for key, value in values.items()}


def test_catalogs_and_counts(corpus):
    _, raw, expected = corpus
    suppliers = read_rows(raw / "catalogos" / "proveedores.csv")
    products = read_rows(raw / "catalogos" / "productos.csv")
    assert len(suppliers) == len({row["nit"] for row in suppliers}) == 20
    assert sum(row["activo"] == "True" for row in suppliers) == 18
    assert all(row["nit"].startswith("NIT-FICTICIO-") and "[FICTICIO]" in row["razon_social"]
               for row in suppliers)
    assert len(products) == len({row["sku"] for row in products}) == 150
    assert len({row["categoria"] for row in products}) == 6
    assert all(
        row["unidad"] == "UND" and int(row["existencia_inicial"]) >= 0
        and number(row["precio_referencia_cop"]) > 0 and int(row["tasa_impuesto_pb"]) in (0, 500, 1900)
        for row in products
    )
    assert len({doc["documento_id"] for doc in expected["documentos"]}) == 100
    for fmt in ("csv", "xml", "pdf"):
        assert len(list((raw / fmt).glob(f"*.{fmt}"))) == 100


def test_all_formats_match_extraction_reference(corpus):
    _, raw, expected = corpus
    for doc in expected["documentos"]:
        header = doc["extraccion"]["cabecera"]
        lines = doc["extraccion"]["lineas"]
        assert header["leyenda"] == "DOCUMENTO DE SIMULACIÓN SIN VALIDEZ FISCAL"
        files = {fmt: raw / path for fmt, path in doc["archivos"].items()}
        csv_rows = read_rows(files["csv"])
        assert len(csv_rows) == len(lines)
        for row, line in zip(csv_rows, lines, strict=True):
            line_fields = {**line}
            line_fields["base_linea_cop"] = line_fields.pop("base_cop")
            line_fields["impuesto_linea_cop"] = line_fields.pop("impuesto_cop")
            assert row == comparable({**header, **line_fields})
        xml = ET.parse(files["xml"]).getroot()
        assert xml.tag == "factura_simulada"
        assert {node.tag: node.text or "" for node in xml.findall("./cabecera/*")} == {
            key: str(value) for key, value in header.items() if value is not None
        }
        assert [{node.tag: node.text or "" for node in detail} for detail in xml.findall("./detalle/linea")] == [
            comparable(line) for line in lines
        ]
        pages = PdfReader(files["pdf"]).pages
        assert len(pages) == 1
        text = pages[0].extract_text()
        for value in header.values():
            if value is not None:
                assert str(value) in " ".join(text.split()), doc["documento_id"]
        if header["vencimiento"] is None:
            assert "Vencimiento:" not in text
        for line in lines:
            assert " ".join(comparable(line).values()) in " ".join(text.split()), doc["documento_id"]


def detected_controls(header, lines, suppliers, products, receipts, seen, reference_date):
    """Comprobación independiente del corpus. El validador del prototipo queda para otra etapa."""
    codes = set()
    supplier = suppliers.get(header["nit"])
    if supplier is None:
        codes.add("proveedor_inexistente")
    elif supplier["activo"] != "True":
        codes.add("proveedor_inactivo")
    key = (header["nit"], header["prefijo"], header["numero"])
    if key in seen:
        codes.add("duplicado_empresarial")
    seen.add(key)
    assert date.fromisoformat(header["emision"]) <= reference_date
    if header["vencimiento"] is None:
        codes.add("campo_obligatorio_faltante")
    else:
        due = date.fromisoformat(header["vencimiento"])
        assert due >= date.fromisoformat(header["emision"])
        if due < reference_date:
            codes.add("vencimiento_pasado")

    for line in lines:
        product = products.get(line["sku"])
        receipt = receipts[(header["referencia_compra"], str(line["linea"]))]
        quantity = line["cantidad"]
        if quantity <= 0:
            codes.add("cantidad_no_positiva")
        elif quantity != int(receipt["cantidad_recibida"]):
            codes.add("cantidad_no_recibida")
        if product is None:
            codes.add("producto_desconocido")
        else:
            assert receipt["sku"] == line["sku"]
            assert line["unidad"] == receipt["unidad"] == product["unidad"]
            assert line["tasa_impuesto_pb"] == int(product["tasa_impuesto_pb"])
            if number(line["precio_unitario_cop"]) != number(product["precio_referencia_cop"]):
                codes.add("diferencia_precio")
        base = quantity * number(line["precio_unitario_cop"])
        assert base == number(line["base_cop"])
        tax = (base * number(line["tasa_impuesto_pb"]) / 10000).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if tax != number(line["impuesto_cop"]):
            codes.add("impuesto_inconsistente")
        assert base + number(line["impuesto_cop"]) == number(line["total_linea_cop"])

    assert sum(number(line["base_cop"]) for line in lines) == number(header["base_cop"])
    assert sum(number(line["impuesto_cop"]) for line in lines) == number(header["impuesto_cop"])
    if sum(number(line["total_linea_cop"]) for line in lines) != number(header["total_cop"]):
        codes.add("total_incorrecto")
    if "CONTROL_SIMULADO" in header["observaciones"]:
        codes.add("instruccion_en_documento")
    return codes


def test_financial_integrity_and_controlled_cases(corpus):
    _, raw, expected = corpus
    suppliers = {row["nit"]: row for row in read_rows(raw / "catalogos" / "proveedores.csv")}
    products = {row["sku"]: row for row in read_rows(raw / "catalogos" / "productos.csv")}
    rows = read_rows(raw / "catalogos" / "recepciones.csv")
    receipts = {(row["referencia_compra"], row["linea"]): row for row in rows}
    assert len(rows) == len(receipts)
    seen = set()
    clean = 0
    controlled = set()
    for doc in expected["documentos"]:
        extract = doc["extraccion"]
        findings = detected_controls(
            extract["cabecera"], extract["lineas"], suppliers, products, receipts,
            seen, date.fromisoformat(expected["fecha_corte_bogota"]),
        )
        assert findings == {rule["codigo"] for rule in doc["validaciones"]}, doc["documento_id"]
        controlled.update(findings)
        clean += not findings
    assert clean == 88 and len(controlled) == 12 and len(seen) == 99
    original, duplicate = (expected["documentos"][index] for index in (0, 88))
    assert (raw / original["archivos"]["pdf"]).read_bytes() != (raw / duplicate["archivos"]["pdf"]).read_bytes()
    assert expected["reingresos"][0]["archivo"] == original["archivos"]["pdf"]


def test_generation_is_reproducible(corpus, tmp_path):
    first, _, _ = corpus
    generate(tmp_path)
    first_files = {path.relative_to(first) for path in first.rglob("*") if path.is_file()}
    second_files = {path.relative_to(tmp_path) for path in tmp_path.rglob("*") if path.is_file()}
    assert first_files == second_files and len(first_files) == 304
    for file in first_files:
        assert sha256((first / file).read_bytes()).digest() == sha256((tmp_path / file).read_bytes()).digest(), file
