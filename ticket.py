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
CMD_UNIDIRECCIONAL = b"\x1b\x55\x01"               # ESC U 1: imprimir en un solo sentido (impacto)
CMD_AVANCE_LINEAS = b"\n\n\n\n\n"                  # Espacio para arrancar el ticket en la barra de corte manual
# Nota: el corte automático (GS V) se eliminó: la impresora no tiene cortador y ese
# comando la dejaba en error (LED rojo).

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

# Las líneas de "=" a todo lo ancho son muy densas para la impresora de impacto
# TM-U220: en el diagnóstico del 17/12/2026 una sola línea "=" x 40 bastó para
# dejarla en error (LED rojo, 2 parpadeos). Se reemplazan por "-" (la mitad de puntos).
USAR_SEPARADORES_LIGEROS = True


def linea_separadora(caracter="=", ancho=ANCHO_80MM):
    """Genera una línea divisoria."""
    if USAR_SEPARADORES_LIGEROS and caracter == "=":
        caracter = "-"
    return caracter * ancho

def codificar_para_impresora(texto):
    """
    Quita los espacios al final de cada renglón (el carro de la impresora de impacto no
    tiene que recorrerlos) y codifica el texto para la impresora.
    """
    texto = "\n".join(linea.rstrip() for linea in texto.split("\n"))
    return _codificar(texto)


def _codificar(texto):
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
    if cod_err == 170:
        return ("La impresora en {} dejó de aceptar datos a mitad del ticket (Error 170: ocupada). "
                "Normalmente significa que entró en error (LED rojo) mientras imprimía.").format(puerto)
    if cod_err == 1460:
        return "Tiempo de espera agotado al comunicarse con el puerto {} (Error 1460).".format(puerto)
    return "Error al escribir en puerto {} (código Win32 {}).".format(puerto, cod_err)


# Estado del puerto paralelo (IOCTL_PAR_QUERY_INFORMATION, ntddpar.h). Es lo mismo que usa
# la cola de Windows para saber si una impresora LPT está sin papel o fuera de línea.
IOCTL_PAR_QUERY_INFORMATION = 0x00160004
PARALLEL_PAPER_EMPTY = 0x04
PARALLEL_OFF_LINE = 0x08
PARALLEL_POWER_OFF = 0x10
PARALLEL_NOT_CONNECTED = 0x20
PARALLEL_BUSY = 0x40
_NOMBRES_PARALELO = (
    (0x01, "INIT"), (0x02, "AUTOFEED"), (PARALLEL_PAPER_EMPTY, "SIN_PAPEL"),
    (PARALLEL_OFF_LINE, "FUERA_DE_LINEA/ERROR"), (PARALLEL_POWER_OFF, "APAGADA"),
    (PARALLEL_NOT_CONNECTED, "NO_CONECTADA"), (PARALLEL_BUSY, "OCUPADA"), (0x80, "SELECCIONADA"),
)

# Señales de GetCommModemStatus (puerto serie)
MS_CTS_ON = 0x0010
MS_DSR_ON = 0x0020

# Tiempo máximo que WriteFile puede quedarse esperando a que la impresora LPT/COM
# acepte los datos. Sin esto, con la impresora en error la escritura podía quedarse
# colgada sin dejar nada en el registro.
TIMEOUT_ESCRITURA_PUERTO_MS = 8000

# Envío pausado por renglones en el puerto paralelo (ver diagnóstico en _enviar_a_puerto_directo_windows).
ENVIO_POR_RENGLONES = True
PAUSA_ENTRE_RENGLONES_SEG = 0.25   # ~ lo que tarda la TM-U220 en imprimir un renglón
MAX_BYTES_BLOQUE = 48


def dividir_en_renglones(datos_bytes, max_bytes=None):
    """
    Divide el flujo en bloques que terminan en salto de línea (b"\n"), de máximo
    max_bytes cada uno. Los comandos ESC/POS del inicio (ESC @, ESC t) y del final
    (ESC p del cajón) quedan dentro de un mismo bloque y nunca se parten.
    """
    if max_bytes is None:
        max_bytes = MAX_BYTES_BLOQUE
    bloques = []
    for renglon in datos_bytes.split(b"\n"):
        bloques.append(renglon + b"\n")
    bloques[-1] = bloques[-1][:-1]          # el último no tenía salto de línea
    if not bloques[-1]:
        bloques.pop()
    salida = []
    for b in bloques:
        # Renglón demasiado largo: partirlo, cuidando no cortar un comando ESC/GS.
        while len(b) > max_bytes:
            corte = max_bytes
            for i in range(max(0, corte - 5), corte):
                if b[i:i + 1] in (b"\x1b", b"\x1d", b"\x10"):
                    corte = i
                    break
            if corte == 0:
                corte = max_bytes
            salida.append(b[:corte])
            b = b[corte:]
        if b:
            salida.append(b)
    return salida


# Tiempo que se vigila el puerto paralelo después de enviar un ticket. La TM-U220 (impacto)
# tarda varios segundos en imprimir y el error puede aparecer a mitad del ticket, así que
# se vigila todo ese tiempo aunque el puerto ya se vea "listo" (los datos ya están en su búfer).
ESPERA_PUERTO_SEG = 6.0
# Envíos cortos (cajón, recuperación) solo se vigilan este tiempo mínimo.
ESPERA_PUERTO_CORTO_SEG = 1.0


