/**
 * DomoLink Électroménager — Unified Home Assistant Panel
 * Custom Web Component <domolink-electromenager-panel>
 */

const BRAND_COLORS = {
  home_connect: "#005691",
  miele: "#a6192e",
  hon: "#0085ca",
  whirlpool: "#eeb111",
  homewhiz: "#007bc0",
  electrolux: "#011e41",
  connectlife: "#00a0af",
  smartthings: "#1428a0",
  samsung_local: "#1428a0",
  manual_power: "#10b981",
  lg_thinq: "#a50034",
  liebherr: "#1b365d",
  cookidoo: "#009a44",
  homeid: "#0b5ed7",
  dyson: "#7f3f98",
  dreame: "#c9a050",
  roborock: "#e43d30",
  irobot: "#6cc24a",
  ecovacs: "#0072ce",
  eufy_clean: "#00a9e0",
  narwal: "#38b2ac",
  onkyo: "#111827",
  denon: "#b91c1c",
  sonos: "#0f172a",
  devialet: "#d97706",
  yamaha: "#4f46e5",
  pjlink: "#7c3aed",
  lg_webos: "#a50034",
  sony_bravia: "#1d4ed8",
  wiim: "#0284c7",
  bluos: "#2563eb",
  kef: "#0f766e",
  focal_naim: "#dc2626",
  bose: "#334155",
  bang_olufsen: "#78716c",
  philips_tv: "#0b5ed7",
  roku: "#6d28d9",
  kodi: "#0ea5e9",
  cambridge_audio: "#0f172a",
  sennheiser: "#0284c7",
  panasonic_tv: "#1e40af",
  google_cast: "#2563eb",
  spotify: "#1db954",
  klipsch: "#b45309",
  bowers_wilkins: "#1f2937",
  hisense_tv: "#00a0af",
  tcl_tv: "#dc2626",
  heos: "#1e3a8a",
  samsung_tizen: "#1428a0",
  apple_tv: "#111827",
  fire_tv: "#f97316",
  jbl: "#ea580c",
  harman_kardon: "#334155",
  marshall: "#78350f",
};

const OPTION_LABELS_FR = {
  listening_mode: "Mode d'écoute",
  sound_mode: "Mode audio",
  surround_mode: "Mode Surround",
  sound_program: "Programme sonore",
  eq_preset: "Égaliseur (EQ)",
  audio_output: "Sortie audio",
  sound_output: "Sortie audio",
  sound_profile: "Profil sonore",
  zone2_power: "Alimentation Zone 2",
  zone3_power: "Alimentation Zone 3",
  night_mode: "Mode Nuit",
  dialog_enhance: "Amélioration dialogues",
  dialogue_mode: "Mode Dialogues",
  loudness: "Loudness",
  subwoofer: "Caisson de basses",
  sam: "SAM (Devialet)",
  room_adaptation: "Adaptation pièce",
  av_mute: "Volet / AV Mute",
  freeze: "Gel d'image",
  picture_mode: "Mode d'image",
  scene_mode: "Mode Scène",
  ambilight: "Ambilight",
  desk_mode: "Mode Bureau",
  wall_mode: "Mode Mur",
  bass_extension: "Extension basses",
  ambeo_3d: "AMBEO 3D",
  temperature: "Température",
  spin_speed: "Essorage",
  rinse_cycles: "Nombre de rinçages",
  dryness: "Degré de séchage",
  dryness_level: "Degré de séchage",
  soil_level: "Niveau de salissure",
  suction: "Aspiration",
  suction_level: "Puissance d'aspiration",
  water_level: "Niveau d'eau",
  cleaning_mode: "Mode de nettoyage",
  mop_extend: "Extension serpillère",
  holiday: "Mode Vacances",
  super_cool: "Super Froid",
  super_freeze: "Super Congélation",
  eco_mode: "Mode Éco",
  vario_speed: "VarioSpeed (Rapide)",
  extra_dry: "Séchage Extra",
  half_load: "Demi-charge",
};

const REMOTE_KEY_LABELS = {
  up: "▲",
  down: "▼",
  left: "◀",
  right: "▶",
  select: "OK",
  enter: "OK",
  ok: "OK",
  back: "↩ Retour",
  home: "🏠 Accueil",
  menu: "☰ Menu",
  setup: "⚙ Réglages",
  info: "ℹ Info",
  channel_up: "CH+",
  channel_down: "CH−",
  ch_up: "CH+",
  ch_down: "CH−",
  volume_up: "V+",
  volume_down: "V−",
  vol_up: "V+",
  vol_down: "V−",
  play_pause: "⏯ Lecture",
  mute: "🔇 Muet",
};

const MULTIMEDIA_CATEGORIES = new Set(["tv", "projector", "avr", "audio"]);

const CATEGORY_LABELS = {
  laundry: "Lavage & Séchage",
  dishwasher: "Lave-vaisselle",
  cooking: "Cuisson & Cuisine",
  refrigeration: "Froid & Cave à vin",
  coffee: "Café & Boissons",
  robot_vacuum: "Robots Aspirateurs",
  lawn_mower: "Tondeuses Robots",
  air_treatment: "Traitement de l'air",
  tv: "TV & Écrans",
  projector: "Vidéoprojecteurs",
  avr: "Amplis & Home-Cinéma",
  audio: "Audio & Enceintes Hi-Fi",
  other: "Autres appareils",
};

const STATE_META = {
  running: { label: "En cours", color: "#38bdf8", pulse: true },
  cleaning: { label: "Nettoyage", color: "#38bdf8", pulse: true },
  preheating: { label: "Préchauffage", color: "#fb923c", pulse: true },
  delayed: { label: "Départ différé", color: "#a78bfa", pulse: true },
  paused: { label: "En pause", color: "#fbbf24", pulse: false },
  finished: { label: "Terminé", color: "#34d399", pulse: false },
  docked: { label: "Sur base", color: "#94a3b8", pulse: false },
  charging: { label: "En charge", color: "#4ade80", pulse: false },
  error: { label: "Erreur", color: "#f87171", pulse: true },
  offline: { label: "Hors ligne", color: "#64748b", pulse: false },
  off: { label: "Éteint", color: "#64748b", pulse: false },
  winter: { label: "❄️ En hivernage", color: "#38bdf8", pulse: false },
  idle: { label: "Prêt", color: "#94a3b8", pulse: false },
};

const CONNECTION_LABELS = {
  local: { label: "Local", cls: "conn-local" },
  cloud_mqtt: { label: "MQTT", cls: "conn-mqtt" },
  cloud_ws: { label: "WS", cls: "conn-ws" },
  cloud_rest: { label: "Cloud", cls: "conn-cloud" },
};

const ACTIVE_STATES = new Set(["running", "delayed", "cleaning", "preheating"]);

const SAMSUNG_COURSE_NAMES = {
  "1B": "Coton",
  "1C": "Éco 40-60",
  "1D": "Super Speed",
  "1E": "Rapide 15 min",
};

const PHASE_LABELS_FR = {
  wash: "Lavage",
  rinse: "Rinçage",
  spin: "Essorage",
  drying: "Séchage",
  prewash: "Prélavage",
  weightSensing: "Pesée",
  delayWash: "Départ différé",
  airWash: "Aération",
  cooling: "Refroidissement",
  finish: "Terminé",
  Cleaning: "Nettoyage",
  Standby: "Veille",
  Paused: "En pause",
  "Returning to charge": "Retour à la base",
  Charging: "En charge",
  "Charging Completed": "Charge terminée",
  Mopping: "Lavage serpillère",
  "Mop Drying": "Séchage serpillères",
  "Mop Washing": "Lavage serpillères",
  "Returning to wash": "Retour lavage",
  Mapping: "Cartographie",
  "Cleaning paused": "Nettoyage en pause",
  "Auto-Emptying": "Vidage automatique",
  "Spot cleaning": "Nettoyage localisé",
  "Returning for dust collection": "Retour vidage",
  "Cleaning washboard base": "Nettoyage base",
  Sanitizing: "Assainissement",
};

const DOCK_LABELS_FR = {
  status: "Statut",
  auto_empty: "Vidage auto",
  mop_wash: "Lavage serpillères",
  hot_dry: "Séchage air chaud",
  wash_water_temp: "Temp. eau lavage",
};

const DOCK_STATUS_FR = {
  "0": "Inactif",
  "1": "En veille",
  "2": "Lavage serpillères",
  "3": "Séchage",
  "4": "En pause",
  "5": "Vidage",
  "6": "Remplissage eau",
  idle: "Inactif",
  washing: "Lavage serpillères",
  drying: "Séchage",
  emptying: "Vidage",
  paused: "En pause",
};

const OPTION_VALUES_FR = {
  true: "Oui",
  on: "Oui",
  false: "Non",
  off: "Non",
  quiet: "Silencieux",
  standard: "Standard",
  strong: "Fort",
  turbo: "Turbo",
  low: "Faible",
  medium: "Moyen",
  high: "Élevé",
  sweep: "Aspiration",
  mop: "Lavage",
  "sweep & mop": "Aspiration + Lavage",
  "mop after sweep": "Lavage après aspiration",
};

const TV_APP_NAMES = {
  "com.mb.android": "Emby",
  "com.netflix.ninja": "Netflix",
  "com.google.android.youtube.tv": "YouTube",
  "com.amazon.amazonvideo.livingroom": "Prime Video",
  "com.disney.disneyplus": "Disney+",
  "com.apple.atve.androidtv.appletv": "Apple TV",
  "tv.plex.android": "Plex",
  "com.plexapp.android": "Plex",
  "org.jellyfin.androidtv": "Jellyfin",
  "org.videolan.vlc": "VLC",
  "com.spotify.tv.android": "Spotify",
  "com.molotov.app": "Molotov",
  "com.canal.android.canal": "Canal+",
  "fr.francetv.pluzz": "France TV",
  "com.arte.tv": "Arte",
  "org.xbmc.kodi": "Kodi",
  "tv.twitch.android.app": "Twitch",
  "com.google.android.tvlauncher": "Accueil TV",
  "com.google.android.apps.tv.launcherx": "Accueil TV",
};

function formatOptionLabel(val) {
  const low = String(val).trim().toLowerCase();
  return OPTION_VALUES_FR[low] || String(val);
}

function programLabel(name) {
  const raw = String(name || "");
  const low = raw.trim().toLowerCase();
  if (TV_APP_NAMES[low]) return TV_APP_NAMES[low];
  const m = /Course_([0-9A-F]+)$/i.exec(raw);
  if (!m) return raw;
  const code = m[1].toUpperCase();
  return SAMSUNG_COURSE_NAMES[code] || `Programme ${code}`;
}

function phaseLabel(phase) {
  if (!phase || String(phase).toLowerCase() === "none") return "";
  return PHASE_LABELS_FR[phase] || String(phase);
}

function renderTempSparkline(points, accent = "#38bdf8") {
  if (!Array.isArray(points) || points.length < 2) {
    return `<div style="font-size:0.74rem;color:#64748b;margin-top:6px">Collecte de la courbe en cours…</div>`;
  }
  const vals = points.map(Number).filter((v) => !Number.isNaN(v));
  if (vals.length < 2) return "";
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = Math.max(1, max - min);
  const w = 180;
  const h = 38;
  const coords = vals
    .map((v, i) => {
      const x = ((i / (vals.length - 1)) * (w - 8) + 4).toFixed(1);
      const y = (h - 4 - ((v - min) / span) * (h - 8)).toFixed(1);
      return `${x},${y}`;
    })
    .join(" ");
  return `<svg viewBox="0 0 ${w} ${h}" style="width:100%;height:38px;margin-top:6px;display:block">
    <polyline fill="none" stroke="${accent}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" points="${coords}" />
  </svg>`;
}

