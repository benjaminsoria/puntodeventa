# 💾 Guía de Actualización Segura y Respaldos en Memoria USB
## Punto de Venta - Dulcería

Esta guía explica paso a paso cómo actualizar el sistema en la computadora de la dulcería **sin perder ni alterar ningún dato existente** (productos, inventario, precios, ventas y cortes de caja), y cómo realizar respaldos periódicos en una memoria USB (Pendrive).

---

## 🔒 Regla de Oro: ¿Dónde está guardada tu información?

Toda la información del negocio vive en un **único archivo**:
```text
C:\puntodeventa\dulceria.db
```
En este archivo SQLite se almacenan:
- Catálogo de dulces, códigos de barras y precios de compra/venta.
- Existencias de inventario.
- Historial completo de ventas, cobros y folios de tickets.
- Turnos y cortes de caja diarios.
- Nombre de la tienda, teléfono y configuración de periféricos.

> **IMPORTANTE:**  
> Mientras **NUNCA sobreescribas ni borres el archivo `dulceria.db`** de tu computadora de trabajo, tus datos estarán 100% a salvo en cualquier actualización de código.

---

## 📦 Parte 1: Cómo instalar la actualización (Estabilidad, Impresora y Cajón) sin afectar tus datos

Esta actualización corrige el error `Error al escribir en puerto LPT1: [Errno 22] Invalid argument`, evita que el programa se trabe o se cierre de golpe al cobrar/imprimir y reduce errores de LED rojo en impresoras térmicas.

### 📋 Lista exacta de archivos que debes cambiar

Copia y reemplaza **únicamente estos 8 archivos `.py`** en la carpeta del programa en la computadora de la dulcería:

| Archivo a reemplazar | Qué corrige / mejora |
| :--- | :--- |
| **`ticket.py`** | Detección de impresoras USB/red con `EnumPrintersW`, escritura nativa Win32 para `LPT`/`COM`/`PRN` (sin `Errno 22`), pulso único seguro de cajón, respeto de la opción de corte en pruebas y ejecución en segundo plano con tiempo límite. |
| **`ventas.py`** | Cobro sin congelar la ventana, prevención de doble cobro con `Enter`, y avisos de impresora/cajón sin bloquear diálogos modales. |
| **`caja.py`** | Impresión del corte de caja y apertura manual de cajón en segundo plano, corrigiendo el bloqueo de ventanas modales al cerrar turno. |
| **`configuracion.py`** | Pruebas de impresión y cajón sin congelar la pantalla, respeto del checkbox **"Cortar papel automáticamente"** al probar impresora y lectura segura de ajustes. |
| **`reportes.py`** | Reimpresión de tickets en segundo plano sin trabar el historial y protección ante cantidades vacías. |
| **`main.py`** | Registro automático de errores en `pos_errores.log` (evita cierres silenciosos en `pythonw.exe`) y bloqueo de atajos `F7`/`F8`/`F12` mientras hay una ventana modal abierta. |
| **`database.py`** | Tiempo de espera de 15 s ante bloqueos de SQLite, cierre seguro de conexiones y normalización de valores vacíos en configuración. |
| **`inventario.py`** | Protección al mostrar existencias y precios si algún registro llegara a tener valores vacíos. |

**Archivos opcionales (no afectan el funcionamiento si no los copias):**
- `test_pos.py` *(pruebas automáticas de desarrollo)*.
- `MANUAL_ACTUALIZACION_Y_RESPALDOS.md` *(este manual)*.

> **⛔ ARCHIVOS QUE NUNCA DEBES COPIAR NI REEMPLAZAR:**
> - **`dulceria.db`** *(contiene tus productos, inventario, ventas y cortes reales de la tienda)*.
> - Carpetas **`respaldos/`**, **`tickets/`** y **`cortes/`** de la computadora de la dulcería.
> - No hace falta copiar la carpeta `__pycache__/` (Python la regenera automáticamente).

> **GARANTÍA DE SEGURIDAD PARA TU BASE DE DATOS:**  
> La estructura de **`dulceria.db` no cambia ni requiere migraciones**. Todos tus productos, precios, historial de ventas, turnos y cortes de caja se conservan intactos.

---

### Procedimiento Paso a Paso para Actualizar

#### Paso 1: Cerrar el Punto de Venta en la computadora de la dulcería
Asegúrate de que el programa esté completamente cerrado antes de copiar los archivos.

