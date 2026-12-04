"""Mide extracción tradicional con la referencia aislada del flujo operativo."""

import csv
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
import os
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory

from src.db import ROOT, connection, create_user, initialize
from src.extractors import ExtractionError, extract
from src.extraction_workflow import review_findings, validation_capture
from src.purchases import propose, receive, transaction

FORMATS = ("pdf", "csv", "xml")
RAW = ROOT / "data/raw/simulacion"
REFERENCE = ROOT / "data/processed/simulacion/resultados_esperados.json"
REPORTS = ROOT / "reports"
MONETARY = {"base_cop", "impuesto_cop", "total_cop", "precio_unitario_cop", "total_linea_cop"}


def normalized(value, field):
    if value is None or value == "":
        return None
    if field in MONETARY:
        return Decimal(value)
    if isinstance(value, str):
        return " ".join(value.split())
    return value


def flat(extraction):
    result = {}
    for name, value in extraction["cabecera"].items():
        result[f"cabecera.{name}"] = normalized(value, name)
    for index, line in enumerate(extraction["lineas"], 1):
        for name, value in line.items():
            result[f"lineas.{index}.{name}"] = normalized(value, name)
    return result


def field_group(path):
    parts = path.split(".")
    return f"{parts[0]}.{parts[-1]}"


def observe(reference, actual, stats):
    clean = True
    for path in sorted(reference.keys() | actual.keys()):
        target, received = reference.get(path), actual.get(path)
        field = stats[field_group(path)]
        field["campos_evaluados"] += 1
        if target == received:
            field["aciertos"] += 1
            if target is None:
                field["ausencias_esperadas_correctas"] += 1
        elif target is None:
            field["valores_inesperados"] += 1
            clean = False
        elif received is None:
            field["campos_faltantes"] += 1
            clean = False
        else:
            field["valores_incorrectos"] += 1
            clean = False
    return clean


def context_for_duplicate(db, report, actor, doc):
    # El original queda en revisión activa para comprobar el duplicado empresarial.
    capture = validation_capture(report, True, "Escenario sintético de evaluación.")
    propose(db, actor, "evaluacion-original", "evaluacion", doc["id"], capture)


def measure(fmt, db_path, fixtures, as_of, reentries):
    initialize(db_path)
    create_user(db_path, "evaluador", "operador")
    stats = defaultdict(Counter)
    total = Counter()
    anomaly = defaultdict(Counter)
    times = []
    outputs = {}
    with connection(db_path) as db:
        actor = db.execute("SELECT id FROM usuarios WHERE identidad='evaluador'").fetchone()[0]
        for case in fixtures:
            doc_id = case["documento_id"]
            data = (RAW / case["archivos"][fmt]).read_bytes()
            expected = flat(case["extraccion"])
            total["documentos"] += 1
            try:
                report = extract(fmt, data)
            except ExtractionError as error:
                total["errores_extraccion"] += 1
                total[f"error.{error.code}"] += 1
                actual = {}
                codes = set()
            else:
                times.append(report.duracion_ms)
                actual = flat(report.model_dump(mode="json"))
                # Las reglas usan el corte del corpus, con un contexto operativo independiente.
                with transaction(db):
                    inserted = db.execute(
                        """INSERT INTO documentos(operador_id, nombre, formato, hash, contenido, recibido_en, estado)
                           VALUES (?, ?, ?, ?, ?, ?, 'recibido')""",
                        (actor, doc_id, fmt, sha256(data).hexdigest(), data, f"{as_of}T12:00:00+00:00"),
                    ).lastrowid
                doc = {"id": inserted, "recibido_en": f"{as_of}T12:00:00+00:00"}
                codes = {item.codigo for item in review_findings(db, doc, report, as_of)}
                if doc_id == "doc-001":
                    context_for_duplicate(db, report, actor, doc)
            outputs[doc_id] = actual
            if observe(expected, actual, stats) and actual:
                total["documentos_correctos"] += 1
            for rule in case["validaciones"]:
                counter = anomaly[rule["codigo"]]
                counter["anomalías_esperadas"] += 1
                counter["anomalías_detectadas"] += rule["codigo"] in codes
            labeled = {rule["codigo"] for rule in case["validaciones"]}
            for unexpected in codes - labeled - {"revision_humana_requerida", "recepcion_no_confirmada"}:
                anomaly[unexpected]["hallazgos_fuera_de_etiqueta"] += 1
        # Reingresar el mismo archivo con otra clave, tal como indica la referencia.
        for replay in reentries:
            relative = Path(replay["archivo"])
            if relative.suffix != f".{fmt}":
                continue
            result = receive(db, actor, "reingreso-evaluacion", "evaluacion", relative.name, (RAW / relative).read_bytes())
            event = db.execute(
                "SELECT evento FROM auditoria WHERE documento_id = ? ORDER BY id DESC LIMIT 1",
                (result.body["id"],),
            ).fetchone()
            counter = anomaly[replay["codigo"]]
            counter["anomalías_esperadas"] += 1
            counter["anomalías_detectadas"] += result.status == 200 and event["evento"] == replay["codigo"]
    for counter in stats.values():
        total.update(counter)
    total["exactitud_pct"] = round(total["aciertos"] * 100 / total["campos_evaluados"], 4)
    total["mediana_ms"] = round(median(times), 3) if times else None
    total["p95_ms"] = round(quantiles(times, n=20, method="inclusive")[-1], 3) if len(times) > 1 else None
    return total, stats, anomaly, outputs


