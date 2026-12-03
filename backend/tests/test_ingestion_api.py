"""API de cargas de datos (/api/ingestion) contra PostgreSQL real: validacion, todo o nada e idempotencia (RF-02).

Requiere TEST_DB_NAME (base desechable: se BORRA su esquema `datil`), TEST_DB_HOST, TEST_DB_PORT, POSTGRES_USER y
POSTGRES_PASSWORD. Desde backend/:  python -I tests/test_ingestion_api.py
"""
import io
import json
import os
import sys
import unittest
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "database" / "migration"))
sys.path.insert(0, str(ROOT / "backend"))

import run_migrations  # noqa: E402

APP_PASSWORD, RO_PASSWORD = "clave-app-de-prueba", "clave-ro-de-prueba"
D = Decimal

PRECIOS = "fuente,codigo,fecha,valor\nbanxico,SERIE_T,2026-12-01,10.5\nbanxico,SERIE_T,2026-12-02,10.75\n"
MOVIMIENTOS = "usuario,fecha_hora,tipo,monto_mxn,nota\nbeto,2026-12-01,deposito,5000,SPEI\nbeto,2026-12-02,retiro,1000.50,\n"
POSICIONES = "usuario,simbolo,tipo,cantidad,fecha_corte,costo_mxn\nbeto,AAPL,accion,10,2026-12-01,1500\nbeto,CETES28,bono,3,2026-12-01,\n"


