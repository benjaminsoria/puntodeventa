# -*- coding: utf-8 -*-
"""
Pruebas automáticas para verificar la lógica de negocio, base de datos y corte de caja.
"""

import os
import tempfile
import unittest
import database
import ticket as modulo_ticket

# Las pruebas no deben escribir en el registro real de la tienda
modulo_ticket.ARCHIVO_LOG_IMPRESION = os.path.join(tempfile.gettempdir(), "pos_test_impresora_errores.log")

class TestPuntoDeVenta(unittest.TestCase):

    def setUp(self):
        # Usar una base de datos de prueba
        self.db_path = database.obtener_ruta_db()
        database.inicializar_db()

    def test_catalogo_inicial(self):
        productos = database.obtener_todos_los_productos()
        self.assertGreaterEqual(len(productos), 10, "Deben existir productos precargados.")

        # Verificar búsqueda por código
        p = database.buscar_producto_por_codigo("101")
        self.assertIsNotNone(p)
        self.assertIn("Mazapán", p['nombre'])

    def test_abrir_turno_y_venta(self):
        # Asegurar que hay turno abierto
        turno = database.obtener_turno_actual()
        if not turno:
            exito, id_turno = database.abrir_turno(200.0, "Fondo de prueba")
            self.assertTrue(exito)
        else:
            id_turno = turno['id']

        # Producto para vender
        p = database.buscar_producto_por_codigo("101") # Mazapan 7.00, stock inicial
        stock_original = p['stock']

        carrito = [{
            'id': p['id'],
            'codigo': p['codigo'],
            'nombre': p['nombre'],
            'precio': p['precio_venta'],
            'costo': p['precio_costo'],
            'cantidad': 2
        }]

        # Total venta = 14.00, Pago con 20.00, Cambio = 6.00
        exito, msg, ticket = database.registrar_venta(id_turno, carrito, 20.0, "Efectivo")
        self.assertTrue(exito)
        self.assertEqual(ticket['total'], 14.00)
        self.assertEqual(ticket['cambio'], 6.00)

        # Verificar que el stock se descontó
        p_actualizado = database.buscar_producto_por_codigo("101")
        self.assertEqual(p_actualizado['stock'], stock_original - 2)

        # Verificar resumen de caja
        resumen = database.calcular_resumen_caja(id_turno)
        self.assertGreaterEqual(resumen['total_ventas'], 14.00)

        # Probar cancelación de venta
        exito_cancel, msg_cancel = database.cancelar_venta(ticket['id_venta'], "Prueba de error")
        self.assertTrue(exito_cancel)

        # Verificar que el stock se restableció
        p_restablecido = database.buscar_producto_por_codigo("101")
        self.assertEqual(p_restablecido['stock'], stock_original)

    def test_tickets_y_cortes(self):
        import ticket
        cfg = database.obtener_configuracion()
        datos_venta = {
            'folio': 'T-99999',
            'fecha_hora': '2026-11-05 10:00:00',
            'total': 25.50,
            'pago_con': 50.00,
            'cambio': 24.50,
            'articulos': [
                {'nombre': 'Mazapán de la Rosa', 'cantidad': 2, 'precio': 7.00, 'subtotal': 14.00},
                {'nombre': 'Pelón Pelo Rico', 'cantidad': 1, 'precio': 11.50, 'subtotal': 11.50}
            ]
        }
        texto_t = ticket.generar_texto_ticket(datos_venta, cfg)
        self.assertIn("T-99999", texto_t)
        self.assertIn("TOTAL A PAGAR", texto_t)

        ruta_t = ticket.guardar_ticket_en_archivo(datos_venta, cfg)
        self.assertIsNotNone(ruta_t)
        self.assertTrue(os.path.exists(ruta_t))

        # Probar ticket con formato de 70mm (36 columnas)
        cfg_70 = dict(cfg)
        cfg_70['ancho_ticket'] = 36
        texto_t_70 = ticket.generar_texto_ticket(datos_venta, cfg_70)
        self.assertIn("T-99999", texto_t_70)
        self.assertIn("TOTAL A PAGAR", texto_t_70)
        for linea in texto_t_70.split("\n"):
            self.assertLessEqual(len(linea), 36)

        # Probar que especificar '70' o '70mm' normaliza correctamente a 36 columnas
        self.assertEqual(ticket.resolver_ancho_ticket(70), 36)
        self.assertEqual(ticket.resolver_ancho_ticket("70mm"), 36)
        self.assertEqual(ticket.resolver_ancho_ticket(36), 36)

        cfg_70_str = dict(cfg)
        cfg_70_str['ancho_ticket'] = "70"
        texto_t_70_str = ticket.generar_texto_ticket(datos_venta, cfg_70_str)
        for linea in texto_t_70_str.split("\n"):
            self.assertLessEqual(len(linea), 36)

        # Probar corte de caja
        resumen = {
            'id_turno': 99,
            'fecha_inicio': '2026-11-05 08:00:00',
            'fecha_fin': '2026-11-05 20:00:00',
            'monto_inicial': 200.0,
            'num_ventas': 15,
            'total_ventas': 850.0,
            'total_costo': 500.0,
            'ganancia_estimada': 350.0,
            'total_entradas': 50.0,
            'total_salidas': 100.0,
            'dinero_esperado': 1000.0
        }
        movs = [{'tipo': 'SALIDA', 'motivo': 'Pago a repartidor', 'monto': 100.0}]
        texto_c = ticket.generar_texto_corte(resumen, movs, cfg)
        self.assertIn("CORTE DE CAJA", texto_c)
        self.assertIn("TOTAL ESPERADO EN CAJA", texto_c)

        # Probar corte de caja con formato 70mm
        texto_c_70 = ticket.generar_texto_corte(resumen, movs, cfg_70)
        self.assertIn("CORTE DE CAJA", texto_c_70)
        self.assertIn("TOTAL ESPERADO EN CAJA", texto_c_70)
        for linea in texto_c_70.split("\n"):
            self.assertLessEqual(len(linea), 36)

        ruta_c = ticket.guardar_corte_en_archivo(resumen, movs, cfg)
        self.assertIsNotNone(ruta_c)
        self.assertTrue(os.path.exists(ruta_c))

    def test_respaldo(self):
        exito, ruta = database.crear_respaldo()
        self.assertTrue(exito)
        self.assertTrue(os.path.exists(ruta))

    def test_impresora_y_cajon(self):
        import ticket

        # 1. Probar guardar y recuperar configuración con periféricos
        database.guardar_configuracion(
            nombre="Dulcería Test",
            telefono="55-0000-0000",
            direccion="Calle 123",
            mensaje="Gracias!",
            ancho=32,
            impresora="POS-58",
            imprimir_automatico=1,
            abrir_cajon_automatico=1,
            cortar_papel=1
        )
        cfg = database.obtener_configuracion()
        self.assertEqual(cfg['impresora'], "POS-58")
        self.assertEqual(cfg['ancho_ticket'], 32)
        self.assertEqual(cfg['imprimir_automatico'], 1)
        self.assertEqual(cfg['abrir_cajon_automatico'], 1)

        # 2. Probar generación de bytes para 58mm y 80mm
        datos_venta = {
            'folio': 'T-00002',
            'fecha_hora': '2026-11-07 12:00:00',
            'total': 20.00,
            'pago_con': 50.00,
            'cambio': 30.00,
            'articulos': [
                {'nombre': 'Paleta Payaso', 'cantidad': 1, 'precio': 18.00, 'subtotal': 18.00},
                {'nombre': 'Bubbaloo', 'cantidad': 1, 'precio': 2.00, 'subtotal': 2.00}
            ]
        }

        # Con cajón; nunca se envía el comando de corte automático (GS V)
        bytes_con_cajon = ticket.generar_bytes_ticket(datos_venta, cfg, abrir_cajon=True)
        self.assertIn(ticket.CMD_INIT, bytes_con_cajon)
        self.assertIn(ticket.CMD_ABRIR_CAJON, bytes_con_cajon)
        self.assertNotIn(b"\x1d\x56", bytes_con_cajon)
        self.assertIn(b"TOTAL A PAGAR", bytes_con_cajon)

        # Sin cajón
        bytes_sin_cajon = ticket.generar_bytes_ticket(datos_venta, cfg, abrir_cajon=False)
        self.assertNotIn(ticket.CMD_ABRIR_CAJON, bytes_sin_cajon)
        self.assertNotIn(b"\x1d\x56", bytes_sin_cajon)

        # 3. Probar envío de apertura de cajón
        ok_cajon, msg_cajon = ticket.abrir_cajon("POS-58")
        self.assertTrue(ok_cajon)

        # 4. Probar envío de ticket
        ok_imp, msg_imp = ticket.imprimir_ticket(datos_venta, cfg, abrir_cajon_tambien=True)
        self.assertTrue(ok_imp)

        # 5. Probar prueba de impresora y cajón (58mm, 70mm y 80mm)
        ok_test_imp, _ = ticket.probar_impresion("POS-58", 32)
        self.assertTrue(ok_test_imp)
        ok_test_imp_70, _ = ticket.probar_impresion("POS-70", 36)
        self.assertTrue(ok_test_imp_70)
        ok_test_imp_70_mm, _ = ticket.probar_impresion("POS-70", 70)
        self.assertTrue(ok_test_imp_70_mm)
        ok_test_caj, _ = ticket.probar_cajon("POS-58")
        self.assertTrue(ok_test_caj)

        # Verificar opciones de ancho disponibles
        opciones = ticket.obtener_opciones_ancho()
        anchos_disponibles = [op[0] for op in opciones]
        self.assertIn(32, anchos_disponibles)
        self.assertIn(36, anchos_disponibles)
        self.assertIn(40, anchos_disponibles)
        self.assertEqual(ticket.ANCHO_70MM, 36)

        # 6. Probar reconstrucción de ticket para reimpresión
        turno = database.obtener_turno_actual()
        if not turno:
            _, id_turno = database.abrir_turno(100.0, "Turno Test")
        else:
            id_turno = turno['id']

        carrito = [{'id': 1, 'codigo': '101', 'nombre': 'Mazapan', 'precio': 7.0, 'costo': 4.0, 'cantidad': 1, 'subtotal': 7.0}]
        exito_v, _, dt = database.registrar_venta(id_turno, carrito, 10.0, "Efectivo")
        self.assertTrue(exito_v)

        datos_reimp = database.preparar_datos_ticket_desde_venta(dt['id_venta'])
        self.assertIsNotNone(datos_reimp)
        self.assertEqual(datos_reimp['folio'], dt['folio'])
        self.assertEqual(len(datos_reimp['articulos']), 1)

        ok_reimp, _ = ticket.imprimir_ticket(datos_reimp, cfg, abrir_cajon_tambien=False)
        self.assertTrue(ok_reimp)

        # Restaurar configuración por defecto para no alterar la BD de producción
        database.guardar_configuracion(
            nombre="Dulcería La Bendición",
            telefono="55-1234-5678",
            direccion="Av. Principal #123, Col. Centro",
            mensaje="¡Gracias por su compra! Vuelva pronto.",
            ancho=40,
            impresora="",
            imprimir_automatico=1,
            abrir_cajon_automatico=1,
            cortar_papel=1
        )

    def test_etiquetas_doc_exportacion(self):
        import etiquetas
        import datetime

        # 1. Verificar dimensiones especificadas (1.5 cm de alto por 5.0 cm de ancho)
        self.assertEqual(etiquetas.COLUMNAS_POR_HOJA, 4)
        self.assertEqual(etiquetas.FILAS_POR_HOJA, 17)
        self.assertEqual(etiquetas.ETIQUETAS_POR_HOJA, 68)
        self.assertEqual(etiquetas.ANCHO_ETIQUETA_TWIPS, 2835)  # 5.0 cm exactos (5 * 567)
        self.assertEqual(etiquetas.ALTO_ETIQUETA_TWIPS, 850)    # 1.5 cm exactos (1.5 * 567)

        # 2. Verificar función de escape para acentos y caracteres especiales
        texto_prueba = "Mazapán & Piñata de Café (100% Güero)"
        texto_escapado = etiquetas.escapar_rtf(texto_prueba)
        self.assertTrue(all(ord(c) < 128 for c in texto_escapado), "El RTF generado debe ser 100% ASCII seguro.")
        self.assertIn(r"\'e1", texto_escapado)  # á
        self.assertIn(r"\'f1", texto_escapado)  # ñ

        # 3. Probar formateo de precios
        self.assertEqual(etiquetas.formatear_precio(15), "$15.00")
        self.assertEqual(etiquetas.formatear_precio(7.5), "$7.50")
        self.assertEqual(etiquetas.formatear_precio("12.50"), "$12.50")

        # 4. Probar generación de RTF con lista de productos
        prods = [
            {'nombre': 'Paleta Payaso', 'precio_venta': 18.00},
            {'nombre': 'Mazapán de la Rosa 28g', 'precio_venta': 7.00},
            {'nombre': 'Bubbaloo Fresa', 'precio_venta': 2.00}
        ]
        rtf_doc = etiquetas.generar_rtf_etiquetas(prods, copias_por_producto=1)
        self.assertIsNotNone(rtf_doc)
        self.assertIn(r"{\rtf1", rtf_doc)
        self.assertIn("Paleta Payaso", rtf_doc)
        self.assertIn("$18.00", rtf_doc)
        self.assertIn(r"\trrh-850", rtf_doc)  # Altura fija de 1.5 cm

        # 5. Probar exportación a archivo en el Escritorio
        exito, msg, ruta = etiquetas.exportar_etiquetas_escritorio(prods, copias_por_producto=2)
        self.assertTrue(exito)
        self.assertIsNotNone(ruta)
        self.assertTrue(os.path.exists(ruta))

        # Verificar nombre de archivo: etiquetas_YYYY-MM-DD.doc
        hoy = datetime.datetime.now().strftime("%Y-%m-%d")
        self.assertIn("etiquetas_{}".format(hoy), os.path.basename(ruta))
        self.assertTrue(ruta.endswith(".doc"))

        # 6. Probar lista vacía
        exito_vacia, msg_vacia, ruta_vacia = etiquetas.exportar_etiquetas_escritorio([])
        self.assertFalse(exito_vacia)
        self.assertIsNone(ruta_vacia)

    def test_interpretar_y_formatear_cantidades(self):
        import ventas
        # Probar parseo de cantidades decimales y formatos de peso
        self.assertEqual(ventas.interpretar_cantidad(".500"), 0.5)
        self.assertEqual(ventas.interpretar_cantidad("0.5"), 0.5)
        self.assertEqual(ventas.interpretar_cantidad("0,500"), 0.5)
        self.assertEqual(ventas.interpretar_cantidad(",250"), 0.25)
        self.assertEqual(ventas.interpretar_cantidad("500g"), 0.5)
        self.assertEqual(ventas.interpretar_cantidad("250 gr"), 0.25)
        self.assertEqual(ventas.interpretar_cantidad("100 gramos"), 0.1)
        self.assertEqual(ventas.interpretar_cantidad("1/2"), 0.5)
        self.assertEqual(ventas.interpretar_cantidad("1/4"), 0.25)
        self.assertEqual(ventas.interpretar_cantidad("3/4"), 0.75)
        self.assertEqual(ventas.interpretar_cantidad("1.5 kg"), 1.5)
        self.assertEqual(ventas.interpretar_cantidad("2"), 2.0)
        self.assertEqual(ventas.interpretar_cantidad(""), 1.0)
        self.assertIsNone(ventas.interpretar_cantidad("abc", valor_defecto=None))

        # Probar formateo para vista de usuario
        self.assertEqual(ventas.formatear_cantidad(1.0), "1")
        self.assertEqual(ventas.formatear_cantidad(2), "2")
        self.assertEqual(ventas.formatear_cantidad(0.5), "0.500")
        self.assertEqual(ventas.formatear_cantidad(0.25), "0.250")
        self.assertEqual(ventas.formatear_cantidad(1.25), "1.250")

    def test_venta_articulo_no_catalogado_medio_kilo(self):
        # Caso de uso del usuario: Dulces sueltos, precio kilo $200, cantidad .500 gramos, subtotal $100
        turno = database.obtener_turno_actual()
        if not turno:
            exito, id_turno = database.abrir_turno(150.0, "Turno prueba no catalogado")
            self.assertTrue(exito)
        else:
            id_turno = turno['id']

        carrito = [{
            'id': None,
            'codigo': 'MANUAL',
            'nombre': 'Dulces sueltos a granel',
            'precio': 200.0,
            'costo': 0.0,
            'cantidad': 0.500,
            'subtotal': 100.0
        }]

        # Paga con $100.00 exacto
        exito, msg, dt = database.registrar_venta(id_turno, carrito, 100.0, "Efectivo")
        self.assertTrue(exito)
        self.assertEqual(dt['total'], 100.00)
        self.assertEqual(dt['cambio'], 0.00)
        id_venta = dt['id_venta']

        # Verificar detalle en BD
        detalles = database.obtener_detalle_venta(id_venta)
        self.assertEqual(len(detalles), 1)
        det = detalles[0]
        self.assertIsNone(det['id_producto'])
        self.assertEqual(det['codigo'], 'MANUAL')
        self.assertEqual(det['nombre_producto'], 'Dulces sueltos a granel')
        self.assertAlmostEqual(det['cantidad'], 0.500)
        self.assertEqual(det['precio_unitario'], 200.0)
        self.assertEqual(det['subtotal'], 100.0)

        # Probar reimpresión
        datos_reimp = database.preparar_datos_ticket_desde_venta(id_venta)
        self.assertIsNotNone(datos_reimp)
        self.assertEqual(datos_reimp['total'], 100.0)
        self.assertEqual(len(datos_reimp['articulos']), 1)
        self.assertEqual(datos_reimp['articulos'][0]['nombre'], 'Dulces sueltos a granel')
        self.assertAlmostEqual(datos_reimp['articulos'][0]['cantidad'], 0.500)

        # Probar cancelación (no debe fallar aunque id_producto sea None)
        exito_cancel, msg_cancel = database.cancelar_venta(id_venta, "Prueba cancelación artículo no catalogado")
        self.assertTrue(exito_cancel)

    def test_venta_mixta_catalogado_y_no_catalogado(self):
        # Venta combinada: 1 Mazapán del catálogo + .500 kg de dulces a granel ($200/kg)
        turno = database.obtener_turno_actual()
        if not turno:
            _, id_turno = database.abrir_turno(100.0, "Turno mixto")
        else:
            id_turno = turno['id']

        p_mazapan = database.buscar_producto_por_codigo("101")
        stock_antes = p_mazapan['stock']

        carrito = [
            {
                'id': p_mazapan['id'],
                'codigo': p_mazapan['codigo'],
                'nombre': p_mazapan['nombre'],
                'precio': p_mazapan['precio_venta'], # 7.00
                'costo': p_mazapan['precio_costo'],
                'cantidad': 1,
                'subtotal': p_mazapan['precio_venta']
            },
            {
                'id': None,
                'codigo': 'MANUAL',
                'nombre': 'Gomitas surtidas sueltas',
                'precio': 200.0,
                'costo': 0.0,
                'cantidad': 0.5,
                'subtotal': 100.0
            }
        ]

        total_esperado = round(p_mazapan['precio_venta'] + 100.0, 2)
        exito, msg, dt = database.registrar_venta(id_turno, carrito, 200.0, "Efectivo")
        self.assertTrue(exito)
        self.assertEqual(dt['total'], total_esperado)
        self.assertEqual(dt['cambio'], round(200.0 - total_esperado, 2))

        # Verificar que el stock de Mazapán se descontó en 1
        p_despues = database.buscar_producto_por_codigo("101")
        self.assertEqual(p_despues['stock'], stock_antes - 1)

        # Generar tickets en 58mm, 70mm y 80mm
        import ticket
        cfg = database.obtener_configuracion()

        # 58mm
        cfg_58 = dict(cfg, ancho_ticket=32)
        t_58 = ticket.generar_texto_ticket(dt, cfg_58)
        self.assertIn("Gomitas su", t_58)
        self.assertIn("TOTAL A PAGAR", t_58)
        for linea in t_58.split("\n"):
            self.assertLessEqual(len(linea), 32)

        # 70mm
        cfg_70 = dict(cfg, ancho_ticket=36)
        t_70 = ticket.generar_texto_ticket(dt, cfg_70)
        self.assertIn("Gomitas surt", t_70)
        for linea in t_70.split("\n"):
            self.assertLessEqual(len(linea), 36)

        # 80mm
        cfg_80 = dict(cfg, ancho_ticket=40)
        t_80 = ticket.generar_texto_ticket(dt, cfg_80)
        self.assertIn("Gomitas surtid", t_80)
        for linea in t_80.split("\n"):
            self.assertLessEqual(len(linea), 40)

        # Cancelar venta y verificar que Mazapán regresa a su stock
        database.cancelar_venta(dt['id_venta'], "Restablecer prueba")
        p_restaurado = database.buscar_producto_por_codigo("101")
        self.assertEqual(p_restaurado['stock'], stock_antes)

    def test_puertos_comandos_escpos_y_segundo_plano(self):
        import time
        import ticket

        # 1. Detección estricta de puertos directos (evita confundir nombres de impresoras)
        self.assertTrue(ticket._es_puerto_directo("LPT1"))
        self.assertTrue(ticket._es_puerto_directo("lpt1:"))
        self.assertTrue(ticket._es_puerto_directo("COM3"))
        self.assertTrue(ticket._es_puerto_directo("PRN"))
        self.assertFalse(ticket._es_puerto_directo("Compumax POS-58"))
        self.assertFalse(ticket._es_puerto_directo("POS-80"))
        self.assertEqual(ticket._normalizar_puerto_directo("lpt1:"), "LPT1")

        # 2. Mensajes claros para errores Win32 comunes en puertos LPT/COM
        msg_err2 = ticket._describir_error_puerto_win32("LPT1", 2)
        self.assertIn("LPT1", msg_err2)
        self.assertIn("USB", msg_err2)
        msg_err87 = ticket._describir_error_puerto_win32("LPT1", 87)
        self.assertIn("USB", msg_err87)

        # 3. Pulso único de cajón (sin ráfaga DLE DC4 de 500ms) y al final del ticket
        self.assertNotIn(b"\x10\x14\x01\x00\x05", ticket.CMD_ABRIR_CAJON)
        datos_v = {
            'folio': 'T-88888',
            'fecha_hora': '2026-11-26 12:00:00',
            'total': 10.0,
            'pago_con': 20.0,
            'cambio': 10.0,
            'articulos': [{'nombre': 'Mazapan', 'cantidad': 1, 'precio': 10.0, 'subtotal': 10.0}]
        }
        bytes_t = ticket.generar_bytes_ticket(datos_v, {'ancho_ticket': 40}, abrir_cajon=True)
        self.assertTrue(bytes_t.endswith(ticket.CMD_ABRIR_CAJON))

        # 4. probar_impresion y corte de caja nunca envían corte automático (GS V)
        captura = []
        original_enviar = ticket.enviar_raw_a_impresora
        try:
            def fake_enviar(nombre, datos, doc_name="Ticket POS"):
                captura.append((nombre, datos, doc_name))
                return True, "OK"

            ticket.enviar_raw_a_impresora = fake_enviar
            ok_prueba, _ = ticket.probar_impresion("POS-58", 32)
            self.assertTrue(ok_prueba)
            self.assertNotIn(b"\x1d\x56", captura[-1][1])

            ok_corte, _ = ticket.imprimir_corte({'id_turno': 1}, [], {'impresora': 'POS-58', 'ancho_ticket': 32})
            self.assertTrue(ok_corte)
            self.assertNotIn(b"\x1d\x56", captura[-1][1])
        finally:
            ticket.enviar_raw_a_impresora = original_enviar

        # 5. Ejecución en segundo plano con resultado y timeout
        ok_bg, msg_bg = ticket.ejecutar_en_segundo_plano(lambda: (True, "Listo"), timeout_seg=2.0)
        self.assertTrue(ok_bg)
        self.assertEqual(msg_bg, "Listo")

        ok_to, msg_to = ticket.ejecutar_en_segundo_plano(lambda: (time.sleep(0.3) or True, "Tarde"), timeout_seg=0.05)
        self.assertFalse(ok_to)
        self.assertIn("Tiempo de espera", msg_to)

    def test_estado_cola_sin_falsas_alarmas(self):
        """El 'Error' pasajero de Windows mientras la impresora imprime NO debe reportarse."""
        import datetime
        import ticket
        # Error genérico (impresora ocupada / búfer lleno) -> no es problema
        self.assertIsNone(ticket.problema_fisico(
            ticket.JOB_STATUS_ERROR | ticket.JOB_STATUS_USER_INTERVENTION | ticket.JOB_STATUS_BLOCKED_DEVQ,
            ticket.PRINTER_STATUS_ERROR))
        # Problemas físicos claros -> sí se reportan
        self.assertIn("papel", ticket.problema_fisico(ticket.JOB_STATUS_PAPEROUT))
        self.assertIn("tapa", ticket.problema_fisico(0, ticket.PRINTER_STATUS_DOOR_OPEN))
        self.assertIn("apagada", ticket.problema_fisico(ticket.JOB_STATUS_OFFLINE))

        # Antigüedad de trabajos (SYSTEMTIME en UTC)
        hace = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=90)
        st = [hace.year, hace.month, 0, hace.day, hace.hour, hace.minute, hace.second, 0]
        edad = ticket._edad_trabajo_seg(st)
        self.assertTrue(88 < edad < 95)
        self.assertIsNone(ticket._edad_trabajo_seg([0] * 8))

        # Solo los trabajos viejos cuentan como atorados
        trabajos = [
            (1, "Ticket T-1", ticket.JOB_STATUS_ERROR, 90.0),
            (2, "Ticket T-2", ticket.JOB_STATUS_ERROR, 3.0),
            (3, "Ticket T-3", 0, None),
        ]
        self.assertEqual([t[0] for t in ticket.trabajos_atorados(trabajos)], [1])

    def test_registro_de_errores_impresion(self):
        """Las fallas de impresión quedan guardadas con su detalle en el log."""
        import ticket
        ruta = ticket.ARCHIVO_LOG_IMPRESION
        if os.path.exists(ruta):
            os.remove(ruta)

        # Falla real: sin impresora configurada -> se registra como ERROR
        ok, msg = ticket.enviar_raw_a_impresora("", b"hola", doc_name="Ticket T-77777")
        self.assertFalse(ok)
        with open(ruta, encoding="utf-8") as f:
            contenido = f.read()
        self.assertIn("ERROR", contenido)
        self.assertIn("Ticket T-77777", contenido)
        self.assertIn(msg, contenido)

        # Éxito -> también se registra (nivel OK) para saber qué fue lo último enviado
        ok, _ = ticket.enviar_raw_a_impresora("POS-58", ticket.CMD_INIT + b"hola" + ticket.CMD_ABRIR_CAJON,
                                              doc_name="Ticket T-77778")
        self.assertTrue(ok)
        with open(ruta, encoding="utf-8") as f:
            contenido = f.read()
        self.assertIn("| OK | Ticket T-77778", contenido)
        self.assertIn("pulso de apertura de cajón: SÍ", contenido)

        # División en renglones para el envío pausado a LPT1: no pierde bytes ni parte comandos
        tk = ticket.generar_bytes_ticket({"folio": "T-1", "articulos": []}, {"ancho_ticket": 40}, abrir_cajon=True)
        bloques = ticket.dividir_en_renglones(tk)
        self.assertEqual(b"".join(bloques), tk)
        self.assertTrue(all(len(b) <= ticket.MAX_BYTES_BLOQUE for b in bloques))
        self.assertTrue(bloques[0].startswith(ticket.CMD_INIT + ticket.CMD_SELECCIONAR_CP850))
        self.assertIn(ticket.CMD_ABRIR_CAJON, bloques[-1])

        # Estado del puerto paralelo (LPT1)
        self.assertIsNone(ticket.problema_puerto_paralelo(None))
        self.assertIsNone(ticket.problema_puerto_paralelo(0x80 | ticket.PARALLEL_BUSY))
        self.assertIn("papel", ticket.problema_puerto_paralelo(ticket.PARALLEL_PAPER_EMPTY))
        self.assertIn("LED rojo", ticket.problema_puerto_paralelo(ticket.PARALLEL_OFF_LINE))

        # Decodificación legible de los bits de Windows
        self.assertIn("ERROR", ticket._bits_a_texto(ticket.JOB_STATUS_ERROR | 0x10, ticket._NOMBRES_JOB))
        self.assertIn("IMPRIMIENDO", ticket._bits_a_texto(ticket.JOB_STATUS_ERROR | 0x10, ticket._NOMBRES_JOB))
        self.assertIn("vacía", ticket._texto_trabajos([])[0])

        # Rotación al superar el tamaño máximo
        original = ticket.TAMANO_MAX_LOG
        try:
            ticket.TAMANO_MAX_LOG = 10
            ticket.registrar_evento_impresion("ERROR", "Prueba rotación", "POS-58", "x")
            self.assertTrue(os.path.exists(ruta + ".1"))
        finally:
            ticket.TAMANO_MAX_LOG = original
            for r in (ruta, ruta + ".1"):
                if os.path.exists(r):
                    os.remove(r)

if __name__ == '__main__':
    unittest.main()
