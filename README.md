![Compresor de Video](docs/cover.webp)

# Compresor de Video

Una herramienta local para reducir el tamaño de videos con FFmpeg. La interfaz se abre en el navegador, pero los videos se leen y guardan en tu computadora: no se suben a ningún sitio.

## Cómo abrirlo

Necesitas Python 3.8 o posterior y FFmpeg con `ffprobe`. Para usar el selector de archivos también necesitas Tkinter. Si el selector no abre, puedes pegar la ruta del video.

- **Windows:** instala Python y FFmpeg y abre `INICIAR_WINDOWS.bat`. Si FFmpeg no está en el PATH, puedes colocar `ffmpeg.exe` y `ffprobe.exe` junto a `app.py`.
- **Linux Mint / Ubuntu:** instala los componentes con `sudo apt install python3 python3-tk ffmpeg` y ejecuta `./INICIAR_LINUX.sh` desde la carpeta del proyecto.
- **macOS:** con Python, FFmpeg y (opcionalmente) Tkinter instalados, ejecuta `python3 app.py`.

No abras `index.html` directamente. Si el navegador no se abre solo, copia la dirección que aparece en la terminal. Déjala abierta mientras trabajas; pulsa **Ctrl+C** para cerrar el servidor local.

## Modos

| Modo | Qué hace |
| --- | --- |
| **Tamaño objetivo** | Calcula el bitrate a partir de la duración y el tamaño deseado. Codifica en una pasada, sin cortar el video; el tamaño es aproximado y puede quedar por encima del objetivo. |
| **Alta calidad visual (CRF)** | Permite elegir una calidad constante en vez de fijar un tamaño. Un CRF menor prioriza la calidad y suele producir archivos más grandes. |
| **Sin pérdida de píxeles** | Guarda en MKV con HEVC sin pérdida y copia las pistas de audio compatibles. Puede generar archivos más grandes o fallar con formatos de píxel no admitidos. |

En modo tamaño objetivo, **Automático** prueba NVIDIA NVENC, Intel Quick Sync y AMD AMF si FFmpeg y el equipo los admiten; si ninguno está disponible, usa la CPU. Los otros dos modos usan la CPU. Para H.264 o HEVC por CPU, FFmpeg debe incluir `libx264` o `libx265`, respectivamente.

La salida se guarda como `nombre_comprimido` junto al original o en la carpeta elegida. No se modifica el original. Los modos objetivo y CRF conservan solo la primera pista de audio (AAC estéreo); no se copian subtítulos ni pistas de video adicionales.

El servidor escucha únicamente en `127.0.0.1`. El proyecto está pensado para ejecutarse localmente, no para publicarlo como servicio web.
