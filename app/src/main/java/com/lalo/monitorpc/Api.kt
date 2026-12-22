package com.lalo.monitorpc

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

data class Gpu(val nombre: String, val pct: Double, val vram: Double, val vramTotal: Double, val temp: Double, val vatios: Double, val ventilador: Double)
data class Disco(val unidad: String, val libre: Int, val total: Int)
data class Sesion(val titulo: String, val carpeta: String, val haceS: Int)
data class Cadena(val script: String, val proyecto: String, val paso: String, val linea: String)
data class Tarea(val tarea: String, val proyecto: String, val cpu: Double, val ramMb: Int)
data class Proceso(val nombre: String, val cpu: Double, val ramMb: Int, val tarea: String, val proyecto: String)
data class Trabajo(val nombre: String, val proyecto: String, val corre: Boolean, val pct: Double?, val etiqueta: String,
                   val desdeS: Int, val pasoS: Int?, val fin: String, val ultima: String)
data class Comfy(val enCurso: Int, val enCola: Int, val trabajo: String, val proyecto: String)
data class Estado(
    val hora: String, val cpu: Double, val ramUsada: Double, val ramTotal: Double, val ramPct: Int,
    val gpu: Gpu?, val discos: List<Disco>, val sesiones: List<Sesion>, val cadenas: List<Cadena>,
    val comfy: Comfy?, val tareas: List<Tarea>, val top: List<Proceso>, val trabajos: List<Trabajo>,
)

/** Pregunta al PC. Solo se llama mientras la app está en pantalla. */
object Api {
    suspend fun estado(host: String, clave: String): Estado = withContext(Dispatchers.IO) {
        val h = if (host.contains(':')) host else "$host:8765"
        val c = URL("http://$h/estado").openConnection() as HttpURLConnection
        c.connectTimeout = 4000; c.readTimeout = 15000
        c.setRequestProperty("X-Clave", clave.trim().uppercase())
        try {
            when (c.responseCode) {
                200 -> {}
                403 -> error("Clave incorrecta")
                else -> error("El PC respondió ${c.responseCode}")
            }
            parse(JSONObject(c.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }))
        } finally { c.disconnect() }
    }

    private fun <T> JSONArray?.lista(f: (JSONObject) -> T): List<T> =
        if (this == null) emptyList() else (0 until length()).map { f(getJSONObject(it)) }

    private fun parse(j: JSONObject): Estado {
        val r = j.getJSONObject("ram")
        val g = j.optJSONObject("gpu")
        val cf = j.optJSONObject("comfyui")
        return Estado(
            hora = j.optString("hora"), cpu = j.optDouble("cpu", 0.0),
            ramUsada = r.optDouble("usada_gb"), ramTotal = r.optDouble("total_gb"), ramPct = r.optInt("pct"),
            gpu = g?.let { Gpu(it.optString("nombre"), it.optDouble("pct", 0.0), it.optDouble("vram_gb", 0.0), it.optDouble("vram_total_gb", 1.0),
                it.optDouble("temp", 0.0), it.optDouble("vatios", 0.0), it.optDouble("ventilador", 0.0)) },
            discos = j.optJSONArray("discos").lista { Disco(it.optString("unidad"), it.optInt("libre_gb"), it.optInt("total_gb")) },
            sesiones = j.optJSONArray("sesiones").lista { Sesion(it.optString("titulo"), it.optString("carpeta"), it.optInt("hace_s")) },
            cadenas = j.optJSONArray("cadenas").lista { Cadena(it.optString("script"), it.optString("proyecto"), it.optString("paso"), it.optString("ultima_linea")) },
            comfy = cf?.let { Comfy(it.optInt("en_curso"), it.optInt("en_cola"), it.optString("trabajo"), it.optString("proyecto")) },
            tareas = j.optJSONArray("tareas").lista { Tarea(it.optString("tarea"), it.optString("proyecto"), it.optDouble("cpu", 0.0), it.optInt("ram_mb")) },
            trabajos = j.optJSONArray("trabajos").lista {
                Trabajo(it.optString("nombre"), it.optString("proyecto"), it.optString("estado") == "corre",
                    if (it.isNull("pct") || !it.has("pct")) null else it.optDouble("pct"), it.optString("etiqueta"),
                    it.optInt("desde_s"), if (it.isNull("paso_s") || !it.has("paso_s")) null else it.optInt("paso_s"), it.optString("fin"), it.optString("ultima"))
            },
            top = j.optJSONArray("top").lista { Proceso(it.optString("nombre"), it.optDouble("cpu", 0.0), it.optInt("ram_mb"), it.optString("tarea"), it.optString("proyecto")) },
        )
    }
}
