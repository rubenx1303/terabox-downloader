"""
Descargador de TeraBox desde la terminal (archivos sueltos y carpetas enteras),
usando la librería TeraboxDL (pip install terabox-downloader==1.8).

Uso:
    python descargar_terabox.py      (o doble clic en "Descargar TeraBox.bat")

Te pide la cookie "ndus" de tu cuenta de TeraBox y el enlace de la página
compartida (lo que sale en la barra de direcciones). Descarga todo lo que haya
dentro, subcarpetas incluidas, en  Descargas\\TeraBox.
La cookie solo se envía a TeraBox.
"""
import getpass
import os
import re
import shutil
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse, parse_qs

# Para que los nombres con tildes, emojis, etc. no rompan la consola de Windows
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

try:
    import requests
    from TeraboxDL import TeraboxDL
except ImportError:
    print("Falta la librería. Instálala con:\n  python -m pip install terabox-downloader==1.8")
    input("\nPulsa Enter para salir...")
    sys.exit(1)

CARPETA_SCRIPT = Path(__file__).resolve().parent
ARCHIVO_COOKIE = CARPETA_SCRIPT / "cookie_terabox.txt"
CARPETA_DESTINO = Path.home() / "Downloads" / "TeraBox"
POR_PAGINA = 100
PARALELO_POR_DEFECTO = 4   # archivos descargándose a la vez
PARALELO_MAXIMO = 8
REINTENTOS = 8
TROZO = 256 * 1024


# ----------------------------------------------------------------- utilidades
def normalizar_cookie(valor: str) -> str:
    """Acepta tanto 'ndus=XXXX' como solo 'XXXX'."""
    valor = valor.strip().strip('"').strip("'").replace("\x16", "")
    if not valor:
        return ""
    if not valor.lower().startswith("ndus="):
        valor = "ndus=" + valor
    return valor


def obtener_cookie() -> str:
    if ARCHIVO_COOKIE.exists():
        guardada = normalizar_cookie(ARCHIVO_COOKIE.read_text(encoding="utf-8"))
        if guardada:
            print(f"Usando la cookie guardada en {ARCHIVO_COOKIE.name}")
            return guardada

    print("Pega la cookie 'ndus' de TeraBox y pulsa Enter.")
    print("(No verás nada mientras la pegas: es normal, está oculta.)")
    cookie = normalizar_cookie(getpass.getpass("Cookie ndus: "))
    if not cookie:
        # Algunas consolas no dejan pegar en modo oculto: probamos en modo visible
        print("No se recibió nada. Pégala de nuevo (esta vez se verá):")
        cookie = normalizar_cookie(input("Cookie ndus: "))
    if not cookie:
        print("Sin cookie no se puede continuar.")
        sys.exit(1)

    if input("¿Guardarla para no tener que pegarla la próxima vez? (s/N): ").strip().lower() == "s":
        ARCHIVO_COOKIE.write_text(cookie, encoding="utf-8")
        print(f"Guardada en {ARCHIVO_COOKIE.name} (bórrala cuando quieras).")
    return cookie


def nombre_seguro(nombre: str) -> str:
    """Evita rutas raras y caracteres que Windows no admite en nombres de archivo."""
    nombre = os.path.basename(str(nombre).replace("\\", "/")) or "archivo_terabox"
    nombre = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", nombre).strip(" .")
    return nombre or "archivo_terabox"


def tam_legible(n: int) -> str:
    for unidad in ("bytes", "KB", "MB", "GB", "TB"):
        if n < 1024 or unidad == "TB":
            return f"{n:.2f} {unidad}" if unidad != "bytes" else f"{n} bytes"
        n /= 1024


def entre(texto: str, inicio: str, fin: str) -> str:
    i = texto.find(inicio)
    if i == -1:
        return ""
    i += len(inicio)
    j = texto.find(fin, i)
    return texto[i:j] if j != -1 else ""


# ------------------------------------------------------------ API de TeraBox
class ErrorTerabox(Exception):
    pass


