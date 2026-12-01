# -*- coding: utf-8 -*-
"""
Módulo de Formateo e Impresión de Tickets y Apertura de Cajón de Dinero.
Compatible con impresoras térmicas (58mm / 70mm / 80mm), puertos USB, LPT, COM y Spooler de Windows.
Diseñado específicamente para Windows XP SP3, 7, 8, 10 y 11 usando únicamente la librería estándar de Python.
"""

import os
import re
import sys
import datetime
import textwrap
import threading
import time

# Importación segura de ctypes y winreg para Windows XP+
try:
    import ctypes
    from ctypes import wintypes
except ImportError:
    ctypes = None
    wintypes = None

try:
    import winreg
except ImportError:
    winreg = None

# Constantes ESC/POS para Ticketera y Cajón de Dinero
CMD_INIT = b"\x1b\x40"                             # Inicializar impresora (ESC @)
CMD_SELECCIONAR_CP850 = b"\x1b\x74\x02"            # Tabla de caracteres CP850 (Multilingual)
CMD_CORTE_PAPEL = b"\x1d\x56\x00"                  # Corte total de papel (GS V 0)
CMD_CORTE_PARCIAL = b"\x1d\x56\x01"                # Corte parcial de papel (GS V 1)
CMD_AVANCE_LINEAS = b"\n\n\n\n\n"                  # Espacio para que el ticket salga del cortador

# Secuencia estándar para apertura de cajón monedero por puerto RJ11 (DK):
# Un solo pulso de 50ms al Pin 2 (evita sobrecarga de 24V y errores en impresoras térmicas).
CMD_ABRIR_CAJON_PIN2 = b"\x1b\x70\x00\x19\xfa"     # ESC p 0 25 250 (Pin 2)
CMD_ABRIR_CAJON_PIN5 = b"\x1b\x70\x01\x19\xfa"     # ESC p 1 25 250 (Pin 5)
CMD_ABRIR_CAJON = CMD_ABRIR_CAJON_PIN2

# Estructura DOC_INFO_1W y PRINTER_INFO_1W de Windows Spooler
if ctypes and wintypes:
    class DOC_INFO_1W(ctypes.Structure):
        _fields_ = [
            ("pDocName", wintypes.LPWSTR),
            ("pOutputFile", wintypes.LPWSTR),
            ("pDatatype", wintypes.LPWSTR),
        ]

    class PRINTER_INFO_1W(ctypes.Structure):
        _fields_ = [
            ("Flags", wintypes.DWORD),
            ("pDescription", wintypes.LPWSTR),
            ("pName", wintypes.LPWSTR),
            ("pComment", wintypes.LPWSTR),
        ]

    class COMMTIMEOUTS(ctypes.Structure):
        _fields_ = [
            ("ReadIntervalTimeout", wintypes.DWORD),
            ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
            ("ReadTotalTimeoutConstant", wintypes.DWORD),
            ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
            ("WriteTotalTimeoutConstant", wintypes.DWORD),
        ]
else:
    DOC_INFO_1W = None
    PRINTER_INFO_1W = None
    COMMTIMEOUTS = None


# ==========================================================
# CONFIGURACIÓN Y CONSTANTES DE ANCHO DE IMPRESORA TÉRMICA
# ==========================================================
ANCHO_58MM = 32   # Columnas estándar para impresora térmica compacta de 58 mm
ANCHO_70MM = 36   # Columnas estándar para impresora térmica mediana de 70 mm
ANCHO_80MM = 40   # Columnas estándar para impresora térmica grande de 80 mm (compatible 40 a 48)

OPCIONES_ANCHO = (
    (ANCHO_58MM, "58 mm (32 car.)"),
    (ANCHO_70MM, "70 mm (36 car.)"),
    (ANCHO_80MM, "80 mm (40 car.)"),
)

def obtener_opciones_ancho():
    """Retorna una lista de tuplas (columnas, etiqueta) con los anchos térmicos soportados."""
    return list(OPCIONES_ANCHO)

def resolver_ancho_ticket(ancho_configurado):
    """
    Normaliza el ancho del ticket al número de columnas correspondiente.
    Soporta la especificación en milímetros (58, 70, 80) o en columnas (32, 36, 40, etc.).
    """
    if ancho_configurado is None:
        return ANCHO_80MM
    try:
        if isinstance(ancho_configurado, str):
            val_limpio = "".join([c for c in ancho_configurado if c.isdigit()])
            val = int(val_limpio) if val_limpio else ANCHO_80MM
        else:
            val = int(ancho_configurado)
    except (ValueError, TypeError):
        return ANCHO_80MM

    # Si se especificó en milímetros:
    if val in (58, 57):
        return ANCHO_58MM
    elif val in (70, 69, 72):
        return ANCHO_70MM
    elif val in (80, 76):
        return ANCHO_80MM

    # Si ya se especificó en número de columnas:
    if val <= 33:
        return ANCHO_58MM
    elif val <= 37:
        return ANCHO_70MM
    else:
        return val


# ==========================================================
# UTILIDADES DE TEXTO Y FORMATEO
# ==========================================================

def centrar_texto(texto, ancho):
    """Centra una línea de texto según el ancho especificado."""
    return texto.center(ancho)

def linea_separadora(caracter="=", ancho=ANCHO_80MM):
    """Genera una línea divisoria."""
    return caracter * ancho

def codificar_para_impresora(texto):
    """
    Codifica el texto en bytes compatibles con la impresora térmica (CP850 / CP437 / Latin-1).
    Evita caracteres extraños en impresoras térmicas de Windows XP.
    """
    try:
        return texto.encode('cp850', errors='replace')
    except Exception:
        try:
            return texto.encode('cp437', errors='replace')
        except Exception:
            try:
                return texto.encode('latin-1', errors='replace')
            except Exception:
                return texto.encode('ascii', errors='replace')

def formatear_cantidad_ticket(cant, max_len=5):
    """
    Formatea la cantidad de forma compacta y legible para ticket térmico.
    Si cabe como entero (ej. 1, 2): '1', '2'.
    Si es decimal: muestra decimales limpios sin ceros redundantes a la derecha.
    Ej: 0.5 -> '0.5' o '0.500'; si excede max_len compacta a '.5' o '.500'.
    """
    try:
        c = float(cant)
        if c.is_integer():
            return "{:.0f}".format(c)
        s = "{:.3f}".format(c).rstrip('0')
        if s.endswith('.'):
            s += '0'
        if len(s) <= max_len:
            return s
        if s.startswith("0.") and len(s) - 1 <= max_len:
            return s[1:]
        return s[:max_len]
    except Exception:
        return str(cant)[:max_len]

