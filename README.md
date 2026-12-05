# ♞ MovilChess

Ajedrez online en tiempo real **o contra la máquina**, pensado para el celular. **PWA instalable**, backend **FastAPI + WebSockets**, reglas completas de ajedrez y emparejamiento por **código QR**.

![PWA](https://img.shields.io/badge/PWA-instalable-5ce0b3)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)

---

## ✨ Qué incluye

- **Contra la máquina**: juega solo, sin esperar a que haya alguien conectado. Tres niveles (fácil, normal, difícil) y eliges blancas, negras o al azar.
- **Partida rápida**: emparejamiento automático con otro jugador conectado.
- **Salas privadas**: crea una sala, comparte el código o el enlace y juega con un amigo.
- **Reglas reales** con `python-chess`: enroque, al paso, promoción, jaque, jaque mate, ahogado, material insuficiente y repeticiones.
- **Reconexión**: si se cae la red o recargas, la partida se recupera durante 60 s (si no vuelves, pierdes por abandono).
- **Chat**, oferta de tablas, rendición y **revancha** con colores invertidos.
- **PWA**: manifest, service worker, iconos, modo offline y pantalla completa.
- **Código QR** generado por el propio servidor, con detección de IP local.
- **Túnel HTTPS automático** con `cloudflared` para poder instalar la PWA de verdad en el celular.
- Interfaz táctil en español, sin registro y sin dependencias de frontend (HTML/CSS/JS puro).

---

## 🚀 Inicio rápido

### 1. Instalar dependencias

```powershell
cd movilchess
py -m pip install -r requirements.txt
```

> Requiere Python 3.10 o superior.

### 2. Arrancar (recomendado: con HTTPS para instalar en el celular)

```powershell
py serve.py --tunnel
```

o haz doble clic en **`start-tunnel.bat`**.

Se abrirá un túnel HTTPS con `cloudflared`, se mostrará la URL pública y un **QR en la terminal**. Escanéalo con el celular: la app se abre por HTTPS y Chrome/Safari ofrecerá instalarla.

> `cloudflared` debe estar instalado. En Windows:
> ```powershell
> winget install --id Cloudflare.cloudflared
> ```
> El túnel rápido es público mientras esté activo y cambia de URL cada vez.

### 3. Alternativa: solo red local (sin instalar nada extra)

```powershell
py serve.py
```

o **`start.bat`**. Se muestra `http://TU_IP:8000` y un QR. El celular debe estar en la misma WiFi.

> **Importante:** los navegadores solo permiten instalar una PWA completa desde **HTTPS** (o `localhost`). Por HTTP en la red local podrás jugar y crear un acceso directo, pero no tendrás el modo app. Para la instalación real usa `--tunnel`.

---

## 📱 Instalar en el celular

1. Ejecuta `py serve.py --tunnel` en la PC.
2. En la app, toca **“Instalar en el celular”** (o escanea el QR de la terminal).
3. Escanea el QR con la cámara del celular.
4. **Android/Chrome:** menú `⋮` → *Instalar aplicación* (o *Añadir a pantalla de inicio*).
5. **iPhone/Safari:** botón Compartir `⎋` → *Añadir a pantalla de inicio* → *Añadir*.

La app aparece en el launcher y se abre sin barra del navegador.

También puedes compartir una partida: al crear una sala, el botón **Compartir** envía un enlace `https://…/?room=ABCDE` que entra directo a la partida.

---

## 🤖 App Android (APK)

Además de la PWA hay una app nativa hecha con Capacitor, en `mobile/`.

- La app pide una vez la **dirección del servidor** y la guarda en el teléfono.
  - En casa: `http://IP-DE-TU-PC:8000`
  - Publicada: `https://tu-servidor.onrender.com`
- Detecta sola `http`/`https` y usa `ws`/`wss` para el WebSocket.
- Oculta la tarjeta de instalación PWA y no registra el service worker.
- Se puede cambiar el servidor desde el enlace **Servidor:** de la pantalla de inicio.

Compilar:

```powershell
cd mobile
node build-www.mjs
npx cap sync android
cd android
.\gradlew.bat assembleDebug
```

APK resultante: `mobile\android\app\build\outputs\apk\debug\app-debug.apk`.
Detalles en [`mobile/README.md`](mobile/README.md).

---

## ☁️ Publicar el servidor en Internet (Render)

El proyecto ya incluye `Dockerfile`, `render.yaml` y `Procfile`, así que cualquier
host con Docker sirve. Con Render (plan gratis):

1. Sube el proyecto a GitHub (ya está en `frank19857/movilchess`).
2. Entra en <https://dashboard.render.com> con la cuenta de GitHub.
3. **New + → Blueprint** → elige el repositorio `movilchess` → **Apply**.
4. Render construye la imagen y te da una URL `https://movilchess-xxxx.onrender.com`.
5. Comprueba `<URL>/healthz` (debe responder `{"status":"ok"}`).
6. En la app Android escribe esa URL y pulsa **Conectar**.

Notas del plan gratis:

- El servicio se **duerme** tras ~15 minutos sin visitas; la primera petición tarda
  unos 30–50 s en despertarlo.
- Las partidas viven en memoria: si el servicio se reinicia o duerme, se pierden.
- Un solo proceso (`uvicorn`, sin `--workers`) para que el emparejamiento funcione.

---

## 🎮 Cómo jugar

| Acción | Cómo |
|---|---|
| Contra la máquina | **Jugar contra la máquina** → elige nivel y color |
| Partida rápida | **Buscar rival online** |
| Jugar con un amigo | **Crear sala** → comparte el código/enlace → el amigo pulsa **Unirse** |
| Mover | Toca una pieza y luego la casilla destino |
| Promocionar | Elige reina, torre, alfil o caballo |
| Tablas | **Tablas** → el rival acepta o rechaza (la máquina acepta si va perdiendo) |
| Rendirse | **Rendirse** |
| Revancha | Al terminar, **Revancha** (contra la máquina empieza al instante) |

Consejo: en el celular, el botón **Movs.** abre el historial y **Chat** el panel de mensajes.

---

## 🏗️ Estructura

```
movilchess/
├── backend/
│   ├── main.py                  # FastAPI, WebSockets, reglas y estado de partidas
│   └── bot.py                   # Motor de la máquina (negamax + alfa-beta)
├── frontend/
│   ├── index.html               # Interfaz (una sola página)
│   └── static/
│       ├── app.js               # Cliente WebSocket, tablero y PWA
│       ├── styles.css           # Diseño responsive
│       ├── sw.js                # Service Worker (offline)
│       ├── manifest.webmanifest # Manifest PWA
│       ├── offline.html         # Pantalla sin conexión
│       ├── icons/               # Iconos 192/512/maskable/apple
│       └── pieces/              # 12 piezas SVG
├── mobile/                      # App Android (Capacitor)
│   ├── capacitor.config.json
│   ├── build-www.mjs            # Copia frontend → www + marca nativa
│   ├── generate_assets.py       # Iconos y splash Android
│   ├── android/                 # Proyecto Gradle
│   └── README.md
├── tests/test_app.py            # Pruebas HTTP + WebSocket
├── generate_icons.py            # Regenera los iconos con Pillow
├── serve.py                     # Arranque + QR + túnel cloudflared
├── Dockerfile / render.yaml     # Publicación en Render o cualquier host Docker
├── Procfile
├── start.bat / start-tunnel.bat # Atajos para Windows
├── requirements.txt
└── README.md
```

---

## ⚙️ Configuración

| Ajuste | Cómo |
|---|---|
| Puerto | `py serve.py --port 8080` (si está ocupado usa el siguiente libre) |
| Interfaz | `py serve.py --host 127.0.0.1` |
| URL pública | variable `PUBLIC_URL=https://mi-dominio.com` |
| Abrir navegador | `py serve.py --open` |
| Sin túnel | `py serve.py` |

### Firewall (solo modo red local)

```powershell
# PowerShell como administrador
New-NetFirewallRule -DisplayName "MovilChess" -Direction Inbound -LocalPort 8000 -Protocol TCP -Action Allow
```

---

## 🔌 Protocolo WebSocket

Endpoint: `ws://<host>/ws` (o `wss://` con HTTPS).

**Cliente → servidor**

```jsonc
{ "type": "hello", "clientId": "uuid", "name": "Ana" }
{ "type": "quick_match" }
{ "type": "create_room" }
{ "type": "join_room", "code": "ABCDE" }
{ "type": "play_bot", "level": "easy|normal|hard", "color": "white|black|random" }
{ "type": "cancel_queue" }
{ "type": "move", "uci": "e2e4" }          // promoción: "e7e8q"
{ "type": "resign" }
{ "type": "draw_offer" } | { "type": "draw_accept" } | { "type": "draw_decline" }
{ "type": "chat", "text": "hola" }
{ "type": "rematch" }
{ "type": "leave" }
{ "type": "set_name", "name": "Ana" }
{ "type": "ping", "t": 123456 }
```

**Servidor → cliente**

```jsonc
{ "type": "welcome", "clientId": "...", "version": "1.2.0" }
{ "type": "queued", "mode": "quick|room", "code": "ABCDE" }
{ "type": "state", "event": "start|move|resume|gameover|draw_offer|...", "game": { ... } }
{ "type": "chat", "message": { "from": "white", "name": "Ana", "text": "hola", "ts": 0 } }
{ "type": "error", "message": "..." }
{ "type": "opponent_status", "connected": true }
{ "type": "draw_offered", "from": "white" }
{ "type": "rematch_offered" } | { "type": "rematch_waiting" }
```

El objeto `game` incluye FEN, turno, lista de movimientos SAN, movimientos legales (solo para quien debe mover), última jugada, jaque, capturas y estado. En las partidas contra la máquina añade `bot: true` y `botLevel`.

La validación **siempre ocurre en el servidor**; el cliente solo usa la lista de movimientos legales para resaltar casillas. En el modo máquina, el servidor calcula y aplica su jugada en segundo plano.

---

## 🧪 Pruebas

```powershell
py -m pip install -r requirements-dev.txt
py -m pytest -q
```

Cubren: assets PWA, QR, emparejamiento, salas, movimientos legales/ilegales, jaque mate, rendición, tablas, revancha, chat, reconexión y partida contra la máquina.

---

## 🛠️ Notas técnicas

- El estado vive en memoria: al reiniciar el servidor se pierden las partidas en curso.
- No hay cuentas, ELO ni reloj. Es un ajedrez casual.
- La reconexión usa un `clientId` guardado en `localStorage`; el servidor espera 60 s antes de declarar abandono.
- El QR se genera en `/api/qr.png?url=…` y la configuración en `/api/config`.
- Si el QR muestra una IP equivocada (VPN, WSL, Docker), usa `--tunnel` o define `PUBLIC_URL`.
- La PWA se registra solo en contextos seguros (HTTPS o `localhost`), como exigen los navegadores.

### Regenerar iconos

```powershell
py generate_icons.py
```

---

## 📄 Licencia

MIT. Úsalo, modifícalo y compártelo.

### Créditos de las piezas

Las piezas SVG son el set **cburnett** de Colin M. L. Burnett, usado por
[lichess](https://github.com/lichess-org/lila/tree/master/public/piece/cburnett),
con licencia [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
