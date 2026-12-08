# Compresor de video

![Compresor de video](docs/portada-compresion-antes-despues.webp)

Hice esta app para comprimir videos en mi computadora. Abre en el navegador y usa FFmpeg para procesar los archivos sin subirlos a internet.

## Instalación

Necesitás Python 3.8 o superior y FFmpeg con `ffprobe`. Tkinter sirve para abrir el selector de archivos; si no lo tenés, podés pegar la ruta del video.

- **Windows:** abrí `INICIAR_WINDOWS.bat`. Si FFmpeg no está en el PATH, poné `ffmpeg.exe` y `ffprobe.exe` junto a `app.py`.
- **Linux Mint y Ubuntu:** instalá `python3`, `python3-tk` y `ffmpeg`. Desde la carpeta del proyecto, ejecutá `./INICIAR_LINUX.sh`.
- **macOS:** ejecutá `python3 app.py` desde la carpeta del proyecto.

Si no se abre el navegador, copiá la dirección que aparece en la terminal. Dejá esa ventana abierta mientras usás la app.

## Cómo usarlo

1. Elegí un video o pegá su ruta.
2. Elegí un modo y ajustá la configuración.
3. Presioná **Comprimir video**. El archivo sale con el sufijo `_comprimido` junto al original, salvo que elijas otra carpeta.

| Modo | Cuándo usarlo |
| --- | --- |
| **Tamaño objetivo** | Si necesitás acercarte a un peso en MB. Hace una sola pasada y el archivo puede quedar por encima del valor elegido. |
| **CRF** | Si querés controlar la calidad sin fijar el tamaño. Cuanto menor sea el CRF, mayor será la calidad y normalmente también el peso. |
| **Sin pérdida** | Si querés conservar los píxeles. Guarda en MKV con HEVC y el archivo puede quedar más pesado. |

El modo **Automático** prueba la aceleración de NVIDIA, Intel o AMD cuando está disponible; si no, usa la CPU. Los modos de tamaño objetivo y CRF conservan la primera pista de audio en AAC estéreo y no copian subtítulos. El original queda intacto.
