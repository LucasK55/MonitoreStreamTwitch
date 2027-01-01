# Bot de Discord para Monitoreo de Streams de Twitch

Este proyecto es un bot de Discord que monitorea una lista de canales de Twitch y realiza acciones automáticas cuando detecta que alguno está transmitiendo en vivo. Además, responde a mensajes en Discord que contengan enlaces de Twitch y puede interactuar automáticamente en el chat del stream.

## Características

- Monitorea canales de Twitch especificados y detecta cuándo están en vivo.
- Abre automáticamente el stream en el navegador y envía un mensaje predefinido en el chat del canal.
- Responde a mensajes de Discord que contengan enlaces de Twitch, abriendo el enlace y enviando el mensaje en el chat.
- Abre cada transmisión una sola vez: vale el primer aviso que llegue (Discord o la API de Twitch) y el otro se ignora.
- Ignora enlaces que no sean de Twitch por seguridad.
- Reproduce un sonido al abrir un stream.

## Descarga rápida (sin instalar Python)

1. Descargá la última versión: **[StreamMonitor.exe](https://github.com/LucasK55/MonitoreStreamTwitch/releases/latest/download/StreamMonitor.exe)**. Las versiones anteriores están en [Releases](https://github.com/LucasK55/MonitoreStreamTwitch/releases).
2. Ponelo en cualquier carpeta y abrilo con doble clic.
3. La primera vez, Windows puede mostrar **"Windows protegió su PC"** porque el programa no está firmado. Tocá **Más información › Ejecutar de todas formas**.
4. En **Cuentas**, cargá el token de tu bot de Discord y tocá **Conectar con Twitch**.

### Conectar con Twitch

1. En **Cuentas**, tocá **Conectar con Twitch**.
2. Se abre `twitch.tv/activate` en el navegador y la app muestra un código.
3. Escribí el código en esa página (o confirmalo si ya aparece) y tocá **Autorizar**.
4. La app muestra **Conectado como tu_usuario**. La sesión se renueva sola; si no usás la app por más de 30 días, Twitch pide conectar de nuevo.

La app no necesita ningún Client Secret: usa una aplicación de Twitch de tipo **Público**, cuyo Client ID va dentro del programa (no es un dato secreto). Para usar tu propia app de Twitch, abrí **Opciones avanzadas** en Cuentas.

#### Para quien publica la app: registrar el Client ID público

1. Entrá a la [consola de desarrolladores de Twitch](https://dev.twitch.tv/console/apps) y tocá **Registrar tu aplicación**.
2. Nombre: por ejemplo `Stream Monitor`. URL de redireccionamiento de OAuth: `http://localhost` (no se usa, pero es obligatoria). Categoría: **Application Integration**.
3. En **Tipo de cliente** elegí **Público** y guardá.
4. Copiá el **Client ID** en `TWITCH_PUBLIC_CLIENT_ID` dentro de `twitch_auth.py` y recompilá el `.exe`.

La configuración se guarda en `%APPDATA%\MonitoreStreamTwitch`, así que podés reemplazar el `.exe` por una versión nueva sin perderla.

Para llevarlo a otra PC solo copiás `StreamMonitor.exe` (las claves no viajan con el archivo: hay que cargarlas de nuevo en esa PC).

## Requisitos

- [Python](https://www.python.org/downloads/) 3.8 o superior (ver la guía de instalación más abajo).
- Las librerías de `requirements.txt`: [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter), [discord.py](https://github.com/Rapptz/discord.py), [Requests](https://pypi.org/project/requests/) y [PyAutoGUI](https://pypi.org/project/PyAutoGUI/).
- Windows, para el sonido al abrir un stream (`winsound`). En otros sistemas el bot funciona sin sonido.
- Un bot de Discord y su token.
- Una cuenta de Twitch (se conecta desde la app con **Conectar con Twitch**; no hace falta crear claves).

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

El ejecutable queda en `dist\StreamMonitor.exe`. Cada push a GitHub también lo compila automáticamente (pestaña **Actions**), y cuando cambia `APP_VERSION` en `bot_discord.py` y el cambio llega a `main`, se publica solo como una Release nueva.

## Uso

Ejecuta la interfaz con:

```sh
python bot_discord.py
```

La ventana tiene tres secciones:

- **Panel:** botones Iniciar/Detener, estado del bot, lista de canales (con indicador **EN VIVO**; se agregan escribiendo el nombre o pegando el link) y el registro de actividad.
- **Cuentas:** token de Discord y botón **Conectar con Twitch**.
- **Chat y opciones:** mensaje para el chat, posición del chat con el botón **Capturar posición** (reemplaza al viejo `pruebaCoordenadas.py`), intervalo de verificación, sonido y links de Discord.

Los cambios se guardan solos y se aplican aunque el bot esté corriendo (salvo las claves, que requieren reiniciarlo).

La configuración se guarda en `%APPDATA%\MonitoreStreamTwitch\config.json` y la sesión de Twitch en `twitch_auth.json` (en Linux/Mac, `~/.config/MonitoreStreamTwitch/config.json`), nunca dentro del repositorio.

En el [portal de desarrolladores de Discord](https://discord.com/developers/applications) tenés que activar **Message Content Intent** para que el bot lea los links que llegan con `@everyone`.

## Notas

- Las coordenadas del chat dependen de tu resolución y navegador: volvé a capturarlas si cambiás de pantalla.
- El sonido (`winsound`) solo funciona en Windows; en otros sistemas el bot funciona sin sonido.
- No compartas tus tokens ni credenciales en público.

---
[Descargar el ejecutable](https://github.com/LucasK55/MonitoreStreamTwitch/releases/latest/download/StreamMonitor.exe)

¡Contribuciones y sugerencias son bienvenidas!
