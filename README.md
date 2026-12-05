# Bot de Discord para Monitoreo de Streams de Twitch

Este proyecto es un bot de Discord que monitorea una lista de canales de Twitch y realiza acciones automáticas cuando detecta que alguno está transmitiendo en vivo. Además, responde a mensajes en Discord que contengan enlaces de Twitch y puede interactuar automáticamente en el chat del stream.

## Características

- Monitorea canales de Twitch especificados y detecta cuándo están en vivo.
- Abre automáticamente el stream en el navegador y envía un mensaje predefinido en el chat del canal.
- Responde a mensajes de Discord que contengan enlaces de Twitch, abriendo el enlace y enviando el mensaje en el chat.
- Ignora enlaces que no sean de Twitch por seguridad.
- Reproduce un sonido al abrir un stream.

## Descarga rápida (sin instalar Python)

1. Andá a la sección **Releases** del repositorio (o a **Actions › Compilar ejecutable de Windows ›** la última ejecución › **Artifacts**) y descargá `StreamMonitor.exe`.
2. Ponelo en cualquier carpeta y abrilo con doble clic.
3. La primera vez, Windows puede mostrar **"Windows protegió su PC"** porque el programa no está firmado. Tocá **Más información › Ejecutar de todas formas**.
4. Cargá tus claves en **Cuentas** y listo. La configuración se guarda en `%APPDATA%\MonitoreStreamTwitch`, así que podés reemplazar el `.exe` por una versión nueva sin perderla.

Para llevarlo a otra PC solo copiás `StreamMonitor.exe` (las claves no viajan con el archivo: hay que cargarlas de nuevo en esa PC).

## Requisitos

- [Python](https://www.python.org/downloads/) 3.8 o superior (ver la guía de instalación más abajo).
- Las librerías de `requirements.txt`: [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter), [discord.py](https://github.com/Rapptz/discord.py), [Requests](https://pypi.org/project/requests/) y [PyAutoGUI](https://pypi.org/project/PyAutoGUI/).
- Windows, para el sonido al abrir un stream (`winsound`). En otros sistemas el bot funciona sin sonido.
- Un bot de Discord y su token.
- Credenciales de una aplicación de Twitch (Client ID y Client Secret).

## Instalación

### Paso 1: instalar Python (Windows)

Python recomienda instalarlo con el **Python Install Manager** (el instalador nuevo oficial):

1. Abrí la página de [Python Install Manager en Microsoft Store](https://apps.microsoft.com/detail/9NQ7512CXL7T) (o abrí la app **Microsoft Store** y buscá "Python Install Manager") y tocá **Instalar** / **Obtener**.
2. Abrí el menú Inicio, escribí `cmd` y abrí **Símbolo del sistema**.
3. Instalá la última versión de Python con:

   ```sh
   py install
   ```

   Si te pregunta si querés agregar una carpeta al `PATH`, respondé que sí (`y`). Si te ofrece revisar la configuración, aceptá los cambios.
4. Cerrá el Símbolo del sistema, abrilo de nuevo y comprobá que quedó instalado:

   ```sh
   python --version
   python -m pip --version
   ```

   Tiene que aparecer algo como `Python 3.x.x` y `pip 2x.x ...`.

**Alternativa: instalador clásico.** En [python.org/downloads/windows](https://www.python.org/downloads/windows/) descargá el **Windows installer (64-bit)** de una versión estable. En la primera pantalla marcá **Add python.exe to PATH** (abajo de todo) antes de tocar **Install Now**. Si no la marcás, los comandos `python` y `pip` no van a funcionar.

**Si algo falla:**

- *"python no se reconoce como un comando"*: cerrá y volvé a abrir el Símbolo del sistema. Si sigue igual, probá con `py` en lugar de `python` (por ejemplo `py -m pip install -r requirements.txt` y `py bot_discord.py`).
- *Se abre la Microsoft Store al escribir `python`*: andá a **Configuración › Aplicaciones › Configuración avanzada de aplicaciones › Alias de ejecución de aplicaciones** y desactivá los alias `python.exe` y `python3.exe` que dicen "Instalador de aplicaciones".
- *Ya tenías Python instalado de antes*: no hace falta reinstalarlo si `python --version` muestra 3.8 o superior.

### Paso 2: descargar el proyecto

- **Sin Git:** en la página del repositorio en GitHub, tocá **Code › Download ZIP** y descomprimí el archivo en una carpeta.
- **Con Git:** `git clone https://github.com/LucasK55/MonitoreStreamTwitch.git`

### Paso 3: instalar las dependencias

En el Símbolo del sistema, entrá a la carpeta del proyecto e instalá las librerías:

```sh
cd ruta\a\MonitoreStreamTwitch
python -m pip install -r requirements.txt
```

### Compilar el .exe vos mismo (opcional)

```sh
python -m pip install pyinstaller
build_exe.bat
```

El ejecutable queda en `dist\StreamMonitor.exe`. Cada push a GitHub también lo compila automáticamente (pestaña **Actions**), y al crear un tag `v*` (por ejemplo `v2.0`) se publica como Release.

## Uso

Ejecuta la interfaz con:

```sh
python bot_discord.py
```

La ventana tiene tres secciones:

- **Panel:** botones Iniciar/Detener, estado del bot, lista de canales (con indicador **EN VIVO**; se agregan escribiendo el nombre o pegando el link) y el registro de actividad.
- **Cuentas:** token de Discord, Client ID y Client Secret de Twitch.
- **Chat y opciones:** mensaje para el chat, posición del chat con el botón **Capturar posición** (reemplaza al viejo `pruebaCoordenadas.py`), intervalo de verificación, sonido y links de Discord.

Los cambios se guardan solos y se aplican aunque el bot esté corriendo (salvo las claves, que requieren reiniciarlo).

La configuración se guarda en `%APPDATA%\MonitoreStreamTwitch\config.json` (en Linux/Mac, `~/.config/MonitoreStreamTwitch/config.json`), nunca dentro del repositorio.

En el [portal de desarrolladores de Discord](https://discord.com/developers/applications) tenés que activar **Message Content Intent** para que el bot lea los links que llegan con `@everyone`.

## Notas

- Las coordenadas del chat dependen de tu resolución y navegador: volvé a capturarlas si cambiás de pantalla.
- El sonido (`winsound`) solo funciona en Windows; en otros sistemas el bot funciona sin sonido.
- No compartas tus tokens ni credenciales en público.

---

¡Contribuciones y sugerencias son bienvenidas!
