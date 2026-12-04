# Bot de Discord para Monitoreo de Streams de Twitch

Este proyecto es un bot de Discord que monitorea una lista de canales de Twitch y realiza acciones automáticas cuando detecta que alguno está transmitiendo en vivo. Además, responde a mensajes en Discord que contengan enlaces de Twitch y puede interactuar automáticamente en el chat del stream.

## Características

- Monitorea canales de Twitch especificados y detecta cuándo están en vivo.
- Abre automáticamente el stream en el navegador y envía un mensaje predefinido en el chat del canal.
- Responde a mensajes de Discord que contengan enlaces de Twitch, abriendo el enlace y enviando el mensaje en el chat.
- Ignora enlaces que no sean de Twitch por seguridad.
- Reproduce un sonido al abrir un stream.

## Requisitos

- Python 3.8 o superior
- [Discord.py](https://github.com/Rapptz/discord.py)
- [Requests](https://pypi.org/project/requests/)
- [PyAutoGUI](https://pypi.org/project/PyAutoGUI/)
- [winsound](https://docs.python.org/3/library/winsound.html) (solo Windows)
- Un archivo de sonido llamado `sound.wav` en el mismo directorio que el script.
- Un bot de Discord y sus credenciales.
- Credenciales de aplicación de Twitch (Client ID y Client Secret).

## Instalación

1. Clona este repositorio.
2. Instala las dependencias:

   ```sh
   pip install -r requirements.txt
   ```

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