def preparar_enlace(cabeceras: dict, enlace: str) -> dict:
    """Abre la página compartida y saca los datos que pide la API para listar."""
    r = requests.get(enlace, headers=cabeceras, timeout=30)
    if not r.ok:
        raise ErrorTerabox(f"No se pudo abrir el enlace (código {r.status_code}).")

    consulta = parse_qs(urlparse(r.url).query)
    surl = (consulta.get("surl") or [""])[0]
    if not surl:
        # Enlaces tipo .../s/1XXXX: el surl es lo que va detrás de "/s/1"
        m = re.search(r"/s/1([A-Za-z0-9_-]+)", r.url) or re.search(r"/s/1([A-Za-z0-9_-]+)", enlace)
        surl = m.group(1) if m else ""
    if not surl:
        raise ErrorTerabox("Ese enlace no parece un enlace compartido de TeraBox.")

    pagina = r.text
    m = re.search(r"fn%28%22([0-9A-Fa-f]+)%22%29", pagina)
    js_token = m.group(1) if m else ""
    logid = entre(pagina, "dp-logid=", "&")  # ya no siempre viene; es opcional
    bdstoken = entre(pagina, 'bdstoken":"', '"')
    if not js_token:
        raise ErrorTerabox("TeraBox no devolvió los datos esperados (puede que haya cambiado su web).")
    if not bdstoken:
        print("⚠ La cookie no parece estar activa en esta página (¿caducada o de otra cuenta?).")
        print("  Se intentará igualmente; si no hay enlaces de descarga, saca la cookie de nuevo.")

    # Si el enlace apunta a una subcarpeta concreta (…&path=/xxx), empezamos ahí
    ruta = (parse_qs(urlparse(enlace).query).get("path") or [""])[0]
    host = urlparse(r.url).netloc or "www.terabox.app"
    return {"surl": surl, "js_token": js_token, "logid": logid, "host": host,
            "referer": r.url, "ruta_inicial": ruta if ruta not in ("", "/") else ""}


def listar(cabeceras: dict, datos: dict, carpeta: str = "") -> list:
    """Devuelve todos los elementos de una carpeta del enlace (con paginación)."""
    elementos, pagina = [], 1
    while True:
        params = {
            "app_id": "250528", "web": "1", "channel": "dubox", "clienttype": "0",
            "jsToken": datos["js_token"],
            "page": str(pagina), "num": str(POR_PAGINA),
            "by": "name", "order": "asc",
            "site_referer": datos["referer"], "shorturl": datos["surl"],
        }
        if datos.get("logid"):
            params["dp-logid"] = datos["logid"]
        if carpeta:
            params["dir"] = carpeta
            params["root"] = "0"
        else:
            params["root"] = "1"

        r = requests.get(f"https://{datos['host']}/share/list", headers=cabeceras,
                         params=params, timeout=30)
        try:
            resp = r.json()
        except ValueError:
            raise ErrorTerabox(f"Respuesta no válida de TeraBox (código {r.status_code}).")
        if resp.get("errno"):
            raise ErrorTerabox(f"TeraBox respondió con error {resp.get('errno')}: "
                               f"{resp.get('errmsg') or resp.get('show_msg') or 'sin detalle'}")

        lote = resp.get("list") or []
        elementos.extend(lote)
        if len(lote) < POR_PAGINA:
            return elementos
        pagina += 1


def recorrer(cabeceras: dict, datos: dict, carpeta: str, relativa: Path, salida: list) -> None:
    """Recorre carpetas y subcarpetas y apunta cada archivo con su ruta local."""
    for item in listar(cabeceras, datos, carpeta):
        nombre = nombre_seguro(item.get("server_filename", ""))
        if str(item.get("isdir", "0")) == "1":
            print(f"  📁 {relativa / nombre}")
            recorrer(cabeceras, datos, item.get("path", ""), relativa / nombre, salida)
        else:
            salida.append({
                "file_name": nombre,
                "download_link": item.get("dlink", ""),
                "size_bytes": int(item.get("size", 0) or 0),
                "relativa": relativa,
            })


# ---------------------------------------------------------------- descargas
def corto(nombre: str, largo: int = 14) -> str:
    """El final del nombre suele ser lo que distingue (p. ej. '- 01.mkv')."""
    return nombre if len(nombre) <= largo else "…" + nombre[-(largo - 1):]


