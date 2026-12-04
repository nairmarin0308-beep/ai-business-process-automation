"""Inicialización de SQLite y altas locales de identidades de demostración."""

import argparse
from contextlib import contextmanager
import csv
from decimal import Decimal
from hashlib import sha256
import os
from pathlib import Path
import secrets
import sqlite3

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ROLES = ("operador", "aprobador", "consulta")
TECHNICAL_ROLES = {"ingesta": "operador", "indicadores": "consulta", "mcp_consulta": "consulta"}
CATALOGS = ROOT / "data/raw/simulacion/catalogos"


def database_path():
    load_dotenv(ROOT / ".env")
    return ROOT / os.getenv("DATABASE_PATH", "database/prototype.sqlite3")


@contextmanager
def connection(path):
    db = sqlite3.connect(path, timeout=3, isolation_level=None, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def csv_rows(folder, name):
    with (folder / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def migrate_technical_scopes(db):
    schema = db.execute("SELECT sql FROM sqlite_schema WHERE name = 'usuarios_tecnicos'").fetchone()
    if "'mcp_consulta'" in schema["sql"]:
        return
    db.execute("""CREATE TABLE usuarios_tecnicos_migracion (
                    usuario_id INTEGER PRIMARY KEY REFERENCES usuarios(id),
                    alcance TEXT NOT NULL CHECK (alcance IN ('ingesta', 'indicadores', 'mcp_consulta'))
                  ) STRICT""")
    db.execute("INSERT INTO usuarios_tecnicos_migracion SELECT * FROM usuarios_tecnicos")
    db.execute("DROP TABLE usuarios_tecnicos")
    db.execute("ALTER TABLE usuarios_tecnicos_migracion RENAME TO usuarios_tecnicos")


def initialize(path, catalogs=CATALOGS):
    """Crea las tablas e importa claves nuevas sin alterar registros existentes."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    suppliers = csv_rows(catalogs, "proveedores.csv")
    products = csv_rows(catalogs, "productos.csv")
    receipts = csv_rows(catalogs, "recepciones.csv")
    with connection(path) as db:
        db.executescript("BEGIN;\n" + (ROOT / "database/schema.sql").read_text(encoding="utf-8-sig") + "\nCOMMIT;")
        with transaction(db):
            migrate_technical_scopes(db)
            db.executemany(
                """INSERT INTO proveedores VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO NOTHING""",
                [(r["proveedor_id"], r["nit"], r["razon_social"], r["direccion"], r["activo"] == "True")
                 for r in suppliers],
            )
            db.executemany(
                """INSERT INTO productos VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(sku) DO NOTHING""",
                [(r["sku"], r["nombre"], r["categoria"], r["unidad"],
                  int(Decimal(r["precio_referencia_cop"]) * 100), int(r["existencia_inicial"]),
                  int(r["tasa_impuesto_pb"]), r["activo"] == "True") for r in products],
            )
            db.executemany(
                """INSERT INTO recepciones VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(referencia_compra, linea) DO NOTHING""",
                [(r["referencia_compra"], int(r["linea"]), r["sku"], int(r["cantidad_recibida"]),
                  r["unidad"]) for r in receipts],
            )


def digest(value):
    return sha256(value).hexdigest()


def create_user(path, identity, role, scope=None):
    if not identity.strip() or role not in ROLES:
        raise ValueError("Identidad o rol inválido")
    if scope is not None and TECHNICAL_ROLES.get(scope) != role:
        raise ValueError("Alcance técnico incompatible")
    token = secrets.token_urlsafe(32)
    with connection(path) as db, transaction(db):
        user_id = db.execute("INSERT INTO usuarios(identidad, rol, token_hash) VALUES (?, ?, ?)",
                             (identity.strip(), role, digest(token.encode()))).lastrowid
        if scope:
            db.execute("INSERT INTO usuarios_tecnicos(usuario_id, alcance) VALUES (?, ?)", (user_id, scope))
    return token


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    user = sub.add_parser("usuario")
    user.add_argument("identidad")
    user.add_argument("rol", choices=ROLES)
    service = sub.add_parser("servicio")
    service.add_argument("identidad")
    service.add_argument("alcance", choices=TECHNICAL_ROLES)
    args = parser.parse_args()
    path = database_path()
    if args.command == "init":
        initialize(path)
        print(f"Catálogos y esquema disponibles en {path}")
    elif args.command == "usuario":
        print(create_user(path, args.identidad, args.rol))
    else:
        print(create_user(path, args.identidad, TECHNICAL_ROLES[args.alcance], args.alcance))


if __name__ == "__main__":
    main()
