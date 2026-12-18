# -*- coding: utf-8 -*-
"""
Diagnostico paso a paso de la impresora de tickets en LPT1 (EPSON TM-U220).

Envia pruebas cada vez mas completas, una por una, y pregunta que hizo la impresora.
Asi se sabe exactamente que parte (texto, comandos, lineas densas, cajon) la deja en error.
Los resultados se guardan en diagnostico_impresora.txt y en impresora_errores.log.

Uso (en la computadora de la caja, con el punto de venta CERRADO):
    diagnostico_impresora.bat          (o:  C:\\Python34\\python.exe diagnostico_impresora.py LPT1)

Los mensajes de consola van sin acentos para que se vean bien en Windows XP.
"""

import os
import sys
import datetime

import ticket

CARPETA = os.path.dirname(os.path.abspath(__file__))
ARCHIVO_RESULTADOS = os.path.join(CARPETA, "diagnostico_impresora.txt")

ESC_INIT = b"\x1b\x40"
ESC_CP850 = b"\x1b\x74\x02"
AVANCE = b"\n\n\n\n\n"


def _texto(lineas, fin=b"\n"):
    return fin.join(l.encode("cp850", "replace") for l in lineas) + fin


def _ticket(unidireccional=False, abrir_cajon=False, folio="T-DIAG"):
    """Ticket como el del punto de venta (36 columnas, configuración real de la tienda)."""
    datos_venta = {
        "folio": folio, "fecha_hora": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "articulos": [
            {"nombre": "Mazapan de la Rosa", "cantidad": 2, "precio": 7.0, "subtotal": 14.0},
            {"nombre": "Pelon Pelo Rico", "cantidad": 1, "precio": 11.5, "subtotal": 11.5},
            {"nombre": "Paleta Payaso", "cantidad": 3, "precio": 12.0, "subtotal": 36.0},
            {"nombre": "Gomitas enchiladas 1/2 kg", "cantidad": 0.5, "precio": 90.0, "subtotal": 45.0},
        ],
        "total": 106.5, "pago_con": 200.0, "cambio": 93.5,
    }
    config = {"nombre_tienda": "Dulceria Caramelo", "direccion": "Av Santuario Colonia Centro",
              "telefono": "67-7105-1057", "mensaje_ticket": "Gracias por su compra! Vuelva pronto.",
              "ancho_ticket": 36}
    anterior = ticket.MODO_UNIDIRECCIONAL
    ticket.MODO_UNIDIRECCIONAL = unidireccional
    try:
        return ticket.generar_bytes_ticket(datos_venta, config, abrir_cajon=abrir_cajon)
    finally:
        ticket.MODO_UNIDIRECCIONAL = anterior


def construir_pruebas():
    # (titulo, datos, enviar_por_renglones, pedir_confirmacion)
    return [
        ("1. Linea de puntos '.' a TODO lo ancho (40), por renglones: prueba el recorrido del carro",
         ESC_INIT + _texto(["PRUEBA 1: ANCHO COMPLETO LIGERO", "." * 40, "." * 40]) + AVANCE, True, False),
        ("2. Linea '=' de MEDIO ancho (20), de golpe: prueba la densidad",
         ESC_INIT + _texto(["PRUEBA 2: DENSA MEDIO ANCHO", "=" * 20, "=" * 20]) + AVANCE, False, False),
        ("3. Linea '=' a todo lo ancho (40), por renglones y en modo UNIDIRECCIONAL (ESC U 1)",
         ESC_INIT + ticket.CMD_UNIDIRECCIONAL + _texto(["PRUEBA 3: DENSA UNIDIRECCIONAL", "=" * 40, "=" * 40]) + AVANCE,
         True, False),
        ("4. Ticket real de 36 columnas, separadores '-', por renglones (NUEVO MODO DEL SISTEMA)",
         _ticket(), True, False),
        ("5. El mismo ticket + modo UNIDIRECCIONAL (ESC U 1)",
         _ticket(unidireccional=True), True, False),
        ("6. Tres tickets seguidos como la prueba 4 (varias ventas rapidas)",
         _ticket(folio="T-DIAG1") + _ticket(folio="T-DIAG2") + _ticket(folio="T-DIAG3"), True, False),
        ("7. Ticket de la prueba 4 + pulso de apertura de cajon",
         _ticket(abrir_cajon=True), True, True),
    ]


RESPUESTAS = {
    "1": "IMPRIMIO BIEN, sin LED rojo",
    "2": "IMPRIMIO pero quedo con LED rojo",
    "3": "EMPEZO y se trabo a medias, LED rojo",
    "4": "NO HIZO NADA",
}