def generar_texto_ticket(datos_venta, config=None):
    """
    Genera el formato en texto plano para un ticket de compra adaptado a:
    - 58mm (32 columnas)
    - 70mm (36 columnas)
    - 80mm (40 a 48 columnas)
    datos_venta: dict con 'folio', 'fecha_hora', 'articulos', 'total', 'pago_con', 'cambio', 'metodo_pago'
    config: dict con 'nombre_tienda', 'direccion', 'telefono', 'mensaje_ticket', 'ancho_ticket'
    """
    if config is None:
        config = {}

    ancho = resolver_ancho_ticket(config.get('ancho_ticket', ANCHO_80MM))
    lineas = []

    # Encabezado
    nombre_tienda = config.get('nombre_tienda', 'DULCERIA') if config else 'DULCERIA'
    for nom_linea in textwrap.wrap(nombre_tienda.upper(), width=ancho) or [nombre_tienda.upper()]:
        lineas.append(centrar_texto(nom_linea, ancho))
    if config and config.get('direccion'):
        for dir_linea in textwrap.wrap(config.get('direccion'), width=ancho):
            lineas.append(centrar_texto(dir_linea, ancho))
    if config and config.get('telefono'):
        lineas.append(centrar_texto("Tel: " + config.get('telefono'), ancho))

    lineas.append(linea_separadora("=", ancho))
    folio = datos_venta.get('folio', 'T-00000')
    fecha = datos_venta.get('fecha_hora', '')
    lineas.append("FOLIO: {:<12} CAJA: 1".format(folio))
    lineas.append("FECHA: {}".format(fecha))
    lineas.append(linea_separadora("-", ancho))

    total_piezas = 0

    if ancho <= 32:
        # Formato compacto para impresoras de 58mm (32 columnas exactas)
        # CAN(4) DESC(12) P.U(6) TOTAL(7) -> 4+1+12+1+6+1+7 = 31 <= 32
        lineas.append("{:<4} {:<12} {:>6} {:>7}".format("CANT", "PRODUCTO", "P.U.", "TOTAL"))
        lineas.append(linea_separadora("-", ancho))

        for art in datos_venta.get('articulos', []):
            cant = art.get('cantidad', 1)
            total_piezas += cant
            nombre = art.get('nombre', 'Producto')
            if len(nombre) > 12:
                nombre = nombre[:10] + ".."
            precio = float(art.get('precio', 0.0))
            subtotal = float(art.get('subtotal', cant * precio))
            str_cant = formatear_cantidad_ticket(cant, max_len=4)
            lineas.append("{:<4} {:<12} {:>6.2f} {:>7.2f}".format(str_cant, nombre, precio, subtotal))

        lineas.append(linea_separadora("=", ancho))
        str_total_art = "{:.0f}".format(total_piezas) if float(total_piezas).is_integer() else formatear_cantidad_ticket(total_piezas, max_len=6)
        lineas.append("{:<18} {:>13}".format("TOTAL ARTICULOS:", str_total_art))
        lineas.append("{:<18} ${:>12.2f}".format("TOTAL A PAGAR:", float(datos_venta.get('total', 0.0))))
        lineas.append("{:<18} ${:>12.2f}".format("PAGO CON:", float(datos_venta.get('pago_con', 0.0))))
        lineas.append("{:<18} ${:>12.2f}".format("SU CAMBIO:", float(datos_venta.get('cambio', 0.0))))
        lineas.append(linea_separadora("=", ancho))
    elif ancho <= 37:
        # Formato intermedio para impresoras de 70mm (36 columnas exactas)
        # CANT(5) PRODUCTO(15) P.UNIT(6) TOTAL(7) -> 5+1+15+1+6+1+7 = 35 <= 36
        lineas.append("{:<5} {:<15} {:>6} {:>7}".format("CANT", "PRODUCTO", "P.UNIT", "TOTAL"))
        lineas.append(linea_separadora("-", ancho))

        for art in datos_venta.get('articulos', []):
            cant = art.get('cantidad', 1)
            total_piezas += cant
            nombre = art.get('nombre', 'Producto')
            if len(nombre) > 15:
                nombre = nombre[:13] + ".."
            precio = float(art.get('precio', 0.0))
            subtotal = float(art.get('subtotal', cant * precio))
            str_cant = formatear_cantidad_ticket(cant, max_len=5)
            lineas.append("{:<5} {:<15} {:>6.2f} {:>7.2f}".format(str_cant, nombre, precio, subtotal))

        lineas.append(linea_separadora("=", ancho))
        str_total_art = "{:.0f}".format(total_piezas) if float(total_piezas).is_integer() else formatear_cantidad_ticket(total_piezas, max_len=6)
        lineas.append("{:<20} {:>15}".format("TOTAL ARTICULOS:", str_total_art))
        lineas.append("{:<20} ${:>14.2f}".format("TOTAL A PAGAR:", float(datos_venta.get('total', 0.0))))
        lineas.append("{:<20} ${:>14.2f}".format("PAGO CON:", float(datos_venta.get('pago_con', 0.0))))
        lineas.append("{:<20} ${:>14.2f}".format("SU CAMBIO:", float(datos_venta.get('cambio', 0.0))))
        lineas.append(linea_separadora("=", ancho))
    else:
        # Formato estándar para impresoras de 80mm (40 a 48 columnas)
        w_prod = max(15, ancho - 24)
        header = "{:<6} {:<" + str(w_prod) + "} {:>7} {:>8}"
        lineas.append(header.format("CANT", "PRODUCTO", "P.UNIT", "TOTAL"))
        lineas.append(linea_separadora("-", ancho))

        for art in datos_venta.get('articulos', []):
            cant = art.get('cantidad', 1)
            total_piezas += cant
            nombre = art.get('nombre', 'Producto')
            if len(nombre) > w_prod:
                nombre = nombre[:w_prod - 2] + ".."
            precio = float(art.get('precio', 0.0))
            subtotal = float(art.get('subtotal', cant * precio))
            str_cant = formatear_cantidad_ticket(cant, max_len=6)
            row_fmt = "{:<6} {:<" + str(w_prod) + "} {:>7.2f} {:>8.2f}"
            lineas.append(row_fmt.format(str_cant, nombre, precio, subtotal))

        lineas.append(linea_separadora("=", ancho))
        w_tit = ancho - 15
        fmt_art = "{:>" + str(w_tit) + "} {:>14}"
        fmt_tot = "{:>" + str(w_tit) + "} ${:>13.2f}"
        str_total_art = "{:.0f}".format(total_piezas) if float(total_piezas).is_integer() else formatear_cantidad_ticket(total_piezas, max_len=7)
        lineas.append(fmt_art.format("TOTAL DE ARTICULOS:", str_total_art))
        lineas.append(fmt_tot.format("TOTAL A PAGAR:", float(datos_venta.get('total', 0.0))))
        lineas.append(fmt_tot.format("PAGO CON:", float(datos_venta.get('pago_con', 0.0))))
        lineas.append(fmt_tot.format("SU CAMBIO:", float(datos_venta.get('cambio', 0.0))))
        lineas.append(linea_separadora("=", ancho))

    # Pie de ticket
    mensaje = config.get('mensaje_ticket', '¡Gracias por su preferencia!') if config else '¡Gracias por su preferencia!'
    for parte in mensaje.split("\n"):
        parte = parte.strip()
        if not parte:
            continue
        for sublinea in textwrap.wrap(parte, width=ancho) or [parte]:
            lineas.append(centrar_texto(sublinea, ancho))

    lineas.append("")
    return "\n".join(lineas)

