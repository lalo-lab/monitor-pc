# Monitor PC

App Android para ver desde el móvil, en la red de casa, cómo se usan los recursos del PC (CPU, RAM, GPU, VRAM, temperatura, discos) y más o menos en qué tarea o proyecto de Claude se están usando.

**Sin nada en segundo plano:** la app pregunta al PC cada 2,5 s solo mientras está en pantalla. Cuando la cierras o cambias de app, deja de preguntar. El servidor del PC no mide ni envía nada por su cuenta: solo calcula cuando le llega una pregunta con la clave correcta, y solo desde la red local.

## PC (Windows)
1. `pc\autoarranque.ps1` lo deja arrancando oculto al iniciar Windows (o abre `pc\iniciar.cmd` a mano). `pc\ver_clave.cmd` muestra la **dirección** y la **clave**.
2. La primera vez Windows pregunta por el firewall: permite **solo redes privadas**.
   Si no pregunta, en PowerShell como administrador:
   `netsh advfirewall firewall add rule name="Monitor PC" dir=in action=allow protocol=TCP localport=8765 profile=private remoteip=localsubnet`
3. Se usa solo Python de serie: no hace falta instalar nada.

## Móvil
1. Descarga `monitor-pc.apk` de [Releases](../../releases/latest) e instálalo.
2. Escribe la dirección y la clave en ⚙.
3. Cuando hay versión nueva, la app lo avisa al abrirla y se actualiza con un botón.

## Qué muestra
- CPU, RAM, GPU, VRAM, temperatura y vatios de la GPU, con una gráfica de los últimos minutos.
- **Qué está haciendo:** las cadenas `.sh` en marcha (proyecto, paso actual y última línea del log), la cola de ComfyUI con su proyecto, y las tareas pesadas (ComfyUI, Wan, Flux, voz, Whisper, Blender, LLM, ffmpeg).
- Las conversaciones de Claude con actividad en los últimos 30 min (por el título).
- Los procesos que más consumen y el espacio libre en disco.

## Publicar una versión nueva
Sube `versionCode` y `versionName` en `app/build.gradle.kts` y ejecuta `.\publicar.ps1 "qué cambió"`.