def registrar(texto):
    with open(ARCHIVO_RESULTADOS, "a", encoding="utf-8") as f:
        f.write(texto + "\n")


def preguntar(msg, validas):
    while True:
        r = input(msg).strip()
        if r in validas:
            return r
        print("  Respuesta no valida. Opciones: " + ", ".join(validas))


def main():
    if os.name != "nt":
        print("Este diagnostico solo funciona en Windows.")
        return
    puerto = (sys.argv[1] if len(sys.argv) > 1 else "LPT1").upper()

    print("=" * 70)
    print(" DIAGNOSTICO DE IMPRESORA EN " + puerto)
    print("=" * 70)
    print("Antes de empezar:")
    print(" - Cierre el punto de venta y el otro sistema.")
    print(" - Apague y encienda la impresora; el LED de error debe estar APAGADO.")
    print(" - Fijese si el LED rojo PARPADEA o queda FIJO cuando falle, y cuente")
    print("   los parpadeos: eso indica el tipo de error de la EPSON.")
    print("")
    colas = ticket.impresoras_en_puerto(puerto)
    print("Impresoras de Windows instaladas en {}: {}".format(puerto, ", ".join(colas) if colas else "ninguna"))
    print("AUTOPRUEBA DE LA EPSON (muy importante):")
    print(" Apague la impresora, mantenga presionado FEED y enciendala. Suelte FEED")
    print(" cuando empiece a imprimir. Si pide continuar, presione FEED otra vez.")
    print("   1 = La autoprueba se imprimio COMPLETA, sin LED rojo")
    print("   2 = La autoprueba se trabo con LED rojo")
    print("   3 = No la hice")
    autoprueba = preguntar("  Resultado de la autoprueba (1-3): ", ["1", "2", "3"])
    autoprueba = {"1": "COMPLETA sin error", "2": "SE TRABO con LED rojo", "3": "no se hizo"}[autoprueba]
    print("")
    print("Apague y encienda la impresora para empezar con el LED apagado.")
    input("Presione ENTER para comenzar...")

    registrar("=" * 70)
    registrar("Diagnostico {} en {} | colas de Windows en el puerto: {} | autoprueba Epson: {}".format(
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), puerto, ", ".join(colas) or "ninguna", autoprueba))

    for titulo, datos, por_renglones, confirmar in construir_pruebas():
        print("")
        print("-" * 70)
        print(titulo)
        if confirmar:
            if preguntar("  Esta prueba abre el cajon. Hacerla? (s/n): ", ["s", "n"]) != "s":
                registrar("{} -> OMITIDA".format(titulo))
                continue
        input("  Verifique que el LED rojo este APAGADO y presione ENTER para enviar...")

        diag = {"lineas": [], "aviso": False}
        try:
            ticket.ENVIO_POR_RENGLONES = por_renglones
            ok, msg = ticket._enviar_a_puerto_directo_windows(puerto, datos, diag)
        except Exception as e:
            ok, msg = False, "Excepcion: {}".format(e)
        print("  Programa: {} - {}".format("OK" if ok else "ERROR", msg.split("\n")[0]))
        for linea in diag["lineas"]:
            print("    " + linea)

        print("  Que hizo la impresora?")
        for k in sorted(RESPUESTAS):
            print("    {} = {}".format(k, RESPUESTAS[k]))
        r = preguntar("  Respuesta (1-4): ", list(RESPUESTAS))
        parpadeo = ""
        if r in ("2", "3"):
            parpadeo = input("  El LED rojo parpadea o esta fijo? Cuantos parpadeos? (escriba): ").strip()

        registrar("{} | bytes={} | modo={} | programa={} | impresora={}{}".format(
            titulo, len(datos), "por renglones" if por_renglones else "de golpe", "OK" if ok else "ERROR: " + msg.replace("\n", " "), RESPUESTAS[r],
            " | LED: " + parpadeo if parpadeo else ""))
        for linea in diag["lineas"]:
            registrar("    " + linea)
        ticket.registrar_evento_impresion(
            "DIAGNOSTICO", titulo, puerto, "Impresora: {}{}".format(RESPUESTAS[r], " | LED: " + parpadeo if parpadeo else ""),
            diag["lineas"], len(datos))

        if r in ("2", "3"):
            print("")
            print("  >> Esta prueba fallo. Apague y encienda la impresora antes de seguir.")
            if preguntar("  Continuar con las siguientes pruebas? (s/n): ", ["s", "n"]) != "s":
                break

    print("")
    print("Diagnostico terminado. Resultados guardados en:")
    print("  " + ARCHIVO_RESULTADOS)
    input("Presione ENTER para salir...")


if __name__ == "__main__":
    main()