def guardar_ticket_en_archivo(datos_venta, config):
    """Guarda una copia del ticket en la carpeta tickets/ como respaldo."""
    directorio_base = os.path.dirname(os.path.abspath(__file__))
    carpeta_tickets = os.path.join(directorio_base, "tickets")
    if not os.path.exists(carpeta_tickets):
        try:
            os.makedirs(carpeta_tickets)
        except Exception:
            pass

    nombre_archivo = "ticket_{}.txt".format(datos_venta.get('folio', 'sin_folio'))
    ruta_archivo = os.path.join(carpeta_tickets, nombre_archivo)

    texto = generar_texto_ticket(datos_venta, config)
    try:
        with open(ruta_archivo, "w", encoding="utf-8") as f:
            f.write(texto)
        return ruta_archivo
    except Exception:
        try:
            with open(ruta_archivo, "w", encoding="latin-1", errors="replace") as f:
                f.write(texto)
            return ruta_archivo
        except Exception:
            return None

def generar_texto_corte(resumen_caja, movimientos, config=None):
    """
    Genera el formato en texto del Corte de Caja diario adaptado a 58mm, 70mm u 80mm.
    """
    if config is None:
        config = {}

    ancho = resolver_ancho_ticket(config.get('ancho_ticket', ANCHO_80MM))
    lineas = []

    nombre_tienda = config.get('nombre_tienda', 'DULCERIA') if config else 'DULCERIA'
    for nom_linea in textwrap.wrap(nombre_tienda.upper(), width=ancho) or [nombre_tienda.upper()]:
        lineas.append(centrar_texto(nom_linea, ancho))
    lineas.append(centrar_texto("CORTE DE CAJA / CIERRE DE TURNO", ancho))
    lineas.append(linea_separadora("=", ancho))

    lineas.append("TURNO ID: #{}".format(resumen_caja.get('id_turno', 1)))
    lineas.append("APERTURA: {}".format(resumen_caja.get('fecha_inicio', '')))
    lineas.append("CIERRE:   {}".format(resumen_caja.get('fecha_fin') or datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    lineas.append(linea_separadora("-", ancho))

    if ancho <= 32:
        w_etiq = 18
        w_val = 12
        fmt_fila = "{:<" + str(w_etiq) + "} ${:>" + str(w_val) + ".2f}"
        fmt_fila_txt = "{:<" + str(w_etiq) + "}   {:>" + str(w_val) + "}"
    elif ancho <= 37:
        w_etiq = 20
        w_val = 14
        fmt_fila = "{:<" + str(w_etiq) + "} ${:>" + str(w_val) + ".2f}"
        fmt_fila_txt = "{:<" + str(w_etiq) + "}   {:>" + str(w_val - 1) + "}"
    else:
        w_etiq = 25
        w_val = 12
        fmt_fila = "{:<" + str(w_etiq) + "} ${:>" + str(w_val) + ".2f}"
        fmt_fila_txt = "{:<" + str(w_etiq) + "}   {:>" + str(w_val) + "}"

    lineas.append(fmt_fila.format("(+) Fondo Inicial:", float(resumen_caja.get('monto_inicial', 0.0))))
    lineas.append(fmt_fila.format("(+) Ventas Efectivo:", float(resumen_caja.get('total_ventas', 0.0))))
    lineas.append(fmt_fila_txt.format("    Num. Ventas:", resumen_caja.get('num_ventas', 0)))
    lineas.append(fmt_fila.format("(+) Entradas:", float(resumen_caja.get('total_entradas', 0.0))))
    lineas.append(fmt_fila.format("(-) Salidas/Gastos:", float(resumen_caja.get('total_salidas', 0.0))))
    lineas.append(linea_separadora("=", ancho))
    if ancho <= 37:
        lineas.append("TOTAL ESPERADO EN CAJA:")
        lineas.append("{:>{w}}".format("${:.2f}".format(float(resumen_caja.get('dinero_esperado', 0.0))), w=ancho))
    else:
        lineas.append(fmt_fila.format("TOTAL ESPERADO EN CAJA:", float(resumen_caja.get('dinero_esperado', 0.0))))
    lineas.append(linea_separadora("=", ancho))

    lineas.append(fmt_fila.format("Costo Mercancia:", float(resumen_caja.get('total_costo', 0.0))))
    lineas.append(fmt_fila.format("GANANCIA ESTIMADA:", float(resumen_caja.get('ganancia_estimada', 0.0))))
    lineas.append(linea_separadora("-", ancho))

    if movimientos:
        lineas.append(centrar_texto("DETALLE DE MOVIMIENTOS", ancho))
        if ancho <= 32:
            lineas.append("{:<4} {:<16} {:>9}".format("TIPO", "MOTIVO", "MONTO"))
            lineas.append(linea_separadora("-", ancho))
            for mov in movimientos:
                tipo = mov.get('tipo', 'MOV')[:3]
                motivo = mov.get('motivo', '')
                if len(motivo) > 16:
                    motivo = motivo[:14] + ".."
                monto = float(mov.get('monto', 0.0))
                lineas.append("{:<4} {:<16} ${:>8.2f}".format(tipo, motivo, monto))
        elif ancho <= 37:
            lineas.append("{:<5} {:<19} {:>10}".format("TIPO", "MOTIVO", "MONTO"))
            lineas.append(linea_separadora("-", ancho))
            for mov in movimientos:
                tipo = mov.get('tipo', 'MOV')[:5]
                motivo = mov.get('motivo', '')
                if len(motivo) > 19:
                    motivo = motivo[:17] + ".."
                monto = float(mov.get('monto', 0.0))
                lineas.append("{:<5} {:<19} ${:>9.2f}".format(tipo, motivo, monto))
        else:
            lineas.append("{:<8} {:<20} {:>10}".format("TIPO", "MOTIVO", "MONTO"))
            lineas.append(linea_separadora("-", ancho))
            for mov in movimientos:
                tipo = mov.get('tipo', 'MOV')
                motivo = mov.get('motivo', '')
                if len(motivo) > 18:
                    motivo = motivo[:16] + ".."
                monto = float(mov.get('monto', 0.0))
                lineas.append("{:<8} {:<20} ${:>9.2f}".format(tipo, motivo, monto))
        lineas.append(linea_separadora("-", ancho))

    lineas.append("")
    if ancho <= 32:
        lineas.append("Firma: " + ("_" * max(8, ancho - 7)))
    else:
        lineas.append("Firma Responsable: " + ("_" * max(8, ancho - 19)))
    lineas.append("")
    return "\n".join(lineas)

def guardar_corte_en_archivo(resumen_caja, movimientos, config):
    """Guarda el reporte del corte de caja en la carpeta cortes/."""
    directorio_base = os.path.dirname(os.path.abspath(__file__))
    carpeta_cortes = os.path.join(directorio_base, "cortes")
    if not os.path.exists(carpeta_cortes):
        try:
            os.makedirs(carpeta_cortes)
        except Exception:
            pass

    fecha_hoy = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    nombre_archivo = "corte_turno_{}_{}.txt".format(resumen_caja.get('id_turno', 1), fecha_hoy)
    ruta_archivo = os.path.join(carpeta_cortes, nombre_archivo)

    texto = generar_texto_corte(resumen_caja, movimientos, config)
    try:
        with open(ruta_archivo, "w", encoding="utf-8") as f:
            f.write(texto)
        return ruta_archivo
    except Exception:
        try:
            with open(ruta_archivo, "w", encoding="latin-1", errors="replace") as f:
                f.write(texto)
            return ruta_archivo
        except Exception:
            return None


# ==========================================================
# GESTIÓN Y DETECCIÓN DE IMPRESORAS EN WINDOWS XP+
# ==========================================================

def _es_puerto_directo(nombre):
    """Indica si el destino es un puerto físico clásico (LPTx, COMx, PRN)."""
    if not nombre:
        return False
    return bool(re.match(r"^(LPT\d+|COM\d+|PRN):?$", nombre.strip().upper()))


def _normalizar_puerto_directo(nombre):
    """Normaliza 'LPT1:' o 'com1' -> 'LPT1', 'COM1'."""
    return nombre.strip().upper().rstrip(":")


def obtener_impresora_predeterminada():
    """
    Obtiene el nombre de la impresora predeterminada de Windows.
    Utiliza GetDefaultPrinterW de winspool.drv o el registro de Windows.
    """
    if os.name != 'nt' or not ctypes:
        return None

    # Método 1: winspool.drv GetDefaultPrinterW (con firmas Win32 explícitas)
    try:
        winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
        winspool.GetDefaultPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
        winspool.GetDefaultPrinterW.restype = wintypes.BOOL

        tam = wintypes.DWORD(0)
        winspool.GetDefaultPrinterW(None, ctypes.byref(tam))
        if tam.value > 0:
            buf = ctypes.create_unicode_buffer(tam.value)
            if winspool.GetDefaultPrinterW(buf, ctypes.byref(tam)):
                if buf.value:
                    return buf.value.strip()
    except Exception:
        pass

    # Método 2: Registro de Windows (100% compatible con Windows XP)
    if winreg:
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Windows")
            val, _ = winreg.QueryValueEx(key, "Device")
            winreg.CloseKey(key)
            if val:
                nombre = val.split(',')[0].strip()
                if nombre:
                    return nombre
        except Exception:
            pass

    return None

def listar_impresoras_instaladas():
    """
    Retorna la lista de impresoras instaladas en el sistema operativo.
    En Windows consulta EnumPrintersW (winspool.drv) y el Registro como respaldo
    (compatible con XP, 7, 10 y 11, incluyendo impresoras USB y de red).
    """
    impresoras = []
    if os.name != 'nt':
        return ["Impresora de Prueba (Simulador Linux)"]

    # Método 1: API nativa EnumPrintersW (detecta impresoras locales, USB y de red)
    if ctypes and PRINTER_INFO_1W:
        try:
            PRINTER_ENUM_LOCAL = 0x00000002
            PRINTER_ENUM_CONNECTIONS = 0x00000004
            flags = PRINTER_ENUM_LOCAL | PRINTER_ENUM_CONNECTIONS

            winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
            winspool.EnumPrintersW.argtypes = [
                wintypes.DWORD, wintypes.LPWSTR, wintypes.DWORD,
                ctypes.c_void_p, wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)
            ]
            winspool.EnumPrintersW.restype = wintypes.BOOL

            needed = wintypes.DWORD(0)
            returned = wintypes.DWORD(0)
            winspool.EnumPrintersW(flags, None, 1, None, 0, ctypes.byref(needed), ctypes.byref(returned))
            if needed.value > 0:
                buf = ctypes.create_string_buffer(needed.value)
                if winspool.EnumPrintersW(flags, None, 1, buf, needed.value, ctypes.byref(needed), ctypes.byref(returned)):
                    infos = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_1W))
                    for i in range(returned.value):
                        nom = infos[i].pName
                        if nom and nom.strip() and nom.strip() not in impresoras:
                            impresoras.append(nom.strip())
        except Exception:
            pass

    # Método 2: Registro de usuario (HKCU) y de sistema (HKLM) como respaldo
    if winreg:
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows NT\CurrentVersion\Devices")
            idx = 0
            while True:
                try:
                    nombre, _, _ = winreg.EnumValue(key, idx)
                    if nombre and nombre.strip() and nombre.strip() not in impresoras:
                        impresoras.append(nombre.strip())
                    idx += 1
                except OSError:
                    break
            winreg.CloseKey(key)
        except Exception:
            pass

        try:
            key_lm = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Print\Printers")
            idx = 0
            while True:
                try:
                    sub = winreg.EnumKey(key_lm, idx)
                    if sub and sub.strip() and sub.strip() not in impresoras:
                        impresoras.append(sub.strip())
                    idx += 1
                except OSError:
                    break
            winreg.CloseKey(key_lm)
        except Exception:
            pass

    return impresoras

