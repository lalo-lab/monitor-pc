package com.lalo.monitorpc

import android.content.Context
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.LifecycleResumeEffect
import kotlinx.coroutines.*

private val Fondo = Color(0xFF0F172A)
private val Tarjeta = Color(0xFF1E293B)
private val Texto = Color(0xFFE2E8F0)
private val Suave = Color(0xFF94A3B8)
private val Verde = Color(0xFF4ADE80)
private val Azul = Color(0xFF60A5FA)
private val Violeta = Color(0xFFC084FC)
private val Ambar = Color(0xFFFBBF24)
private val Rojo = Color(0xFFF87171)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { MaterialTheme(colorScheme = darkColorScheme(primary = Azul, surface = Tarjeta, background = Fondo)) { Pantalla() } }
    }
}

private const val INTERVALOS_MS = 2500L
private const val HISTORIA = 60

@Composable
fun Pantalla() {
    val ctx = LocalContext.current
    val prefs = remember { ctx.getSharedPreferences("monitor", Context.MODE_PRIVATE) }
    var host by remember { mutableStateOf(prefs.getString("host", "") ?: "") }
    var clave by remember { mutableStateOf(prefs.getString("clave", "") ?: "") }
    var ajustes by remember { mutableStateOf(host.isBlank() || clave.isBlank()) }
    var estado by remember { mutableStateOf<Estado?>(null) }
    var errorTxt by remember { mutableStateOf<String?>(null) }
    val histCpu = remember { mutableStateListOf<Float>() }
    val histGpu = remember { mutableStateListOf<Float>() }
    var update by remember { mutableStateOf<UpdateInfo?>(null) }
    var progreso by remember { mutableStateOf<Float?>(null) }
    val scope = rememberCoroutineScope()

    // Al abrir: si hay versión nueva en GitHub, se baja e instala sola (sin tocar nada)
    LaunchedEffect(Unit) {
        val u = Updater.check(ctx) ?: return@LaunchedEffect
        update = u; progreso = 0f
        runCatching { Updater.downloadAndInstall(ctx, u) { progreso = it } }
        progreso = null
    }

    // Preguntar al PC SOLO mientras la app está en pantalla. Al salir se cancela: nada queda en segundo plano.
    LifecycleResumeEffect(host, clave, ajustes) {
        val job = if (!ajustes && host.isNotBlank()) scope.launch {
            while (isActive) {
                try {
                    val e = Api.estado(host, clave)
                    estado = e; errorTxt = null
                    histCpu.add(e.cpu.toFloat()); histGpu.add((e.gpu?.pct ?: 0.0).toFloat())
                    while (histCpu.size > HISTORIA) histCpu.removeAt(0)
                    while (histGpu.size > HISTORIA) histGpu.removeAt(0)
                } catch (ce: CancellationException) { throw ce
                } catch (t: Throwable) {
                    errorTxt = when {
                        t.message == "Clave incorrecta" -> "Clave incorrecta: revísala en ⚙"
                        else -> "Sin conexión con el PC (¿mismo Wi-Fi? ¿servidor encendido?)"
                    }
                }
                delay(INTERVALOS_MS)
            }
        } else null
        onPauseOrDispose { job?.cancel() }
    }

    Column(Modifier.fillMaxSize().background(Fondo).systemBarsPadding().verticalScroll(rememberScrollState()).padding(12.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Monitor PC", color = Texto, fontSize = 22.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
            Text(estado?.hora?.let { "act. $it" } ?: "", color = Suave, fontSize = 12.sp)
            TextButton(onClick = { ajustes = true }) { Text("⚙", fontSize = 20.sp, color = Texto) }
        }
        update?.let { u ->
            Caja(Ambar.copy(alpha = .15f)) {
                Text(if (progreso != null) "Actualizando a ${u.version}…" else "Versión nueva ${u.version} disponible", color = Ambar, fontWeight = FontWeight.Bold)
                if (u.notes.isNotBlank()) Text(u.notes, color = Texto, fontSize = 13.sp)
                val p = progreso
                if (p != null) LinearProgressIndicator(progress = { p }, modifier = Modifier.fillMaxWidth().padding(top = 6.dp))
                else Button(onClick = { scope.launch { progreso = 0f; runCatching { Updater.downloadAndInstall(ctx, u) { progreso = it } }; progreso = null } },
                    modifier = Modifier.padding(top = 6.dp)) { Text("Actualizar (${u.sizeMb} MB)") }
            }
        }
        errorTxt?.let { Caja(Rojo.copy(alpha = .15f)) { Text(it, color = Rojo) } }

        val e = estado
        if (e == null) {
            if (errorTxt == null && !ajustes) Text("Conectando…", color = Suave, modifier = Modifier.padding(12.dp))
        } else {
            Caja {
                Medidor("CPU", e.cpu / 100, "${e.cpu.toInt()} %", Verde)
                Medidor("RAM", e.ramPct / 100.0, "${e.ramUsada} / ${e.ramTotal} GB", Azul)
                e.gpu?.let { g ->
                    Medidor("GPU", g.pct / 100, "${g.pct.toInt()} %", Violeta)
                    Medidor("VRAM", g.vram / g.vramTotal, "${g.vram} / ${g.vramTotal} GB", Violeta.copy(alpha = .7f))
                    val tc = if (g.temp >= 83) Rojo else if (g.temp >= 75) Ambar else Suave
                    Text("${g.nombre}   ${g.temp.toInt()} °C · ${g.vatios.toInt()} W · ventilador ${g.ventilador.toInt()} %", color = tc, fontSize = 12.sp)
                }
                Grafica(histCpu, histGpu)
                Text("Verde CPU · violeta GPU · últimos ${(HISTORIA * INTERVALOS_MS / 1000) / 60 + 1} min con la app abierta", color = Suave, fontSize = 11.sp)
            }

            Titulo("Qué está haciendo")
            Caja {
                if (e.cadenas.isEmpty() && e.trabajos.isEmpty() && e.comfy?.enCurso ?: 0 == 0 && e.tareas.isEmpty()) Text("Nada pesado en marcha", color = Suave)
                var cabEspera = false
                e.trabajos.forEach { t ->
                    if (!t.corre && !cabEspera) {
                        cabEspera = true
                        Text("En espera", color = Suave, fontSize = 12.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 4.dp, bottom = 2.dp))
                    }
                    FilaTrabajo(t)
                }
                if (e.trabajos.isEmpty()) e.cadenas.forEach { c ->
                    Text("▶ ${c.proyecto.ifBlank { "?" }}  (${c.script})", color = Verde, fontWeight = FontWeight.Bold)
                    if (c.paso.isNotBlank()) Text("Paso: ${c.paso}", color = Texto, fontSize = 13.sp)
                    if (c.linea.isNotBlank()) Text(c.linea, color = Suave, fontSize = 12.sp, fontFamily = FontFamily.Monospace)
                    Spacer(Modifier.height(6.dp))
                }
                e.comfy?.takeIf { it.enCurso > 0 || it.enCola > 0 }?.let { c ->
                    Text("ComfyUI: ${c.enCurso} en curso, ${c.enCola} en cola", color = Violeta, fontWeight = FontWeight.Bold)
                    if (c.trabajo.isNotBlank()) Text("${c.trabajo}${if (c.proyecto.isNotBlank()) "  →  ${c.proyecto}" else ""}", color = Suave, fontSize = 12.sp)
                    Spacer(Modifier.height(6.dp))
                }
                e.tareas.sortedByDescending { it.ramMb }.forEach { t ->
                    Fila(t.tarea + if (t.proyecto.isNotBlank()) " · ${t.proyecto}" else "", "${t.cpu} % · ${mb(t.ramMb)}")
                }
            }

            Titulo("Conversaciones de Claude (últimos 30 min)")
            Caja {
                if (e.sesiones.isEmpty()) Text("Ninguna activa", color = Suave)
                e.sesiones.forEach { s ->
                    val vivo = s.haceS < 90
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Box(Modifier.size(8.dp).clip(RoundedCornerShape(4.dp)).background(if (vivo) Verde else Suave))
                        Spacer(Modifier.width(8.dp))
                        Text(s.titulo, color = Texto, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
                        Text("${s.carpeta} · ${hace(s.haceS)}", color = Suave, fontSize = 12.sp)
                    }
                }
            }

            Titulo("Procesos que más consumen")
            Caja {
                e.top.forEach { p ->
                    val n = if (p.tarea.isNotBlank()) "${p.tarea}${if (p.proyecto.isNotBlank()) " · ${p.proyecto}" else ""}" else p.nombre
                    Fila(n, "${p.cpu} % · ${mb(p.ramMb)}")
                }
            }

            Titulo("Discos")
            Caja { e.discos.forEach { d -> Medidor("${d.unidad}:", 1.0 - d.libre.toDouble() / d.total.coerceAtLeast(1), "${d.libre} GB libres de ${d.total}", Suave) } }
            Text("La app solo pregunta al PC mientras está abierta. Versión ${Updater.currentVersion(ctx)}", color = Suave, fontSize = 11.sp, modifier = Modifier.padding(top = 8.dp))
        }
    }

    if (ajustes) {
        var h by remember { mutableStateOf(host) }
        var k by remember { mutableStateOf(clave) }
        AlertDialog(
            onDismissRequest = { if (host.isNotBlank()) ajustes = false },
            title = { Text("Conectar con el PC") },
            text = {
                Column {
                    Text("En el PC, la ventana «Monitor PC» muestra la dirección y la clave.", fontSize = 13.sp)
                    OutlinedTextField(h, { h = it.trim() }, label = { Text("Dirección (ej. 192.168.0.15)") }, singleLine = true)
                    OutlinedTextField(k, { k = it.trim() }, label = { Text("Clave") }, singleLine = true)
                }
            },
            confirmButton = {
                Button(onClick = {
                    prefs.edit().putString("host", h).putString("clave", k).apply()
                    host = h; clave = k; estado = null; histCpu.clear(); histGpu.clear(); ajustes = false
                }, enabled = h.isNotBlank() && k.isNotBlank()) { Text("Guardar") }
            },
            dismissButton = { if (host.isNotBlank()) TextButton(onClick = { ajustes = false }) { Text("Cancelar") } },
        )
    }
}

