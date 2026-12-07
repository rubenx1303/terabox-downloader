# TeraBox Downloader

Descarga archivos y **carpetas enteras** de TeraBox desde la terminal, sin instalar la aplicación de escritorio de TeraBox.

Pegas el enlace compartido (el de la barra de direcciones del navegador) y el script recorre todo lo que hay dentro, subcarpetas incluidas, y lo descarga manteniendo la misma estructura.

## Características

- 📁 **Carpetas completas**: recorre subcarpetas y respeta la estructura original.
- ⏯️ **Reanudación**: si una descarga se corta, vuelve a pegar el mismo enlace y continúa donde se quedó.
- ⏭️ **Salta lo ya descargado**: los archivos completos no se vuelven a bajar.
- 🌐 **Dominios espejo**: funciona con `terabox.com`, `1024tera.com`, `1024terabox.com`, `terabox.app`…
- 🔁 Reintentos automáticos ante cortes de conexión.
- 🔒 La cookie solo se envía a TeraBox, nunca a servidores de terceros.

## Requisitos

- Windows, Linux o macOS
- [Python 3.8+](https://www.python.org/downloads/)
- Una cuenta de TeraBox (vale la gratuita)

## Instalación

```bash
git clone https://github.com/rubenx1303/terabox-downloader.git
cd terabox-downloader
pip install -r requirements.txt
```

## Obtener la cookie `ndus`

El script necesita la cookie de sesión `ndus` de tu cuenta de TeraBox:

1. Entra en TeraBox desde el navegador e inicia sesión.
2. Pulsa `F12` para abrir las herramientas de desarrollador.
3. Ve a **Application** (en Firefox: **Almacenamiento**) → **Cookies** → el dominio de TeraBox (por ejemplo `https://www.1024tera.com`).
4. Busca la cookie **`ndus`** y copia su **valor**.

> ⚠️ La cookie da acceso a tu cuenta de TeraBox. No la compartas ni la subas a ningún sitio. El archivo donde se guarda (`cookie_terabox.txt`) ya está en el `.gitignore`.

## Uso

**Windows:** doble clic en `Descargar TeraBox.bat`.

**Cualquier sistema:**

```bash
python descargar_terabox.py
```

Después:

1. Pega la cookie `ndus` (no se verá mientras la pegas, es normal) y elige si quieres guardarla para la próxima vez.
2. Pega el enlace de TeraBox de un archivo o de una carpeta, por ejemplo:
   ```
   https://www.1024tera.com/sharing/link?surl=XXXXXXXXXXXX
   https://www.terabox.com/s/1XXXXXXXXXXXX
   ```
3. El script muestra cuántos archivos ha encontrado y cuánto ocupan. Pulsa Enter para empezar.

Los archivos se guardan en `Descargas/TeraBox`.

Puedes pegar varios enlaces seguidos; para salir, pulsa Enter sin escribir nada.

## Solución de problemas

| Mensaje | Qué hacer |
|---|---|
| `La cookie no parece estar activa` / `no dio enlace de descarga` | La cookie ha caducado. Borra `cookie_terabox.txt` y vuelve a sacarla del navegador. |
| `TeraBox no devolvió los datos esperados` | TeraBox ha cambiado su web. Abre un *issue*. |
| `Falta la librería` | Ejecuta `pip install -r requirements.txt`. |
| La descarga se corta | Vuelve a pegar el mismo enlace: continúa donde se quedó. |

## Créditos

Usa la librería [TeraboxDL](https://github.com/Damantha126/TeraboxDL) (MIT) para las descargas.

## Aviso

Proyecto no oficial, sin relación con TeraBox. Úsalo solo con contenido que tengas derecho a descargar y respetando las condiciones de uso de TeraBox.

## Licencia

[MIT](LICENSE)