function esc(str) {
  if (str === null || str === undefined) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatDuration(seconds) {
  if (seconds === null || seconds === undefined || Number.isNaN(Number(seconds))) {
    return "--:--";
  }
  const s = Math.max(0, Math.floor(Number(seconds)));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}

function getCategorySvg(category, accent = "#38bdf8") {
  switch (category) {
    case "laundry":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="10" y="6" width="44" height="52" rx="6" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <line x1="10" y1="18" x2="54" y2="18" stroke="currentColor" stroke-width="2"/>
        <circle cx="19" cy="12" r="2" fill="${accent}"/>
        <circle cx="26" cy="12" r="2" fill="currentColor" opacity="0.5"/>
        <rect x="38" y="10" width="10" height="4" rx="1.5" fill="currentColor" opacity="0.6"/>
        <circle cx="32" cy="37" r="13" stroke="${accent}" stroke-width="2.5"/>
        <circle cx="32" cy="37" r="8" stroke="currentColor" stroke-width="1.5" stroke-dasharray="3 2" opacity="0.7"/>
        <path d="M24 38c3-3 6 3 9 0s5-2 7 0" stroke="${accent}" stroke-width="2" stroke-linecap="round"/>
      </svg>`;
    case "dishwasher":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="10" y="6" width="44" height="52" rx="5" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <line x1="10" y1="16" x2="54" y2="16" stroke="currentColor" stroke-width="2"/>
        <rect x="24" y="10" width="16" height="3" rx="1.5" fill="${accent}"/>
        <circle cx="32" cy="36" r="11" stroke="currentColor" stroke-width="2" opacity="0.8"/>
        <circle cx="32" cy="36" r="5" stroke="${accent}" stroke-width="2"/>
        <path d="M20 26l2 2M44 26l-2 2M22 48h20" stroke="${accent}" stroke-width="2" stroke-linecap="round"/>
      </svg>`;
    case "cooking":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="9" y="8" width="46" height="48" rx="5" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <circle cx="20" cy="14" r="2" fill="currentColor"/>
        <circle cx="28" cy="14" r="2" fill="currentColor"/>
        <circle cx="44" cy="14" r="2.5" fill="${accent}"/>
        <rect x="16" y="23" width="32" height="25" rx="3" stroke="currentColor" stroke-width="2"/>
        <line x1="22" y1="27" x2="42" y2="27" stroke="${accent}" stroke-width="2.5" stroke-linecap="round"/>
        <path d="M24 41c2-4 5-4 8 0s6 4 8 0" stroke="${accent}" stroke-width="2" stroke-linecap="round" opacity="0.85"/>
      </svg>`;
    case "refrigeration":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="14" y="6" width="36" height="52" rx="5" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <line x1="14" y1="36" x2="50" y2="36" stroke="currentColor" stroke-width="2"/>
        <line x1="20" y1="16" x2="20" y2="28" stroke="${accent}" stroke-width="2.5" stroke-linecap="round"/>
        <line x1="20" y1="42" x2="20" y2="50" stroke="${accent}" stroke-width="2.5" stroke-linecap="round"/>
        <path d="M36 16v10M31 21h10M32.5 17.5l7 7M39.5 17.5l-7 7" stroke="${accent}" stroke-width="1.8" stroke-linecap="round"/>
      </svg>`;
    case "coffee":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="13" y="8" width="38" height="48" rx="6" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <path d="M22 22h20v6H22z" stroke="currentColor" stroke-width="1.8"/>
        <path d="M25 36h14v10a5 5 0 0 1-5 5h-4a5 5 0 0 1-5-5V36z" stroke="${accent}" stroke-width="2"/>
        <path d="M39 39h3a3 3 0 0 1 0 6h-3" stroke="${accent}" stroke-width="2"/>
        <line x1="32" y1="28" x2="32" y2="34" stroke="${accent}" stroke-width="2" stroke-linecap="round"/>
      </svg>`;
    case "robot_vacuum":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <circle cx="32" cy="32" r="22" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <circle cx="32" cy="32" r="15" stroke="currentColor" stroke-width="1.5" opacity="0.45"/>
        <circle cx="32" cy="24" r="5" stroke="${accent}" stroke-width="2.2"/>
        <circle cx="32" cy="24" r="1.8" fill="${accent}"/>
        <path d="M20 42c4 3 20 3 24 0" stroke="${accent}" stroke-width="2.2" stroke-linecap="round"/>
      </svg>`;
    case "air_treatment":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="18" y="8" width="28" height="48" rx="14" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <ellipse cx="32" cy="24" rx="7" ry="11" stroke="${accent}" stroke-width="2.2"/>
        <path d="M10 22c4-3 7 3 11 0M43 28c4-3 7 3 11 0M11 36c3-2 6 2 9 0" stroke="${accent}" stroke-width="1.8" stroke-linecap="round"/>
        <circle cx="32" cy="46" r="2.2" fill="${accent}"/>
      </svg>`;
    case "tv":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="6" y="12" width="52" height="34" rx="4" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <rect x="11" y="17" width="42" height="24" rx="2" stroke="${accent}" stroke-width="1.8"/>
        <path d="M24 52h16M32 46v6" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
      </svg>`;
    case "projector":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="8" y="22" width="48" height="22" rx="5" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <circle cx="42" cy="33" r="7" stroke="${accent}" stroke-width="2.2"/>
        <circle cx="42" cy="33" r="2.5" fill="${accent}"/>
        <line x1="15" y1="29" x2="26" y2="29" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        <line x1="15" y1="35" x2="26" y2="35" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
        <path d="M16 44v4M48 44v4" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"/>
      </svg>`;
    case "avr":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="6" y="18" width="52" height="28" rx="4" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <rect x="20" y="24" width="24" height="10" rx="2" stroke="${accent}" stroke-width="1.8"/>
        <circle cx="13" cy="32" r="3.5" stroke="currentColor" stroke-width="2"/>
        <circle cx="51" cy="32" r="3.5" stroke="${accent}" stroke-width="2"/>
        <path d="M24 40h16" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
      </svg>`;
    case "audio":
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="16" y="8" width="32" height="48" rx="7" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <circle cx="32" cy="21" r="5" stroke="${accent}" stroke-width="2"/>
        <circle cx="32" cy="40" r="10" stroke="${accent}" stroke-width="2.4"/>
        <circle cx="32" cy="40" r="3" fill="${accent}"/>
      </svg>`;
    default:
      return `<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">
        <rect x="12" y="10" width="40" height="44" rx="8" stroke="currentColor" stroke-width="2.5" fill="rgba(15,23,42,0.55)"/>
        <circle cx="32" cy="32" r="10" stroke="${accent}" stroke-width="2.2"/>
        <path d="M32 22v5M32 37v5M22 32h5M37 32h5" stroke="${accent}" stroke-width="2" stroke-linecap="round"/>
      </svg>`;
  }
}

class DomoLinkElectromenagerPanel extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._hass = null;
    this._narrow = false;
    this._data = null;
    this._loading = false;
    this._error = null;
    this._refreshTimer = null;

    this._viewMode = localStorage.getItem("domolink_em_view_mode") || "category";
    if (!["room", "category", "brand"].includes(this._viewMode)) {
      this._viewMode = "category";
    }
    this._quickFilter = "all"; // "all" | "active" | "alerts"
    this._categoryFilter = "all";
    this._searchQuery = "";
    this._maintenanceExpanded = false;

    this._selectedUid = null;
    this._modalTab = "control"; // "control" | "telemetry" | "consumables" | "energy"
    this._scanOpen = false;
    this._settingsOpen = false;
    this._scanning = false;
    this._scanResults = [];
    this._scanError = null;
    this._toast = null;
    this._toastTimer = null;
    this._lastUpdated = null;
    this._initialized = false;
    this._pendingRender = false;
    this._lastModalKey = null;
    try {
      this._themePref = localStorage.getItem("domolink_electro_theme") || "auto";
    } catch (_e) {
      this._themePref = "auto";
    }
  }

  _applyTheme() {
    const isLight =
      this._themePref === "light" ||
      (this._themePref === "auto" &&
        this._hass &&
        this._hass.themes &&
        this._hass.themes.darkMode === false);
    this.setAttribute("data-theme", isLight ? "light" : "dark");
  }

  set hass(hass) {
    this._hass = hass;
    this._applyTheme();
    const firstSet = !this._hass && Boolean(hass);
    this._hass = hass;
    if (firstSet && !this._initialized) {
      this._initialized = true;
      this.render();
      this.fetchDashboard();
    }
  }

  set narrow(val) {
    this._narrow = Boolean(val);
    this.render();
  }

  connectedCallback() {
    this._onKeyDown = (e) => {
      if (e.key === "Escape" && this._selectedUid) {
        this._selectedUid = null;
        this.render();
      }
    };
    window.addEventListener("keydown", this._onKeyDown);
    if (this._hass && !this._data) {
      this.fetchDashboard();
    }
    this._scheduleRefresh();
  }

  disconnectedCallback() {
    window.removeEventListener("keydown", this._onKeyDown);
    if (this._refreshTimer) {
      clearTimeout(this._refreshTimer);
      this._refreshTimer = null;
    }
    if (this._toastTimer) {
      clearTimeout(this._toastTimer);
      this._toastTimer = null;
    }
  }

  _scheduleRefresh() {
    if (this._refreshTimer) {
      clearTimeout(this._refreshTimer);
    }
    const appliances = this._data?.appliances || [];
    const hasActive = appliances.some((a) => ACTIVE_STATES.has(a.state));
    const intervalMs = hasActive ? 10000 : 30000;
    this._refreshTimer = setTimeout(() => {
      if (this._hass) {
        this.fetchDashboard(true);
      } else {
        this._scheduleRefresh();
      }
    }, intervalMs);
  }

  async fetchDashboard(silent = false) {
    if (!this._hass) return;
    if (!silent) {
      this._loading = true;
      this.render();
    }
    try {
      const payload = await this._hass.callWS({
        type: "domolink_electromenager/get_dashboard",
      });
      this._data = payload;
      this._error = null;
      this._lastUpdated = new Date();
    } catch (err) {
      this._error = err?.message || "Impossible de charger le tableau de bord DomoLink.";
    } finally {
      this._loading = false;
      const activeEl = this.shadowRoot?.activeElement;
      const isInteracting =
        silent &&
        activeEl &&
        ["SELECT", "INPUT", "TEXTAREA"].includes(activeEl.tagName);
      if (isInteracting) {
        this._pendingRender = true;
        activeEl.addEventListener(
          "blur",
          () => {
            if (this._pendingRender) {
              this._pendingRender = false;
              this.render();
            }
          },
          { once: true }
        );
      } else {
        this._pendingRender = false;
        this.render();
      }
      this._scheduleRefresh();
    }
  }

  async sendCommand(appliance, command, params = {}) {
    if (!this._hass || !appliance) return;
    try {
      const payload = {
        type: "domolink_electromenager/command",
        entry_id: appliance.entry_id,
        appliance_id: appliance.uid,
        uid: appliance.uid,
        command,
      };
      if (params && Object.keys(params).length > 0) {
        payload.params = params;
      }
      await this._hass.callWS(payload);
      this._showToast(`Commande « ${command} » envoyée à ${appliance.name}`, "success");
      await this.fetchDashboard(true);
    } catch (err) {
      this._showToast(err?.message || `Échec de la commande ${command}`, "error");
    }
  }

  async triggerHolidayMode() {
    const appliances = this._data?.appliances || [];
    const fridges = appliances.filter((a) => a.category === "refrigeration");
    if (fridges.length === 0) {
      this._showToast("Aucun réfrigérateur ou cave à vin compatible détecté.", "warning");
      return;
    }
    let okCount = 0;
    for (const fridge of fridges) {
      try {
        await this._hass.callWS({
          type: "domolink_electromenager/command",
          entry_id: fridge.entry_id,
          appliance_id: fridge.uid,
          uid: fridge.uid,
          command: "set_option",
          params: { option: "holiday", value: true },
        });
        okCount += 1;
      } catch (_e) {
        // Continue on other compatible fridges
      }
    }
    if (okCount > 0) {
      this._showToast(`Mode Vacances activé sur ${okCount} appareil(s) de froid.`, "success");
      await this.fetchDashboard(true);
    } else {
      this._showToast("Impossible d'activer le Mode Vacances sur les appareils détectés.", "error");
    }
  }

  _showToast(message, type = "info") {
    this._toast = { message, type };
    if (this._toastTimer) clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => {
      this._toast = null;
      this.render();
    }, 4000);
    this.render();
  }

  _openAddHubFlow() {
    this._scanOpen = false;
    this.render();
    const targetUrl = "/config/integrations/dashboard/add?domain=domolink_electromenager";
    window.history.pushState(null, "", targetUrl);
    window.dispatchEvent(new Event("location-changed"));
  }

  async _installDiscoveredHub(brand, host, port, name) {
    if (!this._hass) {
      this._openAddHubFlow();
      return;
    }
    this._installingKey = `${brand}:${host}`;
    this.render();
    try {
      const res = await this._hass.callWS({
        type: "domolink_electromenager/add_discovered_hub",
        brand,
        host,
        port: Number(port) || 0,
        name,
      });
      if (res?.status === "created") {
        this._showToast(`✅ ${name} installé avec succès !`, "success");
        this._scanOpen = false;
        await this.fetchDashboard(true);
      } else if (res?.status === "aborted") {
        this._showToast(`${name} est déjà configuré.`, "info");
        await this.openNetworkScan();
      } else {
        this._showToast(`Finalisez l'authentification pour ${name} dans l'assistant.`, "info");
        this._scanOpen = false;
        this.render();
        const targetUrl = "/config/integrations/integration/domolink_electromenager";
        window.history.pushState(null, "", targetUrl);
        window.dispatchEvent(new Event("location-changed"));
      }
    } catch (err) {
      this._showToast(err?.message || `Impossible d'installer ${name}`, "error");
    } finally {
      this._installingKey = null;
      this.render();
    }
  }

  async openNetworkScan() {
    this._scanOpen = true;
    this._scanning = true;
    this._scanError = null;
    this._scanResults = [];
    this.render();
    if (!this._hass) {
      this._scanning = false;
      this.render();
      return;
    }
    try {
      const res = await this._hass.callWS({
        type: "domolink_electromenager/scan_network",
      });
      this._scanResults = res?.devices || [];
    } catch (err) {
      this._scanError = err?.message || "Impossible de scanner le réseau local.";
    } finally {
      this._scanning = false;
      this.render();
    }
  }

  _getFilteredAppliances() {
    const appliances = this._data?.appliances || [];
    const q = this._searchQuery.trim().toLowerCase();

    return appliances.filter((a) => {
      if (this._quickFilter === "appliances" && MULTIMEDIA_CATEGORIES.has(a.category)) {
        return false;
      }
      if (this._quickFilter === "multimedia" && !MULTIMEDIA_CATEGORIES.has(a.category)) {
        return false;
      }
      if (this._quickFilter === "active" && !ACTIVE_STATES.has(a.state)) {
        return false;
      }
      if (this._quickFilter === "alerts") {
        const hasAlert = (a.alerts && a.alerts.length > 0) ||
          (a.consumables && a.consumables.some((c) => c.remaining_pct <= 25));
        if (!hasAlert) return false;
      }
      if (this._categoryFilter !== "all" && a.category !== this._categoryFilter) {
        return false;
      }
      if (q) {
        const haystack = [
          a.name,
          a.brand_display,
          a.brand,
          a.model,
          a.room || "",
          a.program_name || "",
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });
  }

  _groupAppliances(list) {
    const groups = new Map();
    for (const app of list) {
      let key;
      let label;
      let accent = null;
      if (this._viewMode === "room") {
        key = app.room || "Non assigné";
        label = key;
      } else if (this._viewMode === "brand") {
        key = app.brand || app.brand_display;
        label = app.brand_display || app.brand;
        accent = BRAND_COLORS[app.brand] || "#38bdf8";
      } else {
        key = app.category || "other";
        label = app.category_label || CATEGORY_LABELS[key] || "Autres";
      }
      if (!groups.has(key)) {
        groups.set(key, { key, label, accent, items: [] });
      }
      groups.get(key).items.push(app);
    }
    return Array.from(groups.values()).sort((a, b) => a.label.localeCompare(b.label, "fr"));
  }

  _getLowConsumables() {
    const appliances = this._data?.appliances || [];
    const items = [];
    for (const app of appliances) {
      for (const c of app.consumables || []) {
        if (c.remaining_pct <= 25) {
          items.push({ appliance: app, consumable: c });
        }
      }
    }
    return items.sort((a, b) => a.consumable.remaining_pct - b.consumable.remaining_pct);
  }

  async savePrefs(patch, successMsg = "Préférences enregistrées.") {
    if (!this._hass) return;
    try {
      const res = await this._hass.callWS({
        type: "domolink_electromenager/save_prefs",
        prefs: patch,
      });
      if (this._data && res?.user_prefs) {
        this._data.user_prefs = res.user_prefs;
      }
      this._showToast(successMsg, "success");
      await this.fetchDashboard(true);
    } catch (err) {
      this._showToast(err?.message || "Impossible d'enregistrer les préférences.", "error");
    }
  }

  async copyDiagnostics(app) {
    if (!this._hass || !app) return;
    try {
      const res = await this._hass.callWS({
        type: "domolink_electromenager/get_diagnostics",
        uid: app.uid,
      });
      const text = JSON.stringify(res?.diagnostics || app, null, 2);
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        this._showToast(`Diagnostic anonymisé copié (${app.name})`, "success");
      } else {
        window.prompt("Copiez ce diagnostic JSON :", text);
      }
    } catch (err) {
      this._showToast(err?.message || "Impossible de générer le diagnostic.", "error");
    }
  }

  _getSolarSuggestion() {
    const hour = new Date().getHours();
    const appliances = this._data?.appliances || [];
    const deferrable = appliances.filter(
      (a) => (a.category === "laundry" || a.category === "dishwasher") && a.state === "idle"
    );
    const eco = this._data?.eco_live || {};
    if (eco.solar_w !== undefined && eco.solar_w !== null && Number(eco.solar_w) >= 600) {
      const w = Math.round(Number(eco.solar_w));
      return {
        badge: `☀️ Surplus ${w} W`,
        text: deferrable.length
          ? `${deferrable.length} appareil(s) prêt(s) : surplus solaire actif (${w} W), moment idéal pour lancer un cycle !`
          : `Surplus photovoltaïque en direct : ${w} W disponibles.`,
        tone: "solar",
      };
    }
    if (eco.tariff) {
      const tLow = String(eco.tariff).toLowerCase();
      if (tLow.includes("hc") || tLow.includes("creus") || tLow.includes("bleu")) {
        return {
          badge: `⚡ Tarif ${eco.tariff}`,
          text: deferrable.length
            ? `Tarif avantageux (${eco.tariff}) : ${deferrable.length} appareil(s) prêt(s) à démarrer.`
            : `Tarif actif : ${eco.tariff} — consommation optimisée.`,
          tone: "offpeak",
        };
      }
      if (tLow.includes("rouge") || tLow.includes("hp") || tLow.includes("plein")) {
        return {
          badge: `⚠️ Tarif ${eco.tariff}`,
          text: deferrable.length
            ? `Tarif élevé (${eco.tariff}) : utilisez le départ différé pour vos ${deferrable.length} appareil(s).`
            : `Tarif actif : ${eco.tariff} — privilégiez le départ différé.`,
          tone: "neutral",
        };
      }
    }
    const ecoPrefs = this._data?.user_prefs?.eco_sensors || {};
    if (ecoPrefs.no_offpeak) {
      return {
        badge: "Tarif de base",
        text: deferrable.length
          ? `Tarif unique (sans heures creuses) : ${deferrable.length} appareil(s) prêt(s) à démarrer librement.`
          : "Tarif unique actif (sans heures creuses).",
        tone: "neutral",
      };
    }
    if (hour >= 11 && hour <= 15) {
      return {
        badge: "Pic Solaire",
        text: deferrable.length
          ? `${deferrable.length} appareil(s) prêt(s) : idéal pour lancer un cycle sur surplus photovoltaïque.`
          : "Fenêtre solaire optimale (11h–15h) pour vos cycles énergivores.",
        tone: "solar",
      };
    }
    if (hour >= 22 || hour < 6) {
      return {
        badge: "Heures Creuses",
        text: deferrable.length
          ? `Tarif heures creuses actif : ${deferrable.length} appareil(s) éligible(s).`
          : "Plage Heures Creuses active : consommation optimisée.",
        tone: "offpeak",
      };
    }
    return {
      badge: "Éco-Conseil",
      text: deferrable.length
        ? `${deferrable.length} appareil(s) en attente : utilisez le départ différé vers 12h ou 22h30.`
        : "Planifiez vos cycles de lavage en heures creuses ou pic solaire.",
      tone: "neutral",
    };
  }

  render() {
    if (!this.shadowRoot) return;

    const modalKey = this._selectedUid
      ? `${this._selectedUid}:${this._modalTab}`
      : this._settingsOpen
        ? "settings"
        : this._scanOpen
          ? "scan"
          : null;
    const prevModalBody = this.shadowRoot.querySelector(".modal-body");
    const keepModalScroll = modalKey && modalKey === this._lastModalKey;
    const prevModalScroll = keepModalScroll && prevModalBody ? prevModalBody.scrollTop : 0;
    this._lastModalKey = modalKey;

    const kpis = this._data?.kpis || {
      total: 0,
      active: 0,
      total_power_w: 0,
      alerts: 0,
      brands_count: 0,
    };
    const filtered = this._getFilteredAppliances();
    const groups = this._groupAppliances(filtered);
    const lowConsumables = this._getLowConsumables();
    const solar = this._getSolarSuggestion();
    const categoriesPresent = this._data?.facets?.categories || Object.keys(CATEGORY_LABELS);
    const selectedApp = (this._data?.appliances || []).find((a) => a.uid === this._selectedUid) || null;

    this.shadowRoot.innerHTML = `
      <style>
        :host {
          display: block;
          min-height: 100vh;
          background: radial-gradient(circle at 12% 0%, rgba(56, 189, 248, 0.12), transparent 36%),
                      radial-gradient(circle at 88% 8%, rgba(168, 85, 247, 0.10), transparent 34%),
                      #0b1120;
          color: #f1f5f9;
          font-family: var(--paper-font-body1_-_font-family, "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif);
          box-sizing: border-box;
        }
        :host([data-theme="light"]) {
          background: radial-gradient(circle at 12% 0%, rgba(56, 189, 248, 0.14), transparent 36%),
                      radial-gradient(circle at 88% 8%, rgba(168, 85, 247, 0.10), transparent 34%),
                      #f1f5f9;
          color: #0f172a;
        }
        :host([data-theme="light"]) .title-block h1 {
          background: linear-gradient(135deg, #0f172a 0%, #2563eb 100%);
          -webkit-background-clip: text;
          -webkit-text-fill-color: transparent;
        }
        :host([data-theme="light"]) .subtitle,
        :host([data-theme="light"]) .kpi-label,
        :host([data-theme="light"]) .kpi-sub,
        :host([data-theme="light"]) .card-meta,
        :host([data-theme="light"]) .card-sub {
          color: #475569;
        }
        :host([data-theme="light"]) .kpi-card,
        :host([data-theme="light"]) .card,
        :host([data-theme="light"]) .appliance-card,
        :host([data-theme="light"]) .modal-card,
        :host([data-theme="light"]) .filter-bar,
        :host([data-theme="light"]) .group-section {
          background: rgba(255, 255, 255, 0.94);
          border-color: rgba(15, 23, 42, 0.10);
          color: #0f172a;
          box-shadow: 0 2px 12px rgba(15, 23, 42, 0.05);
        }
        :host([data-theme="light"]) .kpi-value,
        :host([data-theme="light"]) .card-title,
        :host([data-theme="light"]) .appliance-name {
          color: #0f172a;
        }
        :host([data-theme="light"]) .btn,
        :host([data-theme="light"]) select,
        :host([data-theme="light"]) input {
          background: #ffffff;
          color: #0f172a;
          border-color: rgba(15, 23, 42, 0.16);
        }
        :host([data-theme="light"]) .btn-primary {
          background: #2563eb;
          color: #ffffff;
          border-color: #2563eb;
        }
        * { box-sizing: border-box; }

        .container {
          max-width: 1480px;
          margin: 0 auto;
          padding: 20px 24px 48px;
        }

        /* Header */
        .header {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 16px;
          margin-bottom: 20px;
        }
        .title-block h1 {
          margin: 0;
          font-size: 1.65rem;
          font-weight: 700;
          letter-spacing: -0.02em;
          background: linear-gradient(135deg, #f8fafc 0%, #93c5fd 100%);
          -webkit-background-clip: text;
          -webkit-text-fill-color: transparent;
        }
        .subtitle {
          margin-top: 4px;
          font-size: 0.82rem;
          color: #94a3b8;
          display: flex;
          align-items: center;
          gap: 10px;
        }
        .live-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
          background: #34d399;
          box-shadow: 0 0 8px #34d399;
          display: inline-block;
        }

        .header-actions {
          display: flex;
          align-items: center;
          gap: 10px;
          flex-wrap: wrap;
        }

        .btn {
          display: inline-flex;
          align-items: center;
          gap: 7px;
          border: 1px solid rgba(148, 163, 184, 0.2);
          background: rgba(30, 41, 59, 0.72);
          color: #e2e8f0;
          padding: 8px 14px;
          border-radius: 10px;
          font-size: 0.84rem;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.18s ease;
          backdrop-filter: blur(10px);
        }
        .btn:hover {
          background: rgba(51, 65, 85, 0.9);
          border-color: rgba(148, 163, 184, 0.4);
          transform: translateY(-1px);
        }
        .btn-primary {
          background: linear-gradient(135deg, #0284c7, #2563eb);
          border-color: rgba(56, 189, 248, 0.45);
          color: #fff;
        }
        .btn-primary:hover {
          background: linear-gradient(135deg, #0369a1, #1d4ed8);
        }
        .btn-danger {
          background: rgba(239, 68, 68, 0.16);
          border-color: rgba(248, 113, 113, 0.35);
          color: #fca5a5;
        }
        .btn-danger:hover {
          background: rgba(239, 68, 68, 0.28);
        }
        .btn-sm {
          padding: 5px 10px;
          font-size: 0.78rem;
          border-radius: 8px;
        }
        .spin {
          animation: spin 1s linear infinite;
        }
        @keyframes spin {
          to { transform: rotate(360deg); }
        }

        /* KPIs */
        .kpi-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
          gap: 14px;
          margin-bottom: 18px;
        }
        .kpi-card {
          background: rgba(17, 24, 39, 0.72);
          border: 1px solid rgba(148, 163, 184, 0.14);
          border-radius: 14px;
          padding: 14px 16px;
          backdrop-filter: blur(12px);
          display: flex;
          flex-direction: column;
          gap: 4px;
        }
        .kpi-label {
          font-size: 0.76rem;
          text-transform: uppercase;
          letter-spacing: 0.05em;
          color: #94a3b8;
        }
        .kpi-value {
          font-size: 1.55rem;
          font-weight: 700;
          color: #f8fafc;
          display: flex;
          align-items: baseline;
          gap: 8px;
        }
        .kpi-sub {
          font-size: 0.76rem;
          color: #64748b;
        }

        /* Smart Features Bar */
        .smart-bar {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
          gap: 12px;
          margin-bottom: 18px;
        }
        .smart-card {
          background: rgba(30, 41, 59, 0.56);
          border: 1px solid rgba(148, 163, 184, 0.15);
          border-radius: 12px;
          padding: 12px 14px;
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          backdrop-filter: blur(10px);
        }
        .smart-card.warn {
          border-color: rgba(251, 191, 36, 0.35);
          background: rgba(120, 53, 15, 0.22);
        }
        .smart-card.solar {
          border-color: rgba(56, 189, 248, 0.32);
        }
        .smart-badge {
          font-size: 0.72rem;
          font-weight: 700;
          padding: 3px 8px;
          border-radius: 999px;
          background: rgba(56, 189, 248, 0.18);
          color: #7dd3fc;
          white-space: nowrap;
        }
        .smart-card.warn .smart-badge {
          background: rgba(251, 191, 36, 0.2);
          color: #fde68a;
        }
        .smart-text {
          font-size: 0.82rem;
          color: #cbd5e1;
          line-height: 1.35;
        }

        .maintenance-drawer {
          background: rgba(17, 24, 39, 0.85);
          border: 1px solid rgba(251, 191, 36, 0.32);
          border-radius: 12px;
          padding: 12px 16px;
          margin-bottom: 18px;
          display: grid;
          gap: 8px;
        }
        .maint-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          padding: 6px 0;
          border-bottom: 1px solid rgba(148, 163, 184, 0.1);
          font-size: 0.84rem;
        }
        .maint-row:last-child { border-bottom: none; }

        /* Controls Bar: View Switcher + Filters + Search */
        .controls-bar {
          display: flex;
          flex-wrap: wrap;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          margin-bottom: 14px;
          padding: 12px 14px;
          background: rgba(17, 24, 39, 0.68);
          border: 1px solid rgba(148, 163, 184, 0.14);
          border-radius: 14px;
          backdrop-filter: blur(12px);
        }

        .segmented {
          display: inline-flex;
          background: rgba(15, 23, 42, 0.85);
          border: 1px solid rgba(148, 163, 184, 0.16);
          border-radius: 10px;
          padding: 3px;
          gap: 3px;
        }
        .seg-btn {
          border: none;
          background: transparent;
          color: #94a3b8;
          padding: 7px 14px;
          border-radius: 8px;
          font-size: 0.83rem;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.15s ease;
        }
        .seg-btn.active {
          background: linear-gradient(135deg, #0284c7, #2563eb);
          color: #fff;
          box-shadow: 0 2px 10px rgba(37, 99, 235, 0.35);
        }

        .filter-pills {
          display: flex;
          align-items: center;
          gap: 6px;
          flex-wrap: wrap;
        }
        .pill {
          border: 1px solid rgba(148, 163, 184, 0.2);
          background: rgba(30, 41, 59, 0.55);
          color: #cbd5e1;
          padding: 6px 12px;
          border-radius: 999px;
          font-size: 0.8rem;
          font-weight: 600;
          cursor: pointer;
          transition: all 0.15s ease;
        }
        .pill.active {
          background: rgba(56, 189, 248, 0.22);
          border-color: #38bdf8;
          color: #e0f2fe;
        }

        .search-box {
          position: relative;
          min-width: 220px;
          flex: 1 1 240px;
          max-width: 340px;
        }
        .search-input {
          width: 100%;
          background: rgba(15, 23, 42, 0.85);
          border: 1px solid rgba(148, 163, 184, 0.2);
          color: #f8fafc;
          padding: 8px 12px 8px 34px;
          border-radius: 10px;
          font-size: 0.84rem;
          outline: none;
        }
        .search-input:focus {
          border-color: #38bdf8;
        }
        .search-icon {
          position: absolute;
          left: 11px;
          top: 50%;
          transform: translateY(-50%);
          color: #64748b;
          pointer-events: none;
          font-size: 0.85rem;
        }

        .cat-chips {
          display: flex;
          flex-wrap: wrap;
          gap: 7px;
          margin-bottom: 20px;
        }

        /* Group Sections & Appliance Grid */
        .group-section {
          margin-bottom: 26px;
        }
        .group-header {
          display: flex;
          align-items: center;
          justify-content: space-between;
          margin-bottom: 12px;
          padding-bottom: 6px;
          border-bottom: 1px solid rgba(148, 163, 184, 0.12);
        }
        .group-title {
          display: flex;
          align-items: center;
          gap: 10px;
          font-size: 1.05rem;
          font-weight: 700;
          color: #e2e8f0;
        }
        .group-dot {
          width: 10px;
          height: 10px;
          border-radius: 50%;
          background: #38bdf8;
        }
        .group-count {
          font-size: 0.78rem;
          color: #94a3b8;
          background: rgba(30, 41, 59, 0.8);
          padding: 2px 9px;
          border-radius: 999px;
        }

        .cards-grid {
          display: grid;
          grid-template-columns: repeat(auto-fill, minmax(305px, 1fr));
          gap: 16px;
        }

        .app-card {
          position: relative;
          background: linear-gradient(160deg, rgba(30, 41, 59, 0.78), rgba(17, 24, 39, 0.88));
          border: 1px solid rgba(148, 163, 184, 0.16);
          border-radius: 16px;
          padding: 16px;
          cursor: pointer;
          transition: transform 0.18s ease, border-color 0.18s ease, box-shadow 0.18s ease;
          backdrop-filter: blur(12px);
          display: flex;
          flex-direction: column;
          gap: 12px;
        }
        .app-card:hover {
          transform: translateY(-2px);
          border-color: rgba(56, 189, 248, 0.45);
          box-shadow: 0 12px 28px rgba(2, 6, 23, 0.55);
        }
        .app-card.offline {
          opacity: 0.68;
        }

        .card-top {
          display: flex;
          align-items: flex-start;
          justify-content: space-between;
          gap: 12px;
        }
        .card-ident {
          display: flex;
          align-items: center;
          gap: 12px;
          min-width: 0;
        }
        .cat-svg {
          width: 48px;
          height: 48px;
          flex-shrink: 0;
          color: #cbd5e1;
        }
        .card-title {
          font-size: 0.98rem;
          font-weight: 700;
          color: #f8fafc;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }
        .card-sub {
          font-size: 0.77rem;
          color: #94a3b8;
          margin-top: 2px;
          white-space: nowrap;
          overflow: hidden;
          text-overflow: ellipsis;
        }

        .badges-col {
          display: flex;
          flex-direction: column;
          align-items: flex-end;
          gap: 5px;
          flex-shrink: 0;
        }
        .brand-badge {
          font-size: 0.75rem;
          font-weight: 700;
          padding: 3px 8px;
          border-radius: 6px;
          color: #fff;
          letter-spacing: 0.02em;
        }
        .conn-pill {
          font-size: 0.75rem;
          font-weight: 700;
          padding: 2px 7px;
          border-radius: 999px;
          border: 1px solid rgba(148, 163, 184, 0.24);
          color: #cbd5e1;
          background: rgba(15, 23, 42, 0.65);
        }
        .conn-local { border-color: rgba(52, 211, 153, 0.45); color: #6ee7b7; }
        .conn-mqtt { border-color: rgba(56, 189, 248, 0.45); color: #7dd3fc; }
        .conn-ws { border-color: rgba(167, 139, 250, 0.45); color: #c4b5fd; }

        .state-row {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
        }
        .state-pill {
          display: inline-flex;
          align-items: center;
          gap: 6px;
          font-size: 0.8rem;
          font-weight: 600;
        }
        .state-dot {
          width: 8px;
          height: 8px;
          border-radius: 50%;
        }
        .state-dot.pulse {
          animation: pulse 1.6s infinite;
        }
        @keyframes pulse {
          0%, 100% { opacity: 1; transform: scale(1); }
          50% { opacity: 0.45; transform: scale(1.3); }
        }
        .countdown {
          font-variant-numeric: tabular-nums;
          font-size: 0.86rem;
          font-weight: 700;
          color: #e2e8f0;
        }

        .program-line {
          font-size: 0.81rem;
          color: #cbd5e1;
          min-height: 18px;
        }
        .progress-track {
          width: 100%;
          height: 6px;
          background: rgba(15, 23, 42, 0.8);
          border-radius: 999px;
          overflow: hidden;
        }
        .progress-fill {
          height: 100%;
          background: linear-gradient(90deg, #38bdf8, #818cf8);
          border-radius: 999px;
          transition: width 0.4s ease;
        }

        .card-footer {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 8px;
          margin-top: auto;
          padding-top: 6px;
          border-top: 1px solid rgba(148, 163, 184, 0.1);
        }
        .metrics-snippet {
          display: flex;
          align-items: center;
          gap: 10px;
          font-size: 0.77rem;
          color: #94a3b8;
          flex-wrap: wrap;
        }
        .warn-badge {
          background: rgba(251, 191, 36, 0.18);
          color: #fcd34d;
          border: 1px solid rgba(251, 191, 36, 0.45);
          padding: 3px 9px;
          border-radius: 999px;
          font-size: 0.75rem;
          font-weight: 700;
          cursor: pointer;
          transition: background 0.15s ease, transform 0.15s ease;
        }
        .warn-badge:hover {
          background: rgba(251, 191, 36, 0.32);
          transform: translateY(-1px);
        }
        .quick-actions {
          display: flex;
          gap: 6px;
        }

        /* Modal */
        .modal-backdrop {
          position: fixed;
          inset: 0;
          background: rgba(2, 6, 23, 0.75);
          backdrop-filter: blur(6px);
          display: flex;
          align-items: center;
          justify-content: center;
          z-index: 1000;
          padding: 16px;
        }
        .modal {
          width: 100%;
          max-width: 880px;
          max-height: 92vh;
          background: #111827;
          border: 1px solid rgba(148, 163, 184, 0.22);
          border-radius: 18px;
          display: flex;
          flex-direction: column;
          overflow: hidden;
          box-shadow: 0 24px 60px rgba(0, 0, 0, 0.65);
        }
        .modal-header {
          padding: 18px 20px;
          background: rgba(30, 41, 59, 0.65);
          border-bottom: 1px solid rgba(148, 163, 184, 0.15);
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
        }
        .modal-tabs {
          display: flex;
          gap: 4px;
          padding: 10px 20px 0;
          border-bottom: 1px solid rgba(148, 163, 184, 0.14);
          background: rgba(15, 23, 42, 0.5);
          overflow-x: auto;
        }
        .tab-btn {
          border: none;
          background: transparent;
          color: #94a3b8;
          padding: 10px 14px;
          font-size: 0.84rem;
          font-weight: 600;
          cursor: pointer;
          border-bottom: 2px solid transparent;
          white-space: nowrap;
        }
        .tab-btn.active {
          color: #38bdf8;
          border-bottom-color: #38bdf8;
        }
        .modal-body {
          padding: 20px;
          overflow-y: auto;
          display: grid;
          gap: 16px;
        }
        .panel-box {
          background: rgba(30, 41, 59, 0.48);
          border: 1px solid rgba(148, 163, 184, 0.14);
          border-radius: 12px;
          padding: 14px;
        }
        .panel-box h4 {
          margin: 0 0 10px;
          font-size: 0.88rem;
          color: #e2e8f0;
        }
        .mm-now-playing {
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          padding: 12px 14px;
          border-radius: 10px;
          background: linear-gradient(135deg, rgba(56, 189, 248, 0.12), rgba(99, 102, 241, 0.12));
          border: 1px solid rgba(56, 189, 248, 0.25);
        }
        .mm-vol-row {
          display: flex;
          align-items: center;
          gap: 10px;
          flex-wrap: wrap;
        }
        .mm-slider {
          flex: 1;
          min-width: 140px;
          accent-color: #38bdf8;
          cursor: pointer;
        }
        .mm-num-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
          gap: 10px;
        }
        .mm-num-item {
          background: rgba(15, 23, 42, 0.5);
          border: 1px solid rgba(148, 163, 184, 0.15);
          border-radius: 10px;
          padding: 10px 12px;
        }
        .mm-num-head {
          display: flex;
          justify-content: space-between;
          font-size: 0.78rem;
          color: #cbd5e1;
          margin-bottom: 6px;
        }
        .mm-dpad {
          display: flex;
          flex-wrap: wrap;
          gap: 10px;
        }
        .mm-dpad + .mm-dpad {
          margin-top: 10px;
          padding-top: 10px;
          border-top: 1px solid rgba(148, 163, 184, 0.14);
        }
        .mm-remote-btn {
          font-size: 1rem;
          font-weight: 700;
          padding: 11px 16px;
          min-width: 58px;
          min-height: 44px;
          letter-spacing: 0.01em;
        }
        .control-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
          gap: 12px;
        }
        .field label {
          display: block;
          font-size: 0.76rem;
          color: #94a3b8;
          margin-bottom: 5px;
        }
        .field select, .field input {
          width: 100%;
          background: #0f172a;
          border: 1px solid rgba(148, 163, 184, 0.24);
          color: #f8fafc;
          padding: 8px 10px;
          border-radius: 8px;
          font-size: 0.84rem;
        }
        .btn-row {
          display: flex;
          flex-wrap: wrap;
          gap: 8px;
        }
        .banner-warn {
          background: rgba(251, 191, 36, 0.14);
          border: 1px solid rgba(251, 191, 36, 0.38);
          color: #fde68a;
          padding: 10px 12px;
          border-radius: 10px;
          font-size: 0.82rem;
        }
        .banner-err {
          background: rgba(239, 68, 68, 0.14);
          border: 1px solid rgba(248, 113, 113, 0.35);
          color: #fecaca;
          padding: 12px 14px;
          border-radius: 12px;
          margin-bottom: 16px;
          font-size: 0.85rem;
        }

        .kv-grid {
          display: grid;
          grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
          gap: 10px;
        }
        .kv-item {
          background: rgba(15, 23, 42, 0.65);
          border: 1px solid rgba(148, 163, 184, 0.12);
          border-radius: 10px;
          padding: 10px 12px;
        }
        .kv-k { font-size: 0.72rem; color: #94a3b8; }
        .kv-v { font-size: 1rem; font-weight: 700; color: #f8fafc; margin-top: 2px; }

        .health-bar {
          height: 8px;
          border-radius: 999px;
          background: rgba(15, 23, 42, 0.9);
          overflow: hidden;
          margin-top: 6px;
        }
        .health-fill { height: 100%; border-radius: 999px; }

        .toast {
          position: fixed;
          bottom: 22px;
          right: 22px;
          z-index: 1200;
          padding: 11px 16px;
          border-radius: 10px;
          font-size: 0.84rem;
          font-weight: 600;
          background: #1e293b;
          border: 1px solid rgba(56, 189, 248, 0.45);
          color: #f8fafc;
          box-shadow: 0 10px 30px rgba(0, 0, 0, 0.5);
        }
        .toast.error { border-color: rgba(248, 113, 113, 0.6); color: #fecaca; }
        .toast.warning { border-color: rgba(251, 191, 36, 0.6); color: #fde68a; }

        .empty-state {
          text-align: center;
          padding: 48px 20px;
          color: #94a3b8;
          background: rgba(17, 24, 39, 0.55);
          border: 1px dashed rgba(148, 163, 184, 0.22);
          border-radius: 16px;
        }

        @media (max-width: 640px) {
          .container { padding: 14px; }
          .cards-grid { grid-template-columns: 1fr; }
        }
      </style>

      <div class="container">
        <div class="header">
          <div class="title-block">
            <h1>DomoLink Électroménager</h1>
            <div class="subtitle">
              <span class="live-dot"></span>
              <span>${kpis.brands_count || 0} marque(s) connectée(s)</span>
              ${this._lastUpdated ? `<span>• Mis à jour à ${this._lastUpdated.toLocaleTimeString("fr-FR")}</span>` : ""}
            </div>
          </div>
          <div class="header-actions">
            <button class="btn" id="btn-theme" title="Changer le thème du panneau (Auto / Clair / Sombre)">
              ${this._themePref === "light" ? "☀️ Clair" : this._themePref === "dark" ? "🌙 Sombre" : "🌓 Auto"}
            </button>
            <button class="btn" id="btn-scan" title="Scanner le réseau local et ajouter un hub">
              <span class="${this._scanning ? "spin" : ""}">🔍</span> Scanner
            </button>
            <button class="btn" id="btn-settings" title="Notifications, capteurs Solaire / Heures Creuses">
              ⚙️ Réglages
            </button>
            <button class="btn" id="btn-holiday" title="Activer le mode Vacances sur les réfrigérateurs compatibles">
              ✈️ Mode Vacances
            </button>
            <button class="btn btn-primary" id="btn-refresh">
              <span class="${this._loading ? "spin" : ""}">↻</span> Actualiser
            </button>
          </div>
        </div>

        ${this._error ? `<div class="banner-err">⚠️ ${esc(this._error)}</div>` : ""}

        <div class="kpi-grid">
          <div class="kpi-card">
            <span class="kpi-label">Appareils</span>
            <span class="kpi-value">${kpis.total} <span class="kpi-sub">connectés</span></span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Cycles actifs</span>
            <span class="kpi-value" style="color:#38bdf8">${kpis.active} <span class="kpi-sub">en cours</span></span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Puissance instantanée</span>
            <span class="kpi-value">${kpis.total_power_w} <span class="kpi-sub">W</span></span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Alertes &amp; Entretien</span>
            <span class="kpi-value" style="color:${kpis.alerts > 0 ? "#fbbf24" : "#34d399"}">${kpis.alerts}</span>
          </div>
        </div>

        <div class="smart-bar">
          <div class="smart-card ${lowConsumables.length > 0 ? "warn" : ""}">
            <div>
              <span class="smart-badge">${lowConsumables.length > 0 ? `${lowConsumables.length} Consommable(s) ≤ 25%` : "Entretien OK"}</span>
              <div class="smart-text" style="margin-top:5px">
                ${lowConsumables.length > 0
                  ? `${esc(lowConsumables[0].appliance.name)} : ${esc(lowConsumables[0].consumable.label)} (${lowConsumables[0].consumable.remaining_pct}%)`
                  : "Tous les filtres, sels et consommables sont à niveau."}
              </div>
            </div>
            ${lowConsumables.length > 0
              ? `<button class="btn btn-sm" id="btn-toggle-maint">${this._maintenanceExpanded ? "Masquer" : "Voir"}</button>`
              : ""}
          </div>

          <div class="smart-card ${solar.tone === "solar" ? "solar" : ""}">
            <div>
              <span class="smart-badge">⚡ ${esc(solar.badge)}</span>
              <div class="smart-text" style="margin-top:5px">${esc(solar.text)}</div>
            </div>
          </div>
        </div>

        ${this._maintenanceExpanded && lowConsumables.length > 0 ? `
          <div class="maintenance-drawer">
            ${lowConsumables.map(({ appliance, consumable }) => `
              <div class="maint-row">
                <div>
                  <strong>${esc(appliance.name)}</strong> — ${esc(consumable.label)}
                  <span style="color:#fbbf24;margin-left:6px;font-weight:700">${consumable.remaining_pct}%</span>
                </div>
                <div class="btn-row">
                  ${consumable.resettable
                    ? `<button class="btn btn-sm btn-reset-maint" data-uid="${esc(appliance.uid)}" data-key="${esc(consumable.key)}">Réinitialiser</button>`
                    : ""}
                  <button class="btn btn-sm btn-open-maint" data-uid="${esc(appliance.uid)}">Ouvrir</button>
                </div>
              </div>
            `).join("")}
          </div>
        ` : ""}

        <div class="controls-bar">
          <div class="segmented" role="tablist" aria-label="Mode de regroupement">
            <button class="seg-btn ${this._viewMode === "room" ? "active" : ""}" data-view="room">Par Pièce</button>
            <button class="seg-btn ${this._viewMode === "category" ? "active" : ""}" data-view="category">Par Catégorie</button>
            <button class="seg-btn ${this._viewMode === "brand" ? "active" : ""}" data-view="brand">Par Marque</button>
          </div>

          <div class="filter-pills">
            <button class="pill ${this._quickFilter === "all" ? "active" : ""}" data-qfilter="all">Tous</button>
            <button class="pill ${this._quickFilter === "appliances" ? "active" : ""}" data-qfilter="appliances">Électroménager</button>
            <button class="pill ${this._quickFilter === "multimedia" ? "active" : ""}" data-qfilter="multimedia">🎬 Multimédia</button>
            <button class="pill ${this._quickFilter === "active" ? "active" : ""}" data-qfilter="active">En cours</button>
            <button class="pill ${this._quickFilter === "alerts" ? "active" : ""}" data-qfilter="alerts">Alertes</button>
          </div>

          <div class="search-box">
            <span class="search-icon">🔍</span>
            <input
              type="search"
              id="search-input"
              class="search-input"
              placeholder="Nom, marque, modèle, pièce..."
              value="${esc(this._searchQuery)}"
            />
          </div>
        </div>

        <div class="cat-chips">
          <button class="pill ${this._categoryFilter === "all" ? "active" : ""}" data-cat="all">Toutes catégories</button>
          ${categoriesPresent.map((cat) => `
            <button class="pill ${this._categoryFilter === cat ? "active" : ""}" data-cat="${esc(cat)}">
              ${esc(CATEGORY_LABELS[cat] || cat)}
            </button>
          `).join("")}
        </div>

        ${groups.length === 0
          ? `<div class="empty-state">
              ${this._loading ? "Chargement des appareils DomoLink..." : "Aucun appareil ne correspond aux filtres sélectionnés."}
             </div>`
          : groups.map((grp) => `
              <section class="group-section">
                <div class="group-header">
                  <div class="group-title">
                    <span class="group-dot" style="background:${grp.accent || "#38bdf8"}"></span>
                    <span>${esc(grp.label)}</span>
                  </div>
                  <span class="group-count">${grp.items.length} appareil(s)</span>
                </div>
                <div class="cards-grid">
                  ${grp.items.map((app) => this._renderCard(app)).join("")}
                </div>
              </section>
            `).join("")}
      </div>

      ${selectedApp ? this._renderModal(selectedApp) : ""}
      ${this._scanOpen ? this._renderScanModal() : ""}
      ${this._settingsOpen ? this._renderSettingsModal() : ""}
      ${this._toast ? `<div class="toast ${esc(this._toast.type)}">${esc(this._toast.message)}</div>` : ""}
    `;

    this._bindEvents();

    if (prevModalScroll > 0) {
      const nextModalBody = this.shadowRoot.querySelector(".modal-body");
      if (nextModalBody) {
        nextModalBody.scrollTop = prevModalScroll;
        requestAnimationFrame(() => {
          const mb = this.shadowRoot?.querySelector(".modal-body");
          if (mb) mb.scrollTop = prevModalScroll;
        });
      }
    }
  }

  _isWinterMode(app) {
    const winterMap = (this._data && this._data.user_prefs && this._data.user_prefs.winter_devices) || {};
    return Boolean(app && winterMap[app.uid]);
  }

  _supportsWinterMode(app) {
    if (!app) return false;
    if (app.category === "refrigeration") return false;
    return app.category === "lawn_mower" || app.brand === "manual_power";
  }

  _effectiveStateInfo(app) {
    if (this._isWinterMode(app)) return STATE_META.winter;
    if (app && app.online === false && app.state !== "off") return STATE_META.offline;
    if (app && app.state === "off") return STATE_META.off;
    if (
      app &&
      app.is_on === false &&
      !ACTIVE_STATES.has(app.state) &&
      app.state !== "paused" &&
      app.state !== "error"
    ) {
      return STATE_META.off;
    }
    return STATE_META[app.state] || STATE_META.idle;
  }

  _renderCard(app) {
    const brandColor = BRAND_COLORS[app.brand] || "#38bdf8";
    const isWinter = this._isWinterMode(app);
    const stateInfo = this._effectiveStateInfo(app);
    const conn = CONNECTION_LABELS[app.connection_mode] || CONNECTION_LABELS.cloud_rest;
    const isRunningOrDelayed = !isWinter && app.online !== false && ACTIVE_STATES.has(app.state);
    const countdownSec = app.state === "delayed" ? app.delay_start_seconds : app.remaining_seconds;
    const alertMessages = [];
    if (!isWinter && app.alerts && app.alerts.length > 0) {
      app.alerts.forEach((al) => {
        alertMessages.push(al.message || al.code || "Alerte active");
      });
    }
    if (!isWinter && app.consumables && app.consumables.length > 0) {
      app.consumables
        .filter((c) => c.remaining_pct <= 25)
        .forEach((c) => {
          alertMessages.push(`${c.label} bas (${c.remaining_pct}%)`);
        });
    }
    const hasWarn = alertMessages.length > 0;
    const warnTooltip = alertMessages.join(" • ");

    const snippets = [];
    const zones = app.extra && Array.isArray(app.extra.zones) ? app.extra.zones : [];
    const hasVal = (v) => v !== null && v !== undefined;
    const coldZones = app.category === "refrigeration"
      ? zones.filter((z) => hasVal(z.current_temp) || hasVal(z.target_temp))
      : [];
    if (coldZones.length) {
      coldZones.forEach((z) => {
        const icon = z.name === "Congélateur" ? "❄️" : z.name === "Zone convertible" ? "🔄" : "🌡️";
        const value = hasVal(z.current_temp) ? z.current_temp : z.target_temp;
        snippets.push(`${icon} ${Number(value)}°C`);
      });
    } else if (app.current_temp !== null && app.current_temp !== undefined) {
      snippets.push(`🌡️ ${app.current_temp}°C`);
    } else if (app.target_temp !== null && app.target_temp !== undefined) {
      snippets.push(`🎯 ${app.target_temp}°C`);
    }
    if (app.extra?.air_quality?.aqi !== undefined) {
      snippets.push(`💨 AQI ${app.extra.air_quality.aqi}`);
    }
    const battery = app.extra?.battery_pct ?? app.extra?.battery;
    if (battery !== undefined && battery !== null) {
      snippets.push(`🔋 ${battery}%`);
    }
    if (MULTIMEDIA_CATEGORIES.has(app.category)) {
      if (app.extra?.is_volume_muted) {
        snippets.push("🔇 Muet");
      } else if (app.extra?.volume_pct !== undefined && app.extra?.volume_pct !== null) {
        snippets.push(`🔊 ${app.extra.volume_pct}%`);
      }
      if (app.extra?.audio_format) {
        snippets.push(`🎵 ${app.extra.audio_format}`);
      }
    }
    if (app.plug_power_w !== undefined && app.plug_power_w !== null) {
      snippets.push(`⚡ ${Math.round(Number(app.plug_power_w))} W`);
    } else if (app.power_w) {
      snippets.push(`⚡ ${app.power_w} W`);
    }
    if (app.plug_energy_kwh !== undefined && app.plug_energy_kwh !== null) {
      snippets.push(`🔋 ${Number(app.plug_energy_kwh).toLocaleString("fr-FR")} kWh`);
    }

    let quickBtnHtml = "";
    if (MULTIMEDIA_CATEGORIES.has(app.category)) {
      quickBtnHtml = `
        ${app.supports_power ? `<button class="btn btn-sm ${app.is_on ? "" : "btn-primary"} quick-cmd" data-uid="${esc(app.uid)}" data-cmd="${app.is_on ? "power_off" : "power_on"}">${app.is_on ? "Éteindre" : "Allumer"}</button>` : ""}
        ${app.is_on && app.extra?.volume_pct !== undefined ? `<button class="btn btn-sm quick-mute" data-uid="${esc(app.uid)}" data-muted="${app.extra?.is_volume_muted ? "false" : "true"}">${app.extra?.is_volume_muted ? "🔊" : "🔇"}</button>` : ""}
      `;
    } else if (app.category === "robot_vacuum") {
      if (ACTIVE_STATES.has(app.state)) {
        quickBtnHtml = `
          <button class="btn btn-sm quick-cmd" data-uid="${esc(app.uid)}" data-cmd="pause">Pause</button>
          <button class="btn btn-sm quick-cmd" data-uid="${esc(app.uid)}" data-cmd="dock_return">Base</button>
        `;
      } else {
        quickBtnHtml = `
          <button class="btn btn-sm btn-primary quick-cmd" data-uid="${esc(app.uid)}" data-cmd="start">Nettoyer</button>
          <button class="btn btn-sm quick-cmd" data-uid="${esc(app.uid)}" data-cmd="dock_return">Base</button>
        `;
      }
    } else if (app.supports_start_pause) {
      if (app.state === "running") {
        quickBtnHtml = `<button class="btn btn-sm quick-cmd" data-uid="${esc(app.uid)}" data-cmd="pause">Pause</button>`;
      } else if (app.remote_start_ready === false) {
        quickBtnHtml = `<span style="font-size:0.78rem;color:#94a3b8">Démarrage à distance désactivé</span>`;
      } else if (app.category !== "cooking") {
        quickBtnHtml = `<button class="btn btn-sm btn-primary quick-cmd" data-uid="${esc(app.uid)}" data-cmd="start">Démarrer</button>`;
      }
    } else if (app.supports_power && app.is_on === false && app.category !== "refrigeration") {
      quickBtnHtml = `<button class="btn btn-sm btn-primary quick-cmd" data-uid="${esc(app.uid)}" data-cmd="power_on">⏻ Allumer</button>`;
    }

    return `
      <article class="app-card ${app.online ? "" : "offline"}" data-uid="${esc(app.uid)}">
        <div class="card-top">
          <div class="card-ident">
            <div class="cat-svg">${getCategorySvg(app.category, brandColor)}</div>
            <div style="min-width:0">
              <div class="card-title" title="${esc(app.name)}">${esc(app.name)}</div>
              <div class="card-sub">${esc(app.room || "Non assigné")} • ${esc(app.model)}</div>
            </div>
          </div>
          <div class="badges-col">
            <span class="brand-badge" style="background:${brandColor}">${esc(app.brand_display || app.brand)}</span>
            <span class="conn-pill ${conn.cls}">${conn.label}</span>
          </div>
        </div>

        <div class="state-row">
          <span class="state-pill" style="color:${!app.online && app.extra?.rate_limited_until ? "#f59e0b" : stateInfo.color}">
            <span class="state-dot ${stateInfo.pulse ? "pulse" : ""}" style="background:${!app.online && app.extra?.rate_limited_until ? "#f59e0b" : stateInfo.color}"></span>
            ${!app.online && app.extra?.rate_limited_until
              ? `⏳ Pause quota API — reprise à ${esc(app.extra.rate_limited_until)}`
              : esc(stateInfo.label)}
          </span>
          ${isRunningOrDelayed && countdownSec !== null && countdownSec !== undefined
            ? `<span class="countdown">⏱ ${formatDuration(countdownSec)}</span>`
            : ""}
        </div>

        ${(() => {
          const hasProg = Boolean(app.program_name);
          const pPhase = phaseLabel(app.program_phase);
          if (isWinter || (!hasProg && !pPhase)) return "";
          if (!hasProg && (app.category === "refrigeration" || app.category === "lawn_mower" || app.category === "robot_vacuum" || app.state === "off" || app.online === false)) {
            return "";
          }
          return `
        <div class="program-line">
          ${hasProg ? `<strong>${esc(programLabel(app.program_name))}</strong>` : ""}
          ${pPhase ? `${hasProg ? " — " : ""}<span style="color:#94a3b8">${esc(pPhase)}</span>` : ""}
        </div>
        `;
        })()}

        ${isRunningOrDelayed ? `
          <div class="progress-track">
            <div class="progress-fill" style="width:${Math.max(4, Math.min(100, app.progress_pct ?? 50))}%"></div>
          </div>
        ` : ""}

        <div class="card-footer">
          <div class="metrics-snippet">
            ${snippets.map((s) => `<span>${esc(s)}</span>`).join("")}
            ${hasWarn ? `<button type="button" class="warn-badge btn-open-alerts" data-uid="${esc(app.uid)}" title="${esc(warnTooltip)}">⚠️ Attention${app.alerts?.length ? ` (${app.alerts.length})` : ""}</button>` : ""}
          </div>
          <div class="quick-actions">${quickBtnHtml}</div>
        </div>
      </article>
    `;
  }

  _renderScanModal() {
    const newCount = this._scanResults.filter((d) => !d.already_configured).length;
    return `
      <div class="modal-backdrop" id="scan-backdrop">
        <div class="modal" role="dialog" aria-modal="true" style="max-width:640px">
          <div class="modal-header">
            <div class="modal-title-wrap">
              <div class="modal-title">🔍 Scan réseau &amp; Ajouter un hub</div>
              <div class="modal-sub">Autodécouverte locale mDNS / UDP (Électroménager &amp; Multimédia)</div>
            </div>
            <button class="close-btn" id="scan-close" aria-label="Fermer">✕</button>
          </div>

          <div class="modal-body">
            ${this._scanError ? `<div class="banner-err">⚠️ ${esc(this._scanError)}</div>` : ""}
            <div class="panel-box">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;gap:8px;flex-wrap:wrap">
                <h4 style="margin:0">Appareils détectés (${this._scanResults.length}${newCount > 0 ? ` • ${newCount} nouveau(x)` : ""})</h4>
                <div style="display:flex;gap:8px">
                  <button class="btn" id="btn-rescan" ${this._scanning ? "disabled" : ""}>
                    <span class="${this._scanning ? "spin" : ""}">↻</span> Relancer le scan
                  </button>
                  <button class="btn btn-primary" id="btn-add-hub">➕ Ajouter un hub</button>
                </div>
              </div>

              ${this._scanning
                ? `<div style="padding:18px;text-align:center;color:#94a3b8">⏳ Scan du réseau local en cours (mDNS / UDP)…</div>`
                : this._scanResults.length === 0
                  ? `<div style="padding:14px;color:#94a3b8;font-size:0.88rem">Aucun nouvel appareil local détecté automatiquement. Cliquez sur <strong>➕ Ajouter un hub</strong> pour configurer une marque (cloud ou IP locale).</div>`
                  : `<div style="display:grid;gap:10px">
                      ${this._scanResults.map((d) => `
                        <div style="display:flex;justify-content:space-between;align-items:center;padding:10px 12px;border-radius:10px;background:rgba(15,23,42,0.55);border:1px solid rgba(148,163,184,0.16);gap:10px">
                          <div>
                            <div style="font-weight:600;color:#f8fafc">${esc(d.name)}</div>
                            <div style="font-size:0.8rem;color:#94a3b8">${esc(d.brand_name)} • ${esc(d.host)}:${esc(d.port)}</div>
                          </div>
                          ${d.already_configured
                            ? `<span style="font-size:0.75rem;padding:4px 8px;border-radius:999px;background:rgba(52,211,153,0.15);color:#34d399">Déjà configuré</span>`
                            : `<button class="btn btn-primary btn-scan-configure"
                                  data-brand="${esc(d.brand)}"
                                  data-host="${esc(d.host)}"
                                  data-port="${esc(d.port)}"
                                  data-name="${esc(d.name)}"
                                  ${this._installingKey === `${d.brand}:${d.host}` ? "disabled" : ""}>
                                  ${this._installingKey === `${d.brand}:${d.host}` ? "Installation…" : "Installer"}
                               </button>`}
                        </div>
                      `).join("")}
                    </div>`}
            </div>
          </div>
        </div>
      </div>
    `;
  }

  _renderSettingsModal() {
    const prefs = this._data?.user_prefs || {};
    const notif = prefs.notifications || {};
    const eco = prefs.eco_sensors || {};
    const helpers = this._data?.ha_helpers || {};
    const notifyServices = helpers.notify_services || [];
    const ecoCandidates = helpers.eco_candidates || [];
    const powerSensors = helpers.power_sensors || [];
    const solarOpts = [...ecoCandidates, ...powerSensors].filter(
      (item, idx, arr) => arr.findIndex((x) => x.entity_id === item.entity_id) === idx
    );

    return `
      <div class="modal-backdrop" id="settings-backdrop">
        <div class="modal" role="dialog" aria-modal="true" style="max-width:640px">
          <div class="modal-header">
            <div>
              <div class="card-title" style="font-size:1.1rem">⚙️ Réglages DomoLink Électroménager</div>
              <div class="card-sub">Notifications automatiques &amp; Capteurs Solaire / Heures Creuses</div>
            </div>
            <button class="btn btn-sm" id="settings-close" aria-label="Fermer">✕</button>
          </div>
          <div class="modal-body">
            <div class="panel-box">
              <h4>🔔 Notifications automatiques (fin de cycle &amp; alertes)</h4>
              <div class="control-grid">
                <div class="field">
                  <label>Activer les notifications</label>
                  <select id="pref-notif-enabled">
                    <option value="true" ${notif.enabled ? "selected" : ""}>Activées</option>
                    <option value="false" ${!notif.enabled ? "selected" : ""}>Désactivées</option>
                  </select>
                </div>
                <div class="field">
                  <label>Service de notification HA</label>
                  <input id="pref-notif-service" list="dl-notify-list" placeholder="notify.mobile_app_..." value="${esc(notif.service || "")}" />
                  <datalist id="dl-notify-list">
                    ${notifyServices.map((s) => `<option value="${esc(s)}"></option>`).join("")}
                  </datalist>
                </div>
                <div class="field">
                  <label>Fin de cycle</label>
                  <select id="pref-notif-finished">
                    <option value="true" ${notif.on_finished !== false ? "selected" : ""}>Oui</option>
                    <option value="false" ${notif.on_finished === false ? "selected" : ""}>Non</option>
                  </select>
                </div>
                <div class="field">
                  <label>Alertes critiques (porte, sel, filtre…)</label>
                  <select id="pref-notif-alert">
                    <option value="true" ${notif.on_alert !== false ? "selected" : ""}>Oui</option>
                    <option value="false" ${notif.on_alert === false ? "selected" : ""}>Non</option>
                  </select>
                </div>
              </div>
            </div>

            <div class="panel-box">
              <h4>☀️ Éco-Conseil connecté (Solaire &amp; Heures Creuses / Tempo)</h4>
              <div class="control-grid">
                <div class="field">
                  <label>Capteur surplus / production solaire (W)</label>
                  <input id="pref-eco-solar" list="dl-solar-list" placeholder="sensor.surplus_solaire" value="${esc(eco.solar_entity || "")}" />
                  <datalist id="dl-solar-list">
                    ${solarOpts.map((s) => `<option value="${esc(s.entity_id)}">${esc(s.name)}</option>`).join("")}
                  </datalist>
                </div>
                <div class="field">
                  <label>Capteur tarif / Tempo / Heures Creuses</label>
                  <input id="pref-eco-tariff" list="dl-tariff-list" placeholder="sensor.domolink_edf_tarif" value="${esc(eco.tariff_entity || "")}" />
                  <datalist id="dl-tariff-list">
                    ${ecoCandidates.map((s) => `<option value="${esc(s.entity_id)}">${esc(s.name)}</option>`).join("")}
                  </datalist>
                </div>
                <div class="field">
                  <label>Option tarifaire (Heures Creuses)</label>
                  <select id="pref-eco-no-offpeak">
                    <option value="false" ${!eco.no_offpeak ? "selected" : ""}>Avec Heures Creuses / Tempo</option>
                    <option value="true" ${eco.no_offpeak ? "selected" : ""}>Pas d'heures creuses (tarif de base)</option>
                  </select>
                </div>
              </div>
            </div>

            ${(() => {
              const allPlugLinks = this._data?.user_prefs?.plug_links || {};
              const activeUids = new Set((this._data?.appliances || []).map((a) => a.uid));
              const orphanUids = Object.keys(allPlugLinks).filter((uid) => !activeUids.has(uid));
              if (orphanUids.length === 0) return "";
              return `
            <div class="panel-box">
              <h4>🧹 Nettoyage des associations de prises</h4>
              <div style="font-size:0.84rem;color:#94a3b8;margin-bottom:10px">
                ${orphanUids.length} ancienne${orphanUids.length > 1 ? "s" : ""} association${orphanUids.length > 1 ? "s" : ""} de prise correspond${orphanUids.length > 1 ? "ent" : ""} à des appareils qui n'existent plus dans DomoLink.
              </div>
              <button class="btn btn-sm" id="btn-clean-orphan-plugs">🧹 Oublier les anciens appareils (${orphanUids.length})</button>
            </div>
              `;
            })()}

            <div class="btn-row" style="justify-content:flex-end">
              <button class="btn" id="settings-cancel">Fermer</button>
              <button class="btn btn-primary" id="settings-save">💾 Enregistrer</button>
            </div>
          </div>
        </div>
      </div>
    `;
  }

  _renderModal(app) {
    const brandColor = BRAND_COLORS[app.brand] || "#38bdf8";
    const conn = CONNECTION_LABELS[app.connection_mode] || CONNECTION_LABELS.cloud_rest;
    const isWinter = this._isWinterMode(app);
    const stateInfo = this._effectiveStateInfo(app);

    return `
      <div class="modal-backdrop" id="modal-backdrop">
        <div class="modal" role="dialog" aria-modal="true">
          <div class="modal-header">
            <div class="card-ident">
              <div class="cat-svg">${getCategorySvg(app.category, brandColor)}</div>
              <div>
                <div class="card-title" style="font-size:1.15rem">${esc(app.name)}</div>
                <div class="card-sub">
                  ${esc(app.brand_display)} • ${esc(app.model)} • ${esc(app.room || "Non assigné")}
                  <span class="conn-pill ${conn.cls}" style="margin-left:6px">${conn.label}</span>
                  <span style="color:${stateInfo.color};margin-left:8px;font-weight:600">● ${esc(stateInfo.label)}</span>
                </div>
              </div>
            </div>
            <div style="display:flex;gap:8px;align-items:center">
              ${
                isWinter || this._supportsWinterMode(app)
                  ? `<button class="btn btn-sm ${isWinter ? "btn-primary" : ""}" id="modal-toggle-winter" data-uid="${esc(app.uid)}" title="Mettre l'appareil en hivernage (affiche En hivernage sans alerte ni erreur)">${isWinter ? "❄️ Hivernage actif" : "❄️ Mode hiver"}</button>`
                  : ""
              }
              <button class="btn btn-sm" id="modal-copy-diag" title="Copier le diagnostic JSON anonymisé pour le support">📋 Diagnostic</button>
              <button class="btn btn-sm" id="modal-close" aria-label="Fermer">✕</button>
            </div>
          </div>

          ${(() => {
            const hasConsumables = (app.consumables || []).length > 0;
            const isMultimedia = MULTIMEDIA_CATEGORIES.has(app.category);
            const activeTab = !hasConsumables && this._modalTab === "consumables" ? "control" : this._modalTab;
            return `
          <div class="modal-tabs">
            <button class="tab-btn ${activeTab === "control" ? "active" : ""}" data-tab="control">${isMultimedia ? "Télécommande &amp; Sources" : "Pilotage &amp; Programmes"}</button>
            <button class="tab-btn ${activeTab === "telemetry" ? "active" : ""}" data-tab="telemetry">État &amp; Télémétrie</button>
            ${hasConsumables ? `<button class="tab-btn ${activeTab === "consumables" ? "active" : ""}" data-tab="consumables">Consommables &amp; Entretien</button>` : ""}
            <button class="tab-btn ${activeTab === "energy" ? "active" : ""}" data-tab="energy">Énergie &amp; Alertes</button>
          </div>

          <div class="modal-body">
            ${activeTab === "control" ? this._renderModalControl(app) : ""}
            ${activeTab === "telemetry" ? this._renderModalTelemetry(app) : ""}
            ${activeTab === "consumables" ? this._renderModalConsumables(app) : ""}
            ${activeTab === "energy" ? this._renderModalEnergy(app) : ""}
          </div>
            `;
          })()}
        </div>
      </div>
    `;
  }

  _renderModalControl(app) {
    const programs = app.supported_programs || [];
    const options = app.supported_options || {};
    const remoteDisabled = app.remote_start_ready === false;
    const isMultimedia = MULTIMEDIA_CATEGORIES.has(app.category);
    const extra = app.extra || {};
    const volPct = extra.volume_pct ?? (extra.volume_level !== undefined && extra.volume_level !== null ? Math.round(Number(extra.volume_level) * 100) : null);
    const isMuted = Boolean(extra.is_volume_muted);
    const numericControls = extra.numeric_controls || {};
    const presets = Array.isArray(extra.presets) ? extra.presets : [];
    const remoteKeys = Array.isArray(extra.remote_keys) ? extra.remote_keys : [];

    const isRefrig = app.category === "refrigeration";
    const coldZonesCtrl = isRefrig && Array.isArray(extra.zones) ? extra.zones : [];
    const coldHealth = isRefrig && extra.cold_health && Array.isArray(extra.cold_health.zones)
      ? extra.cold_health
      : null;

    return `
      ${remoteDisabled ? `
        <div class="banner-warn">
          ⚠️ <strong>Démarrage à distance désactivé</strong> sur l'appareil (Remote Start non armé).
          Activez le contrôle à distance sur le bandeau de l'appareil pour lancer un cycle.
        </div>
      ` : ""}

      ${coldHealth ? `
        <div class="panel-box">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px;flex-wrap:wrap">
            <h4 style="margin:0">❄️ Surveillance Froid &amp; Courbes (2h / 7j)</h4>
            <span style="font-size:0.76rem;font-weight:700;padding:3px 9px;border-radius:999px;background:${coldHealth.status === "critical" ? "rgba(239,68,68,0.2);color:#fca5a5" : coldHealth.status === "warning" ? "rgba(251,191,36,0.2);color:#fde68a" : "rgba(52,211,153,0.18);color:#6ee7b7"}">
              ${coldHealth.status === "critical" ? "🚨 Anomalie rapide" : coldHealth.status === "warning" ? "⚠️ Dérive détectée" : "✅ Froid stable"}
            </span>
          </div>
          <div class="kv-grid">
            ${coldHealth.zones.map((z) => {
              const color = z.status === "critical" ? "#f87171" : z.status === "warning" ? "#fbbf24" : "#38bdf8";
              const d2 = z.delta_2h !== null && z.delta_2h !== undefined ? `${z.delta_2h > 0 ? "+" : ""}${z.delta_2h}°C / 2h` : "— / 2h";
              const d7 = z.delta_long !== null && z.delta_long !== undefined ? `${z.delta_long > 0 ? "+" : ""}${z.delta_long}°C / 7j` : `Moy. 24h : ${z.avg_24h}°C`;
              return `
                <div class="kv-item">
                  <div class="kv-k">${esc(z.name)}</div>
                  <div class="kv-v">${esc(z.current)}°C ${z.target !== null && z.target !== undefined ? `<span style="font-size:0.75rem;color:#94a3b8">(cible ${esc(z.target)}°C)</span>` : ""}</div>
                  <div style="font-size:0.72rem;color:#94a3b8;margin-top:3px">${esc(d2)} • ${esc(d7)}</div>
                  ${renderTempSparkline(z.sparkline, color)}
                </div>
              `;
            }).join("")}
          </div>
        </div>
      ` : coldZonesCtrl.length > 0 ? `
        <div class="panel-box">
          <h4>Températures des compartiments</h4>
          <div class="kv-grid">
            ${coldZonesCtrl.map((z) => {
              const cur = z.current_temp ?? z.current ?? z.temp;
              const tgt = z.target_temp ?? z.target;
              const zName = z.name || z.label || (z.zone !== undefined ? `Zone ${Number(z.zone) + 1}` : "Zone");
              return `
                <div class="kv-item">
                  <div class="kv-k">${esc(zName)}</div>
                  <div class="kv-v">${cur !== undefined && cur !== null ? `${esc(cur)}°C` : "—"} ${tgt !== undefined && tgt !== null ? `<span style="font-size:0.75rem;color:#94a3b8">(cible ${esc(tgt)}°C)</span>` : ""}</div>
                </div>
              `;
            }).join("")}
          </div>
        </div>
      ` : ""}

      ${isMultimedia && (extra.media_title || extra.media_artist || extra.audio_format || extra.video_format) ? `
        <div class="mm-now-playing">
          <div>
            <div style="font-weight:700;color:#f8fafc;font-size:0.95rem">🎵 ${esc(extra.media_title || app.program_name || "Lecture en cours")}</div>
            <div style="font-size:0.8rem;color:#94a3b8">
              ${[extra.media_artist, extra.media_album].filter(Boolean).map(esc).join(" • ") || "Flux multimédia actif"}
            </div>
          </div>
          <div style="text-align:right;font-size:0.76rem;color:#38bdf8">
            ${extra.audio_format ? `<div>🔊 ${esc(extra.audio_format)}</div>` : ""}
            ${extra.video_format ? `<div>📺 ${esc(extra.video_format)}</div>` : ""}
          </div>
        </div>
      ` : ""}

      ${isMultimedia && volPct !== null ? `
        <div class="panel-box">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin-bottom:10px;flex-wrap:wrap">
            <h4 style="margin:0">Volume &amp; Audio (${isMuted ? "Muet" : `${volPct}%`}${app.volume_cap ? ` • 🔒 Plafond ${app.volume_cap}%` : ""})</h4>
            <div style="display:flex;align-items:center;gap:6px;font-size:0.78rem;color:#94a3b8">
              <label for="ctrl-vol-cap">🔒 Plafond max :</label>
              <select id="ctrl-vol-cap" style="background:#0f172a;border:1px solid rgba(148,163,184,0.28);color:#f8fafc;border-radius:6px;padding:3px 6px;font-size:0.78rem">
                <option value="100" ${!app.volume_cap || app.volume_cap >= 100 ? "selected" : ""}>100 % (Illimité)</option>
                ${[80, 70, 60, 50, 40, 30, 20].map((c) => `<option value="${c}" ${Number(app.volume_cap) === c ? "selected" : ""}>${c} %</option>`).join("")}
              </select>
            </div>
          </div>
          <div class="mm-vol-row">
            <button class="btn modal-cmd-mute" data-muted="${isMuted ? "false" : "true"}">
              ${isMuted ? "🔇 Réactiver le son" : "🔊 Couper le son"}
            </button>
            <button class="btn modal-cmd" data-cmd="volume_down" title="Baisser">➖</button>
            <input type="range" id="ctrl-volume" class="mm-slider" min="0" max="${app.volume_cap ? Number(app.volume_cap) : 100}" value="${Math.min(volPct, app.volume_cap ? Number(app.volume_cap) : 100)}" />
            <span id="ctrl-volume-val" style="min-width:42px;text-align:right;font-weight:600;color:#f8fafc">${volPct}%</span>
            <button class="btn modal-cmd" data-cmd="volume_up" title="Monter">➕</button>
          </div>
        </div>
      ` : ""}

      <div class="panel-box">
        <h4>${isMultimedia ? "Alimentation & Lecture" : "Actions principales"}</h4>
        <div class="btn-row">
          ${app.supports_power && !(isRefrig && app.is_on) ? `
            <button class="btn ${app.is_on ? "" : "btn-primary"} modal-cmd" data-cmd="${app.is_on ? "power_off" : "power_on"}">
              ⏻ ${app.is_on ? "Éteindre" : "Allumer"}
            </button>
          ` : ""}
          ${isMultimedia ? `<button class="btn modal-cmd" data-cmd="previous_track" title="Piste précédente">⏮</button>` : ""}
          ${app.supports_start_pause ? `
            <button class="btn ${isMultimedia ? "" : "btn-primary"} modal-cmd" data-cmd="start" ${remoteDisabled ? 'title="Démarrage à distance non armé"' : ""}>▶ ${isMultimedia ? "Lecture" : "Démarrer"}</button>
            <button class="btn modal-cmd" data-cmd="pause">⏸ Pause</button>
          ` : ""}
          ${app.supports_stop ? `<button class="btn btn-danger modal-cmd" data-cmd="stop">⏹ ${isMultimedia ? "Stop" : "Arrêter"}</button>` : ""}
          ${isMultimedia ? `<button class="btn modal-cmd" data-cmd="next_track" title="Piste suivante">⏭</button>` : ""}
          ${isMultimedia && extra.shuffle !== undefined ? `
            <button class="btn modal-cmd-shuffle" data-shuffle="${extra.shuffle ? "false" : "true"}">
              🔀 Aléatoire : ${extra.shuffle ? "Actif" : "Inactif"}
            </button>
          ` : ""}
          ${isMultimedia && extra.repeat !== undefined ? `
            <button class="btn modal-cmd-repeat" data-repeat="${extra.repeat === "all" ? "off" : "all"}">
              🔁 Répéter : ${esc(extra.repeat)}
            </button>
          ` : ""}
          ${app.child_lock !== null && app.child_lock !== undefined ? (
            extra.child_lock_readonly
              ? `<span style="display:inline-flex;align-items:center;padding:6px 12px;border-radius:8px;background:rgba(148,163,184,0.12);color:#cbd5e1;font-size:0.84rem">🔒 Sécurité enfant : ${app.child_lock ? "Active" : "Inactive"}</span>`
              : `<button class="btn modal-cmd-lock" data-lock="${app.child_lock ? "false" : "true"}">🔒 Sécurité enfant : ${app.child_lock ? "Active" : "Inactive"}</button>`
          ) : ""}
        </div>
      </div>

      ${isMultimedia && presets.length > 0 ? `
        <div class="panel-box">
          <h4>Favoris &amp; Préselections</h4>
          <div class="btn-row">
            ${presets.map((p) => {
              const id = typeof p === "object" ? (p.id ?? p.index ?? p.name) : p;
              const label = typeof p === "object" ? (p.name || `Preset ${id}`) : `Preset ${p}`;
              return `<button class="btn modal-cmd-preset" data-preset="${esc(id)}">⭐ ${esc(label)}</button>`;
            }).join("")}
          </div>
        </div>
      ` : ""}

      ${(isMultimedia || isRefrig) && Object.keys(numericControls).length > 0 ? `
        <div class="panel-box">
          <h4>${isRefrig ? "Réglages Températures & Zones" : "Réglages Audio, EQ & Zones"}</h4>
          <div class="mm-num-grid">
            ${Object.entries(numericControls).map(([k, meta]) => `
              <div class="mm-num-item">
                <div class="mm-num-head">
                  <span>${esc(meta.label || k)}</span>
                  <strong class="mm-num-val" data-num-val="${esc(k)}">${esc(meta.value ?? 0)}${esc(meta.unit ? ` ${meta.unit}` : "")}</strong>
                </div>
                <input type="range" class="mm-slider ctrl-numeric"
                  data-num-key="${esc(k)}"
                  data-num-unit="${esc(meta.unit || "")}"
                  min="${esc(meta.min ?? -10)}"
                  max="${esc(meta.max ?? 10)}"
                  step="${esc(meta.step ?? 1)}"
                  value="${esc(meta.value ?? 0)}" />
              </div>
            `).join("")}
          </div>
        </div>
      ` : ""}

      ${isMultimedia && remoteKeys.length > 0 ? (() => {
        const primaryOrder = ["vol_up", "volume_up", "vol_down", "volume_down", "ch_up", "channel_up", "ch_down", "channel_down", "mute", "play_pause"];
        const navOrder = ["up", "down", "left", "right", "select", "enter", "ok", "back"];
        const navSet = new Set(navOrder);
        const primaryKeys = [
          ...primaryOrder.filter((k) => remoteKeys.includes(k)),
          ...remoteKeys.filter((k) => !primaryOrder.includes(k) && !navSet.has(k)),
        ];
        const navKeys = navOrder.filter((k) => remoteKeys.includes(k));
        return `
        <div class="panel-box">
          <h4>Télécommande &amp; Navigation OSD</h4>
          ${primaryKeys.length > 0 ? `
          <div class="mm-dpad">
            ${primaryKeys.map((k) => `
              <button class="btn mm-remote-btn modal-cmd-key" data-key="${esc(k)}">${esc(REMOTE_KEY_LABELS[k] || k)}</button>
            `).join("")}
          </div>` : ""}
          ${navKeys.length > 0 ? `
          <div class="mm-dpad">
            ${navKeys.map((k) => `
              <button class="btn mm-remote-btn modal-cmd-key" data-key="${esc(k)}">${esc(REMOTE_KEY_LABELS[k] || k)}</button>
            `).join("")}
          </div>` : ""}
        </div>`;
      })() : ""}

      ${app.category === "robot_vacuum" ? `
        <div class="panel-box">
          <h4>Commandes Station &amp; Robot</h4>
          <div class="btn-row">
            <button class="btn modal-cmd" data-cmd="dock_return">🏠 Retour base</button>
            <button class="btn modal-cmd" data-cmd="dock_empty">🗑️ Vider le bac</button>
            <button class="btn modal-cmd" data-cmd="dock_wash_mop">🧼 Laver serpillères</button>
            <button class="btn modal-cmd" data-cmd="dock_dry_mop">💨 Sécher serpillères</button>
          </div>
        </div>
      ` : ""}

      ${(() => {
        const showPrograms = programs.length > 0 && !(app.category === "robot_vacuum" && (options.suction || options.suction_level));
        const showTemp = app.min_temp !== null && app.max_temp !== null && !(isRefrig && Object.keys(numericControls).length > 0);
        const showDelay = Boolean(app.supports_delay_start);
        const validOptions = Object.entries(options).filter(([, optVals]) => Array.isArray(optVals) && optVals.length > 0);
        if (!showPrograms && !showTemp && !showDelay && validOptions.length === 0) return "";
        return `
      <div class="panel-box">
        <h4>${isMultimedia ? "Source & Modes" : "Programme & Paramètres"}</h4>
        <div class="control-grid">
          ${showPrograms ? `
            <div class="field">
              <label>${isMultimedia ? "Source / Entrée" : "Programme"}</label>
              <select id="ctrl-program">
                ${!programs.includes(app.program_name) ? `<option value="" selected disabled>—</option>` : ""}
                ${programs.map((p) => `<option value="${esc(p)}" ${p === app.program_name ? "selected" : ""}>${esc(p)}</option>`).join("")}
              </select>
            </div>
          ` : ""}

          ${showTemp ? `
            <div class="field">
              <label>Température cible (${app.min_temp}°C – ${app.max_temp}°C)</label>
              <input type="number" id="ctrl-temp" min="${app.min_temp}" max="${app.max_temp}" value="${app.target_temp ?? app.min_temp}" />
            </div>
          ` : ""}

          ${showDelay ? `
            <div class="field">
              <label>Départ différé (minutes)</label>
              <input type="number" id="ctrl-delay" min="0" max="1440" step="15" value="${Math.round((app.delay_start_seconds || 0) / 60)}" />
            </div>
          ` : ""}

          ${validOptions.map(([optKey, optVals]) => {
            const rawCurrent = optKey === "spin_speed"
              ? app.spin_speed
              : optKey === "dryness_level"
                ? app.dryness_level
                : app.extra?.[optKey];
            const normCur = rawCurrent === null || rawCurrent === undefined
              ? ""
              : typeof rawCurrent === "boolean"
                ? (optVals.some((v) => String(v).toLowerCase() === "true") ? (rawCurrent ? "true" : "false") : (rawCurrent ? "on" : "off"))
                : String(rawCurrent);
            const hasMatch = normCur !== "" && optVals.some((v) => String(v).toLowerCase() === normCur.toLowerCase());
            return `
            <div class="field">
              <label>${esc(OPTION_LABELS_FR[optKey] || optKey)}</label>
              <select class="ctrl-option" data-opt="${esc(optKey)}">
                ${!hasMatch ? `<option value="" selected disabled>—</option>` : ""}
                ${(optVals || []).map((v) => `<option value="${esc(v)}" ${hasMatch && normCur.toLowerCase() === String(v).toLowerCase() ? "selected" : ""}>${esc(formatOptionLabel(v))}</option>`).join("")}
              </select>
            </div>
          `;
          }).join("")}
        </div>
        ${(showPrograms || showTemp || showDelay) ? `
        <div class="btn-row" style="margin-top:12px">
          ${showPrograms ? `<button class="btn btn-primary" id="btn-apply-program">${isMultimedia ? "Changer de source" : "Appliquer programme"}</button>` : ""}
          ${showTemp ? `<button class="btn" id="btn-apply-temp">Régler température</button>` : ""}
          ${showDelay ? `<button class="btn" id="btn-apply-delay">Régler départ différé</button>` : ""}
        </div>
        ` : ""}
      </div>
        `;
      })()}
    `;
  }

  _renderModalTelemetry(app) {
    const extra = app.extra || {};
    const zones = extra.zones || extra.temperature_zones;
    const aq = extra.air_quality;
    const rooms = extra.rooms;
    const cc = extra.cooking_center;
    const suctionVal = extra.suction || extra.suction_level || extra.suction_mode || extra.suction_speed;
    const dockInfo = extra.dock;

    const isMultimedia = MULTIMEDIA_CATEGORIES.has(app.category);
    const pPhase = phaseLabel(app.program_phase);
    const detailItems = [];
    if (app.category !== "refrigeration") {
      if (app.program_name && !(app.category === "robot_vacuum" && suctionVal && app.program_name === suctionVal)) {
        detailItems.push([isMultimedia ? "Source" : "Programme", programLabel(app.program_name)]);
      }
      if (!isMultimedia && pPhase) detailItems.push(["Phase", pPhase]);
      if (!isMultimedia && app.remaining_seconds !== null && app.remaining_seconds !== undefined) {
        detailItems.push(["Restant", formatDuration(app.remaining_seconds)]);
      }
      if (!isMultimedia && app.elapsed_seconds !== null && app.elapsed_seconds !== undefined) {
        detailItems.push(["Écoulé", formatDuration(app.elapsed_seconds)]);
      }
    }
    if (app.spin_speed) detailItems.push(["Essorage", app.spin_speed]);
    if (app.dryness_level) detailItems.push(["Séchage", app.dryness_level]);
    if (app.door_open !== null && app.door_open !== undefined) {
      detailItems.push(["Porte", app.door_open ? "Ouverte" : "Fermée"]);
    }
    if (extra.core_temp !== undefined && extra.core_temp !== null) {
      detailItems.push([
        "Sonde à cœur",
        `${extra.core_temp}°C${extra.core_target_temp !== undefined && extra.core_target_temp !== null ? ` / ${extra.core_target_temp}°C` : ""}`,
      ]);
    }
    if (extra.cleaned_area_m2 !== undefined && extra.cleaned_area_m2 !== null) {
      detailItems.push(["Surface nettoyée", `${extra.cleaned_area_m2} m²`]);
    }
    if (suctionVal) detailItems.push(["Aspiration", formatOptionLabel(suctionVal)]);
    if (extra.water_level) detailItems.push(["Débit d'eau", formatOptionLabel(extra.water_level)]);
    if (extra.cleaning_mode) detailItems.push(["Mode de nettoyage", formatOptionLabel(extra.cleaning_mode)]);

    const dockEntries = dockInfo && typeof dockInfo === "object"
      ? Object.entries(dockInfo).filter(([, v]) => v !== null && v !== undefined && v !== "")
      : [];

    return `
      ${detailItems.length > 0 ? `
      <div class="panel-box">
        <h4>État détaillé</h4>
        <div class="kv-grid">
          ${detailItems.map(([k, v]) => `<div class="kv-item"><div class="kv-k">${esc(k)}</div><div class="kv-v">${esc(v)}</div></div>`).join("")}
        </div>
      </div>
      ` : ""}

      ${zones && (!Array.isArray(zones) || zones.length > 0) ? `
        <div class="panel-box">
          <h4>Zones de température</h4>
          <div class="kv-grid">
            ${(Array.isArray(zones) ? zones : Object.entries(zones).map(([name, val]) => ({ name, ...(typeof val === "object" ? val : { current_temp: val }) }))).map((z) => {
              const cur = z.current_temp ?? z.current ?? z.temp;
              const tgt = z.target_temp ?? z.target;
              const zName = z.name || z.label || (z.zone !== undefined ? `Zone ${Number(z.zone) + 1}` : "Zone");
              return `
              <div class="kv-item">
                <div class="kv-k">${esc(zName)}</div>
                <div class="kv-v">${esc(cur ?? "—")}°C ${tgt !== undefined && tgt !== null ? `<span style="font-size:0.75rem;color:#94a3b8">(cible ${esc(tgt)}°C)</span>` : ""}</div>
              </div>
            `;
            }).join("")}
          </div>
        </div>
      ` : ""}

      ${dockEntries.length > 0 ? `
        <div class="panel-box">
          <h4>Station d'accueil</h4>
          <div class="kv-grid">
            ${dockEntries.map(([k, v]) => {
              const label = DOCK_LABELS_FR[k] || k;
              let valStr = typeof v === "boolean" ? (v ? "Oui" : "Non") : String(v);
              if (k === "status") valStr = DOCK_STATUS_FR[valStr.trim().toLowerCase()] || valStr;
              if (k === "wash_water_temp" && !valStr.includes("°")) valStr = `${valStr} °C`;
              return `<div class="kv-item"><div class="kv-k">${esc(label)}</div><div class="kv-v">${esc(valStr)}</div></div>`;
            }).join("")}
          </div>
        </div>
      ` : ""}

      ${aq ? `
        <div class="panel-box">
          <h4>Qualité de l'air</h4>
          <div class="kv-grid">
            ${[
              ["AQI", aq.aqi],
              ["PM2.5", aq.pm25 ?? aq.pm2_5],
              ["PM10", aq.pm10],
              ["VOC", aq.voc],
              ["NO₂", aq.no2],
              ["CO₂", aq.co2],
              ["HCHO", aq.hcho],
            ]
              .filter(([, v]) => v !== undefined && v !== null)
              .map(([k, v]) => `<div class="kv-item"><div class="kv-k">${k}</div><div class="kv-v">${esc(v)}</div></div>`)
              .join("")}
          </div>
        </div>
      ` : ""}

      ${Array.isArray(rooms) && rooms.length > 0 ? `
        <div class="panel-box">
          <h4>Nettoyage par pièce</h4>
          <div class="btn-row">
            ${rooms.map((r) => {
              const rId = typeof r === "object" ? (r.id ?? r.segment_id ?? r.name) : r;
              const rName = typeof r === "object" ? (r.name || `Pièce ${rId}`) : String(r);
              return `<button class="btn btn-sm btn-clean-room" data-room="${esc(rId)}">🧹 ${esc(rName)}</button>`;
            }).join("")}
          </div>
        </div>
      ` : ""}

      ${cc ? `
        <div class="panel-box">
          <h4>Centre de cuisson Thermomix</h4>
          <div class="kv-grid">
            ${Object.entries(cc).map(([k, v]) => `
              <div class="kv-item"><div class="kv-k">${esc(k)}</div><div class="kv-v">${esc(typeof v === "object" ? JSON.stringify(v) : v)}</div></div>
            `).join("")}
          </div>
        </div>
      ` : ""}
    `;
  }

  _renderModalConsumables(app) {
    const items = app.consumables || [];
    if (items.length === 0) {
      return `<div class="empty-state">Aucun consommable ou indicateur d'entretien remonté pour cet appareil.</div>`;
    }
    return `
      <div class="panel-box">
        <h4>Consommables &amp; Maintenance</h4>
        <div style="display:grid;gap:12px">
          ${items.map((c) => {
            const color = c.remaining_pct <= 10 ? "#f87171" : c.remaining_pct <= 25 ? "#fbbf24" : "#34d399";
            return `
              <div style="padding:10px;background:rgba(15,23,42,0.65);border-radius:10px;border:1px solid rgba(148,163,184,0.12)">
                <div style="display:flex;justify-content:space-between;align-items:center;gap:10px">
                  <strong>${esc(c.label)}</strong>
                  <div style="display:flex;align-items:center;gap:8px">
                    <span style="color:${color};font-weight:700">${c.remaining_pct}%</span>
                    ${c.resettable ? `<button class="btn btn-sm modal-reset-cons" data-key="${esc(c.key)}">Réinitialiser</button>` : ""}
                  </div>
                </div>
                <div class="health-bar">
                  <div class="health-fill" style="width:${c.remaining_pct}%;background:${color}"></div>
                </div>
              </div>
            `;
          }).join("")}
        </div>
      </div>
    `;
  }

  _renderModalEnergy(app) {
    const alerts = app.alerts || [];
    const plugLink = (this._data?.user_prefs?.plug_links || {})[app.uid] || {};
    const helpers = this._data?.ha_helpers || {};
    const powerSensors = helpers.power_sensors || [];
    const energySensors = helpers.energy_sensors || [];
    const effPower = app.plug_power_w ?? app.power_w;
    const effEnergy = app.plug_energy_kwh ?? app.energy_kwh_total;
    const hasWater = app.water_l_cycle !== null && app.water_l_cycle !== undefined;
    const energyItems = [];
    if (effPower !== null && effPower !== undefined) energyItems.push(["Puissance instantanée", `${effPower} W`]);
    if (app.energy_kwh_cycle !== null && app.energy_kwh_cycle !== undefined) energyItems.push(["Énergie (cycle)", `${app.energy_kwh_cycle} kWh`]);
    if (effEnergy !== null && effEnergy !== undefined) energyItems.push(["Énergie (totale)", `${effEnergy} kWh`]);
    if (hasWater) energyItems.push(["Eau (cycle)", `${app.water_l_cycle} L`]);

    return `
      ${energyItems.length > 0 ? `
      <div class="panel-box">
        <h4>${hasWater ? "Énergie &amp; Eau" : "Énergie"}</h4>
        <div class="kv-grid">
          ${energyItems.map(([k, v]) => `<div class="kv-item"><div class="kv-k">${esc(k)}</div><div class="kv-v">${esc(v)}</div></div>`).join("")}
        </div>
      </div>
      ` : ""}

      <div class="panel-box">
        <h4>🔌 Associer une prise connectée (optionnel)</h4>
        <div class="control-grid">
          <div class="field">
            <label>Capteur puissance (W)</label>
            <input id="plug-power-entity" list="dl-power-list" placeholder="sensor.prise_power" value="${esc(plugLink.power_entity || "")}" />
            <datalist id="dl-power-list">
              ${powerSensors.map((s) => `<option value="${esc(s.entity_id)}">${esc(s.name)}</option>`).join("")}
            </datalist>
          </div>
          <div class="field">
            <label>Capteur énergie cumulée (kWh)</label>
            <input id="plug-energy-entity" list="dl-energy-list" placeholder="sensor.prise_energy" value="${esc(plugLink.energy_entity || "")}" />
            <datalist id="dl-energy-list">
              ${energySensors.map((s) => `<option value="${esc(s.entity_id)}">${esc(s.name)}</option>`).join("")}
            </datalist>
          </div>
        </div>
        <div class="btn-row" style="margin-top:10px">
          <button class="btn btn-primary btn-sm" id="btn-save-plug">💾 Enregistrer la prise</button>
          ${(plugLink.power_entity || plugLink.energy_entity) ? `<button class="btn btn-sm" id="btn-clear-plug">Dissocier</button>` : ""}
        </div>
      </div>

      <div class="panel-box">
        <h4>Alertes actives (${alerts.length})</h4>
        ${alerts.length === 0
          ? `<div style="color:#94a3b8;font-size:0.84rem">Aucune alerte active sur cet appareil.</div>`
          : `<div style="display:grid;gap:8px">
              ${alerts.map((al) => `
                <div class="banner-warn" style="${al.severity === "critical" ? "border-color:rgba(248,113,113,0.5);background:rgba(239,68,68,0.15);color:#fecaca" : ""}">
                  <strong>[${esc(al.code)}]</strong> ${esc(al.message)}
                </div>
              `).join("")}
            </div>`}
      </div>
    `;
  }

  _bindEvents() {
    const root = this.shadowRoot;
    const appliances = this._data?.appliances || [];
    const byUid = new Map(appliances.map((a) => [a.uid, a]));

    root.getElementById("btn-theme")?.addEventListener("click", () => {
      const order = ["auto", "light", "dark"];
      const cur = this._themePref || "auto";
      this._themePref = order[(order.indexOf(cur) + 1) % order.length];
      try { localStorage.setItem("domolink_electro_theme", this._themePref); } catch (_e) {}
      this._applyTheme();
      this.render();
    });
    root.getElementById("btn-refresh")?.addEventListener("click", () => this.fetchDashboard());
    root.getElementById("btn-scan")?.addEventListener("click", () => this.openNetworkScan());
    root.getElementById("btn-settings")?.addEventListener("click", () => {
      this._settingsOpen = true;
      this.render();
    });
    if (this._settingsOpen) {
      const closeSettings = () => {
        this._settingsOpen = false;
        this.render();
      };
      root.getElementById("settings-close")?.addEventListener("click", closeSettings);
      root.getElementById("settings-cancel")?.addEventListener("click", closeSettings);
      root.getElementById("settings-backdrop")?.addEventListener("click", (e) => {
        if (e.target.id === "settings-backdrop") closeSettings();
      });
      root.getElementById("btn-clean-orphan-plugs")?.addEventListener("click", async () => {
        const allPlugLinks = this._data?.user_prefs?.plug_links || {};
        const activeUids = new Set((this._data?.appliances || []).map((a) => a.uid));
        const patch = {};
        Object.keys(allPlugLinks).forEach((uid) => {
          if (!activeUids.has(uid)) patch[uid] = null;
        });
        if (Object.keys(patch).length > 0) {
          await this.savePrefs({ plug_links: patch }, "Anciennes associations de prises supprimées.");
          this.render();
        }
      });
      root.getElementById("settings-save")?.addEventListener("click", async () => {
        await this.savePrefs({
          notifications: {
            enabled: root.getElementById("pref-notif-enabled")?.value === "true",
            service: root.getElementById("pref-notif-service")?.value || "",
            on_finished: root.getElementById("pref-notif-finished")?.value === "true",
            on_alert: root.getElementById("pref-notif-alert")?.value === "true",
          },
          eco_sensors: {
            solar_entity: root.getElementById("pref-eco-solar")?.value || "",
            tariff_entity: root.getElementById("pref-eco-tariff")?.value || "",
            no_offpeak: root.getElementById("pref-eco-no-offpeak")?.value === "true",
          },
        });
        this._settingsOpen = false;
        this.render();
      });
    }
    root.getElementById("btn-holiday")?.addEventListener("click", () => this.triggerHolidayMode());

    root.getElementById("scan-close")?.addEventListener("click", () => {
      this._scanOpen = false;
      this.render();
    });
    root.getElementById("scan-backdrop")?.addEventListener("click", (e) => {
      if (e.target.id === "scan-backdrop") {
        this._scanOpen = false;
        this.render();
      }
    });
    root.getElementById("btn-rescan")?.addEventListener("click", () => this.openNetworkScan());
    root.getElementById("btn-add-hub")?.addEventListener("click", () => this._openAddHubFlow());
    root.querySelectorAll(".btn-scan-configure").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._installDiscoveredHub(
          btn.dataset.brand,
          btn.dataset.host,
          btn.dataset.port,
          btn.dataset.name
        );
      });
    });
    root.getElementById("btn-toggle-maint")?.addEventListener("click", () => {
      this._maintenanceExpanded = !this._maintenanceExpanded;
      this.render();
    });

    root.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._viewMode = btn.dataset.view;
        localStorage.setItem("domolink_em_view_mode", this._viewMode);
        this.render();
      });
    });

    root.querySelectorAll("[data-qfilter]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._quickFilter = btn.dataset.qfilter;
        this.render();
      });
    });

    root.querySelectorAll("[data-cat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._categoryFilter = btn.dataset.cat;
        this.render();
      });
    });

    const searchInput = root.getElementById("search-input");
    if (searchInput) {
      searchInput.addEventListener("input", (e) => {
        const pos = e.target.selectionStart;
        this._searchQuery = e.target.value;
        this.render();
        const nextInput = this.shadowRoot.getElementById("search-input");
        if (nextInput) {
          nextInput.focus();
          if (pos !== null) nextInput.setSelectionRange(pos, pos);
        }
      });
    }

    root.querySelectorAll(".quick-cmd").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const app = byUid.get(btn.dataset.uid);
        this.sendCommand(app, btn.dataset.cmd);
      });
    });

    root.querySelectorAll(".quick-mute").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const app = byUid.get(btn.dataset.uid);
        this.sendCommand(app, "set_mute", { muted: btn.dataset.muted === "true" });
      });
    });

    root.querySelectorAll(".btn-open-alerts").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        this._selectedUid = btn.dataset.uid;
        this._modalTab = "energy";
        this.render();
      });
    });

    root.querySelectorAll(".app-card").forEach((card) => {
      card.addEventListener("click", () => {
        this._selectedUid = card.dataset.uid;
        this._modalTab = "control";
        this.render();
      });
    });

    root.querySelectorAll(".btn-reset-maint").forEach((btn) => {
      btn.addEventListener("click", () => {
        const app = byUid.get(btn.dataset.uid);
        this.sendCommand(app, "reset_consumable", { key: btn.dataset.key });
      });
    });

    root.querySelectorAll(".btn-open-maint").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._selectedUid = btn.dataset.uid;
        this._modalTab = "consumables";
        this.render();
      });
    });

    // Modal events
    const selectedApp = byUid.get(this._selectedUid);
    root.getElementById("modal-close")?.addEventListener("click", () => {
      this._selectedUid = null;
      this.render();
    });
    root.getElementById("modal-backdrop")?.addEventListener("click", (e) => {
      if (e.target.id === "modal-backdrop") {
        this._selectedUid = null;
        this.render();
      }
    });

    root.querySelectorAll(".tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        this._modalTab = btn.dataset.tab;
        this.render();
      });
    });

    if (selectedApp) {
      root.querySelectorAll(".modal-cmd").forEach((btn) => {
        btn.addEventListener("click", () => this.sendCommand(selectedApp, btn.dataset.cmd));
      });
      root.querySelectorAll(".modal-cmd-lock").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.sendCommand(selectedApp, "set_child_lock", { enabled: btn.dataset.lock === "true" });
        });
      });
      root.querySelectorAll(".modal-cmd-mute").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.sendCommand(selectedApp, "set_mute", { muted: btn.dataset.muted === "true" });
        });
      });
      root.querySelectorAll(".modal-cmd-shuffle").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.sendCommand(selectedApp, "set_shuffle", { shuffle: btn.dataset.shuffle === "true" });
        });
      });
      root.querySelectorAll(".modal-cmd-repeat").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.sendCommand(selectedApp, "set_repeat", { repeat: btn.dataset.repeat });
        });
      });
      root.querySelectorAll(".modal-cmd-preset").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.sendCommand(selectedApp, "recall_preset", { preset: btn.dataset.preset });
        });
      });
      root.querySelectorAll(".modal-cmd-key").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.sendCommand(selectedApp, "send_key", { key: btn.dataset.key });
        });
      });
      const volSlider = root.getElementById("ctrl-volume");
      if (volSlider) {
        volSlider.addEventListener("input", () => {
          const lbl = root.getElementById("ctrl-volume-val");
          if (lbl) lbl.textContent = `${volSlider.value}%`;
        });
        volSlider.addEventListener("change", () => {
          const pct = Math.max(0, Math.min(100, Math.round(Number(volSlider.value))));
          this.sendCommand(selectedApp, "set_volume", { volume_pct: pct, volume_level: pct / 100 });
        });
      }
      root.querySelectorAll(".ctrl-numeric").forEach((slider) => {
        slider.addEventListener("input", () => {
          const lbl = root.querySelector(`[data-num-val="${slider.dataset.numKey}"]`);
          if (lbl) lbl.textContent = `${slider.value}${slider.dataset.numUnit ? ` ${slider.dataset.numUnit}` : ""}`;
        });
        slider.addEventListener("change", () => {
          this.sendCommand(selectedApp, "set_numeric", {
            control: slider.dataset.numKey,
            value: Number(slider.value),
          });
        });
      });
      root.getElementById("btn-apply-program")?.addEventListener("click", () => {
        const prog = root.getElementById("ctrl-program")?.value;
        if (prog) {
          const cmd = MULTIMEDIA_CATEGORIES.has(selectedApp.category) ? "select_source" : "set_program";
          const payload = cmd === "select_source" ? { source: prog } : { program: prog };
          this.sendCommand(selectedApp, cmd, payload);
        }
      });
      root.getElementById("btn-apply-temp")?.addEventListener("click", () => {
        const temp = Number(root.getElementById("ctrl-temp")?.value);
        if (!Number.isNaN(temp)) this.sendCommand(selectedApp, "set_temperature", { temperature: temp });
      });
      root.getElementById("btn-apply-delay")?.addEventListener("click", () => {
        const mins = Number(root.getElementById("ctrl-delay")?.value);
        if (!Number.isNaN(mins)) this.sendCommand(selectedApp, "set_delay_start", { seconds: mins * 60 });
      });
      root.querySelectorAll(".ctrl-option").forEach((sel) => {
        sel.addEventListener("change", () => {
          if (!sel.value) return;
          this.sendCommand(selectedApp, "set_option", { option: sel.dataset.opt, value: sel.value });
        });
      });
      root.querySelectorAll(".btn-clean-room").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.sendCommand(selectedApp, "start", { rooms: [btn.dataset.room] });
        });
      });
      root.getElementById("modal-toggle-winter")?.addEventListener("click", async (ev) => {
      const uid = ev.currentTarget.dataset.uid;
      if (!uid || !this._hass) return;
      const curMap = (this._data && this._data.user_prefs && this._data.user_prefs.winter_devices) || {};
      const nextVal = !Boolean(curMap[uid]);
      try {
        const res = await this._hass.callWS({
          type: "domolink_electromenager/save_prefs",
          prefs: { winter_devices: { [uid]: nextVal } },
        });
        if (this._data && res && res.user_prefs) {
          this._data.user_prefs = res.user_prefs;
        }
        this.showToast(nextVal ? "❄️ Mode hiver activé (En hivernage)" : "☀️ Mode hiver désactivé");
        this.render();
      } catch (err) {
        this.showToast(`Erreur mode hiver : ${err?.message || err}`);
      }
    });
    root.getElementById("modal-copy-diag")?.addEventListener("click", () => {
        this.copyDiagnostics(selectedApp);
      });
      root.getElementById("ctrl-vol-cap")?.addEventListener("change", (e) => {
        const cap = Number(e.target.value);
        this.savePrefs(
          { volume_caps: { [selectedApp.uid]: cap >= 100 ? null : cap } },
          cap >= 100 ? "Plafond volume désactivé." : `Plafond volume fixé à ${cap}%`
        );
      });
      root.getElementById("btn-save-plug")?.addEventListener("click", () => {
        const pEnt = root.getElementById("plug-power-entity")?.value || "";
        const eEnt = root.getElementById("plug-energy-entity")?.value || "";
        this.savePrefs(
          { plug_links: { [selectedApp.uid]: { power_entity: pEnt, energy_entity: eEnt } } },
          "Prise connectée associée."
        );
      });
      root.getElementById("btn-clear-plug")?.addEventListener("click", () => {
        this.savePrefs(
          { plug_links: { [selectedApp.uid]: null } },
          "Prise connectée dissociée."
        );
      });
      root.querySelectorAll(".modal-reset-cons").forEach((btn) => {
        btn.addEventListener("click", () => {
          this.sendCommand(selectedApp, "reset_consumable", { key: btn.dataset.key });
        });
      });
    }
  }
}

if (!customElements.get("domolink-electromenager-panel")) {
  customElements.define("domolink-electromenager-panel", DomoLinkElectromenagerPanel);
}