class Progreso:
    """Lleva la cuenta de lo descargado por todos los hilos y la muestra en una línea."""

    def __init__(self, total: int):
        self.total = total
        self.por_archivo = {}          # nombre corto -> (bytes hechos, bytes totales)
        self.hecho = 0
        self.lock = threading.Lock()
        self.muestras = [(time.time(), 0)]

    def empezar(self, nombre: str, hecho: int, total: int) -> None:
        with self.lock:
            self.por_archivo[nombre] = (hecho, total)

    def sumar(self, nombre: str, n: int) -> None:
        with self.lock:
            h, t = self.por_archivo.get(nombre, (0, 0))
            self.por_archivo[nombre] = (h + n, t)
            self.hecho += n

    def reiniciar(self, nombre: str) -> None:
        """El servidor no aceptó continuar: el archivo empieza de cero."""
        with self.lock:
            h, t = self.por_archivo.get(nombre, (0, 0))
            self.hecho -= h
            self.por_archivo[nombre] = (0, t)

    def terminar(self, nombre: str) -> None:
        with self.lock:
            self.por_archivo.pop(nombre, None)

    def avisar(self, texto: str) -> None:
        with self.lock:
            ancho = shutil.get_terminal_size((100, 20)).columns
            print("\r" + " " * (ancho - 1) + "\r" + texto, flush=True)

    def linea(self) -> str:
        with self.lock:
            ahora = time.time()
            self.muestras.append((ahora, self.hecho))
            self.muestras = [m for m in self.muestras if ahora - m[0] <= 10]
            t0, b0 = self.muestras[0]
            vel = (self.hecho - b0) / (ahora - t0) if ahora > t0 else 0
            pct = self.hecho / self.total * 100 if self.total else 0
            falta = (self.total - self.hecho) / vel if vel > 0 else 0
            eta = time.strftime("%H:%M:%S", time.gmtime(falta)) if vel > 0 else "--:--:--"
            activos = ", ".join(
                f"{corto(n)} {h / t * 100:.0f}%" if t else corto(n)
                for n, (h, t) in self.por_archivo.items()
            )
            return (f"{pct:5.1f}% {tam_legible(self.hecho)}/{tam_legible(self.total)} | "
                    f"{tam_legible(vel)}/s | quedan {eta} | {activos}")

    def mostrar(self) -> None:
        ancho = shutil.get_terminal_size((100, 20)).columns - 1
        print("\r" + self.linea()[:ancho].ljust(ancho), end="", flush=True)


def bajar_archivo(a: dict, cabeceras_dl: dict, progreso: Progreso, parar: threading.Event) -> str:
    """Descarga un archivo con reanudación y reintentos. Devuelve 'ok', 'parado' o un error."""
    ruta = CARPETA_DESTINO / a["relativa"] / a["file_name"]
    ruta.parent.mkdir(parents=True, exist_ok=True)
    total = a["size_bytes"]
    corto = a["file_name"]
    progreso.empezar(corto, ruta.stat().st_size if ruta.exists() else 0, total)
    ultimo_error = ""

    for intento in range(1, REINTENTOS + 1):
        if parar.is_set():
            return "parado"
        hecho = ruta.stat().st_size if ruta.exists() else 0
        if total and hecho >= total:
            progreso.terminar(corto)
            return "ok"
        cab = dict(cabeceras_dl)
        if hecho:
            cab["Range"] = f"bytes={hecho}-"
        try:
            with requests.get(a["download_link"], headers=cab, stream=True, timeout=(20, 60)) as r:
                if r.status_code == 416:          # ya estaba completo
                    progreso.terminar(corto)
                    return "ok"
                r.raise_for_status()
                if hecho and r.status_code == 200:  # no acepta continuar: desde cero
                    progreso.reiniciar(corto)
                    hecho = 0
                with open(ruta, "ab" if hecho else "wb") as f:
                    for trozo in r.iter_content(TROZO):
                        if parar.is_set():
                            return "parado"
                        if trozo:
                            f.write(trozo)
                            progreso.sumar(corto, len(trozo))
            if not total or ruta.stat().st_size >= total:
                progreso.terminar(corto)
                return "ok"
            ultimo_error = "la conexión se cerró antes de terminar"
        except requests.RequestException as e:
            ultimo_error = str(e)[:120]
        espera = min(2 ** intento, 60)
        progreso.avisar(f"  ⚠ {corto}: {ultimo_error}. Reintento {intento}/{REINTENTOS} en {espera}s")
        for _ in range(espera):
            if parar.is_set():
                return "parado"
            time.sleep(1)

    progreso.terminar(corto)
    return ultimo_error or "error desconocido"