@unittest.skipUnless(os.environ.get("TEST_DB_NAME"), "define TEST_DB_NAME para correr contra PostgreSQL")
class IngestionApiTest(unittest.TestCase):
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
        for usuario, rol, puesto in (("root", "admin", None), ("ana", "consultor", "Consultor"),
                                     ("beto", "usuario", "Inversionista")):
            cls.ids[usuario] = cls.dueno.execute(
                "INSERT INTO usuarios (usuario, nombre, contrasena_hash, rol, puesto_id)"
                " VALUES (%s, %s, 'x', %s, (SELECT id FROM puestos WHERE nombre = %s)) RETURNING id",
                (usuario, usuario.title(), rol, puesto)).fetchone()["id"]
        cls.serie_id = cls.dueno.execute(
            "INSERT INTO series_mercado (fuente, codigo, nombre, frecuencia) VALUES ('banxico', 'SERIE_T', 'Serie de prueba', 'diaria') RETURNING id"
        ).fetchone()["id"]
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
        self.dueno.execute("SET session_replication_role = replica")
        self.dueno.execute("TRUNCATE posiciones_externas, cargas, movimientos_efectivo, datos_mercado, auditoria_general RESTART IDENTITY CASCADE")
        self.dueno.execute("UPDATE usuarios SET efectivo_mxn = 0")
        self.dueno.execute("SET session_replication_role = origin")

    def subir(self, quien, tipo, contenido, nombre="carga.csv", **extra):
        datos = {"file": (io.BytesIO(contenido.encode("utf-8") if isinstance(contenido, str) else contenido), nombre)}
        if tipo is not None:
            datos["type"] = tipo
        datos.update(extra)
        headers = {"Authorization": f"Bearer {self.tokens[quien]}"} if quien else {}
        return self.cliente.post("/api/ingestion/uploads", data=datos, content_type="multipart/form-data", headers=headers)

    def contar(self, tabla):
        return self.dueno.execute(f"SELECT count(*) AS n FROM {tabla}").fetchone()["n"]

    # --- precios
    def test_una_carga_de_precios_valida_se_aplica_y_queda_registrada(self):
        r = self.subir("root", "precios", PRECIOS)
        self.assertEqual(r.status_code, 201, r.get_json())
        carga = r.get_json()
        self.assertEqual((carga["estado"], carga["filas_total"], carga["filas_aceptadas"], carga["filas_duplicadas"], carga["errores_total"]),
                         ("procesada", 2, 2, 0, 0))
        filas = self.dueno.execute("SELECT fecha, valor FROM datos_mercado WHERE serie_id = %s ORDER BY fecha", (self.serie_id,)).fetchall()
        self.assertEqual([f["valor"] for f in filas], [D("10.5"), D("10.75")])
        self.assertEqual(self.dueno.execute("SELECT enviado_por FROM cargas").fetchone()["enviado_por"], self.ids["root"])

    def test_subir_el_mismo_archivo_otra_vez_no_cambia_nada(self):
        self.assertEqual(self.subir("root", "precios", PRECIOS).status_code, 201)
        r = self.subir("root", "precios", PRECIOS, nombre="otra-vez.csv")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["repetida"])
        self.assertEqual((self.contar("cargas"), self.contar("datos_mercado")), (1, 2))

    def test_el_mismo_dato_en_otro_archivo_cuenta_como_duplicado_y_no_se_vuelve_a_escribir(self):
        self.subir("root", "precios", PRECIOS)
        r = self.subir("root", "precios", PRECIOS + "banxico,SERIE_T,2026-12-03,11\n")
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual((r.get_json()["filas_aceptadas"], r.get_json()["filas_duplicadas"]), (1, 2))
        self.assertEqual(self.contar("datos_mercado"), 3)

    def test_un_valor_distinto_para_una_fecha_ya_cargada_se_rechaza_en_lugar_de_pisarlo(self):
        self.subir("root", "precios", PRECIOS)
        r = self.subir("root", "precios", "fuente,codigo,fecha,valor\nbanxico,SERIE_T,2026-12-01,99\n")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.dueno.execute("SELECT valor FROM datos_mercado WHERE fecha = '2026-12-01'").fetchone()["valor"], D("10.5"))

    def test_una_serie_que_no_existe_se_rechaza(self):
        r = self.subir("root", "precios", "fuente,codigo,fecha,valor\nbanxico,NO_EXISTE,2026-12-01,1\n")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.get_json()["errores"][0]["campo"], "codigo")

    def test_una_fila_mala_rechaza_todo_el_archivo_y_queda_el_registro_de_por_que(self):
        r = self.subir("root", "precios", PRECIOS + "banxico,SERIE_T,ayer,1\n")
        self.assertEqual(r.status_code, 422)
        cuerpo = r.get_json()
        self.assertEqual((cuerpo["estado"], cuerpo["filas_aceptadas"], cuerpo["errores_total"]), ("rechazada", 0, 1))
        self.assertEqual((cuerpo["errores"][0]["fila"], cuerpo["errores"][0]["campo"]), (4, "fecha"))
        self.assertEqual((self.contar("datos_mercado"), self.contar("cargas")), (0, 1))

    def test_un_archivo_rechazado_se_corrige_y_se_vuelve_a_enviar(self):
        self.assertEqual(self.subir("root", "precios", PRECIOS + "banxico,SERIE_T,ayer,1\n").status_code, 422)
        self.assertEqual(self.subir("root", "precios", PRECIOS).status_code, 201)
        self.assertEqual(self.contar("datos_mercado"), 2)

    def test_json_con_rows_tambien_sirve(self):
        cuerpo = json.dumps({"rows": [{"fuente": "banxico", "codigo": "SERIE_T", "fecha": "2026-12-01", "valor": 10.5}]})
        r = self.subir("root", "precios", cuerpo, nombre="precios.json")
        self.assertEqual((r.status_code, r.get_json()["formato"]), (201, "json"))

    # --- movimientos
    def test_los_movimientos_actualizan_el_efectivo_del_cliente(self):
        r = self.subir("root", "movimientos", MOVIMIENTOS)
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(self.dueno.execute("SELECT efectivo_mxn FROM usuarios WHERE usuario = 'beto'").fetchone()["efectivo_mxn"], D("3999.50"))
        movs = self.dueno.execute("SELECT tipo, monto_mxn, hecho_por, nota FROM movimientos_efectivo ORDER BY id").fetchall()
        self.assertEqual([(m["tipo"], m["monto_mxn"]) for m in movs], [("deposito", D("5000")), ("retiro", D("-1000.50"))])
        self.assertEqual({m["hecho_por"] for m in movs}, {self.ids["root"]})

    def test_un_retiro_sin_saldo_rechaza_la_carga_completa(self):
        r = self.subir("root", "movimientos", "usuario,fecha_hora,tipo,monto_mxn\nbeto,2026-12-01,deposito,100\nbeto,2026-12-02,retiro,500\n")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.get_json()["errores"][0]["fila"], 3)
        self.assertEqual(self.contar("movimientos_efectivo"), 0)

    def test_el_retiro_puede_venir_antes_que_el_deposito_en_el_archivo(self):
        r = self.subir("root", "movimientos", "usuario,fecha_hora,tipo,monto_mxn\nbeto,2026-12-02,retiro,500\nbeto,2026-12-01,deposito,600\n")
        self.assertEqual(r.status_code, 201, r.get_json())

    def test_solo_los_clientes_reciben_movimientos(self):
        for quien in ("ana", "nadie"):
            r = self.subir("root", "movimientos", f"usuario,fecha_hora,tipo,monto_mxn\n{quien},2026-12-01,deposito,100\n")
            self.assertEqual((r.status_code, r.get_json()["errores"][0]["campo"]), (422, "usuario"), quien)

    def test_un_movimiento_que_ya_existe_es_duplicado(self):
        self.subir("root", "movimientos", MOVIMIENTOS)
        r = self.subir("root", "movimientos", MOVIMIENTOS + "beto,2026-12-03,deposito,200,\n")
        self.assertEqual((r.status_code, r.get_json()["filas_aceptadas"], r.get_json()["filas_duplicadas"]), (201, 1, 2))
        self.assertEqual(self.contar("movimientos_efectivo"), 3)

    # --- posiciones del custodio
    def test_las_posiciones_del_custodio_se_guardan_para_conciliar(self):
        r = self.subir("root", "posiciones", POSICIONES)
        self.assertEqual(r.status_code, 201, r.get_json())
        filas = self.dueno.execute("SELECT simbolo, tipo, cantidad, costo_mxn FROM posiciones_externas ORDER BY id").fetchall()
        self.assertEqual([(f["simbolo"], f["tipo"], f["cantidad"], f["costo_mxn"]) for f in filas],
                         [("AAPL", "accion", D("10"), D("1500")), ("CETES28", "bono", D("3"), None)])

    def test_posiciones_de_un_simbolo_o_un_cliente_que_no_existen_se_rechazan(self):
        for fila, campo in (("beto,ZZZ,accion,1,2026-12-01", "simbolo"), ("beto,ZZZ,bono,1,2026-12-01", "simbolo"),
                            ("nadie,AAPL,accion,1,2026-12-01", "usuario")):
            r = self.subir("root", "posiciones", f"usuario,simbolo,tipo,cantidad,fecha_corte\n{fila}\n")
            self.assertEqual((r.status_code, r.get_json()["errores"][0]["campo"]), (422, campo), fila)

    # --- quien y como
    def test_solo_el_admin_carga_datos(self):
        self.assertEqual(self.subir("beto", "precios", PRECIOS).status_code, 403)
        self.assertEqual(self.subir("ana", "precios", PRECIOS).status_code, 403)
        self.assertEqual(self.subir(None, "precios", PRECIOS).status_code, 401)
        self.assertEqual(self.contar("cargas"), 0)

    def test_peticiones_mal_formadas(self):
        self.assertEqual(self.subir("root", "pedidos", PRECIOS).status_code, 400)
        self.assertEqual(self.subir("root", None, PRECIOS).status_code, 400)
        self.assertEqual(self.subir("root", "precios", PRECIOS, nombre="carga.xlsx").status_code, 400)
        sin_archivo = self.cliente.post("/api/ingestion/uploads", data={"type": "precios"}, content_type="multipart/form-data",
                                        headers={"Authorization": f"Bearer {self.tokens['root']}"})
        self.assertEqual(sin_archivo.status_code, 400)
        self.assertEqual(self.subir("root", "precios", b"\x00" * (2 * 1024 * 1024 + 1)).status_code, 413)

    def test_un_archivo_vacio_o_que_no_es_utf8_se_rechaza_con_su_registro(self):
        r = self.subir("root", "precios", b"")
        self.assertEqual((r.status_code, r.get_json()["estado"]), (422, "rechazada"))

    # --- consulta y bitacora
    def test_el_historial_de_cargas_y_su_detalle(self):
        self.subir("root", "precios", PRECIOS + "banxico,SERIE_T,ayer,1\n")
        self.subir("root", "precios", PRECIOS)
        auth = {"Authorization": f"Bearer {self.tokens['root']}"}
        lista = self.cliente.get("/api/ingestion/uploads", headers=auth).get_json()["uploads"]
        self.assertEqual([u["estado"] for u in lista], ["procesada", "rechazada"])
        self.assertNotIn("errores", lista[0])
        detalle = self.cliente.get(f"/api/ingestion/uploads/{lista[1]['id']}", headers=auth).get_json()
        self.assertEqual(detalle["errores"][0]["campo"], "fecha")
        self.assertEqual(self.cliente.get("/api/ingestion/uploads/9999", headers=auth).status_code, 404)
        self.assertEqual(self.cliente.get("/api/ingestion/uploads", headers={"Authorization": f"Bearer {self.tokens['beto']}"}).status_code, 403)

    def test_cada_carga_deja_su_huella_en_la_auditoria(self):
        self.subir("root", "precios", PRECIOS)
        self.subir("root", "precios", PRECIOS + "banxico,SERIE_T,ayer,1\n")
        acciones = [a["accion"] for a in self.dueno.execute(
            "SELECT accion FROM auditoria_general WHERE accion LIKE 'carga_%' ORDER BY id").fetchall()]
        self.assertEqual(acciones, ["carga_datos", "carga_rechazada"])


if __name__ == "__main__":
    unittest.main()