def resolver_nombre_impresora(nombre_configurado):
    """
    Determina la impresora final a usar. Si no se especificó o es 'predeterminada',
    busca la impresora por defecto de Windows.
    """
    if not nombre_configurado or not nombre_configurado.strip():
        return obtener_impresora_predeterminada()

    nom = nombre_configurado.strip()
    nom_lower = nom.lower()

    if "predeterminad" in nom_lower or nom_lower == "default":
        pred = obtener_impresora_predeterminada()
        return pred if pred else nom

    if "ninguna" in nom_lower or "desactivada" in nom_lower:
        return None

    return nom


# ==========================================================
# COMUNICACIÓN DIRECTA CON HARDWARE (SPOOLER, PUERTOS Y ESC/POS)
# ==========================================================

def _describir_error_puerto_win32(puerto, cod_err):
    """Traduce códigos Win32 comunes de puertos LPT/COM a mensajes claros."""
    if cod_err == 2:
        return (
            "El puerto {} no existe o no tiene ninguna impresora conectada (Error 2). "
            "Si su impresora es USB, seleccione el nombre de la impresora en [F5] Ajustes."
        ).format(puerto)
    if cod_err == 5:
        return "Acceso denegado en el puerto {}: otro programa o controlador lo está usando (Error 5).".format(puerto)
    if cod_err in (21, 1167):
        return "La impresora en el puerto {} no está lista o está desconectada (Error {}).".format(puerto, cod_err)
    if cod_err == 87:
        return (
            "El puerto {} rechazó la operación (Error 87). "
            "Si su impresora es USB, seleccione el nombre de la impresora en [F5] Ajustes."
        ).format(puerto)
    if cod_err == 1460:
        return "Tiempo de espera agotado al comunicarse con el puerto {} (Error 1460).".format(puerto)
    return "Error al escribir en puerto {} (código Win32 {}).".format(puerto, cod_err)