def problema_puerto_paralelo(estado):
    """Mensaje para un problema claro del puerto paralelo (o None si no lo hay)."""
    if estado is None:
        return None
    if estado & PARALLEL_PAPER_EMPTY:
        return "La impresora reporta falta de papel."
    if estado & (PARALLEL_POWER_OFF | PARALLEL_NOT_CONNECTED):
        return "La impresora está apagada o el cable paralelo está desconectado."
    if estado & PARALLEL_OFF_LINE:
        return "La impresora está fuera de línea o en estado de error (LED rojo)."
    return None


def _leer_estado_puerto_paralelo(kernel32, hFile):
    """Devuelve el byte de estado del puerto paralelo o None si no se pudo leer."""
    try:
        salida = ctypes.c_ubyte(0)
        devueltos = wintypes.DWORD(0)
        ok = kernel32.DeviceIoControl(hFile, IOCTL_PAR_QUERY_INFORMATION, None, 0,
                                      ctypes.byref(salida), 1, ctypes.byref(devueltos), None)
        if ok and devueltos.value >= 1:
            return salida.value
    except Exception:
        pass
    return None


def _texto_estado_paralelo(estado):
    if estado is None:
        return "no se pudo leer"
    return _bits_a_texto(estado, _NOMBRES_PARALELO)


# Si la configuración dice LPT1/COMx y Windows tiene una impresora instalada en ese
# puerto, imprimir por esa cola en lugar de escribir directo al puerto.
USAR_COLA_DE_WINDOWS_EN_PUERTO = True


def cola_windows_para_puerto(puerto):
    """Nombre de la impresora de Windows instalada en el puerto (prefiere EPSON/TM), o None."""
    if not USAR_COLA_DE_WINDOWS_EN_PUERTO:
        return None
    colas = impresoras_en_puerto(puerto)
    if not colas:
        return None
    for nombre in colas:
        n = nombre.upper()
        if "EPSON" in n or "TM-" in n:
            return nombre
    return colas[0]


def impresoras_en_puerto(puerto):
    """Nombres de las impresoras instaladas en Windows que usan el puerto indicado (ej. LPT1)."""
    encontradas = []
    if os.name != 'nt' or not ctypes or not PRINTER_INFO_2W:
        return encontradas
    puerto = _normalizar_puerto_directo(puerto)
    try:
        winspool = ctypes.WinDLL("winspool.drv", use_last_error=True)
        winspool.EnumPrintersW.argtypes = [
            wintypes.DWORD, wintypes.LPWSTR, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD)
        ]
        winspool.EnumPrintersW.restype = wintypes.BOOL
        flags = 0x00000002   # PRINTER_ENUM_LOCAL
        needed = wintypes.DWORD(0)
        returned = wintypes.DWORD(0)
        winspool.EnumPrintersW(flags, None, 2, None, 0, ctypes.byref(needed), ctypes.byref(returned))
        if needed.value == 0:
            return encontradas
        buf = ctypes.create_string_buffer(needed.value)
        if winspool.EnumPrintersW(flags, None, 2, buf, needed.value, ctypes.byref(needed), ctypes.byref(returned)):
            infos = ctypes.cast(buf, ctypes.POINTER(PRINTER_INFO_2W))
            for i in range(returned.value):
                puertos = [p.strip().upper().rstrip(":") for p in (infos[i].pPortName or "").split(",")]
                if puerto in puertos and infos[i].pPrinterName:
                    encontradas.append(infos[i].pPrinterName)
    except Exception:
        pass
    return encontradas