def descargar_enlace(cliente: TeraboxDL, enlace: str) -> None:
    print("\nLeyendo el contenido del enlace...")
    # Las cabeceras de la librería fijan "Host: www.terabox.app", lo que choca con
    # dominios espejo (1024tera.com, 1024terabox.com…). Las usamos sin él.
    cabeceras = {k: v for k, v in cliente.headers.items() if k.lower() != "host"}
    try:
        datos = preparar_enlace(cabeceras, enlace)
        archivos = []
        recorrer(cabeceras, datos, datos["ruta_inicial"], Path(), archivos)
    except ErrorTerabox as e:
        print(f"✗ {e}")
        return
    except requests.RequestException as e:
        print(f"✗ Error de conexión: {e}")
        return

    if not archivos:
        print("✗ No se encontraron archivos en ese enlace.")
        return

    total = sum(a["size_bytes"] for a in archivos)
    print(f"\nEncontrados {len(archivos)} archivo(s), {tam_legible(total)} en total.")
    print(f"Se guardarán en: {CARPETA_DESTINO}")
    if input("¿Empezar la descarga? (S/n): ").strip().lower() == "n":
        return
    resp = input(f"¿Cuántos archivos a la vez? (1-{PARALELO_MAXIMO}) [{PARALELO_POR_DEFECTO}]: ").strip()
    paralelo = int(resp) if resp.isdigit() else PARALELO_POR_DEFECTO
    paralelo = max(1, min(PARALELO_MAXIMO, paralelo))

    # Separar lo que ya está, lo que no tiene enlace y lo que hay que bajar
    ok, saltados, fallos, pendientes = 0, 0, [], []
    for a in archivos:
        ruta = CARPETA_DESTINO / a["relativa"] / a["file_name"]
        if ruta.exists() and a["size_bytes"] and ruta.stat().st_size >= a["size_bytes"]:
            saltados += 1
        elif not a["download_link"]:
            print(f"  ✗ Sin enlace de descarga: {a['file_name']}")
            fallos.append(a)
        else:
            pendientes.append(a)
    if saltados:
        print(f"{saltados} archivo(s) ya estaban descargados, se saltan.")
    if not pendientes:
        print("No queda nada por descargar.")
        return

    total_pend = sum(a["size_bytes"] for a in pendientes)
    progreso = Progreso(total_pend)
    for a in pendientes:  # contar lo que ya había a medias
        ruta = CARPETA_DESTINO / a["relativa"] / a["file_name"]
        if ruta.exists():
            progreso.hecho += min(ruta.stat().st_size, a["size_bytes"] or ruta.stat().st_size)
    progreso.muestras = [(time.time(), progreso.hecho)]

    print(f"\nDescargando {len(pendientes)} archivo(s), {paralelo} a la vez. "
          f"Ctrl+C para parar (luego se puede continuar).\n")
    parar = threading.Event()
    with ThreadPoolExecutor(max_workers=paralelo) as pool:
        tareas = {pool.submit(bajar_archivo, a, cliente.dlheaders, progreso, parar): a
                  for a in pendientes}
        try:
            while any(not t.done() for t in tareas):
                progreso.mostrar()
                time.sleep(1)
        except KeyboardInterrupt:
            parar.set()
            progreso.avisar("\nParando… (lo descargado se conserva)")
        for t, a in tareas.items():
            res = t.result()
            if res == "ok":
                ok += 1
            elif res != "parado":
                fallos.append(a)
                progreso.avisar(f"  ✗ {a['file_name']}: {res}")
    progreso.mostrar()
    print()
    if parar.is_set():
        raise KeyboardInterrupt

    print("\n" + "=" * 60)
    print(f"Descargados: {ok}   Ya estaban: {saltados}   Fallidos: {len(fallos)}")
    if fallos:
        print("Vuelve a pegar el mismo enlace para reintentar: lo ya bajado se salta")
        print("y lo que quedó a medias continúa donde se cortó.")


def main() -> None:
    print("=" * 60)
    print("  Descargador de TeraBox (archivos y carpetas)")
    print("=" * 60)
    cookie = obtener_cookie()
    cliente = TeraboxDL(cookie)

    while True:
        enlace = input("\nPega el enlace de TeraBox (o Enter vacío para salir): ").strip()
        if not enlace:
            break
        if not enlace.startswith("http"):
            print("Eso no parece un enlace (debe empezar por http).")
            continue
        try:
            descargar_enlace(cliente, enlace)
        except KeyboardInterrupt:
            print("\nDescarga interrumpida. Pega el mismo enlace para continuarla.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nSaliendo.")