def _enviar_a_puerto_directo_windows(puerto_nombre, datos_bytes):
    """
    Escribe datos RAW en un puerto LPT/COM/PRN usando CreateFileW (OPEN_EXISTING)
    en lugar de open(..., 'wb') que falla en Windows con [Errno 22] Invalid argument.
    """
    puerto = _normalizar_puerto_directo(puerto_nombre)
    ruta_dispositivo = r"\\.\{}".format(puerto)

    kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE
    ]
    kernel32.CreateFileW.restype = wintypes.HANDLE

    kernel32.WriteFile.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p
    ]
    kernel32.WriteFile.restype = wintypes.BOOL

    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    FILE_ATTRIBUTE_NORMAL = 0x00000080
    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    hFile = kernel32.CreateFileW(
        ruta_dispositivo,
        GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL,
        None
    )
    if hFile is None or hFile == INVALID_HANDLE_VALUE:
        cod_err = ctypes.get_last_error()
        return False, _describir_error_puerto_win32(puerto, cod_err)

    try:
        # Configurar timeouts si es puerto serie (COMx) para evitar bloqueos indefinidos
        if puerto.startswith("COM") and COMMTIMEOUTS:
            try:
                kernel32.SetCommTimeouts.argtypes = [wintypes.HANDLE, ctypes.POINTER(COMMTIMEOUTS)]
                kernel32.SetCommTimeouts.restype = wintypes.BOOL
                timeouts = COMMTIMEOUTS(0, 0, 0, 10, 4000)
                kernel32.SetCommTimeouts(hFile, ctypes.byref(timeouts))
            except Exception:
                pass

        escrito = wintypes.DWORD(0)
        buffer = ctypes.create_string_buffer(datos_bytes, len(datos_bytes))
        tamano = wintypes.DWORD(len(datos_bytes))
        ok = kernel32.WriteFile(hFile, buffer, tamano, ctypes.byref(escrito), None)
        if not ok:
            cod_err = ctypes.get_last_error()
            return False, _describir_error_puerto_win32(puerto, cod_err)
        if escrito.value < len(datos_bytes):
            return False, "Solo se enviaron {} de {} bytes al puerto {}.".format(escrito.value, len(datos_bytes), puerto)
        return True, "Enviado exitosamente al puerto {}".format(puerto)
    finally:
        kernel32.CloseHandle(hFile)


def enviar_raw_a_impresora(nombre_impresora, datos_bytes, doc_name="Ticket POS"):
    """
    Envía bytes binarios en crudo (RAW ESC/POS) a la impresora.
    Soporta:
    1. Spooler de Windows (winspool.drv) para impresoras USB/Térmicas sin requerir pywin32.
    2. Puertos directos de hardware (LPT1, LPT2, COM1, COM2, COM3, COM4, PRN).
    3. Rutas de red compartidas (\\\\localhost\\Ticketera).
    4. Simulación en entornos de prueba / no-Windows.
    """
    if not datos_bytes:
        return False, "No hay datos para enviar a la impresora."

    if not nombre_impresora or not nombre_impresora.strip():
        return False, "No se ha configurado ninguna impresora."

    nombre_destino = nombre_impresora.strip()

    # Caso 1: En entornos no-Windows (desarrollo/pruebas)
    if os.name != 'nt' or not ctypes:
        return True, "Impresión simulada exitosamente (Entorno no-Windows)"

    # Caso 2: Puertos directos de Windows (LPT1, COM1, PRN) vía Win32 CreateFileW
    if _es_puerto_directo(nombre_destino):
        try:
            return _enviar_a_puerto_directo_windows(nombre_destino, datos_bytes)
        except Exception as e:
            return False, "Error al escribir en puerto {}: {}".format(_normalizar_puerto_directo(nombre_destino), str(e))

    # Caso 3: Impresora de red compartida UNC (\\127.0.0.1\Impresora o \\Equipo\POS)
    if nombre_destino.startswith(r"\\"):
        try:
            with open(nombre_destino, "wb", buffering=0) as f:
                f.write(datos_bytes)
            return True, "Enviado exitosamente a la impresora compartida {}".format(nombre_destino)
        except Exception as e:
            return False, "Error al enviar a impresora compartida {}: {}".format(nombre_destino, str(e))

    # Caso 4: Spooler de Windows mediante winspool.drv (Windows XP SP3 a Windows 11)
    return _enviar_por_spooler_windows(nombre_destino, datos_bytes, doc_name)


# ----------------------------------------------------------
# Verificación del estado real de la impresora y su cola
# ----------------------------------------------------------
# Antes, WritePrinter devolvía "éxito" en cuanto Windows aceptaba el trabajo,
# aunque la impresora estuviera en error (LED rojo) y el trabajo se quedara
# atorado en la cola bloqueando todas las impresiones siguientes.

# Bits de JOB_INFO_1.Status
JOB_STATUS_PAUSED = 0x00000001
JOB_STATUS_ERROR = 0x00000002
JOB_STATUS_DELETING = 0x00000004
JOB_STATUS_OFFLINE = 0x00000020
JOB_STATUS_PAPEROUT = 0x00000040
JOB_STATUS_PRINTED = 0x00000080
JOB_STATUS_DELETED = 0x00000100
JOB_STATUS_BLOCKED_DEVQ = 0x00000200
JOB_STATUS_USER_INTERVENTION = 0x00000400
JOB_STATUS_COMPLETE = 0x00001000
JOB_STATUS_FALLA = (JOB_STATUS_ERROR | JOB_STATUS_OFFLINE | JOB_STATUS_PAPEROUT |
                    JOB_STATUS_BLOCKED_DEVQ | JOB_STATUS_USER_INTERVENTION)
JOB_STATUS_TERMINADO = JOB_STATUS_PRINTED | JOB_STATUS_COMPLETE | JOB_STATUS_DELETED | JOB_STATUS_DELETING

# Bits de PRINTER_INFO_2.Status
PRINTER_STATUS_PAUSED = 0x00000001
PRINTER_STATUS_ERROR = 0x00000002
PRINTER_STATUS_PAPER_JAM = 0x00000008
PRINTER_STATUS_PAPER_OUT = 0x00000010
PRINTER_STATUS_PAPER_PROBLEM = 0x00000040
PRINTER_STATUS_OFFLINE = 0x00000080
PRINTER_STATUS_NOT_AVAILABLE = 0x00001000
PRINTER_STATUS_USER_INTERVENTION = 0x00100000
PRINTER_STATUS_DOOR_OPEN = 0x00400000
PRINTER_ATTRIBUTE_WORK_OFFLINE = 0x00000400

JOB_CONTROL_DELETE = 5

# Tiempo máximo que se espera a que el trabajo salga de la cola de Windows.
# Con el búfer estándar de 4 KB de la TM-U220 un ticket sale de la cola en ~1 s.
ESPERA_COLA_SEG = 8.0

AYUDA_LED_ROJO = (
    "Revise la impresora: si tiene el LED rojo (ERROR) encendido verifique que la tapa "
    "esté bien cerrada, que haya papel y que la cinta esté bien colocada. "
    "Si su impresora NO tiene cortador (ej. EPSON TM-U220D / TM-U220PD), desactive "
    "'Cortar papel automáticamente' en [F5] Ajustes. Después apague y encienda la impresora "
    "y use 'Limpiar Cola de Impresión' en [F5] Ajustes."
)