def write_reports():
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    as_of = date.fromisoformat(reference["fecha_corte_bogota"])
    figures = REPORTS / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=REPORTS, prefix="evaluacion-") as folder:
        measured = {
            fmt: measure(fmt, Path(folder) / f"{fmt}.sqlite3", reference["documentos"], as_of, reference["reingresos"])
            for fmt in FORMATS
        }

    with (REPORTS / "extraction_metrics.csv").open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["metodo", "formato", "nivel", "campo_o_caso", "metrica", "valor"])
        for fmt, (total, fields, anomaly, _) in measured.items():
            for metric in ("documentos", "documentos_correctos", "campos_evaluados", "aciertos", "exactitud_pct",
                           "ausencias_esperadas_correctas", "campos_faltantes", "valores_inesperados",
                           "valores_incorrectos", "errores_extraccion", "mediana_ms", "p95_ms"):
                writer.writerow(["tradicional", fmt, "formato", "", metric, total[metric]])
            for name, counts in sorted(fields.items()):
                for metric in ("campos_evaluados", "aciertos", "campos_faltantes", "valores_incorrectos",
                               "valores_inesperados", "ausencias_esperadas_correctas"):
                    writer.writerow(["tradicional", fmt, "campo", name, metric, counts[metric]])
                writer.writerow(["tradicional", fmt, "campo", name, "exactitud_pct",
                                 round(counts["aciertos"] * 100 / counts["campos_evaluados"], 4)])
            for case, counts in sorted(anomaly.items()):
                for metric, value in sorted(counts.items()):
                    writer.writerow(["tradicional", fmt, "caso", case, metric, value])
            for code, value in sorted(total.items()):
                if code.startswith("error."):
                    writer.writerow(["tradicional", fmt, "error", code, "recuento", value])
        case_ids = [case["documento_id"] for case in reference["documentos"]]
        agreement = sum(
            bool(measured["pdf"][3][doc_id])
            and measured["pdf"][3][doc_id] == measured["csv"][3][doc_id] == measured["xml"][3][doc_id]
            for doc_id in case_ids
        )
        writer.writerow(["tradicional", "pdf+csv+xml", "concordancia", "", "documentos_comparados", len(case_ids)])
        writer.writerow(["tradicional", "pdf+csv+xml", "concordancia", "", "documentos_concordantes", agreement])
    plot(measured, figures / "extraction_comparison.png")
    for fmt, (total, _, _, _) in measured.items():
        print(fmt, dict(total))
    print(f"Concordancia: {agreement}/{len(case_ids)}")


def plot(measured, path):
    os.environ.setdefault("MPLCONFIGDIR", str(ROOT / ".venv" / "matplotlib"))
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    names = [fmt.upper() for fmt in FORMATS]
    totals = [measured[fmt][0] for fmt in FORMATS]
    colors = ["#236578", "#587244", "#90623B"]
    fig, (accuracy, times) = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    fig.suptitle("Extracción tradicional de facturas ficticias · 100 por formato", fontweight="bold")
    scores = [t["exactitud_pct"] for t in totals]
    bars = accuracy.bar(names, scores, color=colors)
    accuracy.bar_label(bars, labels=[f"{value:g} %" for value in scores], padding=4)
    accuracy.set(ylim=(0, 112), ylabel="Exactitud de campo (%)", title="Exactitud de extracción")
    med = [t["mediana_ms"] for t in totals]
    p95 = [t["p95_ms"] for t in totals]
    indices = range(len(names))
    times.bar([i - 0.18 for i in indices], med, width=0.34, color="#236578", label="Mediana")
    times.bar([i + 0.18 for i in indices], p95, width=0.34, color="#9B6037", label="Percentil 95")
    times.set(xticks=list(indices), xticklabels=names, ylabel="Milisegundos", title="Tiempo por documento")
    times.legend(frameon=False)
    for axis in (accuracy, times):
        axis.spines[["top", "right"]].set_visible(False)
        axis.grid(axis="y", alpha=0.18)
        axis.set_axisbelow(True)
    fig.savefig(path, dpi=170)
    plt.close(fig)


if __name__ == "__main__":
    write_reports()