#### Paso 2: Hacer respaldo preventivo
Antes de reemplazar nada, haz una copia de seguridad de `dulceria.db` en tu memoria USB (ver **Parte 2** más abajo).

#### Paso 3: Preparar la memoria USB
Desde tu computadora de desarrollo, copia a una carpeta en tu memoria USB (por ejemplo `Actualizacion_POS`) **solo estos 8 archivos**:
- `ticket.py`
- `ventas.py`
- `caja.py`
- `configuracion.py`
- `reportes.py`
- `main.py`
- `database.py`
- `inventario.py`

*(Opcionalmente puedes copiar `MANUAL_ACTUALIZACION_Y_RESPALDOS.md` y `test_pos.py`, pero **NUNCA** copies `dulceria.db`).*

#### Paso 4: Reemplazar los archivos en la computadora de la dulcería
1. Conecta la memoria USB en la computadora de la dulcería.
2. Abre la carpeta donde está instalado el sistema (usualmente `C:\puntodeventa\`).
3. Selecciona los **8 archivos `.py`** en tu memoria USB, cópialos (`Ctrl + C`) y pégalos (`Ctrl + V`) dentro de `C:\puntodeventa\`.
4. Cuando Windows pregunte si deseas **Reemplazar / Sobreescribir** los archivos existentes, elige **"Sí a todo"**.

#### Paso 5: Configurar correctamente la impresora tras actualizar (Muy importante)
1. Abre el sistema normalmente con `iniciar_pos.bat`.
2. Presiona **`F5`** (o entra a la pestaña **`AJUSTES / USB (F5)`**).
3. En **Impresora de Tickets**, haz clic en **"Buscar Impresoras Conectadas"**.
4. **Si tu impresora se conecta por cable USB**:
   - Selecciona en la lista el **nombre exacto de tu impresora en Windows** (por ejemplo `POS-58`, `POS-80`, `EPSON TM-...`, o `(Predeterminada de Windows)` si ya está marcada como predeterminada en Windows).
   - **No dejes seleccionado `LPT1`** (ese puerto es solo para cable paralelo LPT antiguo; por eso aparecía el error `[Errno 22]`).
5. Haz clic en **"Guardar Cambios de Impresora"**.
6. Prueba primero con **"Probar Impresión de Ticket"** y luego con **"Probar Abrir Cajón"**.

> El sistema **ya no envía la orden de corte automático** de papel (la impresora se corta a mano con la sierra). Esa orden era la que dejaba la impresora con el LED rojo, por eso se quitó la casilla "Cortar papel automáticamente".

#### Paso 6: Qué revisar si llega a ocurrir algún fallo inesperado
Si alguna vez el sistema muestra un error o falla al abrir, revisa el archivo **`pos_errores.log`** que se genera automáticamente dentro de `C:\puntodeventa\`; ahí quedará guardado el detalle exacto con fecha y hora.

**Errores de la impresora de tickets:** cada vez que falla una impresión se guarda el detalle en **`impresora_errores.log`** (en la misma carpeta). Para abrirlo: **`F5` → "Ver Registro de Errores de Impresión"**. Cada entrada trae:
- Fecha y hora, el ticket (folio) y la impresora usada.
- El mensaje que vio el cajero.
- El estado que reportaba Windows de la impresora (ERROR, SIN_PAPEL, FUERA_DE_LINEA, TAPA_ABIERTA, etc.) y los trabajos que había en la cola.
- Cómo fue cambiando el estado del ticket segundo a segundo mientras se imprimía.

También se registran como **AVISO** los tickets que sí salieron pero en los que Windows marcó un error momentáneo, y como **LIMPIEZA** cada uso del botón "Limpiar Cola de Impresión". Si vuelve a fallar, copia ese archivo y compártelo para revisar el error exacto.

---

## 🏷️ Historial de Actualizaciones Previas
- **Exportación de Etiquetas (.doc):** Agregó `etiquetas.py` y el botón **"Exportar Etiquetas (.doc)"** en `inventario.py` (68 etiquetas por hoja Carta, 1.5 cm x 5.0 cm).
- **Impresora 70 mm:** Soporte de ancho de 36 columnas en `ticket.py` y `configuracion.py`.

---

## 🛡️ Parte 2: Manual de Respaldos en Memoria USB

Hacer respaldos periódicos en una memoria USB garantiza que, ante cualquier fallo eléctrico, virus o avería del disco duro, toda la información de la dulcería se recupere en minutos.

---

### Método 1: Respaldo directo desde el sistema (El más fácil y rápido)

El sistema incluye una función automatizada para exportar una copia fechada a tu memoria USB.

1. **Conecta tu memoria USB** en cualquier puerto de la computadora.
2. Abre el Punto de Venta y ve a la pestaña **[F5] AJUSTES / USB**.
3. En la columna derecha (3. Respaldos), haz clic en el botón azul:  
   **`COPIAR A MEMORIA USB`**.
4. Se abrirá una ventana del explorador de Windows:
   - Selecciona la unidad de tu memoria USB (por ejemplo `Disco extraíble (E:)` o `(F:)`).
   - Puedes crear una carpeta llamada `Respaldos_Dulceria` si deseas tenerlos ordenados.
   - Haz clic en **Aceptar**.
5. Aparecerá un mensaje de éxito:
   > *"¡Respaldo Exitoso! Se ha guardado una copia completa de la base de datos en su memoria USB: respaldo_dulceria_AAAAMMDD_HHMMSS.db"*
6. ¡Listo! El archivo contendrá la fecha y hora exacta del respaldo.

---

### Método 2: Respaldo manual desde el Explorador de Windows (Sin abrir el programa)

Si la computadora está apagada o prefieres hacerlo directamente desde Windows:

1. Conecta tu memoria USB.
2. Abre **Mi PC** (o *Equipo*) y entra a la carpeta donde está instalado el sistema:
   ```text
   C:\puntodeventa\
   ```
3. Busca el archivo llamado:
   ```text
   dulceria.db
   ```
4. Haz clic derecho sobre él y selecciona **Copiar** (o presiona `Ctrl + C`).
5. Abre tu memoria USB.
6. Haz clic derecho en un espacio en blanco y selecciona **Pegar** (o presiona `Ctrl + V`).
7. *(Recomendado)* Cambia el nombre del archivo en la memoria para identificarlo, por ejemplo:
   ```text
   dulceria_respaldo_2026_11_15.db
   ```

---

### Método 3: Respaldo Local Rápido (En la misma computadora)

Si no tienes una memoria USB a la mano en ese momento:
1. En **[F5] AJUSTES / USB**, haz clic en **`Guardar Respaldo Local Rápido`**.
2. El sistema guardará una copia en la carpeta `C:\puntodeventa\respaldos\`.
3. Verás la lista de las últimas copias generadas en la tabla inferior de esa misma pantalla.

---

## 🔄 Parte 3: ¿Cómo restaurar un respaldo si ocurre una emergencia?

Si en algún momento necesitas recuperar la información de una fecha anterior:

### Opción A: Desde la interfaz del sistema
1. Conecta la memoria USB con tu respaldo.
2. Ve a **[F5] AJUSTES / USB**.
3. En la columna derecha, haz clic en el botón rojo: **`Restaurar Base de Datos`**.
4. Selecciona el archivo `.db` que tienes guardado en tu memoria USB.
5. El sistema te pedirá confirmación:
   - *Nota de seguridad:* Antes de restaurar, el sistema crea automáticamente un respaldo de lo que tienes actualmente.
6. Al confirmar, los datos se cargarán de inmediato. Cierra y vuelve a abrir el programa.

### Opción B: Restauración manual
1. Cierra el Punto de Venta.
2. Ve a la carpeta `C:\puntodeventa\`.
3. Renombra el archivo dañado como `dulceria_vieja.db`.
4. Copia el archivo de respaldo desde tu USB a `C:\puntodeventa\`.
5. Renómbralo exactamente como:
   ```text
   dulceria.db
   ```
6. Vuelve a abrir el Punto de Venta con `iniciar_pos.bat`.

---

## 📅 Buenas Prácticas de Respaldo

- **Antes de cualquier actualización:** Siempre realiza un respaldo en tu USB antes de reemplazar archivos de código.
- **Frecuencia recomendada:** Al menos una vez por semana o cada fin de quincena tras realizar el corte de caja de la noche.
- **Mantener varias copias:** No borres los respaldos anteriores de la USB; como cada archivo pesa menos de 1 MB, puedes guardar cientos de respaldos sin llenar tu memoria.
- **Cuidado del pendrive:** Guarda la memoria USB en un lugar seguro y protegido del calor o humedad de la tienda.