if ctypes and wintypes:
    class JOB_INFO_1W(ctypes.Structure):
        _fields_ = [
            ("JobId", wintypes.DWORD),
            ("pPrinterName", wintypes.LPWSTR),
            ("pMachineName", wintypes.LPWSTR),
            ("pUserName", wintypes.LPWSTR),
            ("pDocument", wintypes.LPWSTR),
            ("pDatatype", wintypes.LPWSTR),
            ("pStatus", wintypes.LPWSTR),
            ("Status", wintypes.DWORD),
            ("Priority", wintypes.DWORD),
            ("Position", wintypes.DWORD),
            ("TotalPages", wintypes.DWORD),
            ("PagesPrinted", wintypes.DWORD),
            ("Submitted", wintypes.WORD * 8),   # SYSTEMTIME
        ]

    class PRINTER_INFO_2W(ctypes.Structure):
        _fields_ = [
            ("pServerName", wintypes.LPWSTR),
            ("pPrinterName", wintypes.LPWSTR),
            ("pShareName", wintypes.LPWSTR),
            ("pPortName", wintypes.LPWSTR),
            ("pDriverName", wintypes.LPWSTR),
            ("pComment", wintypes.LPWSTR),
            ("pLocation", wintypes.LPWSTR),
            ("pDevMode", ctypes.c_void_p),
            ("pSepFile", wintypes.LPWSTR),
            ("pPrintProcessor", wintypes.LPWSTR),
            ("pDatatype", wintypes.LPWSTR),
            ("pParameters", wintypes.LPWSTR),
            ("pSecurityDescriptor", ctypes.c_void_p),
            ("Attributes", wintypes.DWORD),
            ("Priority", wintypes.DWORD),
            ("DefaultPriority", wintypes.DWORD),
            ("StartTime", wintypes.DWORD),
            ("UntilTime", wintypes.DWORD),
            ("Status", wintypes.DWORD),
            ("cJobs", wintypes.DWORD),
            ("AveragePPM", wintypes.DWORD),
        ]
else:
    JOB_INFO_1W = None
    PRINTER_INFO_2W = None


def _cargar_winspool():
    """Carga winspool.drv con las firmas Win32 explícitas que usa este módulo."""
    winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
    HANDLE, DWORD, BOOL = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL
    PDWORD = ctypes.POINTER(DWORD)

    winspool.OpenPrinterW.argtypes = [wintypes.LPWSTR, ctypes.POINTER(HANDLE), ctypes.c_void_p]
    winspool.OpenPrinterW.restype = BOOL
    winspool.StartDocPrinterW.argtypes = [HANDLE, DWORD, ctypes.c_void_p]
    winspool.StartDocPrinterW.restype = DWORD
    winspool.StartPagePrinter.argtypes = [HANDLE]
    winspool.StartPagePrinter.restype = BOOL
    winspool.WritePrinter.argtypes = [HANDLE, ctypes.c_void_p, DWORD, PDWORD]
    winspool.WritePrinter.restype = BOOL
    winspool.EndPagePrinter.argtypes = [HANDLE]
    winspool.EndPagePrinter.restype = BOOL
    winspool.EndDocPrinter.argtypes = [HANDLE]
    winspool.EndDocPrinter.restype = BOOL
    winspool.ClosePrinter.argtypes = [HANDLE]
    winspool.ClosePrinter.restype = BOOL
    winspool.GetPrinterW.argtypes = [HANDLE, DWORD, ctypes.c_void_p, DWORD, PDWORD]
    winspool.GetPrinterW.restype = BOOL
    winspool.GetJobW.argtypes = [HANDLE, DWORD, DWORD, ctypes.c_void_p, DWORD, PDWORD]
    winspool.GetJobW.restype = BOOL
    winspool.EnumJobsW.argtypes = [HANDLE, DWORD, DWORD, DWORD, ctypes.c_void_p, DWORD, PDWORD, PDWORD]
    winspool.EnumJobsW.restype = BOOL
    winspool.SetJobW.argtypes = [HANDLE, DWORD, DWORD, ctypes.c_void_p, DWORD]
    winspool.SetJobW.restype = BOOL
    return winspool


def _leer_estado_impresora(winspool, hPrinter):
    """Devuelve (Status, Attributes, cJobs) de la impresora o None si no se pudo leer."""
    try:
        needed = wintypes.DWORD(0)
        winspool.GetPrinterW(hPrinter, 2, None, 0, ctypes.byref(needed))
        if needed.value == 0:
            return None
        buf = ctypes.create_string_buffer(needed.value)
        if not winspool.GetPrinterW(hPrinter, 2, buf, needed.value, ctypes.byref(needed)):
            return None
        info = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_2W))[0]
        return info.Status, info.Attributes, info.cJobs
    except Exception:
        return None


def _listar_trabajos(winspool, hPrinter):
    """Devuelve lista de (JobId, documento, Status) de la cola de la impresora."""
    trabajos = []
    try:
        needed = wintypes.DWORD(0)
        returned = wintypes.DWORD(0)
        winspool.EnumJobsW(hPrinter, 0, 255, 1, None, 0, ctypes.byref(needed), ctypes.byref(returned))
        if needed.value == 0:
            return trabajos
        buf = ctypes.create_string_buffer(needed.value)
        if winspool.EnumJobsW(hPrinter, 0, 255, 1, buf, needed.value, ctypes.byref(needed), ctypes.byref(returned)):
            infos = ctypes.cast(buf, ctypes.POINTER(JOB_INFO_1W))
            for i in range(returned.value):
                trabajos.append((infos[i].JobId, infos[i].pDocument or "", infos[i].Status))
    except Exception:
        pass
    return trabajos


def _leer_estado_trabajo(winspool, hPrinter, job_id):
    """Devuelve el Status del trabajo, o None si ya no existe en la cola (ya se envió)."""
    try:
        needed = wintypes.DWORD(0)
        winspool.GetJobW(hPrinter, job_id, 1, None, 0, ctypes.byref(needed))
        if needed.value == 0:
            return None
        buf = ctypes.create_string_buffer(needed.value)
        if not winspool.GetJobW(hPrinter, job_id, 1, buf, needed.value, ctypes.byref(needed)):
            return None
        return ctypes.cast(buf, ctypes.POINTER(JOB_INFO_1W))[0].Status
    except Exception:
        return None


def describir_estado_impresora(status, attributes=0):
    """Traduce los bits de estado de la impresora de Windows a un mensaje en español (o None si está bien)."""
    if attributes & PRINTER_ATTRIBUTE_WORK_OFFLINE:
        return ("Windows tiene la impresora en modo 'Usar impresora sin conexión'. "
                "Abra Impresoras y faxes, haga clic derecho sobre la impresora y desmarque esa opción.")
    if status & PRINTER_STATUS_PAUSED:
        return ("La cola de la impresora está en pausa. Abra Impresoras y faxes, haga clic derecho "
                "sobre la impresora y elija 'Reanudar impresión'.")
    if status & (PRINTER_STATUS_PAPER_OUT | PRINTER_STATUS_PAPER_PROBLEM | PRINTER_STATUS_PAPER_JAM):
        return "La impresora reporta falta de papel o papel atorado."
    if status & PRINTER_STATUS_DOOR_OPEN:
        return "La impresora reporta la tapa abierta."
    if status & (PRINTER_STATUS_OFFLINE | PRINTER_STATUS_NOT_AVAILABLE):
        return "La impresora está apagada, desconectada o fuera de línea."
    if status & (PRINTER_STATUS_ERROR | PRINTER_STATUS_USER_INTERVENTION):
        return "La impresora está en estado de error (LED rojo)."
    return None


