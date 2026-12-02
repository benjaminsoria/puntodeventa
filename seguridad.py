# -*- coding: utf-8 -*-
"""
Módulo de Seguridad: autorización de Administrador.

Protege con contraseña las acciones sensibles del Punto de Venta:
  - Cancelación de ventas
  - Apertura de caja (turno)
  - Cierre / corte de caja

IMPORTANTE: No modifica la base de datos 'dulceria.db'.
La contraseña se guarda cifrada (hash PBKDF2 con sal) en el archivo
'admin.dat' junto al programa. Si se borra ese archivo, el sistema
pedirá crear una contraseña nueva la próxima vez que se requiera.

Compatible con Python 3.4+ y Windows XP (sin dependencias externas).
"""

import os
import json
import hashlib
import hmac
import binascii

try:
    import tkinter as tk
    from tkinter import messagebox
except ImportError:
    tk = None
    messagebox = None

ARCHIVO_ADMIN = "admin.dat"
ITERACIONES = 50000  # suficiente y rápido en equipos antiguos (Pentium III / XP)
LONGITUD_MINIMA = 4


# ==========================================================
# LÓGICA DE CONTRASEÑA (sin interfaz)
# ==========================================================

def obtener_ruta_admin():
    directorio_base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(directorio_base, ARCHIVO_ADMIN)


def _calcular_hash(password, sal, iteraciones):
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), sal, iteraciones)
    return binascii.hexlify(dk).decode("ascii")


def _leer_datos():
    ruta = obtener_ruta_admin()
    if not os.path.exists(ruta):
        return None
    try:
        with open(ruta, "r", encoding="utf-8") as f:
            datos = json.load(f)
        if datos.get("hash") and datos.get("sal"):
            return datos
    except Exception:
        pass
    return None


def existe_password():
    """Indica si ya se configuró la contraseña de administrador."""
    return _leer_datos() is not None


def establecer_password(password):
    """Guarda una nueva contraseña de administrador (cifrada)."""
    if password is None or len(password) < LONGITUD_MINIMA:
        return False, "La contraseña debe tener al menos {} caracteres.".format(LONGITUD_MINIMA)
    sal = os.urandom(16)
    datos = {
        "algoritmo": "pbkdf2_sha256",
        "iteraciones": ITERACIONES,
        "sal": binascii.hexlify(sal).decode("ascii"),
        "hash": _calcular_hash(password, sal, ITERACIONES),
    }
    ruta = obtener_ruta_admin()
    ruta_tmp = ruta + ".tmp"
    try:
        with open(ruta_tmp, "w", encoding="utf-8") as f:
            json.dump(datos, f)
        if os.path.exists(ruta):
            os.remove(ruta)  # os.replace no es atómico en XP; se elimina primero
        os.rename(ruta_tmp, ruta)
        return True, "Contraseña de administrador guardada."
    except Exception as e:
        return False, "No se pudo guardar la contraseña: {}".format(e)


def verificar_password(password):
    """Retorna True si la contraseña coincide con la del administrador."""
    datos = _leer_datos()
    if not datos or password is None:
        return False
    try:
        sal = binascii.unhexlify(datos["sal"].encode("ascii"))
        iteraciones = int(datos.get("iteraciones", ITERACIONES))
        calculado = _calcular_hash(password, sal, iteraciones)
        return hmac.compare_digest(calculado, datos["hash"])
    except Exception:
        return False


# ==========================================================
# INTERFAZ (Tkinter)
# ==========================================================