def _enviar_a_puerto_directo_windows(puerto_nombre, datos_bytes, diag=None):
    """
    Escribe datos RAW en un puerto LPT/COM/PRN usando CreateFileW (OPEN_EXISTING)
    en lugar de open(..., 'wb') que falla en Windows con [Errno 22] Invalid argument.
    En LPT lee el estado del puerto (papel, fuera de línea, error) antes y después
    de enviar, porque WriteFile solo indica que la impresora recibió los bytes en su
    búfer, no que los haya impreso.
    """
    if diag is None:
        diag = {"lineas": [], "aviso": False}
    log = diag["lineas"].append
    puerto = _normalizar_puerto_directo(puerto_nombre)
    ruta_dispositivo = r"\\.\{}".format(puerto)
    es_paralelo = puerto.startswith("LPT") or puerto == "PRN"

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

    kernel32.DeviceIoControl.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
        ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p
    ]
    kernel32.DeviceIoControl.restype = wintypes.BOOL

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
        log("CreateFileW({}) falló con código Win32 {}".format(ruta_dispositivo, cod_err))
        return False, _describir_error_puerto_win32(puerto, cod_err)

    reloj = time.monotonic if hasattr(time, "monotonic") else time.time
    try:
        # Tiempo límite de escritura (LPT y COM) para que una impresora en error
        # no deje la escritura colgada indefinidamente.
        if COMMTIMEOUTS:
            try:
                kernel32.SetCommTimeouts.argtypes = [wintypes.HANDLE, ctypes.POINTER(COMMTIMEOUTS)]
                kernel32.SetCommTimeouts.restype = wintypes.BOOL
                timeouts = COMMTIMEOUTS(0, 0, 0, 0, TIMEOUT_ESCRITURA_PUERTO_MS)
                if not kernel32.SetCommTimeouts(hFile, ctypes.byref(timeouts)):
                    log("SetCommTimeouts no aplicado (código Win32 {})".format(ctypes.get_last_error()))
            except Exception as e:
                log("SetCommTimeouts no aplicado: {}".format(e))

        if es_paralelo:
            est_previo = _leer_estado_puerto_paralelo(kernel32, hFile)
            log("Estado del puerto antes de enviar: {}".format(_texto_estado_paralelo(est_previo)))
            if problema_puerto_paralelo(est_previo):
                diag["aviso"] = True

        def _escribir(bloque):
            escrito = wintypes.DWORD(0)
            buffer = ctypes.create_string_buffer(bloque, len(bloque))
            ok_w = kernel32.WriteFile(hFile, buffer, wintypes.DWORD(len(bloque)), ctypes.byref(escrito), None)
            return ok_w, escrito.value, (0 if ok_w else ctypes.get_last_error())

        t0 = reloj()
        if es_paralelo and ENVIO_POR_RENGLONES and len(datos_bytes) > 64:
            # Envío pausado renglón por renglón. El diagnóstico del 17/12/2026 mostró que la
            # TM-U220PD imprime bien envíos cortos (≤61 bytes) pero se traba o no imprime nada
            # cuando recibe todo el ticket de golpe (316-441 bytes en ~0.1 s).
            bloques = dividir_en_renglones(datos_bytes)
            ok, total_escrito, cod_err = True, 0, 0
            for num, bloque in enumerate(bloques, 1):
                ok, escrito_bloque, cod_err = _escribir(bloque)
                total_escrito += escrito_bloque
                if not ok or escrito_bloque < len(bloque):
                    log("Falló en el renglón {} de {}".format(num, len(bloques)))
                    break
                if num < len(bloques):
                    # Esperar a que la impresora deje de estar OCUPADA y dar tiempo a que imprima el renglón.
                    limite_busy = reloj() + 3.0
                    while True:
                        est = _leer_estado_puerto_paralelo(kernel32, hFile)
                        if problema_puerto_paralelo(est):
                            log("Renglón {} de {}: puerto={}".format(num, len(bloques), _texto_estado_paralelo(est)))
                            break
                        if est is None or not (est & PARALLEL_BUSY) or reloj() >= limite_busy:
                            break
                        time.sleep(0.02)
                    time.sleep(PAUSA_ENTRE_RENGLONES_SEG)
            escrito_value = total_escrito
            log("Envío por renglones: {} de {} bytes en {} bloques, {:.2f}s{}".format(
                total_escrito, len(datos_bytes), len(bloques), reloj() - t0,
                "" if ok else " (código Win32 {})".format(cod_err)))
        else:
            ok, escrito_value, cod_err = _escribir(datos_bytes)
            log("WriteFile: {} de {} bytes en {:.2f}s{}".format(
                escrito_value, len(datos_bytes), reloj() - t0,
                "" if ok else " (código Win32 {})".format(cod_err)))

        if not ok or escrito_value < len(datos_bytes):
            est = _leer_estado_puerto_paralelo(kernel32, hFile) if es_paralelo else None
            if es_paralelo:
                log("Estado del puerto tras la falla: {}".format(_texto_estado_paralelo(est)))
            detalle = problema_puerto_paralelo(est)
            if not ok:
                msg = _describir_error_puerto_win32(puerto, cod_err)
            else:
                msg = ("La impresora en {} dejó de recibir datos: solo se enviaron {} de {} bytes "
                       "en {:.0f} segundos.").format(puerto, escrito_value, len(datos_bytes),
                                                     TIMEOUT_ESCRITURA_PUERTO_MS / 1000.0)
            if detalle:
                msg = "{}\n\n{}".format(detalle, msg)
            return False, "{}\n\n{}".format(msg, AYUDA_LED_ROJO)

        if not es_paralelo:
            # Un puerto serie acepta datos aunque no haya nada conectado (por eso COM2
            # "imprimía con éxito" sin imprimir nada). Una impresora serie encendida
            # activa DSR y/o CTS; si ambas están apagadas no hay nada en el puerto.
            if puerto.startswith("COM"):
                estado_com = wintypes.DWORD(0)
                try:
                    kernel32.GetCommModemStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
                    kernel32.GetCommModemStatus.restype = wintypes.BOOL
                    leido = kernel32.GetCommModemStatus(hFile, ctypes.byref(estado_com))
                except Exception:
                    leido = False
                if leido:
                    log("Señales del puerto serie: CTS={} DSR={}".format(
                        "SI" if estado_com.value & MS_CTS_ON else "NO",
                        "SI" if estado_com.value & MS_DSR_ON else "NO"))
                    if not (estado_com.value & (MS_CTS_ON | MS_DSR_ON)):
                        return False, (
                            "Los datos salieron por {} pero NO se detectó ninguna impresora conectada "
                            "en ese puerto (señales CTS/DSR apagadas). Probablemente la impresora no "
                            "está en {}: elija el nombre de la impresora de Windows o LPT1 en [F5] Ajustes."
                        ).format(puerto, puerto)
            return True, "Enviado exitosamente al puerto {}".format(puerto)

        # WriteFile solo confirma que la impresora recibió los bytes en su búfer.
        # Vigilar el puerto unos segundos para detectar si entra en error al imprimir.
        inicio = reloj()
        inicio_falla = None
        ultimo = "sin leer"
        espera_minima = ESPERA_PUERTO_SEG if len(datos_bytes) > 16 else ESPERA_PUERTO_CORTO_SEG
        if ENVIO_POR_RENGLONES and len(datos_bytes) > 64:
            espera_minima = 2.0   # ya se envió pausado; solo falta que termine el último renglón
        while True:
            est = _leer_estado_puerto_paralelo(kernel32, hFile)
            ahora = reloj()
            if est != ultimo:
                ultimo = est
                log("+{:.2f}s puerto={}".format(ahora - inicio, _texto_estado_paralelo(est)))
            if est is None:
                break   # El controlador no reporta estado: no hay nada que vigilar
            problema = problema_puerto_paralelo(est)
            if problema:
                diag["aviso"] = True
                if inicio_falla is None:
                    inicio_falla = ahora
                elif ahora - inicio_falla >= PERSISTENCIA_FALLA_SEG:
                    return False, "{}\n\nEl ticket se envió a {} pero la impresora no pudo terminarlo.\n\n{}".format(
                        problema, puerto, AYUDA_LED_ROJO)
            else:
                inicio_falla = None
                if not (est & PARALLEL_BUSY) and ahora - inicio >= espera_minima:
                    break   # Lista y sin problemas
            if ahora - inicio >= ESPERA_PUERTO_SEG + (PERSISTENCIA_FALLA_SEG if inicio_falla else 0):
                if est & PARALLEL_BUSY:
                    diag["aviso"] = True
                    log("Después de {:.0f}s el puerto seguía OCUPADO (impresora lenta o detenida).".format(ahora - inicio))
                break
            time.sleep(0.25)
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
    TODOS los envíos se guardan en impresora_errores.log (OK, AVISO o ERROR): así, cuando
    la impresora se queda con el LED rojo, se puede ver qué fue lo último que se le envió.
    """
    diag = {"lineas": [], "aviso": False}
    if datos_bytes and (CMD_ABRIR_CAJON_PIN2 in datos_bytes or CMD_ABRIR_CAJON_PIN5 in datos_bytes):
        diag["lineas"].append("Incluye pulso de apertura de cajón: SÍ")
    reloj = time.monotonic if hasattr(time, "monotonic") else time.time
    t0 = reloj()
    try:
        ok, msg = _enviar_raw(nombre_impresora, datos_bytes, doc_name, diag)
    except Exception as e:
        import traceback
        diag["lineas"].append(traceback.format_exc())
        ok, msg = False, "Error inesperado al imprimir: {}".format(str(e))
    diag["lineas"].append("Duración total: {:.2f}s".format(reloj() - t0))

    if not ok:
        nivel = "ERROR"
    elif diag["aviso"]:
        nivel = "AVISO"
    else:
        nivel = "OK"
    registrar_evento_impresion(nivel, doc_name, nombre_impresora, msg, diag["lineas"], len(datos_bytes or b""))
    return ok, msg


def _enviar_raw(nombre_impresora, datos_bytes, doc_name, diag):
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
        puerto = _normalizar_puerto_directo(nombre_destino)
        cola = cola_windows_para_puerto(puerto)
        if cola:
            # Hay una impresora de Windows instalada en ese puerto (ej. el driver EPSON en LPT1):
            # se imprime por su cola, igual que los demás programas. Escribir directo al puerto
            # mientras el driver/monitor de estado de Windows también lo usa hace que los datos
            # choquen: la impresora empieza a imprimir, se detiene y queda con el LED rojo.
            diag["lineas"].append("Configurada en {}; se usa la cola de Windows '{}' instalada en ese puerto".format(puerto, cola))
            diag["lineas"].append("Tipo de conexión: cola de Windows (spooler)")
            ok, msg = _enviar_por_spooler_windows(cola, datos_bytes, doc_name, diag=diag)
            if ok or diag.get("bytes_enviados"):
                if ok:
                    msg = "{} (por la impresora de Windows '{}', puerto {})".format(msg, cola, puerto)
                return ok, msg
            # La cola no aceptó el trabajo (no se envió nada): intentar directo al puerto.
            diag["lineas"].append("La cola no aceptó el trabajo ({}); se intenta directo a {}".format(msg, puerto))
        diag["lineas"].append("Tipo de conexión: puerto directo {} (sin cola de Windows)".format(puerto))
        try:
            return _enviar_a_puerto_directo_windows(nombre_destino, datos_bytes, diag)
        except Exception as e:
            return False, "Error al escribir en puerto {}: {}".format(_normalizar_puerto_directo(nombre_destino), str(e))

    # Caso 3: Impresora de red compartida UNC (\\127.0.0.1\Impresora o \\Equipo\POS)
    if nombre_destino.startswith(r"\\"):
        diag["lineas"].append("Tipo de conexión: impresora compartida (UNC)")
        try:
            with open(nombre_destino, "wb", buffering=0) as f:
                f.write(datos_bytes)
            return True, "Enviado exitosamente a la impresora compartida {}".format(nombre_destino)
        except Exception as e:
            return False, "Error al enviar a impresora compartida {}: {}".format(nombre_destino, str(e))

    # Caso 4: Spooler de Windows mediante winspool.drv (Windows XP SP3 a Windows 11)
    diag["lineas"].append("Tipo de conexión: cola de Windows (spooler)")
    return _enviar_por_spooler_windows(nombre_destino, datos_bytes, doc_name, diag=diag)


# ----------------------------------------------------------
# Registro de errores de impresión (impresora_errores.log)
# ----------------------------------------------------------
ARCHIVO_LOG_IMPRESION = os.path.join(os.path.dirname(os.path.abspath(__file__)), "impresora_errores.log")
TAMANO_MAX_LOG = 512 * 1024   # Al pasar de 512 KB se renombra a .log.1 y se empieza uno nuevo
_candado_log = threading.Lock()


def registrar_evento_impresion(nivel, operacion, impresora, mensaje, detalle=None, num_bytes=None):
    """
    Agrega una entrada al archivo impresora_errores.log con fecha, impresora, mensaje
    y el detalle técnico (estados de Windows, trabajos en cola, etc.). Nunca lanza excepciones.
    """
    try:
        lineas = [
            "=" * 70,
            "{} | {} | {}".format(datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), nivel, operacion),
            "Impresora: {}".format(impresora if impresora else "(predeterminada / no configurada)"),
        ]
        if num_bytes is not None:
            lineas.append("Bytes a enviar: {}".format(num_bytes))
        lineas.append("Mensaje: {}".format(str(mensaje).replace("\n\n", " | ").replace("\n", " ")))
        for d in (detalle or []):
            lineas.append("  " + str(d).rstrip())
        texto = "\n".join(lineas) + "\n"

        with _candado_log:
            try:
                if os.path.exists(ARCHIVO_LOG_IMPRESION) and os.path.getsize(ARCHIVO_LOG_IMPRESION) > TAMANO_MAX_LOG:
                    respaldo = ARCHIVO_LOG_IMPRESION + ".1"
                    if os.path.exists(respaldo):
                        os.remove(respaldo)
                    os.rename(ARCHIVO_LOG_IMPRESION, respaldo)
            except Exception:
                pass
            with open(ARCHIVO_LOG_IMPRESION, "a", encoding="utf-8") as f:
                f.write(texto)
    except Exception:
        pass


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

# Tiempo que se vigila el trabajo después de enviarlo. Sirve SOLO para detectar
# problemas físicos claros (sin papel, tapa abierta, apagada). Si al terminar este
# tiempo el ticket sigue en la cola sin un problema claro, se considera enviado:
# las impresoras de matriz (TM-U220) son lentas y Windows reporta "Error" de forma
# pasajera mientras su búfer está lleno, aunque el ticket termine imprimiéndose.
ESPERA_COLA_SEG = 12.0

# Un problema físico debe mantenerse este tiempo seguido para reportarse (evita
# falsas alarmas por parpadeos del estado del puerto USB).
PERSISTENCIA_FALLA_SEG = 4.0

# Un trabajo que lleva más de este tiempo en la cola está realmente atorado.
ANTIGUEDAD_ATORADO_SEG = 45.0

# Recuperación de error en tiempo real (DLE ENQ 2: limpia búfer y reanuda; EPSON y
# compatibles) seguido de inicialización. Las impresoras que no lo soportan lo ignoran.
CMD_RECUPERAR_ERROR = b"\x10\x05\x02" + CMD_INIT

AYUDA_LED_ROJO = (
    "Revise la impresora: si tiene el LED rojo (ERROR) encendido verifique que la tapa "
    "esté bien cerrada, que haya papel y que la cinta esté bien colocada. "
    "Después apague y encienda la impresora "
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


def _edad_trabajo_seg(submitted):
    """Segundos transcurridos desde que se envió el trabajo (SYSTEMTIME en UTC), o None."""
    try:
        enviado = datetime.datetime(submitted[0], submitted[1], submitted[3],
                                    submitted[4], submitted[5], submitted[6],
                                    submitted[7] * 1000, tzinfo=datetime.timezone.utc)
        ahora = datetime.datetime.now(datetime.timezone.utc)
        return max(0.0, (ahora - enviado).total_seconds())
    except Exception:
        return None


def _listar_trabajos(winspool, hPrinter):
    """Devuelve lista de (JobId, documento, Status, edad_seg) de la cola de la impresora."""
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
                trabajos.append((infos[i].JobId, infos[i].pDocument or "", infos[i].Status,
                                 _edad_trabajo_seg(list(infos[i].Submitted))))
    except Exception:
        pass
    return trabajos


def trabajos_atorados(trabajos, antiguedad_seg=None):
    """Filtra los trabajos que llevan demasiado tiempo en la cola (realmente atorados)."""
    if antiguedad_seg is None:
        antiguedad_seg = ANTIGUEDAD_ATORADO_SEG
    return [t for t in trabajos
            if t[3] is not None and t[3] >= antiguedad_seg and not (t[2] & JOB_STATUS_TERMINADO)]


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


_NOMBRES_JOB = (
    (JOB_STATUS_PAUSED, "PAUSADO"), (JOB_STATUS_ERROR, "ERROR"), (JOB_STATUS_DELETING, "BORRANDO"),
    (0x00000008, "ENVIANDO_A_COLA"), (0x00000010, "IMPRIMIENDO"), (JOB_STATUS_OFFLINE, "FUERA_DE_LINEA"),
    (JOB_STATUS_PAPEROUT, "SIN_PAPEL"), (JOB_STATUS_PRINTED, "IMPRESO"), (JOB_STATUS_DELETED, "BORRADO"),
    (JOB_STATUS_BLOCKED_DEVQ, "BLOQUEADO"), (JOB_STATUS_USER_INTERVENTION, "REQUIERE_INTERVENCION"),
    (0x00000800, "REINICIADO"), (JOB_STATUS_COMPLETE, "COMPLETO"),
)
_NOMBRES_IMPRESORA = (
    (PRINTER_STATUS_PAUSED, "PAUSADA"), (PRINTER_STATUS_ERROR, "ERROR"), (0x00000004, "BORRANDO"),
    (PRINTER_STATUS_PAPER_JAM, "PAPEL_ATORADO"), (PRINTER_STATUS_PAPER_OUT, "SIN_PAPEL"),
    (PRINTER_STATUS_PAPER_PROBLEM, "PROBLEMA_PAPEL"), (PRINTER_STATUS_OFFLINE, "FUERA_DE_LINEA"),
    (0x00000200, "OCUPADA"), (0x00000400, "IMPRIMIENDO"), (0x00000800, "BANDEJA_LLENA"),
    (PRINTER_STATUS_NOT_AVAILABLE, "NO_DISPONIBLE"), (0x00004000, "PROCESANDO"),
    (0x00040000, "SIN_TONER/CINTA"), (PRINTER_STATUS_USER_INTERVENTION, "REQUIERE_INTERVENCION"),
    (0x00200000, "SIN_MEMORIA"), (PRINTER_STATUS_DOOR_OPEN, "TAPA_ABIERTA"),
)


def _bits_a_texto(valor, nombres):
    """Convierte bits de estado de Windows a texto legible, ej. '0x402 (ERROR|IMPRIMIENDO)'."""
    valor = valor or 0
    activos = [nom for bit, nom in nombres if valor & bit]
    return "0x{:X} ({})".format(valor, "|".join(activos) if activos else "OK")


def _texto_estado_impresora(estado):
    if not estado:
        return "no se pudo leer"
    txt = "{} | trabajos en cola: {}".format(_bits_a_texto(estado[0], _NOMBRES_IMPRESORA), estado[2])
    if estado[1] & PRINTER_ATTRIBUTE_WORK_OFFLINE:
        txt += " | MODO 'USAR SIN CONEXION' ACTIVADO"
    return txt


def _texto_trabajos(trabajos):
    if not trabajos:
        return ["Cola de Windows: vacía"]
    salida = ["Cola de Windows: {} trabajo(s)".format(len(trabajos))]
    for job_id, doc, st, edad in trabajos:
        salida.append("  - #{} '{}' estado={} antigüedad={}".format(
            job_id, doc, _bits_a_texto(st, _NOMBRES_JOB),
            "{:.0f}s".format(edad) if edad is not None else "?"))
    return salida


def problema_fisico(st_trabajo, st_impresora=0):
    """
    Devuelve un mensaje SOLO para problemas físicos claros (sin papel, tapa abierta,
    apagada/desconectada). El bit genérico de "Error" se ignora porque Windows lo
    activa de forma pasajera mientras la impresora está ocupada imprimiendo.
    """
    st_trabajo = st_trabajo or 0
    st_impresora = st_impresora or 0
    if (st_trabajo & JOB_STATUS_PAPEROUT) or (st_impresora & (PRINTER_STATUS_PAPER_OUT | PRINTER_STATUS_PAPER_PROBLEM | PRINTER_STATUS_PAPER_JAM)):
        return "La impresora reporta falta de papel o papel atorado."
    if st_impresora & PRINTER_STATUS_DOOR_OPEN:
        return "La impresora reporta la tapa abierta."
    if (st_trabajo & JOB_STATUS_OFFLINE) or (st_impresora & (PRINTER_STATUS_OFFLINE | PRINTER_STATUS_NOT_AVAILABLE)):
        return "La impresora está apagada, desconectada o fuera de línea."
    return None


def _enviar_por_spooler_windows(nombre_destino, datos_bytes, doc_name, espera_seg=None, verificar=True, diag=None):
    """
    Envía datos RAW por el spooler de Windows. Si verificar=True vigila el trabajo
    unos segundos y solo reporta error ante un problema físico claro y persistente.
    Devuelve (ok, mensaje).
    """
    if espera_seg is None:
        espera_seg = ESPERA_COLA_SEG
    if diag is None:
        diag = {"lineas": [], "aviso": False}
    log = diag["lineas"].append
    try:
        winspool = _cargar_winspool()

        hPrinter = wintypes.HANDLE()
        if not winspool.OpenPrinterW(nombre_destino, ctypes.byref(hPrinter), None):
            cod_err = ctypes.get_last_error()
            log("OpenPrinterW falló con código Win32 {}".format(cod_err))
            return False, "No se pudo abrir la impresora '{}'. Verifique que esté instalada y encendida. (Error {})".format(nombre_destino, cod_err)

        try:
            # 1. Revisión previa: impresora sin conexión/pausada en Windows o trabajos
            #    realmente atorados (con mucho tiempo en la cola).
            if verificar:
                estado = _leer_estado_impresora(winspool, hPrinter)
                trabajos_previos = _listar_trabajos(winspool, hPrinter)
                log("Estado previo de la impresora: {}".format(_texto_estado_impresora(estado)))
                for linea in _texto_trabajos(trabajos_previos):
                    log(linea)
                if estado and (estado[1] & PRINTER_ATTRIBUTE_WORK_OFFLINE or estado[0] & PRINTER_STATUS_PAUSED):
                    return False, describir_estado_impresora(estado[0], estado[1])
                atorados = trabajos_atorados(trabajos_previos)
                if atorados:
                    return False, (
                        "Hay {} trabajo(s) atorado(s) desde hace más de {:.0f} segundos en la cola de "
                        "Windows (ej. '{}'). El ticket nuevo no se envió para no acumularlo.\n\n{}"
                    ).format(len(atorados), ANTIGUEDAD_ATORADO_SEG, atorados[0][1], AYUDA_LED_ROJO)

            # 2. Envío del trabajo RAW
            doc_info = DOC_INFO_1W()
            doc_info.pDocName = doc_name
            doc_info.pOutputFile = None
            doc_info.pDatatype = "RAW"

            job_id = winspool.StartDocPrinterW(hPrinter, 1, ctypes.byref(doc_info))
            if job_id == 0:
                cod_err = ctypes.get_last_error()
                log("StartDocPrinterW falló con código Win32 {}".format(cod_err))
                return False, "No se pudo iniciar el trabajo de impresión en '{}'. (Error {})".format(nombre_destino, cod_err)

            escrito_ok = False
            try:
                if not winspool.StartPagePrinter(hPrinter):
                    cod_err = ctypes.get_last_error()
                    log("StartPagePrinter falló con código Win32 {}".format(cod_err))
                    return False, "Error al iniciar página de impresión. (Error {})".format(cod_err)
                try:
                    bytes_escritos = wintypes.DWORD(0)
                    buffer = ctypes.create_string_buffer(datos_bytes, len(datos_bytes))
                    exito = winspool.WritePrinter(hPrinter, buffer, len(datos_bytes), ctypes.byref(bytes_escritos))
                    if not exito:
                        cod_err = ctypes.get_last_error()
                        log("WritePrinter falló con código Win32 {} (bytes escritos: {})".format(cod_err, bytes_escritos.value))
                        return False, "Error al enviar los datos a la impresora. (Error {})".format(cod_err)
                    escrito_ok = True
                    diag["bytes_enviados"] = True
                    log("Trabajo #{} creado; WritePrinter escribió {} de {} bytes".format(job_id, bytes_escritos.value, len(datos_bytes)))
                finally:
                    winspool.EndPagePrinter(hPrinter)
            finally:
                winspool.EndDocPrinter(hPrinter)
                if not escrito_ok:
                    try:
                        winspool.SetJobW(hPrinter, job_id, 0, None, JOB_CONTROL_DELETE)
                    except Exception:
                        pass

            if not verificar:
                return True, "Enviado a la impresora."

            # 3. Vigilar el trabajo: solo un problema físico persistente es error.
            reloj = time.monotonic if hasattr(time, "monotonic") else time.time
            inicio = reloj()
            limite = inicio + espera_seg
            inicio_falla = None
            ultimo = None
            while True:
                st_job = _leer_estado_trabajo(winspool, hPrinter, job_id)
                est = None if st_job is None or (st_job & JOB_STATUS_TERMINADO) else _leer_estado_impresora(winspool, hPrinter)
                ahora = reloj()

                # Guardar en el diagnóstico solo los cambios de estado
                foto = (st_job, est[0] if est else None)
                if foto != ultimo:
                    ultimo = foto
                    log("+{:.2f}s trabajo={} impresora={}".format(
                        ahora - inicio,
                        "salió de la cola" if st_job is None else _bits_a_texto(st_job, _NOMBRES_JOB),
                        _texto_estado_impresora(est) if est else "-"))
                    if (st_job or 0) & (JOB_STATUS_ERROR | JOB_STATUS_USER_INTERVENTION | JOB_STATUS_BLOCKED_DEVQ) \
                            or (est and est[0] & (PRINTER_STATUS_ERROR | PRINTER_STATUS_USER_INTERVENTION)):
                        diag["aviso"] = True   # error pasajero: se registra aunque el ticket salga bien

                if st_job is None or (st_job & JOB_STATUS_TERMINADO):
                    return True, "Impresión enviada correctamente."

                problema = problema_fisico(st_job, est[0] if est else 0)
                if problema:
                    if inicio_falla is None:
                        inicio_falla = ahora
                    elif ahora - inicio_falla >= PERSISTENCIA_FALLA_SEG:
                        return False, (
                            "{}\n\nEl ticket '{}' quedó en espera y saldrá solo en cuanto se corrija. "
                            "Si ya no lo necesita, use 'Limpiar Cola de Impresión' en [F5] Ajustes."
                        ).format(problema, doc_name)
                else:
                    inicio_falla = None

                if ahora >= limite:
                    # Sigue imprimiéndose (impresora lenta) sin problema físico: no es error.
                    diag["aviso"] = True
                    log("Después de {:.0f}s el trabajo seguía en la cola sin problema físico; se consideró enviado.".format(espera_seg))
                    return True, "Ticket enviado; la impresora lo está imprimiendo."
                time.sleep(0.25)
        finally:
            if hPrinter.value:
                winspool.ClosePrinter(hPrinter)
    except Exception as e:
        import traceback
        log(traceback.format_exc())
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
    if _es_puerto_directo(impresora) and cola_windows_para_puerto(impresora):
        impresora = cola_windows_para_puerto(impresora)
    if _es_puerto_directo(impresora):
        # No hay cola de Windows: solo se puede pedir a la impresora que salga del error.
        ok, msg = enviar_raw_a_impresora(impresora, CMD_RECUPERAR_ERROR, doc_name="Recuperar Impresora")
        if not ok:
            return False, msg
        return True, ("La impresora '{}' no usa cola de Windows. Se le envió la orden de "
                      "recuperación de error.").format(impresora)
    if impresora.startswith("\\\\"):
        return True, "La impresora '{}' no usa cola de Windows; no hay nada que limpiar.".format(impresora)

    try:
        winspool = _cargar_winspool()
        hPrinter = wintypes.HANDLE()
        if not winspool.OpenPrinterW(impresora, ctypes.byref(hPrinter), None):
            return False, "No se pudo abrir la impresora '{}'. (Error {})".format(impresora, ctypes.get_last_error())
        try:
            trabajos = _listar_trabajos(winspool, hPrinter)
            registrar_evento_impresion("LIMPIEZA", "Limpiar cola", impresora,
                                       "Se solicitó limpiar la cola de impresión",
                                       ["Estado: {}".format(_texto_estado_impresora(_leer_estado_impresora(winspool, hPrinter)))]
                                       + _texto_trabajos(trabajos))
            borrados = 0
            for job_id, _doc, _st, _edad in trabajos:
                if winspool.SetJobW(hPrinter, job_id, 0, None, JOB_CONTROL_DELETE):
                    borrados += 1
            estado = _leer_estado_impresora(winspool, hPrinter)
        finally:
            winspool.ClosePrinter(hPrinter)

        # Pedir a la impresora que salga del estado de error (LED rojo) y limpie su búfer.
        _enviar_por_spooler_windows(impresora, CMD_RECUPERAR_ERROR, "Recuperar Impresora", verificar=False)

        aviso = describir_estado_impresora(estado[0], estado[1]) if estado else None
        aviso = "\n\nEstado reportado por Windows: {}".format(aviso) if aviso else ""
        if not trabajos:
            return True, ("No había trabajos en la cola. Se envió a la impresora la orden de "
                          "recuperación de error.{}").format(aviso)
        if borrados < len(trabajos):
            return False, ("Se eliminaron {} de {} trabajos. Los demás pertenecen a otro usuario; "
                           "bórrelos desde Impresoras y faxes.{}").format(borrados, len(trabajos), aviso)
        return True, "Se eliminaron {} trabajo(s) de la cola y se reinició la impresora.{}".format(borrados, aviso)
    except Exception as e:
        return False, "Error al limpiar la cola de impresión: {}".format(str(e))


def ejecutar_en_segundo_plano(funcion, widget=None, callback=None, timeout_seg=25.0):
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
            registrar_evento_impresion("ERROR", "Tarea en segundo plano", None,
                                       "Tiempo de espera agotado ({:.0f}s) al comunicarse con la impresora".format(timeout_seg))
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
            registrar_evento_impresion("ERROR", "Tarea en segundo plano", None,
                                       "La impresora no respondió en {:.0f} segundos (la tarea seguía en curso)".format(timeout_seg))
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

# Impresión unidireccional (ESC U 1): el cabezal imprime solo de ida, más lento y con
# menos esfuerzo para el carro. Se activa si el diagnóstico confirma que ayuda.
MODO_UNIDIRECCIONAL = False


def prefijo_escpos():
    """Comandos iniciales de cada documento: inicializar, (unidireccional) y tabla CP850."""
    partes = [CMD_INIT]
    if MODO_UNIDIRECCIONAL:
        partes.append(CMD_UNIDIRECCIONAL)
    partes.append(CMD_SELECCIONAR_CP850)
    return b"".join(partes)


def generar_bytes_ticket(datos_venta, config, abrir_cajon=False):
    """
    Construye el flujo binario completo en ESC/POS con inicialización,
    texto formateado, avance de papel y apertura de cajón al final (evita caídas de voltaje).
    No incluye corte automático: la impresora se corta a mano.
    """
    partes = []

    # 1-2. Inicializar la impresora y seleccionar tabla de caracteres en español (CP850)
    partes.append(prefijo_escpos())

    # 3. Texto del ticket
    texto_ticket = generar_texto_ticket(datos_venta, config)
    partes.append(codificar_para_impresora(texto_ticket))

    # 4. Avance de papel para que el texto rebase la barra de corte manual
    partes.append(CMD_AVANCE_LINEAS)

    # 5. Abrir cajón de dinero al terminar de imprimir (evita caída de 24V simultánea con el cabezal)
    if abrir_cajon:
        partes.append(CMD_ABRIR_CAJON)

    return b"".join(partes)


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

    datos_bytes = generar_bytes_ticket(datos_venta, config, abrir_cajon=abrir_cajon_tambien)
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

    partes = []
    partes.append(prefijo_escpos())

    texto_corte = generar_texto_corte(resumen_caja, movimientos, config)
    partes.append(codificar_para_impresora(texto_corte))
    partes.append(CMD_AVANCE_LINEAS)

    datos_bytes = b"".join(partes)
    turno_id = resumen_caja.get('id_turno', 1)
    return enviar_raw_a_impresora(impresora, datos_bytes, doc_name="Corte Turno #{}".format(turno_id))

def probar_impresion(nombre_impresora=None, ancho=ANCHO_80MM):
    """
    Imprime un ticket de prueba pequeño para verificar el funcionamiento de la impresora.
    Soporta anchos de 58mm (32 cols), 70mm (36 cols) y 80mm (40 cols).
    """
    impresora = resolver_nombre_impresora(nombre_impresora)
    if not impresora:
        return False, "No se ha seleccionado una impresora para probar."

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
        prefijo_escpos(),
        codificar_para_impresora("\n".join(lineas)),
        CMD_AVANCE_LINEAS,
    ]
    return enviar_raw_a_impresora(impresora, b"".join(partes), doc_name="Prueba Impresora")

def probar_cajon(nombre_impresora=None):
    """
    Envía únicamente la señal de apertura de cajón para verificar la conexión RJ11.
    """
    return abrir_cajon(nombre_impresora)