def _describir_estado_trabajo(status):
    if status & JOB_STATUS_PAPEROUT:
        return "La impresora reporta falta de papel."
    if status & JOB_STATUS_OFFLINE:
        return "La impresora está apagada, desconectada o fuera de línea."
    if status & (JOB_STATUS_ERROR | JOB_STATUS_USER_INTERVENTION | JOB_STATUS_BLOCKED_DEVQ):
        return "La impresora está en estado de error (LED rojo) y no aceptó el trabajo."
    if status & JOB_STATUS_PAUSED:
        return "El trabajo de impresión quedó en pausa."
    return None


def _enviar_por_spooler_windows(nombre_destino, datos_bytes, doc_name, espera_seg=None):
    """
    Envía datos RAW por el spooler de Windows y VERIFICA que el trabajo realmente
    salga de la cola hacia la impresora. Devuelve (ok, mensaje).
    """
    if espera_seg is None:
        espera_seg = ESPERA_COLA_SEG
    try:
        winspool = _cargar_winspool()

        hPrinter = wintypes.HANDLE()
        if not winspool.OpenPrinterW(nombre_destino, ctypes.byref(hPrinter), None):
            cod_err = ctypes.get_last_error()
            return False, "No se pudo abrir la impresora '{}'. Verifique que esté instalada y encendida. (Error {})".format(nombre_destino, cod_err)

        try:
            # 1. Revisión previa: impresora sin conexión/pausada o trabajos atorados
            estado = _leer_estado_impresora(winspool, hPrinter)
            if estado:
                problema = describir_estado_impresora(estado[0], estado[1])
                if problema and (estado[1] & PRINTER_ATTRIBUTE_WORK_OFFLINE or estado[0] & PRINTER_STATUS_PAUSED):
                    return False, problema
            atorados = [t for t in _listar_trabajos(winspool, hPrinter) if t[2] & JOB_STATUS_FALLA]
            if atorados:
                return False, (
                    "Hay {} trabajo(s) atorado(s) en la cola de Windows (ej. '{}') que bloquean la impresora.\n\n{}"
                ).format(len(atorados), atorados[0][1], AYUDA_LED_ROJO)

            # 2. Envío del trabajo RAW
            doc_info = DOC_INFO_1W()
            doc_info.pDocName = doc_name
            doc_info.pOutputFile = None
            doc_info.pDatatype = "RAW"

            job_id = winspool.StartDocPrinterW(hPrinter, 1, ctypes.byref(doc_info))
            if job_id == 0:
                cod_err = ctypes.get_last_error()
                return False, "No se pudo iniciar el trabajo de impresión en '{}'. (Error {})".format(nombre_destino, cod_err)

            escrito_ok = False
            try:
                if not winspool.StartPagePrinter(hPrinter):
                    cod_err = ctypes.get_last_error()
                    return False, "Error al iniciar página de impresión. (Error {})".format(cod_err)
                try:
                    bytes_escritos = wintypes.DWORD(0)
                    buffer = ctypes.create_string_buffer(datos_bytes, len(datos_bytes))
                    exito = winspool.WritePrinter(hPrinter, buffer, len(datos_bytes), ctypes.byref(bytes_escritos))
                    if not exito:
                        cod_err = ctypes.get_last_error()
                        return False, "Error al enviar los datos a la impresora. (Error {})".format(cod_err)
                    escrito_ok = True
                finally:
                    winspool.EndPagePrinter(hPrinter)
            finally:
                winspool.EndDocPrinter(hPrinter)
                if not escrito_ok:
                    try:
                        winspool.SetJobW(hPrinter, job_id, 0, None, JOB_CONTROL_DELETE)
                    except Exception:
                        pass

            # 3. Verificar que el trabajo salga realmente de la cola
            reloj = time.monotonic if hasattr(time, "monotonic") else time.time
            limite = reloj() + espera_seg
            while True:
                st_job = _leer_estado_trabajo(winspool, hPrinter, job_id)
                if st_job is None or (st_job & JOB_STATUS_TERMINADO):
                    return True, "Impresión enviada correctamente."

                problema = _describir_estado_trabajo(st_job)
                if not problema:
                    est = _leer_estado_impresora(winspool, hPrinter)
                    if est:
                        problema = describir_estado_impresora(est[0], est[1])
                if problema:
                    return False, "{}\n\n{}".format(problema, AYUDA_LED_ROJO)

                if reloj() >= limite:
                    return False, (
                        "El trabajo '{}' sigue en la cola de Windows y la impresora no lo ha recibido.\n\n{}"
                    ).format(doc_name, AYUDA_LED_ROJO)
                time.sleep(0.25)
        finally:
            if hPrinter.value:
                winspool.ClosePrinter(hPrinter)
    except Exception as e:
        return False, "Ocurrió una excepción al imprimir: {}".format(str(e))


def limpiar_cola_impresion(nombre_impresora=None):
    """
    Elimina los trabajos pendientes/atorados en la cola de Windows de la impresora.
    Útil cuando la impresora se quedó con el LED rojo y todo lo demás quedó bloqueado.
    """
    impresora = resolver_nombre_impresora(nombre_impresora)
    if not impresora:
        return False, "No hay impresora seleccionada ni predeterminada en Windows."
    if os.name != 'nt' or not ctypes:
        return True, "Cola de impresión limpiada (simulación en entorno no-Windows)."
    if _es_puerto_directo(impresora) or impresora.startswith("\\\\"):
        return True, "La impresora '{}' no usa cola de Windows; no hay nada que limpiar.".format(impresora)

    try:
        winspool = _cargar_winspool()
        hPrinter = wintypes.HANDLE()
        if not winspool.OpenPrinterW(impresora, ctypes.byref(hPrinter), None):
            return False, "No se pudo abrir la impresora '{}'. (Error {})".format(impresora, ctypes.get_last_error())
        try:
            trabajos = _listar_trabajos(winspool, hPrinter)
            borrados = 0
            for job_id, _doc, _st in trabajos:
                if winspool.SetJobW(hPrinter, job_id, 0, None, JOB_CONTROL_DELETE):
                    borrados += 1
            if not trabajos:
                return True, "La cola de impresión ya estaba vacía."
            if borrados < len(trabajos):
                return False, ("Se eliminaron {} de {} trabajos. Los demás pertenecen a otro usuario; "
                               "bórrelos desde Impresoras y faxes.").format(borrados, len(trabajos))
            return True, "Se eliminaron {} trabajo(s) atorado(s) de la cola de impresión.".format(borrados)
        finally:
            winspool.ClosePrinter(hPrinter)
    except Exception as e:
        return False, "Error al limpiar la cola de impresión: {}".format(str(e))