def _centrar(win, ancho, alto):
    win.update_idletasks()
    x = (win.winfo_screenwidth() // 2) - (ancho // 2)
    y = (win.winfo_screenheight() // 2) - (alto // 2)
    win.geometry("{}x{}+{}+{}".format(ancho, alto, max(0, x), max(0, y)))


class _DialogoPassword(object):
    """Ventana modal genérica con 1 o 2 campos de contraseña."""

    def __init__(self, parent, titulo, mensaje, etiquetas, texto_boton, color="#2B6CB0"):
        self.resultado = None
        self.parent = parent
        self.top = tk.Toplevel(parent)
        self.top.title(titulo)
        self.top.resizable(False, False)
        self.top.transient(parent.winfo_toplevel())

        alto = 170 + 60 * len(etiquetas)
        _centrar(self.top, 420, alto)

        f = tk.Frame(self.top, padx=20, pady=15, bg="#F7FAFC")
        f.pack(fill=tk.BOTH, expand=True)

        tk.Label(f, text=titulo.upper(), font=("Arial", 13, "bold"), fg="#1A202C", bg="#F7FAFC").pack()
        tk.Label(f, text=mensaje, font=("Arial", 10), bg="#F7FAFC", fg="#4A5568",
                 wraplength=370, justify="center").pack(pady=(4, 8))

        self.vars = []
        primer_entry = None
        for etiqueta in etiquetas:
            tk.Label(f, text=etiqueta, font=("Arial", 9, "bold"), bg="#F7FAFC").pack(anchor="w")
            var = tk.StringVar()
            entry = tk.Entry(f, textvariable=var, show="*", font=("Arial", 14), justify="center")
            entry.pack(fill=tk.X, pady=(2, 8))
            self.vars.append(var)
            if primer_entry is None:
                primer_entry = entry

        tk.Button(f, text=texto_boton, font=("Arial", 11, "bold"), bg=color, fg="white", pady=5,
                  command=self.aceptar).pack(fill=tk.X, pady=(4, 4))
        tk.Button(f, text="Cancelar", font=("Arial", 10), bg="#E2E8F0",
                  command=self.cancelar).pack(fill=tk.X)

        self.top.bind("<Return>", lambda e: self.aceptar())
        self.top.bind("<KP_Enter>", lambda e: self.aceptar())
        self.top.bind("<Escape>", lambda e: self.cancelar())
        self.top.protocol("WM_DELETE_WINDOW", self.cancelar)

        self.top.grab_set()
        primer_entry.focus_set()

    def aceptar(self):
        self.resultado = [v.get() for v in self.vars]
        self.top.destroy()

    def cancelar(self):
        self.resultado = None
        self.top.destroy()

    def mostrar(self):
        self.parent.wait_window(self.top)
        return self.resultado


def _crear_password_inicial(parent):
    """Solicita crear la contraseña de administrador por primera vez."""
    while True:
        dlg = _DialogoPassword(
            parent,
            "Crear Contraseña de Administrador",
            "Aún no existe una contraseña de administrador.\n"
            "Créela ahora; se pedirá para cancelar ventas y abrir o cerrar caja.",
            ["Nueva contraseña:", "Repetir contraseña:"],
            "Guardar Contraseña",
            color="#38A169",
        )
        res = dlg.mostrar()
        if res is None:
            return False
        nueva, repetida = res
        if nueva != repetida:
            messagebox.showwarning("Atención", "Las contraseñas no coinciden. Intente de nuevo.", parent=parent)
            continue
        ok, msg = establecer_password(nueva)
        if not ok:
            messagebox.showwarning("Atención", msg, parent=parent)
            continue
        messagebox.showinfo("Contraseña Creada",
                            "La contraseña de administrador se guardó correctamente.\n\n"
                            "Guárdela en un lugar seguro.", parent=parent)
        return True


def solicitar_autorizacion(parent, accion):
    """
    Pide la contraseña de administrador para realizar 'accion'.
    Retorna True solo si la contraseña es correcta.
    """
    if not existe_password():
        # La primera vez se crea la contraseña; quien la crea queda autorizado.
        return _crear_password_inicial(parent)

    intentos = 3
    while intentos > 0:
        dlg = _DialogoPassword(
            parent,
            "Autorización de Administrador",
            "Se requiere la contraseña del administrador para:\n{}".format(accion),
            ["Contraseña de administrador:"],
            "Autorizar",
            color="#C53030",
        )
        res = dlg.mostrar()
        if res is None:
            return False
        if verificar_password(res[0]):
            return True
        intentos -= 1
        if intentos > 0:
            messagebox.showerror("Acceso Denegado",
                                 "Contraseña incorrecta. Le quedan {} intento(s).".format(intentos),
                                 parent=parent)
    messagebox.showerror("Acceso Denegado",
                         "Contraseña incorrecta. Operación no autorizada.", parent=parent)
    return False


def cambiar_password_dialogo(parent):
    """Permite cambiar la contraseña de administrador (pide la actual)."""
    if not existe_password():
        return _crear_password_inicial(parent)

    dlg = _DialogoPassword(
        parent,
        "Cambiar Contraseña de Administrador",
        "Ingrese la contraseña actual y la nueva contraseña.",
        ["Contraseña actual:", "Nueva contraseña:", "Repetir nueva contraseña:"],
        "Cambiar Contraseña",
    )
    res = dlg.mostrar()
    if res is None:
        return False
    actual, nueva, repetida = res
    if not verificar_password(actual):
        messagebox.showerror("Acceso Denegado", "La contraseña actual es incorrecta.", parent=parent)
        return False
    if nueva != repetida:
        messagebox.showwarning("Atención", "Las contraseñas nuevas no coinciden.", parent=parent)
        return False
    ok, msg = establecer_password(nueva)
    if ok:
        messagebox.showinfo("Contraseña Actualizada", "La contraseña de administrador se cambió correctamente.", parent=parent)
    else:
        messagebox.showwarning("Atención", msg, parent=parent)
    return ok