@Composable
private fun FilaTrabajo(t: Trabajo) = Column(Modifier.fillMaxWidth().padding(vertical = 5.dp)) {
    val col = if (t.corre) Verde else Suave
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text((if (t.corre) "▶ " else "⏸ ") + t.proyecto.ifBlank { "?" } + "  (${t.nombre})", color = if (t.corre) Texto else Suave,
            fontWeight = FontWeight.Bold, fontSize = 14.sp, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
        Text(t.pct?.let { "${it.toInt()} %" } ?: "—", color = col, fontWeight = FontWeight.Bold, fontSize = 14.sp)
    }
    val p = t.pct
    val mod = Modifier.fillMaxWidth().padding(vertical = 4.dp).height(if (t.corre) 8.dp else 6.dp).clip(RoundedCornerShape(4.dp))
    val pista = Color(0xFF334155)
    if (p != null) LinearProgressIndicator(progress = { (p / 100).toFloat().coerceIn(0f, 1f) }, modifier = mod,
        color = if (t.corre) Verde else Azul.copy(alpha = .55f), trackColor = pista, gapSize = 0.dp, drawStopIndicator = {})
    else LinearProgressIndicator(modifier = mod, color = if (t.corre) Verde.copy(alpha = .7f) else Suave.copy(alpha = .5f), trackColor = pista)
    if (t.etiqueta.isNotBlank()) Text(t.etiqueta, color = if (t.corre) Texto else Suave, fontSize = 13.sp)
    val tiempos = buildList {
        add("lleva ${dur(t.desdeS)}")
        t.pasoS?.let { add(if (t.corre) "paso actual ${dur(it)}" else "esperando ${dur(it)}") }
        if (t.fin.isNotBlank()) add("fin ≈ ${t.fin}")
    }.joinToString(" · ")
    Text(tiempos, color = Suave, fontSize = 11.sp)
    if (t.ultima.isNotBlank()) Text(t.ultima, color = Suave, fontSize = 11.sp, fontFamily = FontFamily.Monospace, maxLines = 1, overflow = TextOverflow.Ellipsis)
}

