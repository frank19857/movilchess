/* MovilChess · cliente web + app Android (Capacitor)
   WebSocket + tablero + PWA install + QR */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  const NATIVE = !!window.__MC_APP__;
  const SERVER_KEY = "movilchess.server";
  // El compilador del APK puede reemplazar esta línea con la URL pública
  // (mobile/build-www.mjs, variable MC_SERVER) para que no haya que escribirla.
  const DEFAULT_SERVER = "";

  const LS = {
    id: "movilchess.clientId",
    name: "movilchess.name",
    sound: "movilchess.sound",
  };

  const FILES = "abcdefgh";
  const ASSET_VERSION = "1.3.0";
  const BOT_LABELS = { easy: "Fácil", normal: "Normal", hard: "Difícil" };

  const state = {
    server: NATIVE ? (localStorage.getItem(SERVER_KEY) || normalizeServer(DEFAULT_SERVER) || "") : "",
    clientId: localStorage.getItem(LS.id) || makeId(),
    name: localStorage.getItem(LS.name) || "",
    sound: localStorage.getItem(LS.sound) !== "0",
    ws: null,
    connected: false,
    connecting: false,
    manualClose: false,
    reconnectAttempt: 0,
    reconnectTimer: null,
    heartbeat: null,
    view: "home",
    game: null,
    selected: null,
    flip: false,
    pendingPromo: null,
    config: null,
    installPrompt: null,
    pendingAction: null,
    roomCode: null,
    unread: 0,
    lastChatTs: 0,
    chatInitialized: false,
    gameOverShownFor: null,
    wakeLock: null,
    lastConnState: "connecting",
    botLevel: "normal",
    botColor: "random",
  };

  localStorage.setItem(LS.id, state.clientId);
  if (!state.name) {
    state.name = `Jugador ${Math.floor(100 + Math.random() * 900)}`;
    localStorage.setItem(LS.name, state.name);
  }

  const el = {};

  function cacheElements() {
    const ids = [
      "view-home", "view-lobby", "view-game",
      "net-banner", "net-banner-text", "conn-dot", "conn-text", "input-name", "home-avatar",
      "btn-server", "server-label", "server-url", "server-error", "btn-save-server", "app-platform",
      "name-check", "btn-sound", "btn-quick", "btn-create", "btn-join",
      "btn-bot", "btn-lobby-bot", "btn-lobby-bot-top", "modal-bot", "bot-level", "bot-color", "btn-start-bot",
      "section-chat",
      "btn-show-qr", "home-qr", "app-version", "online-count",
      "presence", "presence-count", "presence-list",
      "lobby-title", "lobby-sub", "room-box", "room-code", "lobby-tip",
      "btn-copy-code", "btn-share-code", "btn-cancel-queue",
      "game-side", "sheet-backdrop", "board", "board-overlay", "overlay-text",
      "bar-opponent", "bar-me", "game-mode-label", "game-id", "btn-flip",
      "btn-leave-game", "btn-open-moves", "btn-open-chat", "moves-count",
      "chat-badge", "btn-offer-draw", "btn-resign", "draw-banner", "draw-text",
      "draw-actions", "btn-accept-draw", "btn-decline-draw",
      "move-list", "chat-list", "chat-form", "chat-input", "btn-close-side",
      "modal-join", "join-code", "join-error", "btn-do-join",
      "modal-install", "install-qr", "install-url", "btn-copy-url",
      "btn-install-native", "secure-note",
      "modal-promotion", "promo-grid", "btn-cancel-promo",
      "modal-gameover", "go-emblem", "go-title", "go-sub", "go-moves",
      "go-captures", "go-color", "rematch-note", "btn-rematch", "btn-gameover-home",
      "toasts",
    ];
    ids.forEach((id) => {
      el[id.replace(/-([a-z])/g, (_, c) => c.toUpperCase())] = document.getElementById(id);
    });
    el.soundUse = el.btnSound.querySelector("use");
  }

  // --------------------------------------------------------------------- //
  // Utilidades
  // --------------------------------------------------------------------- //

  function makeId() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return "mc-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }

  // -- servidor (solo app nativa) ---------------------------------------- //
  function serverBase() {
    return NATIVE ? state.server : "";
  }

  function apiUrl(path) {
    return serverBase() + path;
  }

  function publicBase() {
    return serverBase() || location.origin;
  }

  function wsUrl() {
    const base = serverBase();
    if (!base) return null;
    const url = new URL(base);
    return `${url.protocol === "https:" ? "wss:" : "ws:"}//${url.host}/ws`;
  }

  function normalizeServer(value) {
    let text = String(value || "").trim();
    if (!text) return null;
    if (!/^https?:\/\//i.test(text)) {
      const host = text.split("/")[0].split(":")[0];
      const local = /^(localhost|127\.|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)/i.test(host);
      text = (local ? "http://" : "https://") + text;
    }
    try {
      const url = new URL(text);
      if (!url.hostname) return null;
      return (url.origin + url.pathname).replace(/\/+$/, "");
    } catch (_) {
      return null;
    }
  }

  function saveServer(value) {
    const url = normalizeServer(value);
    if (!url) return null;
    state.server = url;
    localStorage.setItem(SERVER_KEY, url);
    return url;
  }

  function updateServerLabel() {
    if (!el.btnServer) return;
    el.btnServer.hidden = !NATIVE;
    el.serverLabel.textContent = state.server || "sin configurar";
  }

  function initials(name) {
    const clean = String(name || "").trim();
    return clean ? clean[0].toUpperCase() : "?";
  }

  function setSoundIcon() {
    el.soundUse.setAttribute("href", state.sound ? "#i-sound" : "#i-sound-off");
    el.btnSound.classList.toggle("muted", !state.sound);
    el.btnSound.title = state.sound ? "Silenciar sonido" : "Activar sonido";
  }

  function toast(message, type = "info", ms = 2800) {
    const node = document.createElement("div");
    node.className = `toast ${type}`;
    node.textContent = message;
    el.toasts.appendChild(node);
    while (el.toasts.children.length > 3) el.toasts.firstElementChild.remove();
    setTimeout(() => {
      node.style.opacity = "0";
      node.style.transition = "opacity .2s";
      setTimeout(() => node.remove(), 220);
    }, ms);
  }

  function vibrate(pattern) {
    if (navigator.vibrate) {
      try { navigator.vibrate(pattern); } catch (_) { /* noop */ }
    }
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const area = document.createElement("textarea");
        area.value = text;
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        area.remove();
      }
      toast("Copiado al portapapeles", "success", 1800);
    } catch (_) {
      toast("No se pudo copiar. Copia el texto manualmente.", "error");
    }
  }

  // --------------------------------------------------------------------- //
  // Sonido
  // --------------------------------------------------------------------- //

  let audioCtx = null;

  function ensureAudio() {
    if (!audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return null;
      audioCtx = new Ctx();
    }
    if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
    return audioCtx;
  }

  function tone(freq, duration, delay = 0, type = "sine", volume = 0.045) {
    if (!state.sound) return;
    const ctx = ensureAudio();
    if (!ctx) return;
    try {
      const start = ctx.currentTime + delay;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.setValueAtTime(freq, start);
      gain.gain.setValueAtTime(0.0001, start);
      gain.gain.exponentialRampToValueAtTime(volume, start + 0.012);
      gain.gain.exponentialRampToValueAtTime(0.0001, start + duration);
      osc.connect(gain).connect(ctx.destination);
      osc.start(start);
      osc.stop(start + duration + 0.03);
    } catch (_) { /* noop */ }
  }

  const SFX = {
    select: [[560, 0.03]],
    move: [[430, 0.055]],
    capture: [[190, 0.08], [130, 0.1]],
    check: [[700, 0.08], [900, 0.12]],
    start: [[440, 0.09], [554, 0.09], [659, 0.14]],
    win: [[523, 0.12], [659, 0.12], [784, 0.22]],
    lose: [[392, 0.14], [330, 0.16], [262, 0.26]],
    draw: [[440, 0.12], [440, 0.14]],
  };

  function sfx(name) {
    const notes = SFX[name];
    if (!notes) return;
    notes.forEach(([freq, dur], index) => {
      tone(freq, dur, index * 0.085, name === "capture" ? "triangle" : "sine");
    });
  }

  // --------------------------------------------------------------------- //
  // Conexión
  // --------------------------------------------------------------------- //

  function setConn(status) {
    state.lastConnState = status;
    el.connDot.className = "conn-dot " + (
      status === "online" ? "on" :
      status === "offline" || status === "replaced" ? "off" : "wait"
    );
    el.connText.textContent =
      status === "online" ? "Conectado" :
      status === "replaced" ? "Abierto en otra pestaña" :
      status === "unset" ? "Configura el servidor" :
      status === "offline" ? "Sin conexión · reintentando" : "Conectando…";
    el.netBanner.hidden = status === "online" || status === "unset";
    el.netBannerText.textContent =
      status === "replaced"
        ? "Esta pestaña perdió la sesión porque MovilChess se abrió en otra pestaña. Recarga para volver a jugar."
        : "Sin conexión. Reconectando…";
    updateBoardOverlay();
  }

  function connect() {
    if (state.ws && (state.ws.readyState === WebSocket.OPEN || state.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    clearTimeout(state.reconnectTimer);
    const socketUrl = wsUrl();
    if (NATIVE && !socketUrl) {
      state.connecting = false;
      setConn("unset");
      return;
    }
    state.manualClose = false;
    state.connecting = true;
    setConn("connecting");

    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    let ws;
    try {
      ws = new WebSocket(socketUrl || `${proto}//${location.host}/ws`);
    } catch (_) {
      state.connecting = false;
      scheduleReconnect();
      return;
    }
    state.ws = ws;

    ws.addEventListener("open", () => {
      state.connecting = false;
      state.connected = true;
      state.reconnectAttempt = 0;
      setConn("online");
      startHeartbeat();
      send({ type: "hello", clientId: state.clientId, name: state.name });
    });

    ws.addEventListener("message", (event) => {
      let data;
      try { data = JSON.parse(event.data); } catch (_) { return; }
      handleMessage(data);
    });

    ws.addEventListener("close", (event) => {
      state.connected = false;
      state.connecting = false;
      stopHeartbeat();
      if (state.ws === ws) state.ws = null;
      // 4001 = el servidor cerró esta sesión porque la misma cuenta se abrió
      // en otra pestaña/dispositivo. Reconectar aquí provocaría un bucle.
      if (event.code === 4001) {
        state.manualClose = true;
        clearTimeout(state.reconnectTimer);
        setConn("replaced");
        return;
      }
      if (!state.manualClose) {
        setConn("offline");
        scheduleReconnect();
      }
    });

    ws.addEventListener("error", () => {
      try { ws.close(); } catch (_) { /* noop */ }
    });
  }

  function scheduleReconnect() {
    if (state.manualClose) return;
    if (NATIVE && !serverBase()) return;
    clearTimeout(state.reconnectTimer);
    const base = Math.min(1000 * 2 ** state.reconnectAttempt, 12000);
    const delay = base + Math.floor(Math.random() * 400);
    state.reconnectAttempt += 1;
    state.reconnectTimer = setTimeout(connect, delay);
  }

  function startHeartbeat() {
    stopHeartbeat();
    state.heartbeat = setInterval(() => {
      send({ type: "ping", t: Date.now() });
    }, 20000);
  }

  function stopHeartbeat() {
    if (state.heartbeat) clearInterval(state.heartbeat);
    state.heartbeat = null;
  }

  function send(payload) {
    if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
      toast("Sin conexión. Espera un momento…", "error");
      return false;
    }
    try {
      state.ws.send(JSON.stringify(payload));
      return true;
    } catch (_) {
      return false;
    }
  }

  // --------------------------------------------------------------------- //
  // Mensajes del servidor
  // --------------------------------------------------------------------- //

  function handleMessage(msg) {
    switch (msg.type) {
      case "welcome":
        if (msg.clientId && msg.clientId !== state.clientId) {
          state.clientId = msg.clientId;
          localStorage.setItem(LS.id, state.clientId);
        }
        if (msg.version) el.appVersion.textContent = msg.version;
        // Pequeña espera: si el servidor también envía un estado de partida
        // (reconexión), el enlace profundo no debe iniciar otra acción.
        clearTimeout(handleMessage._pendingTimer);
        handleMessage._pendingTimer = setTimeout(runPendingAction, 300);
        break;
      case "queued":
        showLobby(msg);
        break;
      case "queue_cancelled":
        showView("home");
        break;
      case "state":
        applyGameState(msg.game, msg.event);
        break;
      case "chat":
        onChatMessage(msg.message);
        break;
      case "draw_offered":
        toast("Tu rival ofrece tablas");
        break;
      case "rematch_offered":
        if (state.game) {
          el.rematchNote.hidden = false;
          el.rematchNote.textContent = "Tu rival quiere la revancha.";
          el.btnRematch.disabled = false;
        }
        break;
      case "rematch_waiting":
        el.rematchNote.hidden = false;
        el.rematchNote.textContent = "Esperando a que tu rival acepte…";
        el.btnRematch.disabled = true;
        break;
      case "opponent_status":
        if (state.game) {
          state.game.opponent.connected = !!msg.connected;
          renderPlayers();
          toast(msg.connected ? "Tu rival volvió a conectarse" : "Tu rival se desconectó", msg.connected ? "success" : "error");
        }
        break;
      case "opponent_left":
        toast("Tu rival salió de la partida");
        break;
      case "left":
        resetGame();
        showView("home");
        break;
      case "error":
        toast(msg.message || "Ocurrió un error", "error");
        if (state.view === "lobby" && !state.game) showView("home");
        if (state.view === "game" && state.game && state.game.phase === "finished") {
          el.btnRematch.disabled = false;
        }
        break;
      case "name_updated":
        break;
      case "pong":
        break;
      case "presence":
        renderPresence(msg.players);
        break;
      default:
        break;
    }
  }

  function runPendingAction() {
    const action = state.pendingAction;
    state.pendingAction = null;
    if (!action) return;
    if (action.type === "room") {
      send({ type: "join_room", code: action.code });
      showLobby({ mode: "joining", message: "Entrando a la sala…" });
    } else if (action.type === "quick") {
      send({ type: "quick_match" });
      showLobby({ mode: "quick", message: "Buscando rival…" });
    } else if (action.type === "bot") {
      openBotModal();
    }
  }

  // --------------------------------------------------------------------- //
  // Partida
  // --------------------------------------------------------------------- //

  function applyGameState(game, event) {
    if (!game) return;
    state.pendingAction = null;
    const previous = state.game;
    const sameGame = previous && previous.id === game.id;

    state.game = game;
    if (game.roomCode) state.roomCode = game.roomCode;

    if (!sameGame) {
      state.flip = false;
      state.selected = null;
      state.unread = 0;
      state.gameOverShownFor = null;
      state.chatInitialized = false;
      el.chatList.innerHTML = "";
      el.rematchNote.hidden = true;
      el.btnRematch.disabled = false;
      closeModal("gameover");
      closeModal("promotion");
    }

    if (state.view !== "game") showView("game");

    if (event === "start") {
      state.flip = false;
      state.selected = null;
      toast(game.you === "white" ? "Juegas con blancas · Empieza la partida" : "Juegas con negras · Empieza la partida", "success", 3200);
      sfx("start");
      vibrate(20);
    } else if (event === "resume") {
      toast("Partida recuperada", "success", 2000);
    } else if (event === "draw_declined") {
      toast(game.bot ? "La máquina rechaza las tablas" : "Tu rival rechaza las tablas");
    }

    if (event === "move" && previous && game.moveCount > previous.moveCount) {
      const last = game.lastMove;
      sfx(game.inCheck ? "check" : last && last.capture ? "capture" : "move");
      vibrate(game.inCheck ? 45 : 18);
    }

    if (event === "start" || event === "resume" || !state.chatInitialized) {
      renderChat(game.chat || []);
    }

    renderGame();

    if (game.phase === "finished") {
      if (state.gameOverShownFor !== game.id) {
        state.gameOverShownFor = game.id;
        showGameOver();
      }
    } else {
      closeModal("gameover");
    }
  }

  function renderGame() {
    const game = state.game;
    if (!game) return;

    el.gameModeLabel.textContent = game.bot
      ? `Máquina · ${BOT_LABELS[game.botLevel] || "Normal"}`
      : game.mode === "room" ? "Sala privada" :
        game.mode === "rematch" ? "Revancha" : "Partida rápida";
    el.gameId.textContent = "#" + game.id;

    // La máquina no escribe: ocultamos el chat en estas partidas.
    el.btnOpenChat.hidden = !!game.bot;
    el.btnOpenChat.parentElement.classList.toggle("no-chat", !!game.bot);
    if (el.sectionChat) el.sectionChat.hidden = !!game.bot;

    renderPlayers();
    renderBoard();
    renderMoves();

    const playing = game.phase === "playing";
    el.btnOfferDraw.disabled = !playing || game.drawOffer === game.you;
    el.btnResign.disabled = !playing;
    el.btnFlip.disabled = false;

    el.movesCount.textContent = String(game.moveCount);
    el.movesCount.hidden = game.moveCount === 0;

    if (game.drawOffer && playing) {
      el.drawBanner.hidden = false;
      if (game.drawOffer === game.you) {
        el.drawText.textContent = "Oferta de tablas enviada. Esperando respuesta…";
        el.drawActions.hidden = true;
      } else {
        el.drawText.textContent = "Tu rival ofrece tablas.";
        el.drawActions.hidden = false;
      }
    } else {
      el.drawBanner.hidden = true;
    }

    updateBoardOverlay();
  }

  function renderPlayers() {
    const game = state.game;
    if (!game) return;
    renderPlayerBar(el.barOpponent, game.opponent, false);
    renderPlayerBar(el.barMe, game.me, true);
  }

  function renderPlayerBar(bar, player, isMe) {
    const game = state.game;
    if (!bar || !player) return;

    bar.querySelector("[data-name]").textContent = player.name || (isMe ? "Tú" : "Oponente");
    bar.querySelector("[data-avatar]").textContent = initials(player.name);

    let status = { text: "En espera", kind: "" };
    if (!player.connected) status = { text: "Desconectado", kind: "alert" };
    else if (game.phase === "finished") status = { text: "Partida terminada", kind: "" };
    else if (game.inCheck && game.turn === player.color) status = { text: "¡Jaque!", kind: "alert" };
    else if (game.turn === player.color) status = { text: isMe ? "Tu turno" : "Pensando…", kind: "think" };
    else status = {
      text: isMe ? "En espera" : (game.bot ? "Esperando tu jugada" : "En línea"),
      kind: isMe ? "" : "on",
    };

    bar.querySelector("[data-status]").textContent = status.text;
    const dot = bar.querySelector("[data-conn]");
    dot.className = "conn-dot " + status.kind;

    bar.classList.toggle("turn", game.phase === "playing" && game.turn === player.color);
    bar.classList.toggle("offline", !player.connected);

    const list = game.captured && game.captured[player.color] ? game.captured[player.color] : [];
    const opponentChar = player.color === "white" ? "b" : "w";
    const holder = bar.querySelector("[data-captured]");
    holder.innerHTML = "";
    list.forEach((type) => {
      const img = document.createElement("img");
      img.src = `/static/pieces/${opponentChar}${type}.svg?v=${ASSET_VERSION}`;
      img.alt = type;
      img.loading = "lazy";
      holder.appendChild(img);
    });
  }

  function fenToMap(fen) {
    const map = {};
    const rows = String(fen || "").split(" ")[0].split("/");
    rows.forEach((row, rowIndex) => {
      let file = 0;
      for (const ch of row) {
        if (/\d/.test(ch)) {
          file += Number(ch);
        } else {
          const color = ch === ch.toUpperCase() ? "w" : "b";
          map[FILES[file] + (8 - rowIndex)] = color + ch.toLowerCase();
          file += 1;
        }
      }
    });
    return map;
  }

  function legalDests() {
    const map = new Map();
    const game = state.game;
    if (!game || game.phase !== "playing" || game.turn !== game.you) return map;
    for (const uci of game.legal || []) {
      const from = uci.slice(0, 2);
      const to = uci.slice(2, 4);
      if (!map.has(from)) map.set(from, new Set());
      map.get(from).add(to);
    }
    return map;
  }

  function orientation() {
    const game = state.game;
    if (!game) return "white";
    if (!state.flip) return game.you;
    return game.you === "white" ? "black" : "white";
  }

  function renderBoard() {
    const game = state.game;
    if (!game) return;
    const map = fenToMap(game.fen);
    const dests = legalDests();
    const orient = orientation();
    const selectedDests = state.selected && dests.get(state.selected) ? dests.get(state.selected) : null;
    const meChar = game.you === "white" ? "w" : "b";

    const fragment = document.createDocumentFragment();

    for (let index = 0; index < 64; index += 1) {
      const row = orient === "white" ? Math.floor(index / 8) : 7 - Math.floor(index / 8);
      const col = orient === "white" ? index % 8 : 7 - (index % 8);
      const square = FILES[col] + (8 - row);
      const isLight = (row + col) % 2 === 0;
      const piece = map[square];

      const cell = document.createElement("button");
      cell.type = "button";
      cell.className = "sq " + (isLight ? "light" : "dark");
      cell.dataset.square = square;
      cell.setAttribute("role", "gridcell");
      cell.setAttribute("aria-label", square + (piece ? " " + pieceName(piece) : ""));

      if (game.lastMove && (game.lastMove.from === square || game.lastMove.to === square)) {
        cell.classList.add("last");
      }
      if (state.selected === square) cell.classList.add("selected");
      if (game.check === square) cell.classList.add("check");
      if (piece && piece[0] === meChar && dests.has(square) && game.phase === "playing") {
        cell.classList.add("movable");
      }

      if (selectedDests && selectedDests.has(square)) {
        cell.classList.add(piece ? "hint-capture" : "hint");
      }

      if (piece) {
        const img = document.createElement("img");
        img.className = "piece";
        img.src = `/static/pieces/${piece}.svg?v=${ASSET_VERSION}`;
        img.alt = "";
        img.draggable = false;
        img.decoding = "async";
        cell.appendChild(img);
      }

      // Coordenadas en los bordes del tablero visible
      const lastRow = row === (orient === "white" ? 7 : 0);
      const lastCol = col === (orient === "white" ? 0 : 7);
      if (lastRow) {
        const coord = document.createElement("span");
        coord.className = "coord file";
        coord.textContent = FILES[col];
        cell.appendChild(coord);
      }
      if (lastCol) {
        const coord = document.createElement("span");
        coord.className = "coord rank";
        coord.textContent = String(8 - row);
        cell.appendChild(coord);
      }

      fragment.appendChild(cell);
    }

    el.board.innerHTML = "";
    el.board.appendChild(fragment);
  }

  function pieceName(code) {
    const names = { p: "peón", n: "caballo", b: "alfil", r: "torre", q: "reina", k: "rey" };
    return names[code[1]] || "pieza";
  }

  function onBoardClick(event) {
    const cell = event.target.closest(".sq");
    if (!cell || !state.game) return;
    const game = state.game;
    if (game.phase !== "playing" || game.turn !== game.you) {
      state.selected = null;
      renderBoard();
      return;
    }

    const square = cell.dataset.square;
    const dests = legalDests();

    if (state.selected) {
      if (square === state.selected) {
        state.selected = null;
        renderBoard();
        return;
      }
      const targets = dests.get(state.selected);
      if (targets && targets.has(square)) {
        attemptMove(state.selected, square);
        return;
      }
    }

    const map = fenToMap(game.fen);
    const piece = map[square];
    const meChar = game.you === "white" ? "w" : "b";
    if (piece && piece[0] === meChar && dests.has(square)) {
      state.selected = square;
      sfx("select");
      vibrate(10);
    } else {
      state.selected = null;
    }
    renderBoard();
  }

  function attemptMove(from, to) {
    const map = fenToMap(state.game.fen);
    const piece = map[from];
    const targetRank = Number(to[1]);
    const promotes =
      piece && piece[1] === "p" &&
      ((piece[0] === "w" && targetRank === 8) || (piece[0] === "b" && targetRank === 1));

    if (promotes) {
      state.pendingPromo = { from, to };
      openPromotion(piece[0]);
      return;
    }
    submitMove(from, to, "");
  }

  function submitMove(from, to, promotion) {
    state.selected = null;
    state.pendingPromo = null;
    closeModal("promotion");
    if (!send({ type: "move", uci: from + to + (promotion || "") })) {
      renderBoard();
      return;
    }
    renderBoard();
  }

  function openPromotion(colorChar) {
    el.promoGrid.innerHTML = "";
    const order = [
      ["q", "Reina"],
      ["r", "Torre"],
      ["b", "Alfil"],
      ["n", "Caballo"],
    ];
    order.forEach(([type, label]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "promo-btn";
      btn.setAttribute("aria-label", label);
      const img = document.createElement("img");
      img.src = `/static/pieces/${colorChar}${type}.svg?v=${ASSET_VERSION}`;
      img.alt = label;
      btn.appendChild(img);
      btn.addEventListener("click", () => {
        const promo = state.pendingPromo;
        if (!promo) return;
        submitMove(promo.from, promo.to, type);
      });
      el.promoGrid.appendChild(btn);
    });
    openModal("promotion");
  }

  function renderMoves() {
    const game = state.game;
    if (!game) return;
    const moves = game.moves || [];
    el.moveList.innerHTML = "";

    if (!moves.length) {
      const empty = document.createElement("p");
      empty.className = "empty";
      empty.textContent = "Aún no hay movimientos.";
      el.moveList.appendChild(empty);
      return;
    }

    for (let index = 0; index < moves.length; index += 2) {
      const number = document.createElement("span");
      number.className = "move-no";
      number.textContent = `${index / 2 + 1}.`;
      el.moveList.appendChild(number);

      const white = document.createElement("span");
      white.className = "move-san" + (index === moves.length - 1 ? " last" : "");
      white.textContent = moves[index];
      el.moveList.appendChild(white);

      const black = document.createElement("span");
      black.className = "move-san" + (index + 1 === moves.length - 1 ? " last" : "");
      black.textContent = moves[index + 1] || "";
      el.moveList.appendChild(black);
    }

    el.moveList.scrollTop = el.moveList.scrollHeight;
  }

  function renderChat(messages) {
    el.chatList.innerHTML = "";
    state.lastChatTs = 0;
    state.chatInitialized = true;
    (messages || []).forEach((msg) => appendChatNode(msg, false));
    scrollChat();
    state.unread = 0;
    updateChatBadge();
  }

  function appendChatNode(msg, animate = true) {
    if (!msg || !msg.text) return;
    const game = state.game;
    const mine = game && msg.from === game.you;

    const wrap = document.createElement("div");
    wrap.className = "msg" + (mine ? " mine" : "");
    if (!animate) wrap.style.animation = "none";

    const name = document.createElement("span");
    name.className = "msg-name";
    name.textContent = mine ? "Tú" : (msg.name || (msg.from === "white" ? "Blancas" : "Negras"));

    const text = document.createElement("span");
    text.className = "msg-text";
    text.textContent = msg.text;

    wrap.appendChild(name);
    wrap.appendChild(text);

    const empty = el.chatList.querySelector(".empty");
    if (empty) empty.remove();
    el.chatList.appendChild(wrap);
    if (msg.ts) state.lastChatTs = Math.max(state.lastChatTs, msg.ts);
  }

  function onChatMessage(msg) {
    if (!msg) return;
    if (msg.ts && msg.ts <= state.lastChatTs) return;
    appendChatNode(msg);
    scrollChat();
    if (state.game && msg.from !== state.game.you) {
      const isOpen = el.gameSide.classList.contains("open") && state.view === "game";
      if (!isOpen) {
        state.unread += 1;
        updateChatBadge();
      }
    }
  }

  function scrollChat() {
    el.chatList.scrollTop = el.chatList.scrollHeight;
  }

  function updateChatBadge() {
    if (state.unread > 0) {
      el.chatBadge.textContent = String(state.unread);
      el.chatBadge.hidden = false;
    } else {
      el.chatBadge.hidden = true;
    }
  }

  function updateBoardOverlay() {
    if (!el.boardOverlay) return;
    const game = state.game;
    const disconnected = !state.connected && state.view === "game";
    if (disconnected && game) {
      el.overlayText.textContent =
        state.lastConnState === "replaced" ? "Sesión abierta en otra pestaña" :
        state.lastConnState === "unset" ? "Configura el servidor" : "Reconectando…";
      el.boardOverlay.hidden = false;
    } else {
      el.boardOverlay.hidden = true;
    }
  }

  // --------------------------------------------------------------------- //
  // Fin de partida
  // --------------------------------------------------------------------- //

  function showGameOver() {
    const game = state.game;
    if (!game) return;

    let title, sub, emblem, css;
    if (game.result === "draw") {
      title = "Tablas";
      sub = game.reasonLabel || "Empate";
      emblem = "½";
      css = "draw";
    } else if (game.result === game.you) {
      title = "¡Victoria!";
      sub = game.reasonLabel || "Has ganado la partida";
      emblem = "♔";
      css = "win";
    } else {
      title = "Derrota";
      sub = game.reasonLabel || (game.bot ? "La máquina ha ganado" : "Tu rival ha ganado");
      emblem = "♚";
      css = "lose";
    }

    el.goTitle.textContent = title;
    el.goSub.textContent = sub;
    el.goEmblem.textContent = emblem;
    el.goEmblem.className = "result-emblem " + css;
    el.goMoves.textContent = String(game.moveCount);
    el.goCaptures.textContent = String((game.captured && game.captured[game.you] ? game.captured[game.you].length : 0));
    el.goColor.textContent = game.you === "white" ? "Blancas" : "Negras";
    el.rematchNote.hidden = true;
    el.btnRematch.disabled = false;

    openModal("gameover");
    sfx(game.result === "draw" ? "draw" : game.result === game.you ? "win" : "lose");
    vibrate(game.result === game.you ? [30, 60, 30] : 40);
  }

  // --------------------------------------------------------------------- //
  // Vistas / navegación
  // --------------------------------------------------------------------- //

  function showView(name) {
    state.view = name;
    const views = { home: el.viewHome, lobby: el.viewLobby, game: el.viewGame };
    Object.entries(views).forEach(([key, node]) => {
      node.classList.toggle("active", key === name);
    });
    closeSide();
    if (name === "game") {
      requestWakeLock();
    } else {
      releaseWakeLock();
      if (name === "home") {
        loadStats();
        updateInstallCard();
      }
    }
    updateBoardOverlay();
    document.body.dataset.view = name;
  }

  function resetGame() {
    state.game = null;
    state.selected = null;
    state.pendingPromo = null;
    state.flip = false;
    state.unread = 0;
    state.gameOverShownFor = null;
    state.chatInitialized = false;
    state.lastChatTs = 0;
    el.board.innerHTML = "";
    el.moveList.innerHTML = "";
    el.chatList.innerHTML = "";
    el.chatBadge.hidden = true;
    el.drawBanner.hidden = true;
    closeModal("gameover");
    closeModal("promotion");
    closeSide();
    releaseWakeLock();
  }

  function goHome(confirmLeave = true) {
    const game = state.game;
    if (game && game.phase === "playing" && confirmLeave) {
      const ok = window.confirm("¿Salir de la partida? Se contará como abandono.");
      if (!ok) return;
    }
    if (game) send({ type: "leave" });
    resetGame();
    showView("home");
  }

  // --------------------------------------------------------------------- //
  // Lobby
  // --------------------------------------------------------------------- //

  function showLobby(msg = {}) {
    const mode = msg.mode || "quick";
    showView("lobby");
    el.roomBox.hidden = mode !== "room";
    el.lobbyTip.hidden = mode !== "room";
    el.lobbyTitle.textContent =
      mode === "room" ? "Sala lista" :
      mode === "joining" ? "Entrando a la sala…" :
      mode === "bot" ? "Preparando la máquina…" : "Buscando un rival…";
    el.lobbySub.textContent =
      mode === "room" ? "Comparte el código con tu amigo. La partida inicia al entrar." :
      mode === "joining" ? "Conectando con el anfitrión…" :
      mode === "bot" ? "La partida empieza en un instante." :
      "Te emparejaremos con el siguiente jugador.";
    if (msg.code) {
      state.roomCode = msg.code;
      el.roomCode.textContent = msg.code;
    }
    if (mode === "room") {
      el.roomCode.textContent = msg.code || state.roomCode || "·····";
    }
  }

  async function shareRoom() {
    const code = state.roomCode;
    if (!code) return;
    const url = `${publicBase()}/?room=${code}`;
    const payload = {
      title: "MovilChess",
      text: `Juega al ajedrez conmigo. Código: ${code}`,
      url,
    };
    if (navigator.share) {
      try { await navigator.share(payload); return; } catch (_) { /* usuario canceló */ }
    }
    copyText(url);
  }

  // --------------------------------------------------------------------- //
  // Modales
  // --------------------------------------------------------------------- //

  function openModal(name) {
    const modal = document.getElementById("modal-" + name);
    if (modal) modal.hidden = false;
  }

  function closeModal(name) {
    const modal = document.getElementById("modal-" + name);
    if (modal) modal.hidden = true;
  }

  function anyModalOpen() {
    return $$(".modal").some((m) => !m.hidden);
  }

  // --------------------------------------------------------------------- //
  // Contra la máquina
  // --------------------------------------------------------------------- //

  function openBotModal() {
    $$("#bot-level button").forEach((button) => {
      button.classList.toggle("active", button.dataset.level === state.botLevel);
    });
    $$("#bot-color button").forEach((button) => {
      button.classList.toggle("active", button.dataset.color === state.botColor);
    });
    openModal("bot");
  }

  function startBotGame() {
    if (!send({ type: "play_bot", level: state.botLevel, color: state.botColor })) return;
    closeModal("bot");
    showLobby({ mode: "bot" });
    vibrate(15);
  }

  // --------------------------------------------------------------------- //
  // Instalación / QR
  // --------------------------------------------------------------------- //

  async function loadConfig() {
    try {
      const response = await fetch(apiUrl("/api/config"), { cache: "no-store" });
      if (!response.ok) return;
      state.config = await response.json();
      updateInstallCard();
    } catch (_) { /* offline */ }
  }

  function updateInstallCard() {
    const cfg = state.config;
    if (!cfg) return;
    el.appVersion.textContent = cfg.version || "1.0";
    if (NATIVE) {
      el.btnShowQr.hidden = true;
      return;
    }
    if (cfg.primaryUrl) {
      const src = apiUrl(`/api/qr.png?url=${encodeURIComponent(cfg.primaryUrl)}`);
      el.homeQr.src = src;
      el.installQr.src = src;
      el.installUrl.textContent = cfg.primaryUrl;
    }

    if (cfg.installable) {
      el.secureNote.hidden = true;
    } else {
      el.secureNote.hidden = false;
      el.secureNote.textContent =
        "Estás usando HTTP en red local. Puedes jugar, pero para instalar la app como PWA necesitas HTTPS. Ejecuta `py serve.py --tunnel` y escanea el nuevo QR.";
    }

    if (!state.installPrompt) {
      el.btnInstallNative.hidden = true;
    }
  }

  async function openInstallModal() {
    await loadConfig();
    openModal("install");
  }

  // -- configuración del servidor (app Android) -------------------------- //
  function openServerModal() {
    if (!NATIVE) return;
    el.serverUrl.value = state.server || "";
    el.serverError.hidden = true;
    openModal("server");
    setTimeout(() => el.serverUrl.focus(), 80);
  }

  function submitServer() {
    const url = saveServer(el.serverUrl.value);
    if (!url) {
      el.serverError.textContent =
        "Dirección no válida. Usa por ejemplo https://mi-app.onrender.com o http://192.168.1.20:8000";
      el.serverError.hidden = false;
      return;
    }
    closeModal("server");
    updateServerLabel();
    state.reconnectAttempt = 0;
    clearTimeout(state.reconnectTimer);
    if (state.ws) {
      try { state.ws.close(); } catch (_) { /* noop */ }
      state.ws = null;
    }
    connect();
    loadConfig();
    loadStats();
  }

  // --------------------------------------------------------------------- //
  // Estadísticas y presencia
  // --------------------------------------------------------------------- //

  const PRESENCE_LABEL = {
    playing: "Jugando ahora",
    waiting: "Buscando rival",
    idle: "En la app",
  };

  async function loadStats() {
    try {
      const response = await fetch(apiUrl("/api/stats"), { cache: "no-store" });
      if (!response.ok) return;
      const stats = await response.json();
      el.onlineCount.textContent = String(Math.max(1, stats.players || 1));
    } catch (_) { /* offline */ }
  }

  function renderPresence(players) {
    const list = Array.isArray(players) ? players : [];
    if (el.onlineCount) el.onlineCount.textContent = String(Math.max(1, list.length));
    if (!el.presence) return;
    el.presence.hidden = list.length === 0;
    if (el.presenceCount) el.presenceCount.textContent = String(list.length);

    const frag = document.createDocumentFragment();
    list.forEach((player) => {
      const status = PRESENCE_LABEL[player.status] ? player.status : "idle";
      const chip = document.createElement("li");
      chip.className = `presence-chip is-${status}`;
      chip.title = PRESENCE_LABEL[status];
      const dot = document.createElement("i");
      dot.className = "presence-dot";
      const name = document.createElement("span");
      const isMe = player.id === state.clientId;
      name.textContent = isMe ? `${player.name} (tú)` : player.name;
      chip.append(dot, name);
      frag.appendChild(chip);
    });
    el.presenceList.replaceChildren(frag);
  }

  // --------------------------------------------------------------------- //
  // Wake lock
  // --------------------------------------------------------------------- //

  async function requestWakeLock() {
    if (!("wakeLock" in navigator) || state.wakeLock) return;
    try {
      state.wakeLock = await navigator.wakeLock.request("screen");
      state.wakeLock.addEventListener("release", () => { state.wakeLock = null; });
    } catch (_) { /* noop */ }
  }

  function releaseWakeLock() {
    if (state.wakeLock) {
      try { state.wakeLock.release(); } catch (_) { /* noop */ }
      state.wakeLock = null;
    }
  }

  // --------------------------------------------------------------------- //
  // Eventos
  // --------------------------------------------------------------------- //

  function bindEvents() {
    if (NATIVE) {
      el.btnShowQr.hidden = true;
      el.btnServer.hidden = false;
      el.btnServer.addEventListener("click", openServerModal);
      el.btnSaveServer.addEventListener("click", submitServer);
      el.serverUrl.addEventListener("keydown", (event) => {
        if (event.key === "Enter") submitServer();
      });
    }

    // Nombre
    el.inputName.addEventListener("input", () => {
      const value = el.inputName.value.slice(0, 16);
      state.name = value;
      localStorage.setItem(LS.name, value);
      el.homeAvatar.textContent = initials(value);
      el.nameCheck.classList.add("show");
      clearTimeout(bindEvents._nameTimer);
      bindEvents._nameTimer = setTimeout(() => {
        el.nameCheck.classList.remove("show");
        if (value.trim()) send({ type: "set_name", name: value.trim() });
      }, 700);
    });
    el.inputName.addEventListener("blur", () => {
      if (!el.inputName.value.trim()) {
        state.name = "Jugador";
        el.inputName.value = state.name;
        localStorage.setItem(LS.name, state.name);
        el.homeAvatar.textContent = "J";
      }
    });

    // Sonido
    el.btnSound.addEventListener("click", () => {
      state.sound = !state.sound;
      localStorage.setItem(LS.sound, state.sound ? "1" : "0");
      setSoundIcon();
      if (state.sound) sfx("select");
    });

    // Inicio
    el.btnQuick.addEventListener("click", () => {
      if (!send({ type: "quick_match" })) return;
      showLobby({ mode: "quick" });
    });
    el.btnCreate.addEventListener("click", () => {
      if (!send({ type: "create_room" })) return;
      showLobby({ mode: "room", code: "·····" });
    });
    el.btnJoin.addEventListener("click", () => {
      el.joinCode.value = "";
      el.joinError.hidden = true;
      openModal("join");
      setTimeout(() => el.joinCode.focus(), 60);
    });

    // Contra la máquina
    el.btnBot.addEventListener("click", openBotModal);
    el.btnLobbyBot.addEventListener("click", openBotModal);
    el.btnLobbyBotTop.addEventListener("click", openBotModal);
    el.btnStartBot.addEventListener("click", startBotGame);
    $$("#bot-level button").forEach((button) => {
      button.addEventListener("click", () => {
        state.botLevel = button.dataset.level || "normal";
        $$("#bot-level button").forEach((other) => {
          other.classList.toggle("active", other === button);
        });
      });
    });
    $$("#bot-color button").forEach((button) => {
      button.addEventListener("click", () => {
        state.botColor = button.dataset.color || "random";
        $$("#bot-color button").forEach((other) => {
          other.classList.toggle("active", other === button);
        });
      });
    });

    // Sala
    el.btnCancelQueue.addEventListener("click", () => {
      send({ type: "cancel_queue" });
      showView("home");
    });
    $$("[data-go-home]").forEach((btn) => btn.addEventListener("click", () => {
      send({ type: "cancel_queue" });
      showView("home");
    }));
    el.btnCopyCode.addEventListener("click", () => {
      if (state.roomCode) copyText(state.roomCode);
    });
    el.btnShareCode.addEventListener("click", shareRoom);

    // Unirse
    el.joinCode.addEventListener("input", () => {
      el.joinCode.value = el.joinCode.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 5);
      el.joinError.hidden = true;
    });
    el.joinCode.addEventListener("keydown", (event) => {
      if (event.key === "Enter") submitJoin();
    });
    el.btnDoJoin.addEventListener("click", submitJoin);

    // Tablero
    el.board.addEventListener("click", onBoardClick);
    el.btnFlip.addEventListener("click", () => {
      state.flip = !state.flip;
      renderBoard();
    });

    // Acciones de partida
    el.btnLeaveGame.addEventListener("click", () => goHome(true));
    el.btnResign.addEventListener("click", () => {
      if (!state.game || state.game.phase !== "playing") return;
      if (window.confirm("¿Seguro que quieres rendirte?")) {
        send({ type: "resign" });
      }
    });
    el.btnOfferDraw.addEventListener("click", () => {
      const game = state.game;
      if (!game || game.phase !== "playing") return;
      if (game.drawOffer === game.you) {
        toast("Ya enviaste una oferta de tablas");
        return;
      }
      send({ type: "draw_offer" });
    });
    el.btnAcceptDraw.addEventListener("click", () => send({ type: "draw_accept" }));
    el.btnDeclineDraw.addEventListener("click", () => send({ type: "draw_decline" }));

    // Panel lateral
    el.btnOpenMoves.addEventListener("click", () => openSide("moves"));
    el.btnOpenChat.addEventListener("click", () => openSide("chat"));
    el.btnCloseSide.addEventListener("click", closeSide);
    el.sheetBackdrop.addEventListener("click", closeSide);

    // Chat
    el.chatForm.addEventListener("submit", (event) => {
      event.preventDefault();
      const text = el.chatInput.value.trim();
      if (!text) return;
      if (send({ type: "chat", text })) {
        el.chatInput.value = "";
      }
    });

    // Revancha / fin
    el.btnRematch.addEventListener("click", () => {
      if (!state.game) return;
      el.rematchNote.hidden = false;
      el.rematchNote.textContent = "Esperando a tu rival…";
      el.btnRematch.disabled = true;
      send({ type: "rematch" });
    });
    el.btnGameoverHome.addEventListener("click", () => {
      if (state.game) send({ type: "leave" });
      resetGame();
      showView("home");
    });

    // Instalación
    el.btnShowQr.addEventListener("click", openInstallModal);
    el.btnCopyUrl.addEventListener("click", () => {
      if (state.config && state.config.primaryUrl) copyText(state.config.primaryUrl);
    });
    el.btnInstallNative.addEventListener("click", async () => {
      if (!state.installPrompt) return;
      state.installPrompt.prompt();
      try {
        const choice = await state.installPrompt.userChoice;
        if (choice.outcome === "accepted") toast("Instalando MovilChess…", "success");
      } catch (_) { /* noop */ }
      state.installPrompt = null;
      el.btnInstallNative.hidden = true;
    });

    // Cerrar modales
    $$("[data-close-modal]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const modal = btn.closest(".modal");
        if (modal) modal.hidden = true;
      });
    });
    $$(".modal").forEach((modal) => {
      modal.addEventListener("click", (event) => {
        if (event.target === modal) modal.hidden = true;
      });
    });
    el.btnCancelPromo.addEventListener("click", () => {
      state.pendingPromo = null;
      closeModal("promotion");
      state.selected = null;
      renderBoard();
    });

    // Teclado
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        const open = $$(".modal").filter((m) => !m.hidden).pop();
        if (open) open.hidden = true;
        else if (el.gameSide.classList.contains("open")) closeSide();
      }
    });

    // PWA
    window.addEventListener("beforeinstallprompt", (event) => {
      event.preventDefault();
      state.installPrompt = event;
      el.btnInstallNative.hidden = false;
    });
    window.addEventListener("appinstalled", () => {
      state.installPrompt = null;
      el.btnInstallNative.hidden = true;
      toast("¡MovilChess instalada!", "success", 3000);
    });

    // Reconexión al volver a la app
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") {
        if (!state.connected) connect();
        if (state.view === "game") requestWakeLock();
      }
    });

    window.addEventListener("online", () => {
      if (!state.connected) connect();
    });

    window.addEventListener("resize", () => {
      if (window.innerWidth >= 900) closeSide();
    });
  }

  function submitJoin() {
    const code = el.joinCode.value.trim().toUpperCase();
    if (code.length !== 5) {
      el.joinError.textContent = "El código debe tener 5 caracteres.";
      el.joinError.hidden = false;
      return;
    }
    closeModal("join");
    if (!send({ type: "join_room", code })) return;
    showLobby({ mode: "joining" });
  }

  function openSide(section) {
    el.gameSide.classList.add("open");
    el.sheetBackdrop.hidden = false;
    if (section === "chat") {
      state.unread = 0;
      updateChatBadge();
      scrollChat();
      if (window.innerWidth >= 900) el.chatInput.focus();
      else setTimeout(() => el.chatInput.focus(), 250);
    } else {
      const target = document.getElementById("section-moves");
      if (target) target.scrollIntoView({ block: "nearest" });
    }
  }

  function closeSide() {
    el.gameSide.classList.remove("open");
    el.sheetBackdrop.hidden = true;
  }

  // --------------------------------------------------------------------- //
  // Arranque
  // --------------------------------------------------------------------- //

  function parseDeepLinks() {
    const params = new URLSearchParams(location.search);
    const room = (params.get("room") || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 5);
    const quick = params.get("quick") === "1" || params.get("action") === "quick";
    const bot = params.get("bot") === "1" || params.get("action") === "bot";
    if (room.length === 5) {
      state.pendingAction = { type: "room", code: room };
    } else if (quick) {
      state.pendingAction = { type: "quick" };
    } else if (bot) {
      state.pendingAction = { type: "bot" };
    }
    if (room || quick || bot) {
      history.replaceState(null, "", location.pathname);
    }
  }

  function registerServiceWorker() {
    if (NATIVE) return;
    if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
    navigator.serviceWorker.register("/sw.js").catch(() => { /* noop */ });
  }

  function init() {
    cacheElements();
    setSoundIcon();
    el.inputName.value = state.name;
    el.homeAvatar.textContent = initials(state.name);
    bindEvents();
    parseDeepLinks();

    if (NATIVE) {
      el.appPlatform.textContent = "Android";
      updateServerLabel();
    }

    if (NATIVE && !state.server) {
      setConn("unset");
      openServerModal();
    } else {
      loadConfig();
      loadStats();
      connect();
    }
    registerServiceWorker();

    setInterval(() => {
      if (state.view === "home" && document.visibilityState === "visible") loadStats();
    }, 25000);

    // Despertar el audio con el primer toque (política de navegadores).
    document.addEventListener("pointerdown", () => ensureAudio(), { once: true });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
