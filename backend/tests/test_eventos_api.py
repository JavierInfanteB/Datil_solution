"""Eventos corporativos contra PostgreSQL real (RF-02): carga por archivo con estado y errores, idempotencia, solo insercion,
alerta de monitoreo para quien tiene el instrumento y aviso en el tablero del cliente.

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_eventos_api.py
"""
import io
import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"
HOY = date.today()


def vista(*simbolos):
    return {"holdings": [{"symbol": s, "type": "accion", "currency": "USD", "value": 1000.0} for s in simbolos],
            "cash": 100000.0, "portfolio_total": 100000.0 + 1000.0 * len(simbolos), "invested_total": 1000.0 * len(simbolos),
            "holdings_count": len(simbolos), "incomplete": False}


def archivo(*filas):
    cabecera = "simbolo,tipo,evento,fecha_ex,monto,moneda,factor,nota"
    return "\n".join([cabecera, *filas]).encode("utf-8")


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class EventosApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ["DATIL_APP_PASSWORD"], os.environ["DATIL_READONLY_PASSWORD"] = APP_PASSWORD, RO_PASSWORD
        host, port = os.environ.get("TEST_DB_HOST", "localhost"), os.environ.get("TEST_DB_PORT", "5432")
        cls.dueno = psycopg.connect(
            host=host, port=port, dbname=os.environ["TEST_DB_NAME"], user=os.environ.get("POSTGRES_USER", "datil_owner"),
            password=os.environ.get("POSTGRES_PASSWORD", ""), options="-c search_path=datil,public -c timezone=UTC",
            autocommit=True, row_factory=dict_row)
        cls.dueno.execute("DROP SCHEMA IF EXISTS datil CASCADE")
        run_migrations.apply_schema(cls.dueno)
        os.environ.update(DB_HOST=host, DB_PORT=port, DB_NAME=os.environ["TEST_DB_NAME"], DB_USER="datil_app", DB_PASSWORD=APP_PASSWORD)

        cls.ids = {}
        for usuario, rol, puesto in (("root", "admin", None), ("ana", "consultor", "Consultor"), ("beto", "usuario", "Inversionista")):
            cls.ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id)"
                " VALUES (%s, %s, 'x', %s, (SELECT id FROM puestos WHERE nombre = %s)) RETURNING id",
                (usuario, usuario.title(), rol, puesto)).fetchone()["id"]
        for simbolo in ("AAPL", "KO"):
            cls.dueno.execute("INSERT INTO acciones_catalogo (simbolo, nombre, moneda) VALUES (%s, %s, 'USD')", (simbolo, simbolo))

        import app as aplicacion
        from auth.jwt_handler import create_token
        cls.cliente = aplicacion.app.test_client()
        cls.tokens = {}
        for usuario, rol in (("root", "admin"), ("ana", "consultor"), ("beto", "usuario")):
            with aplicacion.app.test_request_context(environ_base={"REMOTE_ADDR": "127.0.0.1"}):
                cls.tokens[usuario] = create_token(cls.ids[usuario], usuario, rol)

    @classmethod
    def tearDownClass(cls):
        cls.dueno.close()

    def setUp(self):
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE eventos_corporativos, alertas_monitoreo_eventos, alertas_monitoreo, cargas, auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")

    def autorizacion(self, quien):
        return {"Authorization": f"Bearer {self.tokens[quien]}"}

    def subir(self, contenido, quien="root", nombre="eventos.csv"):
        return self.cliente.post("/api/ingestion/uploads", headers=self.autorizacion(quien), content_type="multipart/form-data",
                                 data={"type": "eventos", "file": (io.BytesIO(contenido), nombre)})

    def dividendo(self, simbolo="AAPL", dias=7, monto="0.25"):
        return f"{simbolo},accion,dividendo,{HOY + timedelta(days=dias)},{monto},USD,,"

    def escanear(self, *simbolos):
        with mock.patch("modules.monitoring.build_portfolio_view", return_value=vista(*simbolos)):
            return self.cliente.post("/api/monitoring/scan", headers=self.autorizacion("beto"))

    def reglas(self, respuesta):
        return [(a["regla"], a["prioridad"]) for a in respuesta.get_json()["nuevas"] if a["regla"] == "EVENTO_CORPORATIVO"]

    # --- carga
    def test_la_carga_de_eventos_queda_registrada_con_su_estado_y_se_consulta(self):
        r = self.subir(archivo(self.dividendo(), f"KO,accion,split,{HOY + timedelta(days=30)},,,2,"))
        self.assertEqual(r.status_code, 201, r.get_json())
        carga = r.get_json()
        self.assertEqual((carga["tipo"], carga["estado"], carga["filas_aceptadas"], carga["errores_total"]), ("eventos", "procesada", 2, 0))
        lista = self.cliente.get("/api/ingestion/events", headers=self.autorizacion("root")).get_json()["events"]
        self.assertEqual({(e["simbolo"], e["evento"]) for e in lista}, {("AAPL", "dividendo"), ("KO", "split")})

    def test_subir_el_mismo_archivo_otra_vez_no_cambia_nada(self):
        contenido = archivo(self.dividendo())
        self.assertEqual(self.subir(contenido).status_code, 201)
        r = self.subir(contenido)
        self.assertEqual((r.status_code, r.get_json()["repetida"]), (200, True))
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM eventos_corporativos").fetchone()["n"], 1)

    def test_el_mismo_evento_en_otro_archivo_cuenta_como_duplicado(self):
        self.subir(archivo(self.dividendo()))
        r = self.subir(archivo(self.dividendo(), self.dividendo("KO")), nombre="otro.csv")
        self.assertEqual((r.status_code, r.get_json()["filas_aceptadas"], r.get_json()["filas_duplicadas"]), (201, 1, 1))

    def test_un_evento_ya_registrado_con_otros_datos_no_se_sobrescribe(self):
        self.subir(archivo(self.dividendo(monto="0.25")))
        r = self.subir(archivo(self.dividendo(monto="0.30")), nombre="correccion.csv")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.get_json()["estado"], "rechazada")
        self.assertEqual(float(self.dueno.execute("SELECT monto FROM eventos_corporativos").fetchone()["monto"]), 0.25)

    def test_un_instrumento_desconocido_o_un_dato_faltante_rechaza_la_carga_completa(self):
        r = self.subir(archivo(self.dividendo(), self.dividendo("ZZZZ")))
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.dueno.execute("SELECT count(*) AS n FROM eventos_corporativos").fetchone()["n"], 0)
        detalle = self.cliente.get(f"/api/ingestion/uploads/{r.get_json()['id']}", headers=self.autorizacion("root")).get_json()
        self.assertEqual([(e["campo"], e["fila"]) for e in detalle["errores"]], [("simbolo", 3)])
        sin_monto = self.subir(archivo(f"AAPL,accion,dividendo,{HOY + timedelta(days=3)},,,,"), nombre="x.csv")
        self.assertEqual(sin_monto.status_code, 422)

    def test_solo_el_administrador_carga_y_consulta_eventos(self):
        for quien in ("ana", "beto"):
            self.assertEqual(self.subir(archivo(self.dividendo()), quien).status_code, 403)
            self.assertEqual(self.cliente.get("/api/ingestion/events", headers=self.autorizacion(quien)).status_code, 403)

    def test_los_eventos_son_de_solo_insercion_y_cada_tipo_exige_su_dato(self):
        self.subir(archivo(self.dividendo()))
        for sql in ("UPDATE eventos_corporativos SET monto = 1", "DELETE FROM eventos_corporativos", "TRUNCATE eventos_corporativos"):
            with self.assertRaises(psycopg.Error, msg=sql):
                self.dueno.execute(sql)
        carga = self.dueno.execute("SELECT id FROM cargas").fetchone()["id"]
        with self.assertRaises(psycopg.errors.CheckViolation):
            self.dueno.execute("INSERT INTO eventos_corporativos (carga_id, simbolo, tipo, evento, fecha_ex) VALUES (%s, 'KO', 'accion', 'split', %s)", (carga, HOY))

    # --- aviso a quien tiene el instrumento
    def test_quien_tiene_el_instrumento_recibe_una_alerta_del_evento_y_no_se_repite(self):
        self.subir(archivo(self.dividendo("AAPL", dias=7), self.dividendo("KO", dias=7)))
        r = self.escanear("AAPL")
        self.assertEqual(self.reglas(r), [("EVENTO_CORPORATIVO", "baja")])
        self.assertEqual(self.reglas(self.escanear("AAPL")), [])
        alerta = self.cliente.get("/api/monitoring/alerts", headers=self.autorizacion("beto")).get_json()["alerts"]
        self.assertEqual([a["regla"] for a in alerta if a["regla"] == "EVENTO_CORPORATIVO"], ["EVENTO_CORPORATIVO"])
        self.assertIn("AAPL", next(a["mensaje"] for a in alerta if a["regla"] == "EVENTO_CORPORATIVO"))

    def test_el_split_es_de_prioridad_media_y_lo_lejano_o_pasado_no_avisa(self):
        self.subir(archivo(f"AAPL,accion,split,{HOY + timedelta(days=2)},,,4,", f"KO,accion,dividendo,{HOY + timedelta(days=40)},0.5,USD,,",
                           f"KO,accion,dividendo,{HOY - timedelta(days=3)},0.5,USD,,"))
        self.assertEqual(self.reglas(self.escanear("AAPL", "KO")), [("EVENTO_CORPORATIVO", "media")])

    def test_la_ventana_de_aviso_la_define_la_metodologia_de_limites(self):
        self.subir(archivo(self.dividendo("AAPL", dias=30)))
        self.assertEqual(self.reglas(self.escanear("AAPL")), [])
        self.dueno.execute("UPDATE metodologias SET parametros = parametros || '{\"eventos_dias\": 45}'::jsonb WHERE clave = 'limites' AND vigente_hasta IS NULL")
        try:
            self.assertEqual(self.reglas(self.escanear("AAPL")), [("EVENTO_CORPORATIVO", "baja")])
        finally:
            self.dueno.execute("UPDATE metodologias SET parametros = parametros - 'eventos_dias' WHERE clave = 'limites' AND vigente_hasta IS NULL")

    # --- tablero del cliente
    def test_el_tablero_del_cliente_lista_los_eventos_proximos_de_lo_que_tiene(self):
        self.subir(archivo(self.dividendo("AAPL", dias=10), self.dividendo("KO", dias=10), f"AAPL,accion,split,{HOY + timedelta(days=200)},,,2,"))
        with mock.patch("modules.tablero.build_portfolio_view", return_value=vista("AAPL")):
            t = self.cliente.get("/api/tablero", headers=self.autorizacion("beto")).get_json()
        self.assertEqual([(e["simbolo"], e["evento"], e["fecha_ex"]) for e in t["eventos"]], [("AAPL", "dividendo", str(HOY + timedelta(days=10)))])


if __name__ == "__main__":
    unittest.main()
