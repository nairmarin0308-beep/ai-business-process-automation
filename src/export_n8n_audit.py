"""Exporta un inventario de avisos npm sin copiar rutas del equipo ni perfiles."""

import argparse
import csv
import json
from pathlib import Path


def read_json(path):
    return path.read_text(encoding="utf-8-sig")


def advisories(name, vulnerabilities, visited=frozenset()):
    if name in visited:
        return {}
    result = {}
    for cause in vulnerabilities.get(name, {}).get("via", []):
        if isinstance(cause, str):
            result.update(advisories(cause, vulnerabilities, visited | {name}))
        else:
            result[cause["url"]] = cause
    return result


def run(audit_path, lock_path, output):
    report = json.loads(read_json(audit_path))
    lock = json.loads(read_json(lock_path))["packages"]
    vulnerabilities = report["vulnerabilities"]
    with output.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["paquete", "severidad_npm", "directo", "versiones_instaladas",
                         "rango_afectado_npm", "dependencias_causales", "avisos_raiz",
                         "cambio_propuesto_npm"])
        for name, issue in sorted(vulnerabilities.items()):
            versions = {lock[node]["version"] for node in issue["nodes"] if node in lock}
            causes = sorted({item for item in issue["via"] if isinstance(item, str)})
            notices = advisories(name, vulnerabilities)
            writer.writerow([name, issue["severity"], issue["isDirect"], " | ".join(sorted(versions)),
                             issue["range"], " | ".join(causes), " | ".join(sorted(notices)),
                             json.dumps(issue["fixAvailable"], ensure_ascii=False)])
    print(report["metadata"]["vulnerabilities"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("auditoria", "lock", "salida"):
        parser.add_argument(arg, type=Path)
    options = parser.parse_args()
    run(options.auditoria, options.lock, options.salida)