def ejecutar_en_segundo_plano(funcion, widget=None, callback=None, timeout_seg=20.0):
    """
    Ejecuta una operación de hardware (impresión/cajón) en un hilo secundario
    para no congelar la interfaz Tkinter, con tiempo máximo de espera.
    """
    estado = {"listo": False, "ok": False, "msg": ""}

    def _tarea():
        try:
            ok, msg = funcion()
            estado["ok"] = bool(ok)
            estado["msg"] = msg
        except Exception as e:
            estado["ok"] = False
            estado["msg"] = "Error inesperado de hardware: {}".format(str(e))
        finally:
            estado["listo"] = True

    hilo = threading.Thread(target=_tarea)
    hilo.daemon = True
    hilo.start()

    if widget is None:
        hilo.join(timeout_seg)
        if not estado["listo"]:
            return False, "Tiempo de espera agotado al comunicarse con la impresora."
        return estado["ok"], estado["msg"]

    inicio = time.monotonic() if hasattr(time, "monotonic") else time.time()

    def _revisar():
        try:
            if not widget.winfo_exists():
                return
        except Exception:
            return

        if estado["listo"]:
            if callback:
                callback(estado["ok"], estado["msg"])
            return

        ahora = time.monotonic() if hasattr(time, "monotonic") else time.time()
        if (ahora - inicio) >= timeout_seg:
            if callback:
                callback(False, "Tiempo de espera agotado: la impresora no respondió en {:.0f} segundos.".format(timeout_seg))
            return

        widget.after(60, _revisar)

    widget.after(60, _revisar)
    return None

def abrir_cajon(nombre_impresora=None):
    """
    Envía los pulsos eléctricos ESC/POS para abrir el cajón monedero
    conectado a la impresora térmica (puerto RJ11 / DK).
    """
    impresora = resolver_nombre_impresora(nombre_impresora)
    if not impresora:
        return False, "No hay impresora configurada ni predeterminada en Windows."

    # Comando de inicialización + pulsos para disparar el solenoide del cajón
    datos_cajon = CMD_INIT + CMD_ABRIR_CAJON
    return enviar_raw_a_impresora(impresora, datos_cajon, doc_name="Abrir Cajon")

def generar_bytes_ticket(datos_venta, config, abrir_cajon=False, cortar=True):
    """
    Construye el flujo binario completo en ESC/POS con inicialización,
    texto formateado, corte de papel y apertura de cajón al final (evita caídas de voltaje).
    """
    partes = []

    # 1. Inicializar la impresora
    partes.append(CMD_INIT)

    # 2. Seleccionar tabla de caracteres en español (CP850)
    partes.append(CMD_SELECCIONAR_CP850)

    # 3. Texto del ticket
    texto_ticket = generar_texto_ticket(datos_venta, config)
    partes.append(codificar_para_impresora(texto_ticket))

    # 4. Avance de papel para que el texto rebase la cuchilla
    partes.append(CMD_AVANCE_LINEAS)

    # 5. Comando de corte de papel
    if cortar:
        partes.append(CMD_CORTE_PAPEL)

    # 6. Abrir cajón de dinero al terminar de imprimir (evita caída de 24V simultánea con el cabezal)
    if abrir_cajon:
        partes.append(CMD_ABRIR_CAJON)

    return b"".join(partes)

def _bool_cfg(cfg, clave, defecto=True):
    """Lee de forma segura una bandera booleana desde configuración."""
    if not cfg or clave not in cfg or cfg.get(clave) is None:
        return defecto
    try:
        return bool(int(cfg.get(clave)))
    except (ValueError, TypeError):
        return defecto


def imprimir_ticket(datos_venta, config=None, abrir_cajon_tambien=False):
    """
    Imprime un ticket de venta en la impresora configurada o predeterminada.
    Si abrir_cajon_tambien es True, dispara el solenoide del cajón en el mismo trabajo.
    """
    if config is None:
        import database
        config = database.obtener_configuracion()

    impresora = resolver_nombre_impresora(config.get('impresora', ''))
    if not impresora:
        return False, "No hay impresora seleccionada ni predeterminada en Windows."

    cortar = _bool_cfg(config, 'cortar_papel', True)
    datos_bytes = generar_bytes_ticket(datos_venta, config, abrir_cajon=abrir_cajon_tambien, cortar=cortar)
    folio = datos_venta.get('folio', 'T-00000')

    return enviar_raw_a_impresora(impresora, datos_bytes, doc_name="Ticket {}".format(folio))

def imprimir_corte(resumen_caja, movimientos, config=None):
    """
    Imprime el corte de caja diario en la impresora térmica.
    """
    if config is None:
        import database
        config = database.obtener_configuracion()

    impresora = resolver_nombre_impresora(config.get('impresora', ''))
    if not impresora:
        return False, "No hay impresora seleccionada ni predeterminada en Windows."

    cortar = _bool_cfg(config, 'cortar_papel', True)

    partes = []
    partes.append(CMD_INIT)
    partes.append(CMD_SELECCIONAR_CP850)

    texto_corte = generar_texto_corte(resumen_caja, movimientos, config)
    partes.append(codificar_para_impresora(texto_corte))
    partes.append(CMD_AVANCE_LINEAS)

    if cortar:
        partes.append(CMD_CORTE_PAPEL)

    datos_bytes = b"".join(partes)
    turno_id = resumen_caja.get('id_turno', 1)
    return enviar_raw_a_impresora(impresora, datos_bytes, doc_name="Corte Turno #{}".format(turno_id))

def probar_impresion(nombre_impresora=None, ancho=ANCHO_80MM, cortar=None):
    """
    Imprime un ticket de prueba pequeño para verificar el funcionamiento de la impresora.
    Soporta anchos de 58mm (32 cols), 70mm (36 cols) y 80mm (40 cols).
    Respeta la preferencia de corte de papel para evitar errores en impresoras sin cuchilla.
    """
    impresora = resolver_nombre_impresora(nombre_impresora)
    if not impresora:
        return False, "No se ha seleccionado una impresora para probar."

    if cortar is None:
        try:
            import database
            cfg = database.obtener_configuracion()
            cortar = _bool_cfg(cfg, 'cortar_papel', True)
        except Exception:
            cortar = True

    ancho = resolver_ancho_ticket(ancho)
    lineas = []
    lineas.append(centrar_texto("PRUEBA DE IMPRESORA POS", ancho))
    lineas.append(linea_separadora("=", ancho))
    lineas.append("Impresora: {}".format(impresora[:max(10, ancho - 12)]))
    lineas.append("Fecha/Hora: {}".format(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")))

    etiqueta_papel = "80mm"
    if ancho <= 32:
        etiqueta_papel = "58mm"
    elif ancho <= 37:
        etiqueta_papel = "70mm"

    lineas.append("Ancho: {} columnas ({})".format(ancho, etiqueta_papel))
    lineas.append(linea_separadora("-", ancho))
    if ancho <= 32:
        lineas.append(centrar_texto("¡La comunicacion con", ancho))
        lineas.append(centrar_texto("la impresora funciona", ancho))
        lineas.append(centrar_texto("correctamente!", ancho))
    else:
        lineas.append(centrar_texto("¡La comunicacion con la", ancho))
        lineas.append(centrar_texto("impresora funciona correctamente!", ancho))
    lineas.append(linea_separadora("=", ancho))
    lineas.append("\n")

    partes = [
        CMD_INIT,
        CMD_SELECCIONAR_CP850,
        codificar_para_impresora("\n".join(lineas)),
        CMD_AVANCE_LINEAS,
    ]
    if cortar:
        partes.append(CMD_CORTE_PAPEL)
    return enviar_raw_a_impresora(impresora, b"".join(partes), doc_name="Prueba Impresora")

def probar_cajon(nombre_impresora=None):
    """
    Envía únicamente la señal de apertura de cajón para verificar la conexión RJ11.
    """
    return abrir_cajon(nombre_impresora)