private fun dur(s: Int) = when {
    s < 60 -> "$s s"; s < 3600 -> "${s / 60} min"; s < 86400 -> "${s / 3600} h ${s % 3600 / 60} min"; else -> "${s / 86400} d ${s % 86400 / 3600} h"
}

private fun mb(m: Int) = if (m >= 1024) "%.1f GB".format(m / 1024.0) else "$m MB"
private fun hace(s: Int) = when { s < 60 -> "ahora"; s < 3600 -> "hace ${s / 60} min"; else -> "hace ${s / 3600} h" }

@Composable private fun Titulo(t: String) = Text(t, color = Texto, fontWeight = FontWeight.Bold, fontSize = 15.sp, modifier = Modifier.padding(top = 14.dp, bottom = 4.dp))

@Composable
private fun Caja(color: Color = Tarjeta, content: @Composable ColumnScope.() -> Unit) =
    Column(Modifier.fillMaxWidth().padding(vertical = 4.dp).clip(RoundedCornerShape(12.dp)).background(color).padding(12.dp), content = content)

@Composable
private fun Fila(a: String, b: String) = Row(Modifier.fillMaxWidth().padding(vertical = 2.dp)) {
    Text(a, color = Texto, fontSize = 13.sp, modifier = Modifier.weight(1f), maxLines = 1, overflow = TextOverflow.Ellipsis)
    Text(b, color = Suave, fontSize = 13.sp)
}

@Composable
private fun Medidor(nombre: String, f: Double, valor: String, color: Color) = Column(Modifier.padding(vertical = 4.dp)) {
    Row { Text(nombre, color = Texto, fontSize = 13.sp, modifier = Modifier.weight(1f)); Text(valor, color = Suave, fontSize = 13.sp) }
    val c = if (f > .92) Rojo else color
    Box(Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(4.dp)).background(Color(0xFF334155))) {
        Box(Modifier.fillMaxWidth(f.toFloat().coerceIn(0f, 1f)).fillMaxHeight().background(c))
    }
}

@Composable
private fun Grafica(a: List<Float>, b: List<Float>) = Canvas(Modifier.fillMaxWidth().height(70.dp).padding(top = 8.dp)) {
    drawLine(Color(0xFF334155), Offset(0f, size.height), Offset(size.width, size.height))
    for ((serie, col) in listOf(a to Verde, b to Violeta)) {
        if (serie.size < 2) continue
        val p = Path(); val dx = size.width / (HISTORIA - 1)
        val x0 = size.width - (serie.size - 1) * dx
        serie.forEachIndexed { i, v -> val x = x0 + i * dx; val y = size.height * (1 - v / 100f); if (i == 0) p.moveTo(x, y) else p.lineTo(x, y) }
        drawPath(p, col, style = Stroke(width = 3f))
    }
}
