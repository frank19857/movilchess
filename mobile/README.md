# MovilChess · app Android (Capacitor)

Esta carpeta convierte el frontend web en una app Android real (APK instalable).

## Cómo funciona

- `build-www.mjs` copia `../frontend` a `www/` y añade `window.__MC_APP__ = true`
  antes de cargar `app.js`.
- Con esa marca el cliente:
  - pide la dirección del servidor la primera vez y la guarda en `localStorage`;
  - usa `wss://`/`ws://` contra ese servidor en vez de `location.host`;
  - oculta la tarjeta de instalación PWA y el QR;
  - no registra el service worker.
- `www/` es lo que Capacitor empaqueta dentro del APK, así que el juego
  funciona sin conexión a Internet para cargar; solo la partida necesita red.

## Requisitos (una vez)

- JDK 17 o superior (`JAVA_HOME`).
- Android SDK con `platforms;android-36`, `build-tools;36.0.0` (`ANDROID_HOME`).
- Node 20+.

En este equipo las herramientas están en:

```
C:\Users\sumer\AppData\Local\AndroidBuild\jdk\jdk-21.0.13.1+2
C:\Users\sumer\AppData\Local\AndroidBuild\sdk
```

## Compilar el APK

```powershell
cd "F:\OPEN CODE\movilchess\mobile"

# 1. entorno (ajusta si cambiaste de equipo)
$env:JAVA_HOME = "C:\Users\sumer\AppData\Local\AndroidBuild\jdk\jdk-21.0.13.1+2"
$env:ANDROID_HOME = "C:\Users\sumer\AppData\Local\AndroidBuild\sdk"
$env:ANDROID_SDK_ROOT = $env:ANDROID_HOME

# 2. copiar el frontend y sincronizar
node build-www.mjs
npx cap sync android

# 3. compilar
cd android
.\gradlew.bat assembleDebug
```

El APK queda en:

```
mobile\android\app\build\outputs\apk\debug\app-debug.apk
```

Ese archivo se copia al teléfono y se instala permitiendo "Instalar apps
desconocidas". Está firmado con la clave de depuración, sirve para probar.

## Iconos y splash

```powershell
py mobile\generate_assets.py
```

Genera los `mipmap-*`, el icono adaptativo y `drawable/splash.xml` a partir del
diseño de `generate_icons.py`.

## Cambiar el servidor por defecto

La app arranca sin servidor y lo pregunta. Si quieres que un APK ya traiga la
URL pública configurada (sin escribir nada al abrirlo), compila con `MC_SERVER`:

```powershell
$env:MC_SERVER = "https://movilchess.onrender.com"
node build-www.mjs
npx cap sync android
cd android; .\gradlew.bat assembleDebug
```

`build-www.mjs` sustituye `const DEFAULT_SERVER = "";` en `www/static/app.js`
por la URL indicada. Si el usuario ya guardó otra dirección en el teléfono, se
respeta la suya; el enlace **Servidor:** de la pantalla de inicio permite
cambiarla en cualquier momento.

APK ya publicado con `https://movilchess.onrender.com` fija:
`https://github.com/frank19857/movilchess/releases/latest`
