# ♞ MovilChess

Ajedrez online en tiempo real, pensado para el celular. **PWA instalable**, backend **FastAPI + WebSockets**, reglas completas de ajedrez y emparejamiento por **código QR**.

![PWA](https://img.shields.io/badge/PWA-instalable-5ce0b3)
![FastAPI](https://img.shields.io/badge/FastAPI-WebSockets-009688)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB)

---

## ✨ Qué incluye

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

## 🎮 Cómo jugar

| Acción | Cómo |
|---|---|
| Partida rápida | **Jugar ahora** |
| Jugar con un amigo | **Crear sala** → comparte el código/enlace → el amigo pulsa **Unirse** |
| Mover | Toca una pieza y luego la casilla destino |
| Promocionar | Elige reina, torre, alfil o caballo |
| Tablas | **Tablas** → el rival acepta o rechaza |
| Rendirse | **Rendirse** |
| Revancha | Al terminar, **Revancha** (ambos deben aceptar) |

Consejo: en el celular, el botón **Movs.** abre el historial y **Chat** el panel de mensajes.

---

## 🏗️ Estructura

```
movilchess/
├── backend/
│   └── main.py                  # FastAPI, WebSockets, reglas y estado de partidas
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
├── tests/test_app.py            # Pruebas HTTP + WebSocket
├── generate_icons.py            # Regenera los iconos con Pillow
├── serve.py                     # Arranque + QR + túnel cloudflared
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
{ "type": "welcome", "clientId": "...", "version": "1.0.0" }
{ "type": "queued", "mode": "quick|room", "code": "ABCDE" }
{ "type": "state", "event": "start|move|resume|gameover|draw_offer|...", "game": { ... } }
{ "type": "chat", "message": { "from": "white", "name": "Ana", "text": "hola", "ts": 0 } }
{ "type": "error", "message": "..." }
{ "type": "opponent_status", "connected": true }
{ "type": "draw_offered", "from": "white" }
{ "type": "rematch_offered" } | { "type": "rematch_waiting" }
```

El objeto `game` incluye FEN, turno, lista de movimientos SAN, movimientos legales (solo para quien debe mover), última jugada, jaque, capturas y estado.

La validación **siempre ocurre en el servidor**; el cliente solo usa la lista de movimientos legales para resaltar casillas.

---

## 🧪 Pruebas

```powershell
py -m pip install -r requirements-dev.txt
py -m pytest -q
```

Cubren: assets PWA, QR, emparejamiento, salas, movimientos legales/ilegales, jaque mate, rendición, tablas, revancha, chat y reconexión.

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
