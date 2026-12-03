"""Catalogo de monedas contra PostgreSQL real (RF-12): alta y cambio con justificacion y responsable, historial, auditoria,
reglas de baja (MXN y monedas en uso), solo el administrador, evidencia de solo cierre de vigencia y compra solo en monedas activas.

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_monedas_api.py
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"
JUSTIFICACION = "Se habilita para cotizar acciones de ese mercado"


def moneda(codigo="SEK", nombre="Corona sueca", decimales=2, activa=True, justificacion=JUSTIFICACION):
    return {"code": codigo, "name": nombre, "decimals": decimales, "active": activa, "justification": justificacion}


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class MonedasApiTest(unittest.TestCase):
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
        cls.dueno.execute("INSERT INTO acciones_catalogo (simbolo, nombre, moneda) VALUES ('AAPL', 'Apple', 'USD')")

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
        # Vuelve al catalogo de la migracion: borra las versiones hechas por personas y reabre las que se cerraron.
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("DELETE FROM monedas WHERE creada_por IS NOT NULL")
        self.dueno.execute("UPDATE monedas SET vigente_hasta = NULL, activa = TRUE")
        self.dueno.execute("TRUNCATE auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("SET session_replication_role = origin")

    def llamar(self, quien, metodo, ruta, **kw):
        return getattr(self.cliente, metodo)(ruta, headers={"Authorization": f"Bearer {self.tokens[quien]}"}, **kw)

    def cambiar(self, cuerpo, quien="root"):
        return self.llamar(quien, "post", "/api/catalogs/currencies", json=cuerpo)

    def vigentes(self):
        return {m["codigo"]: m for m in self.llamar("root", "get", "/api/catalogs/currencies").get_json()["currencies"]}

    def versiones(self, codigo):
        return self.dueno.execute("SELECT count(*) AS n FROM monedas WHERE codigo = %s", (codigo,)).fetchone()["n"]

    # ------------------------------------------------------------------ consulta
    def test_el_catalogo_trae_las_monedas_de_origen(self):
        vigentes = self.vigentes()
        self.assertEqual({"MXN", "USD", "EUR", "GBP", "JPY", "CAD", "CHF", "BRL", "CNY"}, set(vigentes))
        self.assertEqual(0, vigentes["JPY"]["decimales"])
        self.assertTrue(all(m["activa"] for m in vigentes.values()))

    def test_solo_el_administrador_ve_y_cambia_el_catalogo(self):
        for quien in ("ana", "beto"):
            self.assertEqual(403, self.llamar(quien, "get", "/api/catalogs/currencies").status_code)
            self.assertEqual(403, self.cambiar(moneda(), quien).status_code)
        self.assertEqual(0, self.versiones("SEK"))

    # ------------------------------------------------------------------ alta y cambio
    def test_un_alta_abre_la_primera_version_con_responsable_y_justificacion(self):
        respuesta = self.cambiar(moneda())
        self.assertEqual(201, respuesta.status_code)
        cuerpo = respuesta.get_json()
        self.assertEqual(("SEK", "Corona sueca", 2, True, "root", JUSTIFICACION),
                         (cuerpo["codigo"], cuerpo["nombre"], cuerpo["decimales"], cuerpo["activa"], cuerpo["creada_por"], cuerpo["justificacion"]))
        self.assertIsNone(cuerpo["vigente_hasta"])
        self.assertIn("SEK", self.vigentes())

    def test_un_cambio_cierra_la_version_anterior_y_deja_una_sola_vigente(self):
        self.assertEqual(201, self.cambiar(moneda("JPY", "Yen japonés", 0, activa=False, justificacion="Ya no se opera en Tokio")).status_code)
        historial = self.llamar("root", "get", "/api/catalogs/currencies/jpy").get_json()["versions"]
        self.assertEqual([False, True], [v["activa"] for v in historial])          # la mas nueva primero
        self.assertEqual([None], [v["vigente_hasta"] for v in historial if v["activa"] is False])
        self.assertIsNotNone(historial[1]["vigente_hasta"])
        self.assertEqual(1, self.dueno.execute("SELECT count(*) AS n FROM monedas WHERE codigo = 'JPY' AND vigente_hasta IS NULL").fetchone()["n"])
        self.assertFalse(self.vigentes()["JPY"]["activa"])

    def test_el_cambio_se_audita_con_antes_despues_y_justificacion(self):
        self.cambiar(moneda("JPY", "Yen", 0, justificacion="Se corrige el nombre de la moneda"))
        fila = self.dueno.execute("SELECT usuario_id, accion, objeto_tipo, objeto_id, despues FROM auditoria_general WHERE accion = 'moneda_catalogo'").fetchone()
        self.assertEqual((self.ids["root"], "monedas", "JPY"), (fila["usuario_id"], fila["objeto_tipo"], fila["objeto_id"]))
        self.assertEqual("Yen japonés", fila["despues"]["antes"]["nombre"])
        self.assertEqual("Yen", fila["despues"]["despues"]["nombre"])
        self.assertEqual("Se corrige el nombre de la moneda", fila["despues"]["justificacion"])

    # ------------------------------------------------------------------ lo que se rechaza
    def test_sin_justificacion_o_con_datos_invalidos_no_se_cambia_nada(self):
        for cuerpo in (moneda(justificacion=""), moneda(justificacion="corto"), moneda("SE"), moneda("S1K"), moneda(nombre=""),
                       moneda(decimales=9), moneda(decimales=True), moneda(activa="si")):
            with self.subTest(cuerpo=cuerpo):
                self.assertEqual(400, self.cambiar(cuerpo).status_code)
        self.assertEqual(0, self.versiones("SEK"))

    def test_un_cambio_sin_cambios_se_rechaza(self):
        self.assertEqual(400, self.cambiar(moneda("EUR", "Euro", 2)).status_code)
        self.assertEqual(1, self.versiones("EUR"))

    def test_la_moneda_base_no_se_da_de_baja(self):
        respuesta = self.cambiar(moneda("MXN", "Peso mexicano", 2, activa=False, justificacion="Se intenta apagar la moneda base"))
        self.assertEqual(400, respuesta.status_code)
        self.assertIn("base", respuesta.get_json()["error"])
        self.assertTrue(self.vigentes()["MXN"]["activa"])

    def test_una_moneda_en_uso_no_se_da_de_baja_y_una_sin_uso_si(self):
        respuesta = self.cambiar(moneda("USD", "Dólar estadounidense", 2, activa=False, justificacion="Se intenta apagar el dólar"))
        self.assertEqual(400, respuesta.status_code)
        self.assertIn("1 instrumento", respuesta.get_json()["error"])
        self.assertTrue(self.vigentes()["USD"]["activa"])
        self.assertEqual(201, self.cambiar(moneda("BRL", "Real brasileño", 2, activa=False, justificacion="Sin instrumentos en reales")).status_code)

    def test_historial_de_una_moneda_que_no_existe(self):
        self.assertEqual(404, self.llamar("root", "get", "/api/catalogs/currencies/XXX").status_code)

    # ------------------------------------------------------------------ evidencia
    def test_las_versiones_no_se_reescriben_ni_se_borran(self):
        for sentencia in ("UPDATE monedas SET nombre = 'otro' WHERE codigo = 'USD'", "DELETE FROM monedas WHERE codigo = 'USD'"):
            with self.subTest(sentencia=sentencia), psycopg.connect(
                    host=os.environ["DB_HOST"], port=os.environ["DB_PORT"], dbname=os.environ["DB_NAME"], user="datil_app",
                    password=APP_PASSWORD, options="-c search_path=datil,public", autocommit=True) as app:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    app.execute(sentencia)

    def test_dos_versiones_vigentes_de_una_moneda_no_caben(self):
        with self.assertRaises(psycopg.errors.UniqueViolation):
            self.dueno.execute("INSERT INTO monedas (codigo, nombre, decimales, activa, justificacion) VALUES ('USD', 'Otro dólar', 2, TRUE, 'duplicada')")

    # ------------------------------------------------------------------ efecto en la compra
    def test_no_se_compra_en_una_moneda_dada_de_baja(self):
        self.dueno.execute("UPDATE monedas SET activa = FALSE WHERE codigo = 'USD'")
        orden = {"symbol": "AAPL", "quantity": 1, "asset_type": "accion", "name": "Apple"}
        with mock.patch("modules.trading.get_current_price", return_value={"price": 100.0, "currency": "USD", "change_percent": 0.0, "change_period": "1d"}), \
                mock.patch("modules.trading.get_fx_to_mxn", return_value=17.0):
            respuesta = self.llamar("beto", "post", "/api/trading/buy", json=orden)
        self.assertEqual(400, respuesta.status_code)
        self.assertIn("USD", respuesta.get_json()["error"])
        self.assertEqual(0, self.dueno.execute("SELECT count(*) AS n FROM transacciones").fetchone()["n"])


if __name__ == "__main__":
    unittest.main()
