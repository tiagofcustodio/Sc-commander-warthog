/* ==========================================================================
   SC COMMANDER - CLIENT SCRIPT & AUDIO ENGINE
   ========================================================================== */

let ws = null;
let audioEnabled = true;
let audioCtx = null;
let currentProfile = 'combat';
let currentCurveType = 'expo';
let currentExponent = 1.8;
let currentDeadzone = 0.12;

// Initialize Web Audio Context
function initAudio() {
  if (!audioCtx) {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (AudioContext) {
      audioCtx = new AudioContext();
    }
  }
}

// Cockpit sound generator using Web Audio API
function playCockpitSound(type = 'click') {
  if (!audioEnabled || !audioCtx) return;
  if (audioCtx.state === 'suspended') {
    audioCtx.resume();
  }

  const now = audioCtx.currentTime;

  if (type === 'click') {
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = 'triangle';
    osc.frequency.setValueAtTime(600, now);
    osc.frequency.exponentialRampToValueAtTime(120, now + 0.04);
    gain.gain.setValueAtTime(0.15, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.04);
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start(now);
    osc.stop(now + 0.04);

  } else if (type === 'chirp') {
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(880, now);
    osc.frequency.setValueAtTime(1760, now + 0.05);
    gain.gain.setValueAtTime(0.12, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.12);
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start(now);
    osc.stop(now + 0.12);

  } else if (type === 'afterburner') {
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = 'sawtooth';
    osc.frequency.setValueAtTime(90, now);
    osc.frequency.exponentialRampToValueAtTime(160, now + 0.15);
    gain.gain.setValueAtTime(0.2, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.25);
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start(now);
    osc.stop(now + 0.25);

  } else if (type === 'alert') {
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = 'sawtooth';
    osc.frequency.setValueAtTime(440, now);
    osc.frequency.setValueAtTime(330, now + 0.08);
    gain.gain.setValueAtTime(0.1, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + 0.18);
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start(now);
    osc.stop(now + 0.18);
  }
}

function toggleAudio() {
  audioEnabled = !audioEnabled;
  const btn = document.getElementById('btn-sound');
  btn.textContent = audioEnabled ? 'FX: ATIVO' : 'FX: MUDO';
  btn.style.borderColor = audioEnabled ? 'rgba(0, 210, 255, 0.3)' : 'rgba(255, 51, 85, 0.3)';
  if (audioEnabled) {
    initAudio();
    playCockpitSound('chirp');
  }
}

// Tab Switching & Tactical Topbar Sync (v6.4.3 — 7 Tactical Modules, Inventory inside Telemetry)
const MODULE_META = {
  dashboard: { code: 'MOD // 01', title: 'Dashboard — Mapa Visual, RGB & Telemetria' },
  axes:      { code: 'MOD // 02', title: 'Curvas de Resposta, Eixos & Anti-Drift Analógico' },
  macros:    { code: 'MOD // 03', title: 'Macros c/ Loops & Computador de Bordo AI' },
  telemetry: { code: 'MOD // 04', title: 'Telemetria SC (gRPC) — mobiGlas Health, Environment & Star Inventory' },
  lighting:  { code: 'MOD // 05', title: 'Estúdio de Luzes RGB, Razer Chroma & Philips Ambilight' }
};

function scrollToStarInventory() {
  const sec = document.getElementById('si-inventory-section');
  if (sec) sec.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function switchTab(tabId) {
  let jumpToInv = false;
  if (tabId === 'cheatsheet' || tabId === 'doctor' || tabId === 'matrix') tabId = 'dashboard';
  if (tabId === 'inventory') {
    tabId = 'telemetry';
    jumpToInv = true;
  }
  initAudio();
  playCockpitSound('click');
  document.querySelectorAll('.tab-btn').forEach(btn => btn.classList.remove('active'));
  document.querySelectorAll('.tab-content').forEach(tab => tab.classList.remove('active'));

  const activeBtn = Array.from(document.querySelectorAll('.tab-btn')).find(b => (b.getAttribute('onclick') || '').includes(`'${tabId}'`));
  if (activeBtn) activeBtn.classList.add('active');

  const targetTab = document.getElementById('tab-' + tabId);
  if (targetTab) targetTab.classList.add('active');

  const meta = MODULE_META[tabId];
  if (meta) {
    const codeEl = document.getElementById('topbar-module-code');
    const titleEl = document.getElementById('topbar-module-title');
    if (codeEl) codeEl.textContent = meta.code;
    if (titleEl) titleEl.textContent = meta.title;
  }

  if (tabId === 'axes') {
    syncAxisCalControlsUI();
    drawCurveCanvas();
    drawAnalogScopes();
    renderAllAnalogBars();
  } else if (tabId === 'telemetry') {
    renderStarInventory();
    if (jumpToInv) {
      setTimeout(scrollToStarInventory, 60);
    }
  } else if (tabId === 'lighting') {
    scanRgbConflicts(true);
  }
}

function toggleDashboardStrip() {
  initAudio();
  playCockpitSound('click');
  const strip = document.getElementById('dash-telemetry-strip');
  const btn = document.getElementById('btn-toggle-strip');
  if (!strip) return;
  const collapsed = strip.classList.toggle('collapsed');
  if (btn) btn.textContent = collapsed ? '📊 Painel ▼' : '📊 Painel ▲';
}

// Cockpit Deck Section Sub-Filter
function filterCockpitDeck(section, btnEl) {
  initAudio();
  playCockpitSound('click');
  document.querySelectorAll('.deck-filter-btn').forEach(b => b.classList.remove('active'));
  if (btnEl) btnEl.classList.add('active');

  const baseGrp = document.getElementById('deck-group-base');
  const gripsGrp = document.getElementById('deck-group-grips');
  const stickGrp = document.getElementById('deck-group-stick');

  if (baseGrp) baseGrp.classList.toggle('hidden-deck', section !== 'all' && section !== 'base');
  if (gripsGrp) gripsGrp.classList.toggle('hidden-deck', section !== 'all' && section !== 'grips');
  if (stickGrp) stickGrp.classList.toggle('hidden-deck', section !== 'all' && section !== 'stick');
}

const BASE_MAPPINGS_JS = {
  "APU_ON": { "key": "R", "modifiers": ["ALT"], "desc": "Flight Ready - Ligar Tudo (Alt+R)", "hold_ms": 60 },
  "APU_OFF": { "key": "U", "modifiers": [], "desc": "Power Off - Desligar Sistemas (U)", "hold_ms": 60 },
  "EAC_ON": { "key": "B", "modifiers": [], "desc": "Alternar Master Mode (SCM / NAV - B)", "hold_ms": 300 },
  "EAC_OFF": { "key": "B", "modifiers": [], "desc": "Regressar a Modo Combate SCM (B)", "hold_ms": 300 },
  "RDR_ALTM_ON": { "key": "N", "modifiers": [], "desc": "Recolher Trem de Aterragem (N)", "hold_ms": 60 },
  "RDR_ALTM_OFF": { "key": "N", "modifiers": [], "desc": "Baixar Trem de Aterragem (N)", "hold_ms": 60 },
  "FUEL_L_ON": { "key": "I", "modifiers": [], "desc": "Ligar Propulsores (I)", "hold_ms": 60 },
  "FUEL_L_OFF": { "key": "I", "modifiers": [], "desc": "Desligar Propulsores (I)", "hold_ms": 60 },
  "FUEL_R_ON": { "key": "P", "modifiers": [], "desc": "Ligar Energia das Armas (P)", "hold_ms": 60 },
  "FUEL_R_OFF": { "key": "P", "modifiers": [], "desc": "Desligar Energia das Armas (P)", "hold_ms": 60 },
  "LDGHORN_PRESS": { "key": "N", "modifiers": ["ALT"], "desc": "Chamar ATC / Pedir Aterragem (Alt+N)", "hold_ms": 80 },
  "AP_ENGAGE_PRESS": { "key": "N", "modifiers": ["ALT"], "desc": "Chamar ATC / Aterragem (Alt+N)", "hold_ms": 80 },
  "FLAPS_UP": { "key": "C", "modifiers": [], "desc": "Cruise Control ON/OFF (C)", "hold_ms": 60 },
  "FLAPS_MID": { "key": "K", "modifiers": [], "desc": "Sair de VTOL -> Voo Normal (K)", "hold_ms": 60 },
  "FLAPS_DN": { "key": "K", "modifiers": [], "desc": "Ativar Modo VTOL / Hover (K)", "hold_ms": 60 },
  "PINKY_FWD": { "key": "L", "modifiers": [], "desc": "Faróis Exteriores ON (L)", "hold_ms": 60 },
  "PINKY_MID": { "key": "L", "modifiers": [], "desc": "Faróis Exteriores OFF (L)", "hold_ms": 60 },
  "PINKY_AFT": { "key": "L", "modifiers": [], "desc": "Alternar Luzes / Cabine (L)", "hold_ms": 60 },
  "BOAT_FWD": { "key": "B", "modifiers": [], "desc": "Quantum Mode / Spool (B)", "hold_ms": 60 },
  "BOAT_MID": { "key": "", "modifiers": [], "desc": "Boat Centro (Neutro)", "hold_ms": 0 },
  "BOAT_AFT": { "key": "B", "modifiers": [], "desc": "Regressar SCM / Cancelar Quantum (B)", "hold_ms": 60 },
  "SPDBRK_FWD": { "key": "C", "modifiers": [], "desc": "Cruise Control Toggle (C)", "hold_ms": 60 },
  "SPDBRK_MID": { "key": "", "modifiers": [], "desc": "Speed Brake Neutro", "hold_ms": 0 },
  "SPDBRK_AFT": { "key": "X", "modifiers": [], "desc": "Space Brake / Travão Espacial (X)", "hold_ms": 80 },
  "ENG_L_IGN": { "key": "X", "modifiers": ["ALT"], "desc": "Limpar Visor do Capacete (Alt+X)", "hold_ms": 60 },
  "ENG_L_NORM": { "key": "I", "modifiers": [], "desc": "Propulsores Normais ON (I)", "hold_ms": 60 },
  "ENG_L_MOTOR": { "key": "I", "modifiers": [], "desc": "Cortar Propulsores OFF (I)", "hold_ms": 60 },
  "ENG_R_IGN": { "key": "P", "modifiers": [], "desc": "Alternar Energia das Armas (P)", "hold_ms": 60 },
  "ENG_R_NORM": { "key": "P", "modifiers": [], "desc": "Armas Normais ON (P)", "hold_ms": 60 },
  "ENG_R_MOTOR": { "key": "P", "modifiers": [], "desc": "Cortar Energia das Armas OFF (P)", "hold_ms": 60 },
  "AP_PATH": { "key": "K", "modifiers": ["ALT"], "desc": "Abrir Todas as Portas / Rampas (Alt+K)", "hold_ms": 60 },
  "AP_MID": { "key": "O", "modifiers": ["ALT"], "desc": "Fechar Todas as Portas (Alt+O)", "hold_ms": 60 },
  "AP_ALT": { "key": "L", "modifiers": ["ALT"], "desc": "Trancar Todas as Portas (Alt+L)", "hold_ms": 60 },
  "IDLE_L_OFF": { "key": "I", "modifiers": [], "desc": "Corte Físico Motor Esq. (Cutoff OFF -> I)", "hold_ms": 60 },
  "IDLE_L_IDLE": { "key": "I", "modifiers": [], "desc": "Arranque Motor Esq. (Saída de Cutoff -> I)", "hold_ms": 60 },
  "IDLE_R_OFF": { "key": "I", "modifiers": [], "desc": "Corte Físico Motor Dir. (Cutoff OFF -> I)", "hold_ms": 60 },
  "IDLE_R_IDLE": { "key": "I", "modifiers": [], "desc": "Arranque Motor Dir. (Saída de Cutoff -> I)", "hold_ms": 60 },
  "CHINA_FWD_PRESS": { "key": "LSHIFT", "modifiers": [], "desc": "Boost / Pós-Combustão (Left Shift)", "hold_ms": 100 },
  "CHINA_AFT_PRESS": { "key": "S", "modifiers": [], "desc": "Inverter Propulsão / Recuar (S)", "hold_ms": 80 },
  "MIC_UP_PRESS": { "key": "V", "modifiers": [], "desc": "Modo Scan (V)", "hold_ms": 60 },
  "MIC_RIGHT_PRESS": { "key": "F4", "modifiers": [], "desc": "Câmara Externa 3ª Pessoa (F4)", "hold_ms": 60 },
  "MIC_DOWN_PRESS": { "key": "M", "modifiers": [], "desc": "Modo Mineração / Salvage (M)", "hold_ms": 60 },
  "MIC_LEFT_PRESS": { "key": "", "modifiers": [], "desc": "Desativado (Sem Z / Shift+Z)", "hold_ms": 0 },
  "MIC_PUSH_PRESS": { "key": "NUM_ADD", "modifiers": [], "desc": "Push-to-Talk VOIP (Num +)", "hold_ms": 60 },
  "SLEW_PUSH_PRESS": { "key": "F", "modifiers": [], "desc": "Interação Rápida / Match Vel (F)", "hold_ms": 60 },
  "LTB_PRESS": { "key": "R", "modifiers": ["ALT"], "desc": "Flight Ready Rápido (Alt+R)", "hold_ms": 60 },
  "VISOR_WIPE_PRESS": { "key": "X", "modifiers": ["ALT"], "desc": "Limpar Visor do Capacete (Alt+X)", "hold_ms": 60 },

  // Coolie Hat da Manete (POV 1)
  "COOLIE_UP": { "key": "", "modifiers": [], "desc": "Coolie Hat Cima: Strafe Up (Nativo XML)", "hold_ms": 60 },
  "COOLIE_DOWN": { "key": "", "modifiers": [], "desc": "Coolie Hat Baixo: Strafe Down (Nativo XML)", "hold_ms": 60 },
  "COOLIE_LEFT": { "key": "", "modifiers": [], "desc": "Coolie Hat Esq.: Strafe Left (Nativo XML)", "hold_ms": 60 },
  "COOLIE_RIGHT": { "key": "", "modifiers": [], "desc": "Coolie Hat Dir.: Strafe Right (Nativo XML)", "hold_ms": 60 },

  // Trim Hat do Manche (POV 1 - Capacitores)
  "TRIM_HAT_UP": { "key": "F6", "modifiers": [], "desc": "Capacitor: Energia Máxima aos Propulsores (F6)", "hold_ms": 60 },
  "TRIM_HAT_RIGHT": { "key": "F7", "modifiers": [], "desc": "Capacitor: Energia Máxima aos Escudos (F7)", "hold_ms": 60 },
  "TRIM_HAT_LEFT": { "key": "F5", "modifiers": [], "desc": "Capacitor: Energia Máxima às Armas (F5)", "hold_ms": 60 },
  "TRIM_HAT_DOWN": { "key": "F8", "modifiers": [], "desc": "Capacitor: Equilibrar Energia (F8)", "hold_ms": 60 },

  // Botões Físicos do Manche A-10C (BTN 01 a BTN 19)
  "STICK_BTN_1": { "key": "", "modifiers": [], "desc": "TG1 Gatilho Etapa 1: Armas Grupo 1 (Nativo XML)", "hold_ms": 60 },
  "STICK_BTN_2": { "key": "", "modifiers": [], "desc": "S2 Weapon Release: Lançar Míssil / Laser (Nativo XML)", "hold_ms": 60 },
  "STICK_BTN_3": { "key": "", "modifiers": [], "desc": "S3 Nosewheel Steering: Modo Gimbal / Match Vel (Nativo XML)", "hold_ms": 60 },
  "STICK_BTN_5": { "key": "B", "modifiers": [], "desc": "S1 Master Mode: Alternar SCM / NAV (B)", "hold_ms": 60 },
  "STICK_BTN_6": { "key": "", "modifiers": [], "desc": "TG2 Gatilho Etapa 2: Armas Grupo 2 (Nativo XML)", "hold_ms": 60 },
  "STICK_BTN_7": { "key": "T", "modifiers": [], "desc": "TMS Cima (BTN 07): Selecionar Alvo na Mira (T)", "hold_ms": 60 },
  "STICK_BTN_8": { "key": "5", "modifiers": [], "desc": "TMS Direita (BTN 08): Próximo Alvo Hostil (5)", "hold_ms": 60 },
  "STICK_BTN_9": { "key": "4", "modifiers": [], "desc": "TMS Baixo (BTN 09): Alvo Hostil Mais Próximo (4)", "hold_ms": 60 },
  "STICK_BTN_10": { "key": "", "modifiers": [], "desc": "TMS Esquerda (BTN 10): Fixar Alvo / Hostil Ant. (Nativo XML)", "hold_ms": 60 },
  "STICK_BTN_11": { "key": "TAB", "modifiers": [], "desc": "DMS Cima (BTN 11): Disparar Ping Radar (Tab)", "hold_ms": 60 },
  "STICK_BTN_12": { "key": "7", "modifiers": [], "desc": "DMS Direita (BTN 12): Próximo Todos os Alvos (7)", "hold_ms": 60 },
  "STICK_BTN_13": { "key": "NUM5", "modifiers": [], "desc": "DMS Baixo (BTN 13): Equilibrar Escudos (Num 5)", "hold_ms": 60 },
  "STICK_BTN_14": { "key": "", "modifiers": [], "desc": "DMS Esquerda (BTN 14): Alvo Anterior (Nativo XML)", "hold_ms": 60 },
  "STICK_BTN_15": { "key": "J", "modifiers": [], "desc": "CMS Cima (BTN 15): Lançar Ruído / Chaff (J)", "hold_ms": 60 },
  "STICK_BTN_16": { "key": "", "modifiers": [], "desc": "CMS Direita (BTN 16): +Salva Decoy / Próx. Míssil (Nativo XML)", "hold_ms": 60 },
  "STICK_BTN_17": { "key": "H", "modifiers": [], "desc": "CMS Baixo (BTN 17): Lançar Decoy / Flare (H)", "hold_ms": 60 },
  "STICK_BTN_18": { "key": "", "modifiers": [], "desc": "CMS Esquerda (BTN 18): -Salva Decoy / Míssil Ant. (Nativo XML)", "hold_ms": 60 },
  "STICK_BTN_19": { "key": "", "modifiers": [], "desc": "CMS Push (BTN 19): Salva de Pânico / +Mísseis (Nativo XML)", "hold_ms": 60 },

  // Camada Shift do Manche (S4 Pinky Lever BTN 04 + Botão)
  "S2_SHIFT": { "key": "J", "modifiers": ["ALT"], "desc": "[S4+BTN 02] Ejetar Carga Volátil (Alt+J)", "hold_ms": 80 },
  "S1_SHIFT": { "key": "K", "modifiers": [], "desc": "[S4+BTN 05] Alternar Modo VTOL (K)", "hold_ms": 60 },
  "TMS_UP_SHIFT": { "key": "8", "modifiers": [], "desc": "[S4+BTN 07] Sub-Target: Próximo Sub-componente (8)", "hold_ms": 60 },
  "TMS_RIGHT_SHIFT": { "key": "6", "modifiers": [], "desc": "[S4+BTN 08] Selecionar Próximo Aliado (6)", "hold_ms": 60 },
  "TMS_DOWN_SHIFT": { "key": "8", "modifiers": ["ALT"], "desc": "[S4+BTN 09] Reset Sub-componente (Alt+8)", "hold_ms": 60 },
  "DMS_UP_SHIFT": { "key": "NUM8", "modifiers": [], "desc": "[S4+BTN 11] Reforçar Escudo Frontal (Num 8)", "hold_ms": 60 },
  "DMS_RIGHT_SHIFT": { "key": "NUM6", "modifiers": [], "desc": "[S4+BTN 12] Reforçar Escudo Direito (Num 6)", "hold_ms": 60 },
  "DMS_DOWN_SHIFT": { "key": "NUM2", "modifiers": [], "desc": "[S4+BTN 13] Reforçar Escudo Traseiro (Num 2)", "hold_ms": 60 },
  "DMS_LEFT_SHIFT": { "key": "NUM4", "modifiers": [], "desc": "[S4+BTN 14] Reforçar Escudo Esquerdo (Num 4)", "hold_ms": 60 },
  "CMS_RIGHT_SHIFT": { "key": "G", "modifiers": [], "desc": "[S4+BTN 16] Aumentar Mísseis Armados (G)", "hold_ms": 60 },
  "CMS_LEFT_SHIFT": { "key": "G", "modifiers": ["ALT"], "desc": "[S4+BTN 18] Reset Mísseis Armados (Alt+G)", "hold_ms": 60 }
};

const CLIENT_PROFILES = {
  combat: {
    id: 'combat',
    name: '⚔️ Combate / Dogfight',
    description: 'Otimizado para Master Modes (SCM/NAV), seleção rápida de alvos e contramedidas em pânico.',
    icon: '⚔️',
    borderColor: '#00d2ff',
    afterburner_auto_boost: false,
    split_throttle_mode: 'speed_limiter',
    slider_label: 'LIMITADOR VELOC. (Slider 1):',
    curve_type: 'expo',
    curve_exponent: 2.0,
    highlights: 'EAC: Master Mode (B) • SPDBRK: Cruise(C)/Travão(X) • BOAT: Quantum(B)/SCM • Boost: China FWD (B11)',
    ui_cards: {
      eac_sub: 'Master Mode SCM / NAV',
      eac_tag: 'ARM/OFF: Alternar SCM/NAV (B)',
      spdbrk_sub: 'Cruise (07) / Space Brake (08)',
      spdbrk_tag_a: '07: Cruise (C)',
      spdbrk_tag_b: '08: Travão (X)',
      boat_sub: 'Quantum NAV (09) / SCM (10)',
      boat_tag_a: '09: Quantum (B)',
      boat_tag_b: '10: Armas SCM',
      china_sub: 'Boost (11) / Recuar (12)',
      china_tag_a: '11: Boost (LShift)',
      china_tag_b: '12: Recuar (S)',
      flaps_sub: 'UP (Cruise) / MVR / DN (VTOL)',
      flaps_tag_a: '22: Cruise (C)',
      flaps_tag_b: '23: VTOL (K)'
    },
    mappings: { ...BASE_MAPPINGS_JS }
  },
  mining: {
    id: 'mining',
    name: '⛏️ Mineração & Salvage',
    description: 'Manete esquerda e Slider dedicados à potência do laser de mineração, ajuste de raio trator, scanner de rochas e consumíveis.',
    icon: '⛏️',
    borderColor: '#ffaa00',
    afterburner_auto_boost: false,
    split_throttle_mode: 'mining_laser',
    slider_label: 'POTÊNCIA LASER (Slider 1):',
    curve_type: 'linear',
    curve_exponent: 1.0,
    highlights: 'EAC: Modo Mineração(M) • SPDBRK: Potência/Trator(Wheel) • BOAT: Módulos(Alt+1/2) • CHINA: Ping(Tab)/Jettison',
    ui_cards: {
      eac_sub: 'Modo Mineração / Salvage',
      eac_tag: 'ARM/OFF: Laser Mineração (M)',
      spdbrk_sub: 'Potência Laser / Raio Trator',
      spdbrk_tag_a: '07: +Laser (WheelUp)',
      spdbrk_tag_b: '08: -Laser (WheelDn)',
      boat_sub: 'Consumíveis Mineração 1 & 2',
      boat_tag_a: '09: Módulo 1 (Alt+1)',
      boat_tag_b: '10: Módulo 2 (Alt+2)',
      china_sub: 'Scanner Ping (11) / Ejetar (12)',
      china_tag_a: '11: Ping Rochas (Tab)',
      china_tag_b: '12: Ejetar Carga (Alt+J)',
      flaps_sub: 'Cruise (22) / Hover Estável (23)',
      flaps_tag_a: '22: Cruise (C)',
      flaps_tag_b: '23: Hover VTOL (K)'
    },
    mappings: {
      ...BASE_MAPPINGS_JS,
      "EAC_ON": { "key": "M", "modifiers": [], "desc": "Ativar Modo Mineração / Salvage (M)", "hold_ms": 60 },
      "EAC_OFF": { "key": "M", "modifiers": [], "desc": "Sair do Modo Mineração (M)", "hold_ms": 60 },
      "BOAT_FWD": { "key": "1", "modifiers": ["ALT"], "desc": "Ativar Consumível de Mineração 1 (Alt+1)", "hold_ms": 60 },
      "BOAT_AFT": { "key": "2", "modifiers": ["ALT"], "desc": "Ativar Consumível de Mineração 2 (Alt+2)", "hold_ms": 60 },
      "SPDBRK_FWD": { "key": "MWHEEL_UP", "modifiers": [], "desc": "Aumentar Potência Laser / Distância Trator (Wheel Up)", "hold_ms": 60 },
      "SPDBRK_AFT": { "key": "MWHEEL_DOWN", "modifiers": [], "desc": "Diminuir Potência Laser / Distância Trator (Wheel Down)", "hold_ms": 60 },
      "CHINA_FWD_PRESS": { "key": "TAB", "modifiers": [], "desc": "Disparar Ping de Scanner de Rochas (Tab)", "hold_ms": 80 },
      "CHINA_AFT_PRESS": { "key": "J", "modifiers": ["ALT"], "desc": "Ejetar Carga Instável Quantanium (Alt+J)", "hold_ms": 80 }
    }
  },
  cargo: {
    id: 'cargo',
    name: '📦 Carga & Transporte',
    description: 'Manobras suaves em hangar sem boost acidental, chamada rápida a torres ATC, controlo de portas/rampas e VTOL pesado.',
    icon: '📦',
    borderColor: '#00e676',
    afterburner_auto_boost: false,
    split_throttle_mode: 'speed_limiter',
    slider_label: 'LIMITADOR DOCAGEM (Slider 1):',
    curve_type: 'expo',
    curve_exponent: 1.6,
    highlights: 'EAC: Portas/Rampas(Alt+K) • BOAT: Quantum(B)/Torre ATC(Alt+N) • B15: AutoLand(N) • Auto-Boost: OFF',
    ui_cards: {
      eac_sub: 'Rampas & Portas Exteriores',
      eac_tag: 'ARM/OFF: Abrir/Fechar (Alt+K)',
      spdbrk_sub: 'Cruise Rota (07) / Travão (08)',
      spdbrk_tag_a: '07: Cruise (C)',
      spdbrk_tag_b: '08: Travão (X)',
      boat_sub: 'Quantum (09) / Chamar ATC (10)',
      boat_tag_a: '09: Quantum (B)',
      boat_tag_b: '10: Torre ATC (Alt+N)',
      china_sub: 'Boost Suave (11) / Recuar (12)',
      china_tag_a: '11: Boost (LShift)',
      china_tag_b: '12: Recuar (S)',
      flaps_sub: 'Cruise (22) / VTOL Carga (23)',
      flaps_tag_a: '22: Cruise (C)',
      flaps_tag_b: '23: VTOL Pesado (K)'
    },
    mappings: {
      ...BASE_MAPPINGS_JS,
      "EAC_ON": { "key": "K", "modifiers": ["ALT"], "desc": "Abrir/Fechar Rampas e Portas Exteriores (Alt+K)", "hold_ms": 60 },
      "EAC_OFF": { "key": "K", "modifiers": ["ALT"], "desc": "Fechar Rampas e Portas Exteriores (Alt+K)", "hold_ms": 60 },
      "BOAT_FWD": { "key": "B", "modifiers": [], "desc": "Modo Quantum / Spool de Rota (B)", "hold_ms": 60 },
      "BOAT_AFT": { "key": "N", "modifiers": ["ALT"], "desc": "Chamar Torre ATC / Hangar (Alt+N)", "hold_ms": 80 },
      "LTB_PRESS": { "key": "N", "modifiers": [], "desc": "AutoLand / Aterragem Automática no Pad (Hold N)", "hold_ms": 1200 }
    }
  },
  ground: {
    id: 'ground',
    name: '🚜 Veículos Terrestres',
    description: 'Controlo dedicado para Rovers e Tanques (Ursa, Nova Tonk, Spartan, Cyclone) com travão de mão (Space), faróis e torre.',
    icon: '🚜',
    borderColor: '#ff7733',
    afterburner_auto_boost: false,
    split_throttle_mode: 'speed_limiter',
    slider_label: 'LIMITADOR TERRESTRE (Slider 1):',
    curve_type: 'expo',
    curve_exponent: 1.5,
    highlights: 'EAC: Faróis Veículo(L) • SPDBRK AFT: Travão de Mão(Space) • BOAT: Centrar Torre(R)/Scan(V) • CHINA: Boost/Ré',
    ui_cards: {
      eac_sub: 'Faróis do Veículo Terrestre',
      eac_tag: 'ARM/OFF: Faróis ON/OFF (L)',
      spdbrk_sub: 'Cruise (07) / Travão de Mão (08)',
      spdbrk_tag_a: '07: Cruise (C)',
      spdbrk_tag_b: '08: Travão Mão (Space)',
      boat_sub: 'Centrar Torre (09) / Scan (10)',
      boat_tag_a: '09: Centrar Torre (R)',
      boat_tag_b: '10: Modo Scan (V)',
      china_sub: 'Boost Rover (11) / Marcha-Atrás (12)',
      china_tag_a: '11: Turbo (LShift)',
      china_tag_b: '12: Marcha-Atrás (S)',
      flaps_sub: 'Motor ON (22) / Sistemas OFF (23)',
      flaps_tag_a: '22: Motor ON (I)',
      flaps_tag_b: '23: Power OFF (U)'
    },
    mappings: {
      ...BASE_MAPPINGS_JS,
      "SPDBRK_FWD": { "key": "C", "modifiers": [], "desc": "Cruise / Marcha Constante Terrestre (C)", "hold_ms": 60 },
      "SPDBRK_AFT": { "key": "SPACE", "modifiers": [], "desc": "Travão de Mão Terrestre / Paragem (Space)", "hold_ms": 80 },
      "EAC_ON": { "key": "L", "modifiers": [], "desc": "Ligar Faróis do Veículo Terrestre (L)", "hold_ms": 60 },
      "EAC_OFF": { "key": "L", "modifiers": [], "desc": "Desligar Faróis do Veículo Terrestre (L)", "hold_ms": 60 },
      "BOAT_FWD": { "key": "R", "modifiers": [], "desc": "Centrar Torre do Tanque / Gimbal Lock (R)", "hold_ms": 60 },
      "BOAT_AFT": { "key": "V", "modifiers": [], "desc": "Modo Scan Terrestre (V)", "hold_ms": 60 },
      "FLAPS_UP": { "key": "I", "modifiers": [], "desc": "Ligar Motor do Veículo (I)", "hold_ms": 60 },
      "FLAPS_DN": { "key": "U", "modifiers": [], "desc": "Desligar Sistemas do Veículo (U)", "hold_ms": 60 }
    }
  }
};

// Profile Selection
function selectProfile(profileId) {
  initAudio();
  playCockpitSound('chirp');

  const localProf = CLIENT_PROFILES[profileId] || CLIENT_PROFILES.combat;
  applyProfileData(profileId, localProf);

  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_profile', profile: profileId }));
  } else {
    const nowStr = new Date().toLocaleTimeString('pt-PT', { hour12: false });
    appendLog(nowStr, `Perfil alterado para: ${localProf.name}`, `${localProf.icon} ${localProf.highlights}`);
  }
}

function rescanHardware() {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'rescan_hardware' }));
  }
}

// WebSocket Connection Management
function connectWebSocket() {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const wsUrl = `${protocol}//${window.location.host}/ws`;

  ws = new WebSocket(wsUrl);

  ws.onopen = () => {
    console.log('[Warthog SC] WebSocket conectado.');
    if (window._waitingForUpdateRestart && window._updateRestartSawDisconnect) {
      window.location.reload();
      return;
    }
    appendLog('SISTEMA', 'Ponte WebSocket ligada ao motor DirectInput/WinMM.');
  };

  ws.onmessage = (event) => {
    try {
      const data = JSON.parse(event.data);
      handleServerMessage(data);
    } catch (e) {
      console.error('Erro ao analisar mensagem WS:', e);
    }
  };

  ws.onclose = () => {
    if (window._waitingForUpdateRestart) {
      window._updateRestartSawDisconnect = true;
    }
    console.warn('[Warthog SC] Ligação perdida. A reconectar em 2s...');
    setTimeout(connectWebSocket, 2000);
  };
}

// Message Dispatcher
function handleServerMessage(data) {
  switch (data.type) {
    case 'device_status':
      updateHardwarePods(data.stick, data.throttle, data.sc_live, data.sc_running, data.stick_name, data.throttle_name);
      break;

    case 'cutoff_event':
      updateCutoffBadge(data.left, data.right);
      break;

    case 'hardware_catalog':
      window.cachedCatalog = data;
      renderFullHardwareCatalog(data);
      break;

    case 'shift_event':
      updateShiftLayer(data.active);
      break;

    case 'afterburner_event':
      updateAfterburnerState(data.active);
      break;

    case 'led_status':
      updateBaseLeds(data.leds, data.brightness);
      break;

    case 'x56_rgb_status':
      applyX56RgbStatus(data);
      break;

    case 'modes_state':
      applyModesState(data);
      break;

    case 'input_mode_status':
      applyInputModeStatus(data);
      break;

    case 'active_loops_status':
      applyActiveLoopsStatus(data.loops || []);
      break;

    case 'backup_imported':
      onBackupImported(data);
      break;

    case 'profile_changed':
      applyProfileData(data.profile_id, data.profile_data);
      announceProfileVoice(data.profile_id);
      break;

    case 'switch_event':
      updateSwitchUI(data);
      highlightCatalogButton(data.device, data.button, data.is_down);
      logHardwareButton(data);
      break;

    case 'hat_event':
      updateHatUI(data);
      logHardwareHat(data);
      break;

    case 'ghost_event':
      logGhostEvent(data);
      break;

    case 'initial_throttle_state':
      applyInitialThrottleState(data);
      break;

    case 'axis_event':
      updateAxisTelemetry(data);
      break;

    case 'log':
      appendLog(data.timestamp, data.text, data.key_hit);
      {
        let actId = data.action_id;
        if (!actId && data.text) {
          const m = data.text.match(/\[([A-Za-z0-9_:-]+)\]/);
          if (m) actId = m[1];
        }
        if (actId) triggerShipVoiceForAction(actId, data.desc || data.key_hit || '');
      }
      break;

    case 'macros_updated':
      cachedMacros = data.macros || {};
      renderMacrosList();
      populateMacroSelects();
      renderVisualMapping();
      renderMatrixRows();
      break;

    case 'voice_settings_updated':
      applyVoiceSettings(data.voice_settings);
      break;

    case 'hotas_info':
      applyHotasInfo(data);
      break;

    case 'update_status':
      applyUpdateStatus(data);
      break;

    case 'update_applying':
      onUpdateApplying(data);
      break;

    case 'update_applied':
      onUpdateApplied(data);
      break;

    case 'axis_calibration_updated':
      applyAxisCalibrationData(data.axis_calibration);
      break;

    case 'update_result':
      onGitHubUpdateResult(data);
      break;

    case 'diagnosis':
      renderDiagnosis(data);
      break;

    case 'profile_install_result':
      onProfileInstallResult(data);
      break;

    case 'config':
      populateConfig(data.config);
      if (data.config && data.config.app_version) {
        const hv = document.getElementById('app-version-tag');
        if (hv) hv.textContent = 'v' + data.config.app_version;
      }
      break;

    case 'mapping_updated':
      onMappingUpdated(data);
      break;

    case 'sc_telemetry_update':
      applyScTelemetryUpdate(data);
      break;

    case 'sc_grpc_env_result':
      onScGrpcEnvResult(data);
      break;

    case 'razer_status':
      applyRazerStatus(data);
      break;

    case 'ambilight_status':
      applyAmbilightStatus(data);
      break;

    case 'reactive_lighting_status':
      applyReactiveLightingStatus(data);
      break;

    case 'rgb_conflicts_report':
      applyRgbConflictsReport(data);
      break;

    case 'star_inventory_state':
      applyStarInventoryServerState(data);
      break;

    case 'star_inventory_qty_prompt':
      openStarInventoryQtyPrompt(data);
      break;

    case 'star_inventory_catalog_updated':
      onStarInventoryCatalogUpdated(data);
      break;

    case 'star_inventory_catalog_item_resolved':
      onStarInventoryCatalogItemResolved(data);
      break;

    case 'diag_live':
      applyJoyDiagLive(data);
      break;

    case 'diag_report':
      applyJoyDiagReport(data.report);
      break;

    case 'diag_system_probe':
      applyJoyDiagSystemProbe(data.system, data.context);
      break;

    case 'rgb_conflict_action_result':
      onRgbConflictActionResult(data);
      break;
  }
}

// Hardware & Process Status Pods
function updateHardwarePods(stick, throttle, scLive, scRunning, stickName, throttleName) {
  const podStick = document.getElementById('pod-stick');
  const podThrottle = document.getElementById('pod-throttle');
  const podScProc = document.getElementById('pod-sc-proc');
  const scProcText = document.getElementById('sc-proc-text');

  if (stick) {
    podStick.className = 'pod-badge online';
    podStick.title = stickName || 'Joystick - HOTAS Warthog Conectado';
  } else {
    podStick.className = 'pod-badge offline';
  }

  if (throttle) {
    podThrottle.className = 'pod-badge online';
    podThrottle.title = throttleName || 'Throttle - HOTAS Warthog Conectada';
  } else {
    podThrottle.className = 'pod-badge offline';
  }

  if (scRunning) {
    podScProc.className = 'pod-badge online';
    scProcText.textContent = 'SC.EXE: ONLINE';
  } else {
    podScProc.className = 'pod-badge offline';
    scProcText.textContent = 'SC.EXE: FECHADO';
  }
}

// Idle Cutoff Detent Status Badge (Buttons 29 & 30)
function updateCutoffBadge(cutLeft, cutRight) {
  const badge = document.getElementById('cutoff-badge');
  if (!badge) return;

  if (cutLeft || cutRight) {
    const which = (cutLeft && cutRight) ? 'AMBAS AS MANETES (BTN 29+30)' : (cutLeft ? 'MANETE ESQ. (BTN 29)' : 'MANETE DIR. (BTN 30)');
    badge.style.background = 'rgba(255, 170, 0, 0.18)';
    badge.style.color = 'var(--neon-amber)';
    badge.style.borderColor = 'rgba(255, 170, 0, 0.5)';
    badge.textContent = `⚠️ CUTOFF OFF ATIVO: ${which} — AVANCE PARA IDLE PARA LIBERTAR OS THRUSTERS`;
    playCockpitSound('alert');
  } else {
    badge.style.background = 'rgba(0, 230, 118, 0.12)';
    badge.style.color = 'var(--neon-green)';
    badge.style.borderColor = 'rgba(0, 230, 118, 0.35)';
    badge.textContent = '✅ DETENTOR IDLE: LIVRE (PROPULSORES ATIVOS)';
  }
}

function getThrottleButtonActionId(bNum) {
  const map = {
    1: 'SLEW_PUSH_PRESS', 2: 'MIC_PUSH_PRESS', 3: 'MIC_UP_PRESS', 4: 'MIC_RIGHT_PRESS',
    5: 'MIC_DOWN_PRESS', 6: 'MIC_LEFT_PRESS', 7: 'SPDBRK_FWD', 8: 'SPDBRK_AFT',
    9: 'BOAT_FWD', 10: 'BOAT_AFT', 11: 'CHINA_FWD_PRESS', 12: 'CHINA_AFT_PRESS',
    13: 'PINKY_FWD', 14: 'PINKY_AFT', 15: 'LTB_PRESS', 16: 'FUEL_L_ON',
    17: 'FUEL_R_ON', 18: 'ENG_L_MOTOR', 19: 'ENG_R_MOTOR', 20: 'APU_ON',
    21: 'LDGHORN_PRESS', 22: 'FLAPS_UP', 23: 'FLAPS_DN', 24: 'EAC_ON',
    25: 'RDR_ALTM_ON', 26: 'AP_ENGAGE_PRESS', 27: 'AP_PATH', 28: 'AP_ALT',
    29: 'IDLE_R_OFF', 30: 'IDLE_L_OFF', 31: 'ENG_L_IGN', 32: 'ENG_R_IGN'
  };
  return map[bNum] || null;
}

// Render Full Catalog of 19 Stick Buttons + 32 Throttle Buttons
function renderFullHardwareCatalog(cat) {
  const stickBox = document.getElementById('full-stick-catalog');
  const throttleBox = document.getElementById('full-throttle-catalog');

  if (stickBox && cat.stick_buttons) {
    let html = '';
    // Axes
    for (const [axId, ax] of Object.entries(cat.stick_axes || {})) {
      html += `
        <div class="callout-item" style="border-left-color: var(--neon-green);">
          <div class="callout-num" style="color: var(--neon-green); min-width: 65px;">${axId}</div>
          <div>
            <div class="callout-name">${ax.name} ➔ <code style="color:var(--neon-cyan)">${ax.sc_action}</code></div>
            <div class="callout-desc">${ax.desc}</div>
          </div>
        </div>`;
    }
    // Hats
    for (const [hatId, h] of Object.entries(cat.stick_hats || {})) {
      html += `
        <div class="callout-item" style="border-left-color: var(--neon-cyan); justify-content: space-between;">
          <div style="display: flex; gap: 12px; align-items: center;">
            <div class="callout-num" style="min-width: 65px;">POV</div>
            <div>
              <div class="callout-name">${h.name} (${h.key}) ➔ <code style="color:var(--neon-cyan)">${h.sc_action}</code></div>
              <div class="callout-desc">${h.desc}</div>
            </div>
          </div>
          <button class="edit-btn-pill" onclick="openKeyEditorModal('TRIM_HAT_UP')" title="Configurar teclas do Trim Hat">✏️</button>
        </div>`;
    }
    // All 19 Buttons
    for (const [bNum, b] of Object.entries(cat.stick_buttons)) {
      const isShiftBtn = (bNum === '4');
      const borderCol = isShiftBtn ? 'var(--neon-amber)' : 'rgba(0, 210, 255, 0.45)';
      const actId = `STICK_BTN_${bNum}`;
      html += `
        <div id="cat-stick-btn-${bNum}" class="callout-item" style="border-left-color: ${borderCol}; transition: all 0.15s; justify-content: space-between;">
          <div style="display: flex; gap: 12px; align-items: center;">
            <div class="callout-num" style="min-width: 65px; ${isShiftBtn ? 'color:var(--neon-amber)' : ''}">BTN ${String(bNum).padStart(2, '0')}</div>
            <div>
              <div class="callout-name">${b.name} ➔ <code style="color:var(--neon-cyan)">${b.sc_action}</code></div>
              <div class="callout-desc">${b.desc} <span style="color:var(--neon-amber)">| +Shift: ${b.shift_desc}</span></div>
            </div>
          </div>
          <button class="edit-btn-pill" onclick="openKeyEditorModal('${actId}')" title="Editar tecla deste botão do manche">✏️</button>
        </div>`;
    }
    stickBox.innerHTML = html;
  }

  if (throttleBox && cat.throttle_buttons) {
    let html = '';
    // Axes
    for (const [axId, ax] of Object.entries(cat.throttle_axes || {})) {
      html += `
        <div class="callout-item" style="border-left-color: var(--neon-green);">
          <div class="callout-num" style="color: var(--neon-green); min-width: 65px;">${axId}</div>
          <div>
            <div class="callout-name">${ax.name} ➔ <code style="color:var(--neon-cyan)">${ax.sc_action}</code></div>
            <div class="callout-desc">${ax.desc}</div>
          </div>
        </div>`;
    }
    // Hats
    for (const [hatId, h] of Object.entries(cat.throttle_hats || {})) {
      html += `
        <div class="callout-item" style="border-left-color: var(--neon-cyan); justify-content: space-between;">
          <div style="display: flex; gap: 12px; align-items: center;">
            <div class="callout-num" style="min-width: 65px;">HAT</div>
            <div>
              <div class="callout-name">${h.name} (${h.key}) ➔ <code style="color:var(--neon-cyan)">${h.sc_action}</code></div>
              <div class="callout-desc">${h.desc}</div>
            </div>
          </div>
          <button class="edit-btn-pill" onclick="openKeyEditorModal('COOLIE_UP')" title="Configurar Coolie Hat">✏️</button>
        </div>`;
    }
    // All 32 Buttons
    for (const [bNum, b] of Object.entries(cat.throttle_buttons)) {
      const isCutoff = (bNum === '29' || bNum === '30');
      const borderCol = isCutoff ? 'var(--neon-amber)' : 'rgba(0, 210, 255, 0.45)';
      const actId = getThrottleButtonActionId(Number(bNum));
      const editBtn = actId ? `<button class="edit-btn-pill" onclick="openKeyEditorModal('${actId}')" title="Editar tecla deste interruptor da manete">✏️</button>` : '';
      html += `
        <div id="cat-throttle-btn-${bNum}" class="callout-item" style="border-left-color: ${borderCol}; transition: all 0.15s; justify-content: space-between;">
          <div style="display: flex; gap: 12px; align-items: center;">
            <div class="callout-num" style="min-width: 65px; ${isCutoff ? 'color:var(--neon-amber)' : ''}">BTN ${String(bNum).padStart(2, '0')}</div>
            <div>
              <div class="callout-name">${b.name} ➔ <code style="color:var(--neon-cyan)">${b.sc_action || 'Interno'}</code></div>
              <div class="callout-desc">${b.desc}</div>
            </div>
          </div>
          ${editBtn}
        </div>`;
    }
    throttleBox.innerHTML = html;
  }
  renderVisualMapping();
}

// ==============================================================================
// VISUAL DUAL JOYSTICK MAPPING STUDIO (STICK & THROTTLE)
// ==============================================================================

const STICK_VISUAL_GROUPS = [
  {
    title: '🎯 Gatilhos & Alavancas Frontais',
    color: 'cyan',
    items: [
      { id: '1', actionId: 'STICK_BTN_1', num: 'BTN 01', name: 'TG1 (Gatilho 1º Estágio)', desc: 'Disparo Primário / Laser Mineração (Armas 1)' },
      { id: '6', actionId: 'STICK_BTN_6', num: 'BTN 06', name: 'TG2 (Gatilho 2º Estágio)', desc: 'Fogo Total Grupos 1 + 2' },
      { id: '2', actionId: 'STICK_BTN_2', num: 'BTN 02', name: 'S2 (Weapon Release)', desc: 'Travar e Lançar Mísseis / Bomba' },
      { id: '3', actionId: 'STICK_BTN_3', num: 'BTN 03', name: 'S3 (Nosewheel Steering)', desc: 'Alternar Modo Gimbal / Igualar Velocidade' },
      { id: '4', actionId: 'STICK_BTN_4', num: 'BTN 04', name: 'S4 (Pinky Lever)', desc: '⚡ SHIFT LAYER GLOBAL + Decoupled (Alt+C)', special: 'amber' },
      { id: '5', actionId: 'STICK_BTN_5', num: 'BTN 05', name: 'S1 (Master Mode)', desc: 'Alternar Master Mode SCM / NAV (B)' }
    ]
  },
  {
    title: '🧭 Trim Hat (POV Hat 8-Way)',
    color: 'cyan',
    items: [
      { hatDir: 'up', actionId: 'TRIM_HAT_UP', num: 'POV ▲', name: 'Trim Hat Cima (H1U)', desc: 'Capacitores: Energia Propulsores (F6)' },
      { hatDir: 'right', actionId: 'TRIM_HAT_RIGHT', num: 'POV ▶', name: 'Trim Hat Dir. (H1R)', desc: 'Capacitores: Energia Escudos (F7)' },
      { hatDir: 'down', actionId: 'TRIM_HAT_DOWN', num: 'POV ▼', name: 'Trim Hat Baixo (H1D)', desc: 'Capacitores: Equilibrar Energia (F8)' },
      { hatDir: 'left', actionId: 'TRIM_HAT_LEFT', num: 'POV ◀', name: 'Trim Hat Esq. (H1L)', desc: 'Capacitores: Energia Armas (F5)' }
    ]
  },
  {
    title: '🎯 TMS Hat (Target Management Switch)',
    color: 'cyan',
    items: [
      { id: '7', actionId: 'STICK_BTN_7', num: 'BTN 07', name: 'TMS UP (H2U)', desc: 'Selecionar Alvo sob a Mira (T)' },
      { id: '8', actionId: 'STICK_BTN_8', num: 'BTN 08', name: 'TMS RIGHT (H2R)', desc: 'Próximo Alvo Hostil (5)' },
      { id: '9', actionId: 'STICK_BTN_9', num: 'BTN 09', name: 'TMS DOWN (H2D)', desc: 'Alvo Hostil Mais Próximo / Atacante (4)' },
      { id: '10', actionId: 'STICK_BTN_10', num: 'BTN 10', name: 'TMS LEFT (H2L)', desc: 'Alvo Hostil Anterior' }
    ]
  },
  {
    title: '📡 DMS Hat (Display Management Switch)',
    color: 'cyan',
    items: [
      { id: '11', actionId: 'STICK_BTN_11', num: 'BTN 11', name: 'DMS UP (H3U)', desc: 'Ping de Radar (Tab) + Foco Scan' },
      { id: '12', actionId: 'STICK_BTN_12', num: 'BTN 12', name: 'DMS RIGHT (H3R)', desc: 'Próximo Alvo Geral (7)' },
      { id: '13', actionId: 'STICK_BTN_13', num: 'BTN 13', name: 'DMS DOWN (H3D)', desc: 'Diminuir Foco Scan / Escudos Centro' },
      { id: '14', actionId: 'STICK_BTN_14', num: 'BTN 14', name: 'DMS LEFT (H3L)', desc: 'Alvo Geral Anterior' }
    ]
  },
  {
    title: '🛡️ CMS Hat (Countermeasures Switch)',
    color: 'cyan',
    items: [
      { id: '15', actionId: 'STICK_BTN_15', num: 'BTN 15', name: 'CMS UP (H4U)', desc: 'Lançar Campo de Ruído / Chaff (J)' },
      { id: '16', actionId: 'STICK_BTN_16', num: 'BTN 16', name: 'CMS RIGHT (H4R)', desc: 'Aumentar Salva Decoy / Próximo Míssil' },
      { id: '17', actionId: 'STICK_BTN_17', num: 'BTN 17', name: 'CMS DOWN (H4D)', desc: 'Lançar Flare / Decoy (H)' },
      { id: '18', actionId: 'STICK_BTN_18', num: 'BTN 18', name: 'CMS LEFT (H4L)', desc: 'Diminuir Salva Decoy' },
      { id: '19', actionId: 'STICK_BTN_19', num: 'BTN 19', name: 'CMS PUSH (H4P)', desc: 'Salva de Pânico Contramedidas + Míssil Extra' }
    ]
  },
  {
    title: '📈 Eixos Analógicos Magnéticos H.E.A.R.T (16-Bit)',
    color: 'green',
    items: [
      { num: 'EIXO X', actionId: 'STICK_AXIS_X', name: 'Eixo X (js1_x - Rolar / Roll)', desc: 'Inclinação Lateral Suave 16-Bit', isAxis: true },
      { num: 'EIXO Y', actionId: 'STICK_AXIS_Y', name: 'Eixo Y (js1_y - Arfagem / Pitch)', desc: 'Cabrar e Picar 16-Bit', isAxis: true }
    ]
  }
];

const THROTTLE_VISUAL_GROUPS = [
  {
    title: '🕹️ Punhos das Manetes (Throttle Handles)',
    color: 'amber',
    items: [
      { id: '1', actionId: 'SLEW_PUSH_PRESS', num: 'BTN 01', name: 'SC (Slew Push)', desc: 'Igualar Velocidade Alvo / Interação (F)' },
      { id: '2', actionId: 'MIC_PUSH_PRESS', num: 'BTN 02', name: 'MSP (Mic Push)', desc: 'Push-to-Talk VOIP (Num +)' },
      { id: '3', actionId: 'MIC_UP_PRESS', num: 'BTN 03', name: 'MSU (Mic Up)', desc: 'Alternar Modo Scan (V)' },
      { id: '4', actionId: 'MIC_RIGHT_PRESS', num: 'BTN 04', name: 'MSR (Mic Right)', desc: 'Câmara 3ª Pessoa (F4)' },
      { id: '5', actionId: 'MIC_DOWN_PRESS', num: 'BTN 05', name: 'MSD (Mic Down)', desc: 'Modo Mineração / Salvage (M)' },
      { id: '6', actionId: 'MIC_LEFT_PRESS', num: 'BTN 06', name: 'MSL (Mic Left)', desc: 'Disponível / Personalizado' },
      { id: '7', actionId: 'SPDBRK_FWD', num: 'BTN 07', name: 'SPDF (Speedbrake FWD)', desc: 'Cruise Control ON/OFF (C)' },
      { id: '8', actionId: 'SPDBRK_AFT', num: 'BTN 08', name: 'SPDB (Speedbrake AFT)', desc: 'Travão Espacial (Space Brake - X)' },
      { id: '9', actionId: 'BOAT_FWD', num: 'BTN 09', name: 'BSF (Boat FWD)', desc: 'Quantum Mode / NAV (B)' },
      { id: '10', actionId: 'BOAT_AFT', num: 'BTN 10', name: 'BSB (Boat AFT)', desc: 'Regressar Modo SCM / Armas (B)' },
      { id: '11', actionId: 'CHINA_FWD_PRESS', num: 'BTN 11', name: 'CHF (China Hat FWD)', desc: 'Boost / Pós-Combustão (LShift)' },
      { id: '12', actionId: 'CHINA_AFT_PRESS', num: 'BTN 12', name: 'CHB (China Hat AFT)', desc: 'Inverter Propulsão / Recuar (S)' },
      { id: '13', actionId: 'PINKY_FWD', num: 'BTN 13', name: 'PSF (Pinky FWD)', desc: 'Faróis da Nave (L)' },
      { id: '14', actionId: 'PINKY_AFT', num: 'BTN 14', name: 'PSB (Pinky AFT)', desc: 'Luzes de Cabine' },
      { id: '15', actionId: 'LTB_PRESS', num: 'BTN 15', name: 'LTB (Left Throttle Btn)', desc: 'Flight Ready (Alt+R) / Autoland (N)' }
    ]
  },
  {
    title: '🕹️ Coolie Hat (Strafe 4-Way)',
    color: 'amber',
    items: [
      { hatDir: 'up', actionId: 'COOLIE_UP', num: 'HAT ▲', name: 'Coolie Hat UP (CSU)', desc: 'Propulsor Vertical: Subir (Space)' },
      { hatDir: 'right', actionId: 'COOLIE_RIGHT', num: 'HAT ▶', name: 'Coolie Hat RIGHT (CSR)', desc: 'Guiada Direita / Strafe (D)' },
      { hatDir: 'down', actionId: 'COOLIE_DOWN', num: 'HAT ▼', name: 'Coolie Hat DOWN (CSD)', desc: 'Propulsor Vertical: Descer (LCtrl)' },
      { hatDir: 'left', actionId: 'COOLIE_LEFT', num: 'HAT ◀', name: 'Coolie Hat LEFT (CSL)', desc: 'Guiada Esquerda / Strafe (A)' }
    ]
  },
  {
    title: '🎛️ Consola da Base (Interruptores Físicos)',
    color: 'amber',
    items: [
      { id: '16', actionId: 'FUEL_L_ON', num: 'BTN 16', name: 'EFLNORM (Fuel Left)', desc: 'Energia dos Propulsores ON/OFF (I)' },
      { id: '17', actionId: 'FUEL_R_ON', num: 'BTN 17', name: 'EFRNORM (Fuel Right)', desc: 'Energia das Armas ON/OFF (P)' },
      { id: '18', actionId: 'ENG_L_MOTOR', num: 'BTN 18', name: 'EOLMOTOR (Eng L Motor)', desc: 'Desligar Propulsores (I)' },
      { id: '31', actionId: 'ENG_L_IGN', num: 'BTN 31', name: 'EOLIGN (Eng L IGN)', desc: 'Limpar Visor Capacete (Alt+X)' },
      { id: '19', actionId: 'ENG_R_MOTOR', num: 'BTN 19', name: 'EORMOTOR (Eng R Motor)', desc: 'Desligar Armas (P)' },
      { id: '32', actionId: 'ENG_R_IGN', num: 'BTN 32', name: 'EORIGN (Eng R IGN)', desc: 'Ejetar Nave (Alt+Y)' },
      { id: '20', actionId: 'APU_ON', num: 'BTN 20', name: 'APUON (APU Start)', desc: 'Flight Ready (Alt+R) / Energia Geral' },
      { id: '21', actionId: 'LDGHORN_PRESS', num: 'BTN 21', name: 'LDGH (Horn / ATC)', desc: 'Chamar Torre ATC / Aterragem (Alt+N)' },
      { id: '22', actionId: 'FLAPS_UP', num: 'BTN 22', name: 'FLAPU (Flaps UP)', desc: 'Cruise Control (C) / Retrair Trem' },
      { id: '23', actionId: 'FLAPS_DN', num: 'BTN 23', name: 'FLAPD (Flaps DOWN)', desc: 'Modo VTOL / Hover (K)' },
      { id: '24', actionId: 'EAC_ON', num: 'BTN 24', name: 'EACON (EAC ARM)', desc: 'Energia Geral / Escudos (U)' },
      { id: '25', actionId: 'RDR_ALTM_ON', num: 'BTN 25', name: 'RDRNRM (Radar Altimeter)', desc: 'Trem de Aterragem (N)' },
      { id: '26', actionId: 'AP_ENGAGE_PRESS', num: 'BTN 26', name: 'APENG (Autopilot Btn)', desc: 'Chamar Torre ATC (Alt+N)' },
      { id: '27', actionId: 'AP_PATH', num: 'BTN 27', name: 'APPAT (AP PATH)', desc: 'Abrir Todas as Portas Exteriores (Alt+K)' },
      { id: '28', actionId: 'AP_ALT', num: 'BTN 28', name: 'APALT (AP ALT)', desc: 'Trancar Todas as Portas (Alt+L)' }
    ]
  },
  {
    title: '🛑 Detentores Físicos de Corte (Idle Cutoff)',
    color: 'amber',
    items: [
      { id: '29', actionId: 'IDLE_R_OFF', num: 'BTN 29', name: 'IDLEROFF (Cutoff Dir.)', desc: 'Detentor OFF Manete Direita (Debounce 350ms)' },
      { id: '30', actionId: 'IDLE_L_OFF', num: 'BTN 30', name: 'IDLELOFF (Cutoff Esq.)', desc: 'Detentor OFF Manete Esquerda (Debounce 350ms)' }
    ]
  },
  {
    title: '🚀 Eixos Analógicos & Fricção da Manete',
    color: 'green',
    items: [
      { num: 'EIXO Z', actionId: 'THR_Z', name: 'Eixo Z (js2_z - Manete Esq.)', desc: 'Propulsão Longitudinal Principal', isAxis: true },
      { num: 'EIXO Rz', actionId: 'THR_RZ', name: 'Eixo Rz (js2_rotz - Manete Dir.)', desc: 'Aceleração Sincronizada (Sem Conflito)', isAxis: true },
      { num: 'SLIDER 1', actionId: 'THR_SLIDER', name: 'Slider 1 (js2_slider1 - Fricção)', desc: 'Limitador de Velocidade / Laser', isAxis: true },
      { num: 'SLEW X', actionId: 'THR_SCX', name: 'Eixo X Mini-Stick (js2_x)', desc: 'Strafe Lateral Analógico', isAxis: true },
      { num: 'SLEW Y', actionId: 'THR_SCY', name: 'Eixo Y Mini-Stick (js2_y)', desc: 'Strafe Vertical Analógico', isAxis: true }
    ]
  }
];

// ==============================================================================
// LOGITECH G / SAITEK X56 RHINO — GRUPOS E BOTÕES REAIS DO VISUAL MAP
// ==============================================================================
const X56_STICK_VISUAL_GROUPS = [
  {
    title: '🎯 Gatilho, Botões Principais & Pinky Lever (X56 Stick)',
    color: 'cyan',
    items: [
      { id: '1', actionId: 'X56_STK_1', num: 'BTN 01', name: 'Trigger (Gatilho)', desc: 'Disparo Primário Armas Grupo 1 (Nativo SC)' },
      { id: '2', actionId: 'X56_STK_2', num: 'BTN 02', name: 'Botão A (Topo)', desc: 'Travar e Lançar Mísseis (Nativo SC)' },
      { id: '3', actionId: 'X56_STK_3', num: 'BTN 03', name: 'Botão B (Lateral Polegar)', desc: 'Alternar Gimbal / Armas Grupo 2 (Nativo SC)' },
      { id: '4', actionId: 'X56_STK_4', num: 'BTN 04', name: 'Botão C (C-Stick Push)', desc: 'Alternar Master Mode SCM / NAV (B)' },
      { id: '5', actionId: 'X56_STK_5', num: 'BTN 05', name: 'Botão D (Polegar Inferior)', desc: 'Alternar Voo Decoupled (Alt+C)' },
      { id: '6', actionId: 'X56_STK_6', num: 'BTN 06', name: 'Pinky Lever (Alavanca Metálica)', desc: '⚡ SHIFT LAYER GLOBAL (Segurar para 2ª camada)', special: 'amber' }
    ]
  },
  {
    title: '🧭 POV Hat Superior (8-Way — Capacitores)',
    color: 'cyan',
    items: [
      { hatDir: 'up', actionId: 'TRIM_HAT_UP', num: 'POV ▲', name: 'POV Hat Cima', desc: 'Capacitores: Energia Propulsores (F6)' },
      { hatDir: 'right', actionId: 'TRIM_HAT_RIGHT', num: 'POV ▶', name: 'POV Hat Direita', desc: 'Capacitores: Energia Escudos (F7)' },
      { hatDir: 'down', actionId: 'TRIM_HAT_DOWN', num: 'POV ▼', name: 'POV Hat Baixo', desc: 'Capacitores: Equilibrar Energia (F8)' },
      { hatDir: 'left', actionId: 'TRIM_HAT_LEFT', num: 'POV ◀', name: 'POV Hat Esquerda', desc: 'Capacitores: Energia Armas (F5)' }
    ]
  },
  {
    title: '🎯 H1 Hat (Alvos & Combate)',
    color: 'cyan',
    items: [
      { id: '7', actionId: 'X56_STK_7', num: 'BTN 07', name: 'H1 Cima', desc: 'Selecionar Alvo sob a Mira (T)' },
      { id: '8', actionId: 'X56_STK_8', num: 'BTN 08', name: 'H1 Direita', desc: 'Próximo Alvo Hostil (5)' },
      { id: '9', actionId: 'X56_STK_9', num: 'BTN 09', name: 'H1 Baixo', desc: 'Alvo Hostil Mais Próximo (4)' },
      { id: '10', actionId: 'X56_STK_10', num: 'BTN 10', name: 'H1 Esquerda', desc: 'Próximo Alvo Geral (7)' }
    ]
  },
  {
    title: '🛡️ H2 Hat (Radar & Contramedidas)',
    color: 'cyan',
    items: [
      { id: '11', actionId: 'X56_STK_11', num: 'BTN 11', name: 'H2 Cima', desc: 'Ping de Radar (Tab)' },
      { id: '12', actionId: 'X56_STK_12', num: 'BTN 12', name: 'H2 Direita', desc: 'Campo de Ruído / Chaff (J)' },
      { id: '13', actionId: 'X56_STK_13', num: 'BTN 13', name: 'H2 Baixo', desc: 'Lançar Flare / Decoy (H)' },
      { id: '14', actionId: 'X56_STK_14', num: 'BTN 14', name: 'H2 Esquerda', desc: 'Equilibrar Escudos (Num 5)' }
    ]
  },
  {
    title: '📈 Eixos Analógicos X56 Stick (Roll / Pitch / Twist Yaw)',
    color: 'green',
    items: [
      { num: 'EIXO X', actionId: 'STICK_AXIS_X', name: 'Eixo X (js1_x — Roll)', desc: 'Rolamento Lateral da Nave', isAxis: true },
      { num: 'EIXO Y', actionId: 'STICK_AXIS_Y', name: 'Eixo Y (js1_y — Pitch)', desc: 'Arfagem (Subir / Descer Nariz)', isAxis: true },
      { num: 'TWIST Rz', actionId: 'STICK_AXIS_RZ', name: 'Torção Rz (js1_rotz — Twist Yaw)', desc: 'Guiada Integrada por Torção do Manche', isAxis: true }
    ]
  }
];

const X56_THROTTLE_VISUAL_GROUPS = [
  {
    title: '🎚️ Seletor Rotativo MODE (M1 / M2 / S1) & Slide SLD',
    color: 'amber',
    items: [
      { id: '34', actionId: 'X56_THR_34', num: 'BTN 34', name: 'MODE M1 (Seletor Modo 1)', desc: 'Troca p/ Perfil ⚔️ Combate (ou tecla/macro personalizada)' },
      { id: '35', actionId: 'X56_THR_35', num: 'BTN 35', name: 'MODE M2 (Seletor Modo 2)', desc: 'Troca p/ Perfil ⛏️ Mineração (ou tecla/macro personalizada)' },
      { id: '36', actionId: 'X56_THR_36', num: 'BTN 36', name: 'MODE S1 (Seletor Modo 3)', desc: 'Troca p/ Perfil 📦 Carga (ou tecla/macro personalizada)' },
      { id: '33', actionId: 'X56_THR_33', num: 'BTN 33', name: 'SLD (Slide Switch Cinzento)', desc: 'Alternar Quantum / NAV (B)' }
    ]
  },
  {
    title: '🕹️ Punho da Manete X56 (Botões E / F / G / I / H / K1 / Scroll)',
    color: 'amber',
    items: [
      { id: '1', actionId: 'X56_THR_1', num: 'BTN 01', name: 'Botão E (Punho Sup.)', desc: 'Boost / Pós-Combustão (Hold LShift)' },
      { id: '2', actionId: 'X56_THR_2', num: 'BTN 02', name: 'Botão F (Rotativo Topo)', desc: 'Cruise Control ON/OFF (C)' },
      { id: '3', actionId: 'X56_THR_3', num: 'BTN 03', name: 'Botão G (Rotativo Inf.)', desc: 'Space Brake / Travão Espacial (Hold X)' },
      { id: '4', actionId: 'X56_THR_4', num: 'BTN 04', name: 'Botão I (Punho Inf.)', desc: 'Inverter Propulsão / Recuar (Hold S)' },
      { id: '5', actionId: 'X56_THR_5', num: 'BTN 05', name: 'Botão H (Indicador)', desc: 'Quantum Drive / Master Mode (B)' },
      { id: '28', actionId: 'X56_THR_28', num: 'BTN 28', name: 'K1 Cima (Rocker)', desc: 'Armar Mais Mísseis (G)' },
      { id: '29', actionId: 'X56_THR_29', num: 'BTN 29', name: 'K1 Baixo (Rocker)', desc: 'Reset Salva de Mísseis (Alt+G)' },
      { id: '30', actionId: 'X56_THR_30', num: 'BTN 30', name: 'Scroll Frente', desc: 'Aumentar Limite Veloc./Laser (Wheel Up)' },
      { id: '31', actionId: 'X56_THR_31', num: 'BTN 31', name: 'Scroll Trás', desc: 'Diminuir Limite Veloc./Laser (Wheel Dn)' },
      { id: '32', actionId: 'X56_THR_32', num: 'BTN 32', name: 'Mini-Stick Push', desc: 'Push-to-Talk VOIP (Num +)' }
    ]
  },
  {
    title: '🎛️ Toggles Frontais da Base (SW 1 – SW 6 com Mola)',
    color: 'amber',
    items: [
      { id: '6', actionId: 'X56_THR_6', num: 'BTN 06', name: 'SW 1 (Toggle Esq. ▲)', desc: 'Flight Ready — Ligar Nave (Alt+R)' },
      { id: '7', actionId: 'X56_THR_7', num: 'BTN 07', name: 'SW 2 (Toggle Esq. ▼)', desc: 'Power Off — Desligar Energia (U)' },
      { id: '8', actionId: 'X56_THR_8', num: 'BTN 08', name: 'SW 3 (Toggle Meio ▲)', desc: 'Energia Propulsores ON/OFF (I)' },
      { id: '9', actionId: 'X56_THR_9', num: 'BTN 09', name: 'SW 4 (Toggle Meio ▼)', desc: 'Energia Armas ON/OFF (P)' },
      { id: '10', actionId: 'X56_THR_10', num: 'BTN 10', name: 'SW 5 (Toggle Dir. ▲)', desc: 'Energia Escudos ON/OFF (O)' },
      { id: '11', actionId: 'X56_THR_11', num: 'BTN 11', name: 'SW 6 (Toggle Dir. ▼)', desc: 'Chamar Torre ATC / Aterragem (Alt+N)' }
    ]
  },
  {
    title: '🎛️ Coluna Direita de Toggles (TGL 1 – TGL 4 com Mola)',
    color: 'amber',
    items: [
      { id: '12', actionId: 'X56_THR_12', num: 'BTN 12', name: 'TGL 1 ▲ (Cima)', desc: 'Trem de Aterragem (N)' },
      { id: '13', actionId: 'X56_THR_13', num: 'BTN 13', name: 'TGL 1 ▼ (Baixo)', desc: 'Pedir Aterragem ATC (Alt+N)' },
      { id: '14', actionId: 'X56_THR_14', num: 'BTN 14', name: 'TGL 2 ▲ (Cima)', desc: 'Alternar Modo VTOL / Hover (K)' },
      { id: '15', actionId: 'X56_THR_15', num: 'BTN 15', name: 'TGL 2 ▼ (Baixo)', desc: 'Faróis Exteriores da Nave (L)' },
      { id: '16', actionId: 'X56_THR_16', num: 'BTN 16', name: 'TGL 3 ▲ (Cima)', desc: 'Abrir Todas as Portas (Alt+K)' },
      { id: '17', actionId: 'X56_THR_17', num: 'BTN 17', name: 'TGL 3 ▼ (Baixo)', desc: 'Fechar Todas as Portas (Alt+O)' },
      { id: '18', actionId: 'X56_THR_18', num: 'BTN 18', name: 'TGL 4 ▲ (Cima)', desc: 'Trancar Todas as Portas (Alt+L)' },
      { id: '19', actionId: 'X56_THR_19', num: 'BTN 19', name: 'TGL 4 ▼ (Baixo)', desc: 'Limpar Visor Capacete (Alt+X)' }
    ]
  },
  {
    title: '🕹️ Hats de Polegar H3 & H4 (Scan / Câmara / Strafe)',
    color: 'amber',
    items: [
      { id: '20', actionId: 'X56_THR_20', num: 'BTN 20', name: 'H3 Cima', desc: 'Alternar Modo Scan (V)' },
      { id: '21', actionId: 'X56_THR_21', num: 'BTN 21', name: 'H3 Direita', desc: 'Câmara Externa 3ª Pessoa (F4)' },
      { id: '22', actionId: 'X56_THR_22', num: 'BTN 22', name: 'H3 Baixo', desc: 'Modo Mineração / Salvage (M)' },
      { id: '23', actionId: 'X56_THR_23', num: 'BTN 23', name: 'H3 Esquerda', desc: 'Interação / Match Vel (F)' },
      { id: '24', actionId: 'X56_THR_24', num: 'BTN 24', name: 'H4 Cima', desc: 'Strafe Subir (Hold Space)' },
      { id: '25', actionId: 'X56_THR_25', num: 'BTN 25', name: 'H4 Direita', desc: 'Strafe Direita (Hold D)' },
      { id: '26', actionId: 'X56_THR_26', num: 'BTN 26', name: 'H4 Baixo', desc: 'Strafe Descer (Hold LCtrl)' },
      { id: '27', actionId: 'X56_THR_27', num: 'BTN 27', name: 'H4 Esquerda', desc: 'Strafe Esquerda (Hold A)' }
    ]
  },
  {
    title: '🚀 Eixos Analógicos X56 Throttle (Alavancas X/Y + Rotativos + Mini-Stick)',
    color: 'green',
    items: [
      { num: 'EIXO X', actionId: 'X56_THR_X', name: 'Alavanca Esq. (js2_x)', desc: 'Propulsão Longitudinal Principal (Invertido)', isAxis: true },
      { num: 'EIXO Y', actionId: 'X56_THR_Y', name: 'Alavanca Dir. (js2_y)', desc: 'Aceleração Principal Sincronizada', isAxis: true },
      { num: 'SLIDER 1', actionId: 'X56_THR_SL1', name: 'Rotativo F Topo (js2_slider1)', desc: 'Limitador de Velocidade Absoluto / Laser', isAxis: true },
      { num: 'RTY 3', actionId: 'X56_THR_RTY3', name: 'Rotativo Base RTY 3 (js2_rotz)', desc: 'Controlo Analógico Auxiliar 3', isAxis: true },
      { num: 'RTY 4', actionId: 'X56_THR_RTY4', name: 'Rotativo Base RTY 4 (js2_z)', desc: 'Controlo Analógico Auxiliar 4', isAxis: true },
      { num: 'MINI-STICK', actionId: 'X56_THR_MINI', name: 'Mini-Stick Polegar (js2_rotx / roty)', desc: 'Strafe Lateral & Vertical Analógico', isAxis: true }
    ]
  }
];

const X56_GLOBAL_MODE_IDS = ['X56_THR_34', 'X56_THR_35', 'X56_THR_36'];
const X56_MODE_DEFAULT_LABELS = {
  X56_THR_34: '⚔️ Perfil M1',
  X56_THR_35: '⛏️ Perfil M2',
  X56_THR_36: '📦 Perfil S1'
};

function normalizeModJS(mod) {
  const m = String(mod || '').trim().toUpperCase();
  if (m === 'ALT' || m === 'LEFT ALT') return 'LALT';
  if (m === 'ALTGR' || m === 'RIGHT ALT') return 'RALT';
  if (m === 'CTRL' || m === 'CONTROL' || m === 'LEFT CTRL') return 'LCTRL';
  if (m === 'RIGHT CTRL') return 'RCTRL';
  if (m === 'SHIFT' || m === 'LEFT SHIFT') return 'LSHIFT';
  if (m === 'RIGHT SHIFT') return 'RSHIFT';
  return m;
}

function normalizeModsListJS(mods) {
  const out = [];
  for (const raw of (mods || [])) {
    const nm = normalizeModJS(raw);
    if (nm && !out.includes(nm)) out.push(nm);
  }
  return out;
}

function _resolveModeActionLabel(modeAction) {
  if (!modeAction) return '';
  if (modeAction === 'cycle') return '🔄 Ciclar Modo';
  const found = (cachedModesSummary || []).find(p => p.id === modeAction);
  if (found) return `${found.icon || '🎛️'} ${found.name}`;
  if (CLIENT_PROFILES[modeAction]) return CLIENT_PROFILES[modeAction].name;
  return `🎛️ Modo: ${modeAction}`;
}

function getKeyBadgeHtml(actionId) {
  const m = cachedMatrixMappings[actionId];
  if (!m) {
    if (X56_MODE_DEFAULT_LABELS[actionId]) {
      const lbl = singleModeEnabled ? 'Livre (Editar)' : X56_MODE_DEFAULT_LABELS[actionId];
      return `<span class="key-badge hold-pill" style="font-size:10px; padding:2px 6px;">${lbl}</span>`;
    }
    return `<span class="key-badge dim" style="font-size:10px; opacity:0.75;">Nativo SC</span>`;
  }
  let html = '';
  if (m.mode_action && m.mode_action.trim()) {
    html = `<span class="key-badge hold-pill" style="font-size:10px; padding:2px 6px;" title="Troca de Modo">${_resolveModeActionLabel(m.mode_action.trim())}</span>`;
  } else if (m.macro_id && cachedMacros[m.macro_id]) {
    const mac = cachedMacros[m.macro_id];
    const loopIco = (mac.loop_mode && mac.loop_mode !== 'once') ? ' 🔁' : '';
    html = `<span class="key-badge macro-pill" style="font-size:10px; padding:2px 6px;">${mac.icon || '⚡'} MACRO${loopIco}</span>`;
  } else if (m.key && m.key.trim()) {
    const parts = [];
    for (const mod of normalizeModsListJS(m.modifiers)) {
      parts.push(`<span class="key-badge mod" style="font-size:10px; padding:2px 5px;">${mod}</span>`);
    }
    const pm = (m.press_mode || 'auto').toLowerCase();
    const pmTag = pm === 'pulse' ? ' ⚡' : (pm === 'hold' ? ' ✊' : '');
    parts.push(`<span class="key-badge" style="font-size:10px; padding:2px 5px;">${m.key}${pmTag}</span>`);
    html = parts.join(' + ');
  } else if (X56_MODE_DEFAULT_LABELS[actionId]) {
    const lbl = singleModeEnabled ? 'Livre (Editar)' : X56_MODE_DEFAULT_LABELS[actionId];
    html = `<span class="key-badge hold-pill" style="font-size:10px; padding:2px 6px;" title="Clica Editar para atribuir qualquer tecla, macro ou modo">${lbl}</span>`;
  } else {
    html = `<span class="key-badge dim" style="font-size:10px; opacity:0.75;">Nativo SC</span>`;
  }
  if ((m.long_key && m.long_key.trim()) || (m.long_macro_id && cachedMacros[m.long_macro_id])) {
    const lLabel = (m.long_macro_id && cachedMacros[m.long_macro_id]) ? '⚡HOLD' : `⏱️${m.long_key}`;
    html += ` <span class="key-badge hold-pill" style="font-size:9.5px; padding:2px 5px;" title="Ação Dupla: Pressão Longa (${m.long_threshold_ms || 450}ms)">${lLabel}</span>`;
  }
  if ((m.rgb_color && m.rgb_color.trim()) || (m.rgb_effect && m.rgb_effect !== 'solid')) {
    const ef = m.rgb_effect || 'solid';
    const col = m.rgb_color || '#00D2FF';
    const modeLbl = m.rgb_mode === 'toggle' ? 'Toggle' : (m.rgb_mode === 'while_held' || Number(m.rgb_duration_ms) === 0 ? 'Hold' : `${m.rgb_duration_ms || 1200}ms`);
    html += `<span class="rgb-action-dot" style="background:${col}; box-shadow:0 0 6px ${col};" title="RGB X56: ${ef} • ${col} (${modeLbl})"></span>`;
  }
  return html;
}


// ==============================================================================
// PHYSICAL BUTTON COORDINATES MAP (Percentages relative to transparent cutouts)
// ==============================================================================
const HOTAS_COORDINATES = {
  // Exact grid-verified coordinates for warthog_stick_526x1181.png
  stick: {
    '1': { x: 68.0, y: 28.0, num: 'BTN 01', name: 'TG1 (Gatilho 1º Estágio - Frente)' },
    '6': { x: 66.0, y: 31.5, num: 'BTN 06', name: 'TG2 (Gatilho 2º Estágio - Frente)' },
    '2': { x: 31.0, y: 5.5,  num: 'BTN 02', name: 'S2 (Weapon Release - Botão Vermelho)' },
    '3': { x: 55.0, y: 58.0, num: 'BTN 03', name: 'S3 (Nosewheel Steering - Frente)' },
    '4': { x: 52.0, y: 69.0, num: 'BTN 04', name: 'S4 (Pinky Lever Shift - Base Frente)' },
    '5': { x: 95.5, y: 14.5, num: 'BTN 05', name: 'S1 (Master Mode - Lateral Dir.)' },
    'hat-up':    { x: 61.5, y: 3.5,  num: 'POV ▲', name: 'Trim Hat Cima (H1U)' },
    'hat-right': { x: 71.0, y: 8.0,  num: 'POV ▶', name: 'Trim Hat Dir. (H1R)' },
    'hat-down':  { x: 61.5, y: 12.5, num: 'POV ▼', name: 'Trim Hat Baixo (H1D)' },
    'hat-left':  { x: 52.0, y: 8.0,  num: 'POV ◀', name: 'Trim Hat Esq. (H1L)' },
    '7':  { x: 27.5, y: 14.0, num: 'BTN 07', name: 'TMS UP (H2U)' },
    '8':  { x: 33.0, y: 16.5, num: 'BTN 08', name: 'TMS RIGHT (H2R)' },
    '9':  { x: 27.5, y: 19.0, num: 'BTN 09', name: 'TMS DOWN (H2D)' },
    '10': { x: 22.0, y: 16.5, num: 'BTN 10', name: 'TMS LEFT (H2L)' },
    '11': { x: 53.0, y: 19.0, num: 'BTN 11', name: 'DMS UP (H3U)' },
    '12': { x: 59.0, y: 22.0, num: 'BTN 12', name: 'DMS RIGHT (H3R)' },
    '13': { x: 53.0, y: 25.0, num: 'BTN 13', name: 'DMS DOWN (H3D)' },
    '14': { x: 47.0, y: 22.0, num: 'BTN 14', name: 'DMS LEFT (H3L)' },
    '15': { x: 13.5, y: 31.5, num: 'BTN 15', name: 'CMS UP (H4U)' },
    '16': { x: 19.0, y: 34.5, num: 'BTN 16', name: 'CMS RIGHT (H4R)' },
    '17': { x: 13.5, y: 37.5, num: 'BTN 17', name: 'CMS DOWN (H4D)' },
    '18': { x: 8.5,  y: 34.5, num: 'BTN 18', name: 'CMS LEFT (H4L)' },
    '19': { x: 13.5, y: 34.5, num: 'BTN 19', name: 'CMS PUSH (H4P)' },
    'ax-EIXO_X': { x: 34.0, y: 92.0, num: 'EIXO X', name: 'Eixo Roll (js1_x)' },
    'ax-EIXO_Y': { x: 34.0, y: 92.0, num: 'EIXO Y', name: 'Eixo Pitch (js1_y)' }
  },
  // Exact grid-verified coordinates for warthog_throttle_509x455.png
  throttle: {
    '1':  { x: 50.0, y: 18.0, num: 'BTN 01', name: 'SC (Slew Push - Frente Punho Dir.)' },
    '2':  { x: 72.0, y: 14.5, num: 'BTN 02', name: 'MSP (Mic Push)' },
    '3':  { x: 72.0, y: 11.5, num: 'BTN 03', name: 'MSU (Mic Up)' },
    '4':  { x: 75.0, y: 14.5, num: 'BTN 04', name: 'MSR (Mic Right)' },
    '5':  { x: 72.0, y: 17.5, num: 'BTN 05', name: 'MSD (Mic Down)' },
    '6':  { x: 69.0, y: 14.5, num: 'BTN 06', name: 'MSL (Mic Left)' },
    '7':  { x: 72.5, y: 22.5, num: 'BTN 07', name: 'SPDF (Speedbrake FWD)' },
    '8':  { x: 70.5, y: 25.5, num: 'BTN 08', name: 'SPDB (Speedbrake AFT)' },
    '9':  { x: 69.5, y: 29.5, num: 'BTN 09', name: 'BSF (Boat Switch FWD)' },
    '10': { x: 67.5, y: 32.0, num: 'BTN 10', name: 'BSB (Boat Switch AFT)' },
    '11': { x: 67.5, y: 36.5, num: 'BTN 11', name: 'CHF (China Hat FWD - Vermelho)' },
    '12': { x: 64.5, y: 38.5, num: 'BTN 12', name: 'CHB (China Hat AFT - Vermelho)' },
    '13': { x: 15.0, y: 19.5, num: 'BTN 13', name: 'PSF (Pinky Switch FWD)' },
    '14': { x: 15.0, y: 22.0, num: 'BTN 14', name: 'PSB (Pinky Switch AFT)' },
    '15': { x: 25.0, y: 23.0, num: 'BTN 15', name: 'LTB (Left Throttle Btn)' },
    'hat-up':    { x: 58.0, y: 7.0,  num: 'HAT ▲', name: 'Coolie Hat UP' },
    'hat-right': { x: 61.0, y: 9.0,  num: 'HAT ▶', name: 'Coolie Hat RIGHT' },
    'hat-down':  { x: 58.0, y: 11.0, num: 'HAT ▼', name: 'Coolie Hat DOWN' },
    'hat-left':  { x: 55.0, y: 9.0,  num: 'HAT ◀', name: 'Coolie Hat LEFT' },
    '16': { x: 76.5, y: 39.0, num: 'BTN 16', name: 'EFLNORM (Fuel Flow Left)' },
    '17': { x: 84.5, y: 43.5, num: 'BTN 17', name: 'EFRNORM (Fuel Flow Right)' },
    '18': { x: 64.8, y: 48.0, num: 'BTN 18', name: 'EOLMOTOR (Eng Oper L Motor)' },
    '31': { x: 64.0, y: 44.5, num: 'BTN 31', name: 'EOLIGN (Eng Oper L IGN)' },
    '19': { x: 73.0, y: 51.5, num: 'BTN 19', name: 'EORMOTOR (Eng Oper R Motor)' },
    '32': { x: 72.5, y: 48.0, num: 'BTN 32', name: 'EORIGN (Eng Oper R IGN)' },
    '20': { x: 59.5, y: 53.5, num: 'BTN 20', name: 'APUON (APU Start / Off)' },
    '21': { x: 47.5, y: 61.5, num: 'BTN 21', name: 'LDGH (L/G WRN Silence / ATC)' },
    '22': { x: 27.5, y: 40.5, num: 'BTN 22', name: 'FLAPU (Flaps UP)' },
    '23': { x: 27.5, y: 43.5, num: 'BTN 23', name: 'FLAPD (Flaps DOWN)' },
    '24': { x: 16.0, y: 55.0, num: 'BTN 24', name: 'EACON (EAC ARM / OFF)' },
    '25': { x: 23.0, y: 60.5, num: 'BTN 25', name: 'RDRNRM (RDR ALTM NRM / DIS)' },
    '26': { x: 28.5, y: 66.5, num: 'BTN 26', name: 'APENG (Autopilot Engage)' },
    '27': { x: 34.0, y: 67.0, num: 'BTN 27', name: 'APPAT (AP PATH)' },
    '28': { x: 34.5, y: 70.5, num: 'BTN 28', name: 'APALT (AP ALT)' },
    '29': { x: 47.0, y: 54.5, num: 'BTN 29', name: 'IDLEROFF (Cutoff Dir.)' },
    '30': { x: 43.0, y: 54.0, num: 'BTN 30', name: 'IDLELOFF (Cutoff Esq.)' },
    'ax-SLIDER_1': { x: 62.5, y: 60.0, num: 'SLIDER 1', name: 'Slider 1 (Fricção / Limitador)' },
    'ax-EIXO_Z':   { x: 24.5, y: 15.0, num: 'EIXO Z', name: 'Eixo Z (Manete Esq.)' },
    'ax-EIXO_Rz':  { x: 55.0, y: 14.0, num: 'EIXO Rz', name: 'Eixo Rz (Manete Dir.)' },
    'ax-SLEW_X':   { x: 50.0, y: 18.0, num: 'SLEW X', name: 'Slew X (Mini-Stick)' },
    'ax-SLEW_Y':   { x: 50.0, y: 18.0, num: 'SLEW Y', name: 'Slew Y (Mini-Stick)' }
  }
};

// Calibrated HUD target-lock coordinates for x56_stick.png (600x600) & x56_throttle.png (553x740)
const X56_COORDINATES = {
  stick: {
    '1': { x: 40.5, y: 26.5, num: 'BTN 01', name: 'Trigger (Gatilho)' },
    '2': { x: 44.0, y: 12.5, num: 'BTN 02', name: 'Botão A (Topo)' },
    '3': { x: 53.5, y: 18.0, num: 'BTN 03', name: 'Botão B (Lateral)' },
    '4': { x: 45.0, y: 31.0, num: 'BTN 04', name: 'Botão C (C-Stick Push)' },
    '5': { x: 44.0, y: 36.0, num: 'BTN 05', name: 'Botão D (Polegar)' },
    '6': { x: 39.0, y: 49.0, num: 'BTN 06', name: 'Pinky Lever (Alavanca Metálica)' },
    'hat-up':    { x: 50.8, y: 8.5,  num: 'POV ▲', name: 'POV Hat Cima' },
    'hat-right': { x: 53.8, y: 11.0, num: 'POV ▶', name: 'POV Hat Direita' },
    'hat-down':  { x: 50.8, y: 13.5, num: 'POV ▼', name: 'POV Hat Baixo' },
    'hat-left':  { x: 47.8, y: 11.0, num: 'POV ◀', name: 'POV Hat Esquerda' },
    '7':  { x: 47.0, y: 15.5, num: 'BTN 07', name: 'H1 Cima' },
    '8':  { x: 49.5, y: 18.0, num: 'BTN 08', name: 'H1 Direita' },
    '9':  { x: 47.0, y: 20.5, num: 'BTN 09', name: 'H1 Baixo' },
    '10': { x: 44.5, y: 18.0, num: 'BTN 10', name: 'H1 Esquerda' },
    '11': { x: 53.5, y: 15.5, num: 'BTN 11', name: 'H2 Cima' },
    '12': { x: 56.0, y: 18.0, num: 'BTN 12', name: 'H2 Direita' },
    '13': { x: 53.5, y: 20.5, num: 'BTN 13', name: 'H2 Baixo' },
    '14': { x: 51.0, y: 18.0, num: 'BTN 14', name: 'H2 Esquerda' },
    'ax-EIXO_X':   { x: 51.5, y: 63.0, num: 'EIXO X', name: 'Roll (js1_x)' },
    'ax-EIXO_Y':   { x: 51.5, y: 63.0, num: 'EIXO Y', name: 'Pitch (js1_y)' },
    'ax-TWIST_Rz': { x: 51.5, y: 60.0, num: 'TWIST Rz', name: 'Twist Yaw (js1_rotz)' }
  },
  throttle: {
    '1':  { x: 72.0, y: 33.5, num: 'BTN 01', name: 'Botão E (Punho Sup.)' },
    '2':  { x: 84.5, y: 14.5, num: 'BTN 02', name: 'Botão F (Rotativo Topo)' },
    '3':  { x: 84.5, y: 29.0, num: 'BTN 03', name: 'Botão G (Rotativo Inf.)' },
    '4':  { x: 76.0, y: 38.0, num: 'BTN 04', name: 'Botão I (Punho Inf.)' },
    '5':  { x: 69.5, y: 38.5, num: 'BTN 05', name: 'Botão H (Indicador)' },
    '6':  { x: 38.0, y: 69.5, num: 'BTN 06', name: 'SW 1 (Base Esq. ▲)' },
    '7':  { x: 37.5, y: 73.5, num: 'BTN 07', name: 'SW 2 (Base Esq. ▼)' },
    '8':  { x: 51.0, y: 71.5, num: 'BTN 08', name: 'SW 3 (Base Meio ▲)' },
    '9':  { x: 50.5, y: 75.5, num: 'BTN 09', name: 'SW 4 (Base Meio ▼)' },
    '10': { x: 64.5, y: 73.5, num: 'BTN 10', name: 'SW 5 (Base Dir. ▲)' },
    '11': { x: 64.0, y: 77.5, num: 'BTN 11', name: 'SW 6 (Base Dir. ▼)' },
    '12': { x: 74.5, y: 52.5, num: 'BTN 12', name: 'TGL 1 ▲ (Cima)' },
    '13': { x: 74.0, y: 55.5, num: 'BTN 13', name: 'TGL 1 ▼ (Baixo)' },
    '14': { x: 82.5, y: 49.0, num: 'BTN 14', name: 'TGL 2 ▲ (Cima)' },
    '15': { x: 82.0, y: 52.0, num: 'BTN 15', name: 'TGL 2 ▼ (Baixo)' },
    '16': { x: 77.5, y: 42.0, num: 'BTN 16', name: 'TGL 3 ▲ (Cima)' },
    '17': { x: 77.0, y: 45.0, num: 'BTN 17', name: 'TGL 3 ▼ (Baixo)' },
    '18': { x: 85.0, y: 39.0, num: 'BTN 18', name: 'TGL 4 ▲ (Cima)' },
    '19': { x: 84.5, y: 42.0, num: 'BTN 19', name: 'TGL 4 ▼ (Baixo)' },
    '20': { x: 77.5, y: 33.5, num: 'BTN 20', name: 'H3 Cima' },
    '21': { x: 79.5, y: 35.0, num: 'BTN 21', name: 'H3 Direita' },
    '22': { x: 77.5, y: 36.5, num: 'BTN 22', name: 'H3 Baixo' },
    '23': { x: 75.5, y: 35.0, num: 'BTN 23', name: 'H3 Esquerda' },
    '24': { x: 72.5, y: 36.5, num: 'BTN 24', name: 'H4 Cima' },
    '25': { x: 74.5, y: 38.0, num: 'BTN 25', name: 'H4 Direita' },
    '26': { x: 72.5, y: 39.5, num: 'BTN 26', name: 'H4 Baixo' },
    '27': { x: 70.5, y: 38.0, num: 'BTN 27', name: 'H4 Esquerda' },
    '28': { x: 67.5, y: 31.0, num: 'BTN 28', name: 'K1 Cima' },
    '29': { x: 67.5, y: 34.0, num: 'BTN 29', name: 'K1 Baixo' },
    '30': { x: 33.0, y: 17.0, num: 'BTN 30', name: 'Scroll Frente' },
    '31': { x: 33.0, y: 20.0, num: 'BTN 31', name: 'Scroll Trás' },
    '32': { x: 77.5, y: 34.5, num: 'BTN 32', name: 'Mini-Stick Push' },
    '33': { x: 77.5, y: 26.8, num: 'BTN 33', name: 'SLD (Slide Switch Cinzento)' },
    '34': { x: 23.8, y: 63.2, num: 'BTN 34', name: 'MODE M1 (Modo 1 / Combate)' },
    '35': { x: 25.0, y: 67.6, num: 'BTN 35', name: 'MODE M2 (Modo 2 / Mineração)' },
    '36': { x: 21.0, y: 71.8, num: 'BTN 36', name: 'MODE S1 (Modo 3 / Carga)' },
    'ax-EIXO_X':     { x: 40.0, y: 25.0, num: 'EIXO X', name: 'Alavanca Esq. (js2_x)' },
    'ax-EIXO_Y':     { x: 60.0, y: 25.0, num: 'EIXO Y', name: 'Alavanca Dir. (js2_y)' },
    'ax-SLIDER_1':   { x: 84.5, y: 14.5, num: 'SLIDER 1', name: 'Rotativo F (js2_slider1)' },
    'ax-RTY_3':      { x: 80.0, y: 61.0, num: 'RTY 3', name: 'Rotativo RTY 3 (js2_rotz)' },
    'ax-RTY_4':      { x: 71.0, y: 65.5, num: 'RTY 4', name: 'Rotativo RTY 4 (js2_z)' },
    'ax-MINI-STICK': { x: 77.5, y: 34.5, num: 'MINI-STICK', name: 'Mini-Stick Polegar (rotx/roty)' }
  }
};

function getActiveHotasCoordinates(device) {
  if (activeHotasKit === 'saitek_x56') {
    return X56_COORDINATES[device];
  }
  return HOTAS_COORDINATES[device];
}

function getActiveVisualGroups(device) {
  if (activeHotasKit === 'saitek_x56') {
    return device === 'stick' ? X56_STICK_VISUAL_GROUPS : X56_THROTTLE_VISUAL_GROUPS;
  }
  return device === 'stick' ? STICK_VISUAL_GROUPS : THROTTLE_VISUAL_GROUPS;
}

function showButtonPointer(device, key) {
  const coordsMap = getActiveHotasCoordinates(device);
  if (!coordsMap) return;
  const pos = coordsMap[String(key)];
  if (!pos) return;

  const reticle = document.getElementById(`vmap-reticle-${device}`);
  const badge = document.getElementById(`vmap-badge-${device}`);
  const title = document.getElementById(`vmap-title-${device}`);
  const callout = document.getElementById(`vmap-callout-${device}`);

  if (!reticle) return;

  reticle.style.left = pos.x + '%';
  reticle.style.top = pos.y + '%';

  if (badge) badge.textContent = pos.num;
  if (title) title.textContent = pos.name;

  if (callout) {
    if (pos.x > 58) {
      callout.classList.add('flip-left');
    } else {
      callout.classList.remove('flip-left');
    }
  }

  reticle.classList.add('visible');
}

function hideButtonPointer(device) {
  const reticle = document.getElementById(`vmap-reticle-${device}`);
  if (reticle) reticle.classList.remove('visible');
}

function renderOverlayHotspots() {
  const stickOverlay = document.getElementById('vmap-overlay-stick');
  const throttleOverlay = document.getElementById('vmap-overlay-throttle');

  if (stickOverlay) {
    stickOverlay.querySelectorAll('.vmap-hotspot-pin').forEach(p => p.remove());
    for (const [key, pos] of Object.entries(getActiveHotasCoordinates('stick'))) {
      const pin = document.createElement('div');
      pin.className = 'vmap-hotspot-pin';
      pin.style.left = pos.x + '%';
      pin.style.top = pos.y + '%';
      pin.title = `${pos.num}: ${pos.name} (Clica para editar)`;
      pin.onmouseenter = () => showButtonPointer('stick', key);
      pin.onmouseleave = () => hideButtonPointer('stick');
      pin.onclick = (e) => {
        e.stopPropagation();
        const row = document.getElementById(`vbtn-stick-${key}`);
        if (row) {
          row.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          row.click();
        }
      };
      stickOverlay.appendChild(pin);
    }
  }

  if (throttleOverlay) {
    throttleOverlay.querySelectorAll('.vmap-hotspot-pin').forEach(p => p.remove());
    for (const [key, pos] of Object.entries(getActiveHotasCoordinates('throttle'))) {
      const pin = document.createElement('div');
      pin.className = 'vmap-hotspot-pin';
      pin.style.left = pos.x + '%';
      pin.style.top = pos.y + '%';
      pin.title = `${pos.num}: ${pos.name} (Clica para editar)`;
      pin.onmouseenter = () => showButtonPointer('throttle', key);
      pin.onmouseleave = () => hideButtonPointer('throttle');
      pin.onclick = (e) => {
        e.stopPropagation();
        const row = document.getElementById(`vbtn-throttle-${key}`);
        if (row) {
          row.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          row.click();
        }
      };
      throttleOverlay.appendChild(pin);
    }
  }
}

function renderVisualMapping() {
  const stickCont = document.getElementById('vmap-stick-buttons-container');
  const throttleCont = document.getElementById('vmap-throttle-buttons-container');
  if (!stickCont || !throttleCont) return;

  // Render Stick (adapta automaticamente ao kit ativo — Warthog / Logitech X56 / etc.)
  let stickHtml = '';
  for (const grp of getActiveVisualGroups('stick')) {
    stickHtml += `
      <div class="vmap-group-box">
        <div class="vmap-group-title">${grp.title}</div>
        <div class="vmap-btn-list">`;
    for (const item of grp.items) {
      const keyId = item.hatDir ? `hat-${item.hatDir}` : (item.id || `ax-${item.num.replace(/\s+/g, '_')}`);
      const elId = item.hatDir ? `vbtn-stick-hat-${item.hatDir}` : (item.id ? `vbtn-stick-${item.id}` : `vbtn-stick-ax-${item.num.replace(/\s+/g, '_')}`);
      const keyBadge = item.isAxis 
        ? `<span class="key-badge" style="font-size:10px; color:var(--neon-green); border-color:rgba(0,230,118,0.4);">Analógico</span>`
        : getKeyBadgeHtml(item.actionId);
      const idClass = item.special ? `vmap-btn-id ${item.special}` : (grp.color === 'green' ? 'vmap-btn-id green' : 'vmap-btn-id');
      const editBtn = item.isAxis 
        ? `<button class="btn-secondary" style="padding: 3px 8px; font-size: 11px;" onclick="event.stopPropagation(); switchTab('axes')" title="Ajustar curvas e zonas mortas">🎯 Curva</button>`
        : `<button class="edit-btn-pill" onclick="event.stopPropagation(); openKeyEditorModal('${item.actionId}')" title="Editar tecla e modificadores">✏️ Editar</button>
           <button class="btn-secondary" style="padding: 2px 7px; font-size: 11px; margin-left: 4px;" onclick="event.stopPropagation(); manualTrigger('${item.actionId}')" title="Testar envio de pulso DirectInput">▶</button>`;

      const liveDesc = (!item.isAxis && cachedMatrixMappings[item.actionId] && cachedMatrixMappings[item.actionId].desc)
        ? cachedMatrixMappings[item.actionId].desc
        : item.desc;

      stickHtml += `
        <div id="${elId}" class="vmap-btn-row" 
             onmouseenter="showButtonPointer('stick', '${keyId}')"
             onmouseleave="hideButtonPointer('stick')"
             onclick="${item.isAxis ? "switchTab('axes')" : `openKeyEditorModal('${item.actionId}')`}" 
             title="${item.isAxis ? 'Ajustar curvas de eixo' : 'Clica para editar esta tecla'}">
          <div class="${idClass}">${item.num}</div>
          <div class="vmap-btn-content">
            <div class="vmap-btn-action">${item.name}</div>
            <div class="vmap-btn-sub">${liveDesc}</div>
          </div>
          <div class="vmap-btn-right">
            ${keyBadge}
            ${editBtn}
          </div>
        </div>`;
    }
    stickHtml += `
        </div>
      </div>`;
  }
  stickCont.innerHTML = stickHtml;

  // Render Throttle (adapta automaticamente ao kit ativo — Warthog / Logitech X56 / etc.)
  let throttleHtml = '';
  for (const grp of getActiveVisualGroups('throttle')) {
    throttleHtml += `
      <div class="vmap-group-box">
        <div class="vmap-group-title" style="color: var(--neon-amber);">${grp.title}</div>
        <div class="vmap-btn-list">`;
    for (const item of grp.items) {
      const keyId = item.hatDir ? `hat-${item.hatDir}` : (item.id || `ax-${item.num.replace(/\s+/g, '_')}`);
      const elId = item.hatDir ? `vbtn-throttle-hat-${item.hatDir}` : (item.id ? `vbtn-throttle-${item.id}` : `vbtn-throttle-ax-${item.num.replace(/\s+/g, '_')}`);
      const keyBadge = item.isAxis 
        ? `<span class="key-badge" style="font-size:10px; color:var(--neon-green); border-color:rgba(0,230,118,0.4);">Analógico</span>`
        : getKeyBadgeHtml(item.actionId);
      const idClass = grp.color === 'green' ? 'vmap-btn-id green' : 'vmap-btn-id amber';
      const editBtn = item.isAxis 
        ? `<button class="btn-secondary" style="padding: 3px 8px; font-size: 11px;" onclick="event.stopPropagation(); switchTab('axes')" title="Ajustar curvas e zonas mortas">🎯 Curva</button>`
        : `<button class="edit-btn-pill" onclick="event.stopPropagation(); openKeyEditorModal('${item.actionId}')" title="Editar tecla e modificadores">✏️ Editar</button>
           <button class="btn-secondary" style="padding: 2px 7px; font-size: 11px; margin-left: 4px;" onclick="event.stopPropagation(); manualTrigger('${item.actionId}')" title="Testar envio de pulso DirectInput">▶</button>`;

      const liveDesc = (!item.isAxis && cachedMatrixMappings[item.actionId] && cachedMatrixMappings[item.actionId].desc)
        ? cachedMatrixMappings[item.actionId].desc
        : item.desc;

      throttleHtml += `
        <div id="${elId}" class="vmap-btn-row" 
             onmouseenter="showButtonPointer('throttle', '${keyId}')"
             onmouseleave="hideButtonPointer('throttle')"
             onclick="${item.isAxis ? "switchTab('axes')" : `openKeyEditorModal('${item.actionId}')`}" 
             title="${item.isAxis ? 'Ajustar curvas de eixo' : 'Clica para editar esta tecla'}">
          <div class="${idClass}">${item.num}</div>
          <div class="vmap-btn-content">
            <div class="vmap-btn-action">${item.name}</div>
            <div class="vmap-btn-sub">${liveDesc}</div>
          </div>
          <div class="vmap-btn-right">
            ${keyBadge}
            ${editBtn}
          </div>
        </div>`;
    }
    throttleHtml += `
        </div>
      </div>`;
  }
  throttleCont.innerHTML = throttleHtml;

  // Render interactive pin hotspots on overlay
  renderOverlayHotspots();

  // Re-apply filter if text was present
  const searchInput = document.getElementById('vmap-search-input');
  if (searchInput && searchInput.value) {
    filterVisualMap(searchInput.value);
  }
}

function setVisualMapView(mode) {
  const colStick = document.getElementById('vmap-col-stick');
  const colThrottle = document.getElementById('vmap-col-throttle');
  const mainGrid = document.getElementById('vmap-main-grid');
  const btnBoth = document.getElementById('vmap-btn-view-both');
  const btnStick = document.getElementById('vmap-btn-view-stick');
  const btnThrottle = document.getElementById('vmap-btn-view-throttle');

  btnBoth?.classList.remove('active');
  btnStick?.classList.remove('active');
  btnThrottle?.classList.remove('active');

  if (mode === 'stick') {
    if (colStick) colStick.style.display = 'flex';
    if (colThrottle) colThrottle.style.display = 'none';
    if (mainGrid) mainGrid.style.gridTemplateColumns = '1fr';
    btnStick?.classList.add('active');
  } else if (mode === 'throttle') {
    if (colStick) colStick.style.display = 'none';
    if (colThrottle) colThrottle.style.display = 'flex';
    if (mainGrid) mainGrid.style.gridTemplateColumns = '1fr';
    btnThrottle?.classList.add('active');
  } else {
    // Both side-by-side
    if (colStick) colStick.style.display = 'flex';
    if (colThrottle) colThrottle.style.display = 'flex';
    if (mainGrid) mainGrid.style.gridTemplateColumns = '1fr 1fr';
    btnBoth?.classList.add('active');
  }
}

function filterVisualMap(query) {
  const q = (query || '').trim().toLowerCase();
  const rows = document.querySelectorAll('.vmap-btn-row');
  rows.forEach(row => {
    if (!q) {
      row.style.display = 'flex';
    } else {
      const text = row.textContent.toLowerCase();
      row.style.display = text.includes(q) ? 'flex' : 'none';
    }
  });

  document.querySelectorAll('.vmap-group-box').forEach(box => {
    if (!q) {
      box.style.display = 'block';
    } else {
      const visibleRows = box.querySelectorAll('.vmap-btn-row[style*="display: flex"]');
      box.style.display = visibleRows.length > 0 ? 'block' : 'none';
    }
  });
}

function highlightCatalogButton(device, button, isDown) {
  const el = document.getElementById(`cat-${device}-btn-${button}`);
  if (el) {
    if (isDown) {
      el.style.background = 'rgba(0, 210, 255, 0.22)';
      el.style.boxShadow = '0 0 14px rgba(0, 210, 255, 0.35)';
    } else {
      el.style.background = '';
      el.style.boxShadow = '';
    }
  }

  // Visual Joystick Map real-time hardware illumination and reticle pointer
  const vEl = document.getElementById(`vbtn-${device}-${button}`);
  if (vEl) {
    if (isDown) {
      vEl.classList.add('active');
      showButtonPointer(device, String(button));
    } else {
      vEl.classList.remove('active');
      hideButtonPointer(device);
    }
  }
}

// Pinky Shift Layer Notification
function updateShiftLayer(isActive) {
  const strip = document.getElementById('hud-alert-strip');
  const text = document.getElementById('hud-alert-text');
  if (isActive) {
    strip.className = 'hud-alert-strip';
    text.textContent = '⚡ CAMADA SHIFT ATIVA (PINKY LEVER PREMIDO)';
    playCockpitSound('chirp');
  } else {
    if (!strip.classList.contains('afterburner')) {
      strip.className = 'hud-alert-strip hidden';
    }
  }
}

// Afterburner Detent Notification
function updateAfterburnerState(isActive) {
  const strip = document.getElementById('hud-alert-strip');
  const text = document.getElementById('hud-alert-text');
  const label = document.getElementById('afterburner-status-label');

  if (isActive) {
    strip.className = 'hud-alert-strip afterburner';
    text.textContent = '🚀 PÓS-COMBUSTÃO ENGATADA (AFTERBURNER DETENT ATIVO - BOOST INJETADO)';
    if (label) {
      label.textContent = 'ENGATADO (BOOST LSHIFT)';
      label.style.color = 'var(--neon-green)';
    }
    playCockpitSound('afterburner');
  } else {
    if (label) {
      label.textContent = 'Pronto';
      label.style.color = 'var(--neon-cyan)';
    }
    strip.className = 'hud-alert-strip hidden';
  }
}

// Warthog Throttle Base LEDs
function updateBaseLeds(leds, brightness) {
  if (leds && leds.length >= 5) {
    for (let i = 1; i <= 5; i++) {
      const unit = document.getElementById(`warthog-led-${i}`);
      if (unit) {
        if (leds[i - 1]) {
          unit.classList.add('lit');
        } else {
          unit.classList.remove('lit');
        }
      }
    }
  }
  if (brightness !== undefined) {
    const sBl = document.getElementById('slider-backlight');
    const lBl = document.getElementById('label-backlight');
    if (sBl) sBl.value = brightness;
    if (lBl) lBl.textContent = `Nível ${brightness}`;
  }
}

function toggleHardwareLed(index) {
  initAudio();
  playCockpitSound('click');
  const unit = document.getElementById(`warthog-led-${index}`);
  if (!unit) return;
  const isLit = unit.classList.contains('lit');
  const newState = !isLit;
  if (newState) unit.classList.add('lit'); else unit.classList.remove('lit');

  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_led', led: index, state: newState }));
  }
}

function updateBacklight(val) {
  const lBl = document.getElementById('label-backlight');
  if (lBl) lBl.textContent = `Nível ${val}`;
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_brightness', brightness: parseInt(val) }));
  }
}

function toggleAutoBoost(checked) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_auto_boost', enabled: checked }));
  }
}

// Switch UI State Updates (Todos os 32 Botões + POV1 da Manete Dupla e 19 Botões + POV1 do Manche)
function updateSwitchUI(data, silent = false) {
  if (!silent) {
    playCockpitSound(data.is_down ? 'chirp' : 'click');
  }
  const btnNum = data.button;
  const isDown = data.is_down;

  // --- MANCHE A-10C (JOYSTICK js1: BTN 01..19) ---
  if (data.device === 'stick') {
    if (btnNum === 1) {
      setCardActive('card-stk-1', 'pill-stk-1', isDown, isDown ? 'FOGO GRUPO 1!' : 'LIVRE');
    } else if (btnNum === 6) {
      setCardActive('card-stk-6', 'pill-stk-6', isDown, isDown ? 'FOGO TOTAL (1+2)!' : 'LIVRE');
    } else if (btnNum === 2) {
      setCardActive('card-stk-2', 'pill-stk-2', isDown, isDown ? 'MÍSSIL / RELEASE!' : 'LIVRE');
    } else if (btnNum === 5) {
      setCardActive('card-stk-5', 'pill-stk-5', isDown, isDown ? 'MASTER MODE (B)!' : 'LIVRE');
    } else if (btnNum === 3) {
      setCardActive('card-stk-3', 'pill-stk-3', isDown, isDown ? 'GIMBAL / NWS!' : 'LIVRE');
    } else if (btnNum === 4) {
      setCardActive('card-stk-4', 'pill-stk-4', isDown, isDown ? '⚡ SHIFT ATIVO!' : 'NORMAL');
    } else if (btnNum >= 7 && btnNum <= 10) { // TMS HAT (07..10)
      const tmsMap = {
        7: '⬆️ H2U (07): ALVO NA MIRA (T)',
        8: '➡️ H2R (08): PRÓXIMO HOSTIL (5)',
        9: '⬇️ H2D (09): HOSTIL MAIS PRÓX. (4)',
        10: '⬅️ H2L (10): HOSTIL ANTERIOR / PIN'
      };
      const visTms = document.getElementById('vis-stk-tms');
      setCardActive('card-stk-tms', 'pill-stk-tms', isDown, isDown ? `BTN ${String(btnNum).padStart(2, '0')} ATIVO` : 'CENTRO');
      if (visTms) visTms.textContent = isDown ? tmsMap[btnNum] : '🎯 7:Mira(T) 8:Hostil+ 9:Próx 10:Ant';
    } else if (btnNum >= 11 && btnNum <= 14) { // DMS HAT (11..14)
      const dmsMap = {
        11: '⬆️ H3U (11): PING RADAR (TAB)',
        12: '➡️ H3R (12): PRÓXIMO ALVO (7)',
        13: '⬇️ H3D (13): FOCO SCAN / ESCUDOS',
        14: '⬅️ H3L (14): ALVO ANT. / ÂNGULO'
      };
      const visDms = document.getElementById('vis-stk-dms');
      setCardActive('card-stk-dms', 'pill-stk-dms', isDown, isDown ? `BTN ${btnNum} ATIVO` : 'CENTRO');
      if (visDms) visDms.textContent = isDown ? dmsMap[btnNum] : '📡 11:Ping(Tab) 12:Alvo 13:Foco 14:Âng';
    } else if (btnNum >= 15 && btnNum <= 19) { // CMS HAT (15..19)
      const cmsMap = {
        15: '⬆️ H4U (15): RUÍDO / CHAFF (J)',
        16: '➡️ H4R (16): +SALVA DECOY / MÍSSIL',
        17: '⬇️ H4D (17): LANÇAR DECOY / FLARE (H)',
        18: '⬅️ H4L (18): -SALVA DECOY / MÍSSIL',
        19: '🔴 H4P (19): SALVA DE PÂNICO!'
      };
      const visCms = document.getElementById('vis-stk-cms');
      setCardActive('card-stk-cms', 'pill-stk-cms', isDown, isDown ? `BTN ${btnNum} ATIVO` : 'CENTRO');
      if (visCms) visCms.textContent = isDown ? cmsMap[btnNum] : '🛡️ 15:Chaff(J) 17:Flare(H) 19:Panic';
    }
    return;
  }

  if (data.device !== 'throttle') return;

  // --- INTERRUPTORES DE 2 POSIÇÕES E BOTÕES MOMENTÂNEOS DA BASE ---
  if (btnNum === 16) { // EFL NORM / OVER
    setCardActive('card-efl', 'pill-efl', isDown, isDown ? 'NORM (ENERGIA ON)' : 'OVER (OFF)');
  } else if (btnNum === 17) { // EFR NORM / OVER
    setCardActive('card-efr', 'pill-efr', isDown, isDown ? 'NORM (ARMAS)' : 'OVER (ESCUDOS)');
  } else if (btnNum === 20) { // APU START / OFF
    setCardActive('card-apu', 'pill-apu', isDown, isDown ? 'START (MOTORES)' : 'OFF (DESLIGADO)');
  } else if (btnNum === 21) { // LDG HORN SILENCE BUTTON
    setCardActive('card-ldghorn', 'pill-ldghorn', isDown, isDown ? 'PREMIDO (TREM)' : 'MOMENTÂNEO');
  } else if (btnNum === 24) { // EAC ARM / OFF
    const eacPillMap = {
      combat: isDown ? 'ARM (MODO NAV)' : 'OFF (MODO SCM)',
      mining: isDown ? 'ARM (MINERAÇÃO ON)' : 'OFF (MINERAÇÃO OFF)',
      cargo: isDown ? 'ARM (PORTAS ABERTAS)' : 'OFF (PORTAS FECHADAS)',
      ground: isDown ? 'ARM (FARÓIS ON)' : 'OFF (FARÓIS OFF)'
    };
    setCardActive('card-eac', 'pill-eac', isDown, eacPillMap[currentProfile] || (isDown ? 'ARM (MODO NAV)' : 'OFF (MODO SCM)'));
  } else if (btnNum === 25) { // RDR ALTM NRM / DIS
    setCardActive('card-rdr', 'pill-rdr', isDown, isDown ? 'NRM (TREM RECOLHIDO)' : 'DIS (TREM DESCIDO)');
  } else if (btnNum === 26) { // AUTOPILOT ENGAGE BUTTON
    setCardActive('card-apeng', 'pill-apeng', isDown, isDown ? 'QUANTUM SPOOL!' : 'MOMENTÂNEO');
  } else if (btnNum === 29) { // IDLE CUTOFF LEFT
    setCardActive('card-cutl', 'pill-cutl', isDown, isDown ? 'OFF (CORTE DIR)' : 'IDLE (LIVRE)');
  } else if (btnNum === 30) { // IDLE CUTOFF RIGHT
    setCardActive('card-cutr', 'pill-cutr', isDown, isDown ? 'OFF (CORTE ESQ)' : 'IDLE (LIVRE)');
  }

  // --- INTERRUPTORES DE 3 POSIÇÕES DA BASE ---
  if (btnNum === 18 || btnNum === 31) { // ENG OPER LEFT (31=IGN Cima, 18=MOTOR Baixo)
    set3PosLever('card-eol', 'lever-eol', 'pill-eol', btnNum === 31, isDown, 'IGN (VISOR/RDY)', 'NORM (CENTRO)', 'MOTOR (OFF)');
  } else if (btnNum === 19 || btnNum === 32) { // ENG OPER RIGHT (32=IGN Cima, 19=MOTOR Baixo)
    set3PosLever('card-eor', 'lever-eor', 'pill-eor', btnNum === 32, isDown, 'IGN (ARMAS/EJ)', 'NORM (CENTRO)', 'MOTOR (OFF)');
  } else if (btnNum === 22 || btnNum === 23) { // FLAPS (22=UP, 23=DN)
    if (currentProfile === 'ground') {
      set3PosLever('card-flaps', 'lever-flaps', 'pill-flaps', btnNum === 22, isDown, 'UP (MOTOR ON)', 'MVR (CENTRO)', 'DN (POWER OFF)');
    } else {
      set3PosLever('card-flaps', 'lever-flaps', 'pill-flaps', btnNum === 22, isDown, 'UP (CRUISE)', 'MVR (VOO)', 'DN (VTOL)');
    }
  } else if (btnNum === 27 || btnNum === 28) { // AUTOPILOT SELECT (27=PATH, 28=ALT)
    set3PosLever('card-apsel', 'lever-apsel', 'pill-apsel', btnNum === 27, isDown, 'PATH (ABRIR)', 'ALT/HDG (MID)', 'ALT (TRANCAR)');
  }

  // --- INTERRUPTORES DE 3 POSIÇÕES E BOTÕES DOS PUNHOS (GRIPS) ---
  if (btnNum === 7 || btnNum === 8) { // SPEEDBRAKE (7=FWD, 8=AFT)
    if (currentProfile === 'mining') {
      set3PosLever('card-speedbrake', 'lever-speedbrake', 'pill-speedbrake', btnNum === 7, isDown, 'FWD (+LASER)', 'CENTRO', 'AFT (-LASER)');
    } else if (currentProfile === 'ground') {
      set3PosLever('card-speedbrake', 'lever-speedbrake', 'pill-speedbrake', btnNum === 7, isDown, 'FWD (CRUISE C)', 'CENTRO', 'AFT (TRAVÃO MÃO)');
    } else {
      set3PosLever('card-speedbrake', 'lever-speedbrake', 'pill-speedbrake', btnNum === 7, isDown, 'FWD (CRUISE C)', 'CENTRO', 'AFT (TRAVÃO X)');
    }
  } else if (btnNum === 9 || btnNum === 10) { // BOAT SWITCH (9=FWD, 10=AFT)
    if (currentProfile === 'mining') {
      set3PosLever('card-boat', 'lever-boat', 'pill-boat', btnNum === 9, isDown, 'BSF (MÓDULO 1)', 'BSM (CENTRO)', 'BSB (MÓDULO 2)');
    } else if (currentProfile === 'cargo') {
      set3PosLever('card-boat', 'lever-boat', 'pill-boat', btnNum === 9, isDown, 'BSF (QUANTUM B)', 'BSM (CENTRO)', 'BSB (TORRE ATC)');
    } else if (currentProfile === 'ground') {
      set3PosLever('card-boat', 'lever-boat', 'pill-boat', btnNum === 9, isDown, 'BSF (TORRE R)', 'BSM (CENTRO)', 'BSB (SCAN V)');
    } else {
      set3PosLever('card-boat', 'lever-boat', 'pill-boat', btnNum === 9, isDown, 'BSF (QUANTUM B)', 'BSM (CENTRO)', 'BSB (MODO SCM)');
    }
  } else if (btnNum === 11 || btnNum === 12) { // CHINA HAT (11=FWD, 12=AFT)
    if (currentProfile === 'mining') {
      set3PosLever('card-china', 'lever-china', 'pill-china', btnNum === 11, isDown, 'CHF (PING TAB)', 'CHM (CENTRO)', 'CHB (EJETAR ALT+J)');
    } else {
      set3PosLever('card-china', 'lever-china', 'pill-china', btnNum === 11, isDown, 'CHF (BOOST LSHIFT)', 'CHM (CENTRO)', 'CHB (RECUAR S)');
    }
  } else if (btnNum === 13 || btnNum === 14) { // PINKY SWITCH (13=FWD, 14=AFT)
    set3PosLever('card-pinky', 'lever-pinky', 'pill-pinky', btnNum === 13, isDown, 'PSF (DECOUPLED)', 'PSM (NORMAL)', 'PSB (ESP)');
  } else if (btnNum === 15) { // LEFT THROTTLE BUTTON (LTB)
    setCardActive('card-ltb', 'pill-ltb', isDown, isDown ? 'AUTOLAND ATIVO' : 'MOMENTÂNEO');
  } else if (btnNum === 1) { // SLEW CONTROL PUSH (SC)
    setCardActive('card-slewbtn', 'pill-slewbtn', isDown, isDown ? 'MATCH VELOCITY!' : 'LIVRE');
  } else if (btnNum >= 2 && btnNum <= 6) { // MIC SWITCH 5-WAY HAT (BTN 2..6)
    const micLabels = {
      2: 'MSP (RESET ENERGIA)',
      3: 'MSU (ESCUDOS 100%)',
      4: 'MSR (MOTORES 100%)',
      5: 'MSD (RESET ENERGIA)',
      6: 'MSL (ARMAS 100%)'
    };
    const visMic = document.getElementById('vis-mic');
    if (isDown) {
      setCardActive('card-mic', 'pill-mic', true, `BTN 0${btnNum} ATIVO`);
      if (visMic) visMic.textContent = `⚡ ${micLabels[btnNum]}`;
    } else {
      setCardActive('card-mic', 'pill-mic', false, 'CENTRO');
      if (visMic) visMic.textContent = '⚡ ENERGIA: EQUILIBRADA';
    }
  }
}

function set3PosLever(cardId, pinId, pillId, isUpBtn, isDown, upText, midText, dnText) {
  const card = document.getElementById(cardId);
  const pin = document.getElementById(pinId);
  const pill = document.getElementById(pillId);
  if (!pin || !pill) return;

  if (isUpBtn && isDown) {
    pin.className = 'lever-pin pos-up';
    pill.textContent = upText;
    if (card) card.classList.add('active');
  } else if (!isUpBtn && isDown) {
    pin.className = 'lever-pin pos-dn';
    pill.textContent = dnText;
    if (card) card.classList.add('active');
  } else if (!isDown) {
    pin.className = 'lever-pin pos-mid';
    pill.textContent = midText;
    if (card) card.classList.remove('active');
  }
}

function updateHatUI(data) {
  const dir = (data.direction || 'CENTER').toUpperCase();
  const isActive = dir !== 'CENTER';

  if (data.device === 'stick') {
    const visStickPov = document.getElementById('vis-stk-pov');
    const stickDirMap = {
      'UP': '⬆️ H1U: ENERGIA PROPULSORES (F6)',
      'RIGHT': '➡️ H1R: ENERGIA ESCUDOS (F7)',
      'LEFT': '⬅️ H1L: ENERGIA ARMAS (F5)',
      'DOWN': '⬇️ H1D: EQUILIBRAR ENERGIA (F8)',
      'CENTER': '🔋 CAPACITORES: EQUILÍBRIO'
    };
    setCardActive('card-stk-pov', 'pill-stk-pov', isActive, dir);
    if (visStickPov) visStickPov.textContent = stickDirMap[dir] || `🔋 ${dir}`;

    // Highlight visual map hat buttons for Stick
    ['up', 'right', 'down', 'left'].forEach(d => {
      const vHat = document.getElementById(`vbtn-stick-hat-${d}`);
      if (vHat) {
        if (dir === d.toUpperCase()) vHat.classList.add('active');
        else vHat.classList.remove('active');
      }
    });
    return;
  }

  if (data.device !== 'throttle') return;
  const visCoolie = document.getElementById('vis-coolie');
  const mapDir = {
    'UP': '⬆️ CSU: STRAFE CIMA',
    'DOWN': '⬇️ CSD: STRAFE BAIXO',
    'LEFT': '⬅️ CSL: STRAFE ESQUERDA',
    'RIGHT': '➡️ CSR: STRAFE DIREITA',
    'CENTER': '🕹️ STRAFE: NEUTRO'
  };
  setCardActive('card-coolie', 'pill-coolie', isActive, dir);
  if (visCoolie) visCoolie.textContent = mapDir[dir] || `🕹️ ${dir}`;

  // Highlight visual map hat buttons for Throttle Coolie Hat
  ['up', 'right', 'down', 'left'].forEach(d => {
    const vHat = document.getElementById(`vbtn-throttle-hat-${d}`);
    if (vHat) {
      if (dir === d.toUpperCase()) vHat.classList.add('active');
      else vHat.classList.remove('active');
    }
  });
}

function applyInitialThrottleState(data) {
  if (Array.isArray(data.active_buttons)) {
    for (const b of data.active_buttons) {
      updateSwitchUI({ device: 'throttle', button: b, is_down: true }, true);
      highlightCatalogButton('throttle', b, true);
    }
  } else {
    const mask = data.buttons_mask || 0;
    for (let b = 1; b <= 32; b++) {
      const pressed = Boolean(mask & (1 << (b - 1)));
      if (pressed) {
        updateSwitchUI({ device: 'throttle', button: b, is_down: true }, true);
        highlightCatalogButton('throttle', b, true);
      }
    }
  }
  if (data.pov) {
    updateHatUI({ device: 'throttle', direction: data.pov });
  }
  const stickMask = data.stick_buttons_mask || 0;
  for (let sb = 1; sb <= 19; sb++) {
    const sPressed = Boolean(stickMask & (1 << (sb - 1)));
    if (sPressed) {
      updateSwitchUI({ device: 'stick', button: sb, is_down: true }, true);
      highlightCatalogButton('stick', sb, true);
    }
  }
  if (data.stick_pov) {
    updateHatUI({ device: 'stick', direction: data.stick_pov });
  }
}

function setCardActive(cardId, pillId, active, text) {
  const card = document.getElementById(cardId);
  const pill = document.getElementById(pillId);
  if (!card) return;
  if (active) card.classList.add('active'); else card.classList.remove('active');
  if (pill && text) pill.textContent = text;
}

// Profile application
function applyProfileData(profileId, profileData) {
  const pid = (profileId && CLIENT_PROFILES[profileId]) ? profileId : 'combat';
  currentProfile = pid;

  const fallback = CLIENT_PROFILES[pid] || CLIENT_PROFILES.combat;
  const merged = {
    ...fallback,
    ...(profileData || {}),
    ui_cards: {
      ...(fallback.ui_cards || {}),
      ...((profileData && profileData.ui_cards) || {})
    },
    mappings: {
      ...(fallback.mappings || {}),
      ...((profileData && profileData.mappings) || {})
    }
  };

  // 1. Botões de seleção de perfil no topo
  document.querySelectorAll('.prof-pill').forEach(p => p.classList.remove('active'));
  const btn = document.getElementById(`prof-${pid}`);
  if (btn) btn.classList.add('active');

  // 2. Banner de Perfil Operacional Ativo no Cockpit Deck
  const banner = document.getElementById('active-profile-banner');
  const titleEl = document.getElementById('active-prof-title');
  const descEl = document.getElementById('active-prof-desc');
  const highEl = document.getElementById('active-prof-highlights');
  const boostBadge = document.getElementById('badge-prof-boost');
  const curveBadge = document.getElementById('badge-prof-curve');
  const modeBadge = document.getElementById('badge-prof-mode');

  if (banner && merged.borderColor) {
    banner.style.borderLeftColor = merged.borderColor;
  }
  if (titleEl) {
    titleEl.textContent = singleModeEnabled
      ? '🔒 Modo Único (Teclas Iguais)'
      : (merged.name || fallback.name);
  }
  if (descEl) descEl.textContent = merged.description || fallback.description;
  if (highEl) highEl.textContent = merged.highlights || fallback.highlights;

  const autoBoost = merged.afterburner_auto_boost !== undefined ? Boolean(merged.afterburner_auto_boost) : false;
  if (boostBadge) {
    boostBadge.textContent = autoBoost ? '🔥 Auto-Boost: ON' : '🛡️ Auto-Boost: OFF';
    boostBadge.style.background = autoBoost ? 'rgba(0, 230, 118, 0.14)' : 'rgba(255, 170, 0, 0.14)';
    boostBadge.style.color = autoBoost ? 'var(--neon-green)' : 'var(--neon-amber)';
    boostBadge.style.borderColor = autoBoost ? 'rgba(0, 230, 118, 0.35)' : 'rgba(255, 170, 0, 0.35)';
  }

  const cType = (merged.curve_type || 'expo').toUpperCase();
  const cExp = Number(merged.curve_exponent || 1.8).toFixed(1);
  if (curveBadge) {
    curveBadge.textContent = `📈 Curva: ${cType} ${cExp}`;
  }

  const isMiningMode = merged.split_throttle_mode === 'mining_laser';
  if (modeBadge) {
    modeBadge.textContent = isMiningMode ? '⛏️ Slider: Laser Mineração' : '🕹️ Slider: Limitador Veloc.';
  }

  // 3. Barra de Telemetria (Slider Label + Checkbox Auto-Boost + Estado Afterburner)
  const sliderRoleEl = document.getElementById('slider-role-label');
  if (sliderRoleEl && merged.slider_label) {
    sliderRoleEl.textContent = merged.slider_label;
  }

  const chkBoost = document.getElementById('chk-auto-boost');
  if (chkBoost) {
    chkBoost.checked = autoBoost;
  }
  const abLbl = document.getElementById('afterburner-status-label');
  if (abLbl) {
    abLbl.textContent = autoBoost ? 'Pronto (Auto LShift)' : 'Desativado neste Perfil';
    abLbl.style.color = autoBoost ? 'var(--neon-cyan)' : 'var(--text-dim)';
  }

  // 4. Sincronização das Curvas de Eixos (Aba Curvas & Slew)
  currentCurveType = merged.curve_type || 'expo';
  currentExponent = Number(merged.curve_exponent || 1.8);
  const selCurve = document.getElementById('select-curve-type');
  if (selCurve) selCurve.value = currentCurveType;
  const sldExp = document.getElementById('slider-exponent');
  if (sldExp) sldExp.value = Math.round(currentExponent * 10);
  const lblExp = document.getElementById('label-exponent');
  if (lblExp) lblExp.textContent = currentExponent.toFixed(1);
  drawCurveCanvas();

  // 5. Atualização Dinâmica das Etiquetas dos Cartões Físicos no Cockpit Deck
  const uc = merged.ui_cards || {};
  const setTxt = (id, txt) => {
    const el = document.getElementById(id);
    if (el && txt) el.textContent = txt;
  };
  setTxt('eac-sub', uc.eac_sub);
  setTxt('eac-tag', uc.eac_tag);
  setTxt('spdbrk-sub', uc.spdbrk_sub);
  setTxt('spdbrk-tag-a', uc.spdbrk_tag_a);
  setTxt('spdbrk-tag-b', uc.spdbrk_tag_b);
  setTxt('boat-sub', uc.boat_sub);
  setTxt('boat-tag-a', uc.boat_tag_a);
  setTxt('boat-tag-b', uc.boat_tag_b);
  setTxt('china-sub', uc.china_sub);
  setTxt('china-tag-a', uc.china_tag_a);
  setTxt('china-tag-b', uc.china_tag_b);
  setTxt('flaps-sub', uc.flaps_sub);
  setTxt('flaps-tag-a', uc.flaps_tag_a);
  setTxt('flaps-tag-b', uc.flaps_tag_b);

  // 6. Matriz de Pulsos & Scancodes
  if (merged.mappings) {
    populateMatrix(merged.mappings);
  }
}

// Live Axis Telemetry (Throttle Z, Rz, Slider1 + Slew X/Y + Stick X/Y)
function updateAxisTelemetry(data) {
  updateLiveAxisForCalibration(data);
  // 1. Slew Radar
  if (data.slew_x !== undefined && data.slew_y !== undefined) {
    const dot = document.getElementById('radar-slew-dot');
    if (dot) {
      const posX = (data.slew_x / 65535) * 100;
      const posY = (data.slew_y / 65535) * 100;
      dot.style.left = `${posX}%`;
      dot.style.top = `${posY}%`;
    }
    const sx = document.getElementById('val-slew-x');
    const sy = document.getElementById('val-slew-y');
    if (sx) sx.textContent = data.slew_x;
    if (sy) sy.textContent = data.slew_y;
  }

  // 2. Stick X / Y
  if (data.stick_x !== undefined) {
    const stx = document.getElementById('val-stick-x');
    const sty = document.getElementById('val-stick-y');
    if (stx) stx.textContent = data.stick_x;
    if (sty) sty.textContent = data.stick_y;
  }

  // 3. Throttle Handles (In Warthog hardware: 0 = 100% Forward, 65535 = 0% Idle Back)
  if (data.rz !== undefined) {
    const pctRz = Math.max(0, Math.min(100, Math.round(((65535 - data.rz) / 65535) * 100)));
    const valRz = document.getElementById('val-thr-rz');
    const barRz = document.getElementById('bar-thr-rz');
    if (valRz) valRz.textContent = `${pctRz}%`;
    if (barRz) barRz.style.width = `${pctRz}%`;
  }

  if (data.z !== undefined) {
    const pctZ = Math.max(0, Math.min(100, Math.round(((65535 - data.z) / 65535) * 100)));
    const valZ = document.getElementById('val-thr-z');
    const barZ = document.getElementById('bar-thr-z');
    if (valZ) valZ.textContent = `${pctZ}%`;
    if (barZ) barZ.style.width = `${pctZ}%`;
  }

  if (data.slider !== undefined) {
    const pctSl = Math.max(0, Math.min(100, Math.round(((65535 - data.slider) / 65535) * 100)));
    const valSl = document.getElementById('val-thr-slider');
    const barSl = document.getElementById('bar-thr-slider');
    if (valSl) valSl.textContent = `${pctSl}%`;
    if (barSl) barSl.style.width = `${pctSl}%`;
  }

  // 4. Extra X56 Rotaries / Sliders & Stick Twist Yaw
  if (data.slider2 !== undefined) {
    const pctSl2 = Math.max(0, Math.min(100, Math.round((data.slider2 / 65535) * 100)));
    const valSl2 = document.getElementById('val-thr-slider2');
    const barSl2 = document.getElementById('bar-thr-slider2');
    if (valSl2) valSl2.textContent = `${pctSl2}%`;
    if (barSl2) barSl2.style.width = `${pctSl2}%`;
  }

  if (data.rty3 !== undefined) {
    const pctR3 = Math.max(0, Math.min(100, Math.round((data.rty3 / 65535) * 100)));
    const valR3 = document.getElementById('val-thr-rty3');
    const barR3 = document.getElementById('bar-thr-rty3');
    if (valR3) valR3.textContent = `${pctR3}%`;
    if (barR3) barR3.style.width = `${pctR3}%`;
  }

  if (data.rty4 !== undefined) {
    const pctR4 = Math.max(0, Math.min(100, Math.round((data.rty4 / 65535) * 100)));
    const valR4 = document.getElementById('val-thr-rty4');
    const barR4 = document.getElementById('bar-thr-rty4');
    if (valR4) valR4.textContent = `${pctR4}%`;
    if (barR4) barR4.style.width = `${pctR4}%`;
  }

  if (data.stick_rz !== undefined) {
    const pctYaw = Math.max(0, Math.min(100, Math.round((data.stick_rz / 65535) * 100)));
    const valYaw = document.getElementById('val-stick-rz');
    const barYaw = document.getElementById('bar-stick-rz');
    if (valYaw) valYaw.textContent = `${pctYaw}%`;
    if (barYaw) barYaw.style.width = `${pctYaw}%`;
  }
}

function updateDeadzone(val) {
  document.getElementById('label-deadzone').textContent = `${val}%`;
  currentDeadzone = val / 100;
  const ring = document.getElementById('radar-deadzone-ring');
  if (ring) {
    const size = (val / 50) * 180;
    ring.style.width = `${size}px`;
    ring.style.height = `${size}px`;
  }
  drawCurveCanvas();
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_deadzone', value: parseInt(val) }));
  }
}

function updateYawAssist(val) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_yaw_assist', value: val }));
  }
}

// Curve Graph Renderer (Canvas)
function drawCurveCanvas() {
  const canvas = document.getElementById('curve-canvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const w = canvas.width;
  const h = canvas.height;

  ctx.clearRect(0, 0, w, h);

  ctx.strokeStyle = 'rgba(0, 210, 255, 0.2)';
  ctx.lineWidth = 1;
  ctx.beginPath();
  ctx.moveTo(0, h / 2);
  ctx.lineTo(w, h / 2);
  ctx.moveTo(w / 2, 0);
  ctx.lineTo(w / 2, h);
  ctx.stroke();

  const dzPx = currentDeadzone * (w / 2);
  ctx.fillStyle = 'rgba(255, 170, 0, 0.08)';
  ctx.fillRect((w / 2) - dzPx, 0, dzPx * 2, h);

  ctx.strokeStyle = '#00d2ff';
  ctx.lineWidth = 2.5;
  ctx.shadowColor = 'rgba(0, 210, 255, 0.6)';
  ctx.shadowBlur = 8;
  ctx.beginPath();

  const steps = 60;
  for (let i = 0; i <= steps; i++) {
    const normX = -1.0 + (2.0 * i / steps);
    let effectiveX = 0;
    if (Math.abs(normX) > currentDeadzone) {
      const sign = normX > 0 ? 1 : -1;
      effectiveX = sign * ((Math.abs(normX) - currentDeadzone) / (1.0 - currentDeadzone));
    }

    let normY = 0;
    if (currentCurveType === 'linear') {
      normY = effectiveX;
    } else if (currentCurveType === 'expo') {
      const sign = effectiveX >= 0 ? 1 : -1;
      normY = sign * Math.pow(Math.abs(effectiveX), currentExponent);
    } else if (currentCurveType === 's_curve') {
      const sign = effectiveX >= 0 ? 1 : -1;
      const ax = Math.abs(effectiveX);
      const smooth = (3.0 * ax * ax) - (2.0 * ax * ax * ax);
      normY = sign * (0.5 * smooth + 0.5 * Math.pow(ax, currentExponent));
    }

    const canvasX = (normX + 1.0) * 0.5 * w;
    const canvasY = h - ((normY + 1.0) * 0.5 * h);

    if (i === 0) ctx.moveTo(canvasX, canvasY);
    else ctx.lineTo(canvasX, canvasY);
  }
  ctx.stroke();
  ctx.shadowBlur = 0;
}

function changeCurveType(val) {
  currentCurveType = val;
  drawCurveCanvas();
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_curve_type', curve_type: val }));
  }
}

function changeCurveExponent(val) {
  currentExponent = parseFloat(val);
  document.getElementById('label-exponent').textContent = currentExponent.toFixed(1);
  drawCurveCanvas();
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_curve_exponent', exponent: currentExponent }));
  }
}

// Event Stream Log & Scroll Controls
const _clientBtnPressStart = {};
let _logGhostCount = 0;

function updateLogCountBadge() {
  const stream = document.getElementById('log-stream');
  const badge = document.getElementById('log-count-badge');
  if (!stream || !badge) return;
  const count = stream.children.length;
  badge.textContent = `${count} ${count === 1 ? 'registo' : 'registos'}`;
}

function _formatPressDuration(ms) {
  if (ms == null || isNaN(ms) || Number(ms) < 0) return '';
  const val = Math.round(Number(ms));
  if (val >= 1000) {
    return `${(val / 1000).toFixed(2)}s (${val}ms)`;
  }
  return `${val}ms`;
}

function _resolveHardwareBtnInfo(device, button) {
  const bNumStr = String(button).padStart(2, '0');
  let btnName = `BTN ${bNumStr}`;
  let scAct = '';
  let foundInActiveKit = false;
  if (typeof getActiveVisualGroups === 'function') {
    const groups = getActiveVisualGroups(device) || [];
    for (const grp of groups) {
      for (const item of (grp.items || [])) {
        if (!item.isAxis && !item.hatDir && String(item.id) === String(button)) {
          btnName = `BTN ${bNumStr} • ${item.name}`;
          foundInActiveKit = true;
          break;
        }
      }
      if (foundInActiveKit) break;
    }
  }
  if (!foundInActiveKit && window.cachedCatalog) {
    const dict = device === 'stick' ? window.cachedCatalog.stick_buttons : window.cachedCatalog.throttle_buttons;
    if (dict && dict[button]) {
      btnName = `BTN ${bNumStr} • ${dict[button].name}`;
      scAct = dict[button].sc_action || '';
    }
  }
  return { btnName, scAct };
}

function logHardwareButton(data) {
  const nowStr = new Date().toLocaleTimeString('pt-PT', { hour12: false });
  const devLabel = data.device === 'stick' ? 'MANCHE (js1)' : 'MANETE (js2)';
  const { btnName, scAct } = _resolveHardwareBtnInfo(data.device, data.button);
  const keyId = `${data.device}:${data.button}`;

  if (data.is_down) {
    _clientBtnPressStart[keyId] = performance.now();
    appendLog(nowStr, `${devLabel} [${btnName}]`, `🟢 PREMIDO / ON${scAct ? ' • ' + scAct : ''}`);
  } else {
    let durationMs = (data.duration_ms != null && !isNaN(data.duration_ms)) ? Number(data.duration_ms) : null;
    const startTs = _clientBtnPressStart[keyId];
    delete _clientBtnPressStart[keyId];
    if (durationMs == null && startTs != null) {
      durationMs = Math.max(1, Math.round(performance.now() - startTs));
    }
    appendLog(
      nowStr,
      `${devLabel} [${btnName}]`,
      `⚪ LIBERTADO / OFF${scAct ? ' • ' + scAct : ''}`,
      durationMs != null ? { durationMs } : null,
    );
  }
}

function logHardwareHat(data) {
  const nowStr = new Date().toLocaleTimeString('pt-PT', { hour12: false });
  const devLabel = data.device === 'stick' ? 'MANCHE (js1)' : 'MANETE (js2)';
  const durMs = (data.duration_ms != null && !isNaN(data.duration_ms) && Number(data.duration_ms) > 0)
    ? Number(data.duration_ms)
    : null;
  const prevDir = data.prev_direction && data.prev_direction !== 'CENTER' ? data.prev_direction : '';
  let dirLabel = `Direção: ${data.direction}`;
  if (durMs != null && prevDir) {
    dirLabel = data.direction === 'CENTER'
      ? `Direção: CENTER (soltou ${prevDir})`
      : `Direção: ${data.direction} (antes: ${prevDir})`;
  }
  appendLog(nowStr, `${devLabel} [POV HAT]`, dirLabel, durMs != null ? { durationMs: durMs } : null);
}

function logGhostEvent(data) {
  const nowStr = data.timestamp || new Date().toLocaleTimeString('pt-PT', { hour12: false });
  const device = data.device === 'stick' ? 'stick' : 'throttle';
  const devLabel = device === 'stick' ? 'MANCHE (js1)' : 'MANETE (js2)';
  const btns = Array.isArray(data.buttons) ? data.buttons : [];
  let targetStr = 'ESCUDADO';
  if (btns.length > 0) {
    const resolved = btns.map(b => _resolveHardwareBtnInfo(device, b).btnName);
    targetStr = resolved.join(', ');
  }
  const kindMap = {
    debounce_spike: 'PULSO CURTO',
    release_glitch: 'MICRO-CORTE',
    mutex: 'PAR IMPOSSÍVEL',
    burst: 'RAJADA GHOST',
    quarantine: 'QUARENTENA',
  };
  const kindTag = kindMap[data.kind] || 'BLOQUEADA';
  const reason = data.reason || 'Interferência USB filtrada pelo Escudo Anti-Ghost';
  const durMs = (data.duration_ms != null && !isNaN(data.duration_ms)) ? Number(data.duration_ms) : null;
  const thrMs = (data.threshold_ms != null && !isNaN(data.threshold_ms)) ? Number(data.threshold_ms) : null;

  appendLog(
    nowStr,
    `👻 GHOST ${devLabel} [${targetStr}]`,
    `🛡️ ${kindTag} • ${reason}`,
    { variant: 'ghost', durationMs: durMs, thresholdMs: thrMs },
  );

  _logGhostCount += 1;
  const ghostBadge = document.getElementById('log-ghost-count-badge');
  if (ghostBadge) {
    const totalSession = Number(data.total_blocked) || _logGhostCount;
    ghostBadge.textContent = `👻 ${_logGhostCount}`;
    ghostBadge.title = `Teclas ghost no registo: ${_logGhostCount} (Total bloqueado na sessão: ${totalSession})`;
    ghostBadge.classList.remove('hidden');
  }
}

function appendLog(timestamp, text, keyHit = '', opts = null) {
  const stream = document.getElementById('log-stream');
  if (!stream) return;

  const isGhost = Boolean(opts && opts.variant === 'ghost');
  const entry = document.createElement('div');
  entry.className = isGhost ? 'log-entry ghost' : 'log-entry';

  const timeSpan = document.createElement('span');
  timeSpan.className = 'timestamp';
  timeSpan.textContent = `[${timestamp}]`;

  const textNode = document.createTextNode(` ${text} `);
  entry.appendChild(timeSpan);
  entry.appendChild(textNode);

  if (keyHit) {
    const keySpan = document.createElement('span');
    keySpan.className = 'key-hit';
    keySpan.textContent = `➔ [${keyHit}]`;
    entry.appendChild(keySpan);
  }

  if (opts && opts.durationMs != null && !isNaN(opts.durationMs)) {
    const durVal = Math.round(Number(opts.durationMs));
    const thrVal = (opts.thresholdMs != null && !isNaN(opts.thresholdMs) && Number(opts.thresholdMs) > 0)
      ? Math.round(Number(opts.thresholdMs))
      : 0;
    if (isGhost || durVal > 0) {
      const durBadge = document.createElement('span');
      let cls = 'log-dur-badge';
      if (isGhost) {
        cls += ' ghost';
      } else if (durVal >= 450) {
        cls += ' long';
      }
      durBadge.className = cls;
      if (isGhost) {
        const durText = durVal > 0 ? _formatPressDuration(durVal) : '<10ms';
        durBadge.textContent = thrVal > 0 ? `⏱️ ${durText} / mín ${thrVal}ms` : `⏱️ ${durText}`;
        durBadge.title = 'Duração do pulso ghost bloqueado';
      } else {
        durBadge.textContent = `⏱️ ${_formatPressDuration(durVal)}`;
        durBadge.title = durVal >= 450
          ? `Pressão longa: ${durVal}ms`
          : `Tempo de pressão: ${durVal}ms`;
      }
      entry.appendChild(durBadge);
    }
  }

  stream.appendChild(entry);

  // Limitar a 250 registos para manter o scroll fluido
  while (stream.children.length > 250) {
    stream.removeChild(stream.firstChild);
  }

  updateLogCountBadge();

  const autoScrollChk = document.getElementById('chk-log-autoscroll');
  if (!autoScrollChk || autoScrollChk.checked) {
    stream.scrollTop = stream.scrollHeight;
  }
}

function scrollLogToTop() {
  const stream = document.getElementById('log-stream');
  if (stream) stream.scrollTop = 0;
}

function scrollLogToBottom() {
  const stream = document.getElementById('log-stream');
  if (stream) stream.scrollTop = stream.scrollHeight;
}

function clearLogStream() {
  initAudio();
  playCockpitSound('click');
  const stream = document.getElementById('log-stream');
  if (!stream) return;
  const nowStr = new Date().toLocaleTimeString('pt-PT', { hour12: false });
  stream.innerHTML = `
    <div class="log-entry">
      <span class="timestamp">[${nowStr}]</span> Registo limpo. A aguardar cliques, tempo de pressão e eventos ghost...
    </div>`;
  _logGhostCount = 0;
  const ghostBadge = document.getElementById('log-ghost-count-badge');
  if (ghostBadge) {
    ghostBadge.textContent = '👻 0';
    ghostBadge.classList.add('hidden');
  }
  updateLogCountBadge();
}

// Diagnóstico do actionmaps (o painel visual Auto-Doctor foi removido; mantém apenas
// a sincronização do caminho do Star Citizen LIVE e tolera elementos em falta).
function renderDiagnosis(data) {
  if (!data || typeof data !== 'object') return;

  // Compatibilidade: só atualiza o banner antigo se ainda existir no DOM.
  const banner = document.getElementById('doctor-banner');
  if (banner) {
    const title = document.getElementById('doctor-title');
    const desc = document.getElementById('doctor-desc');
    const js1Name = document.getElementById('diag-js1-name');
    const js2Name = document.getElementById('diag-js2-name');
    const anomaliesBox = document.getElementById('anomalies-box');
    banner.className = 'glass-panel health-banner hud-brackets ' + (data.healthy ? 'healthy' : 'warning');
    if (title) title.textContent = data.healthy
      ? '✅ Thrusters, Manche (19B) e Manete (32B) Perfeitamente Sincronizados'
      : '⚠️ Anomalias de Thrusters / Controlos Detetadas no Star Citizen';
    if (desc) desc.textContent = data.healthy
      ? 'Nenhum bloqueio de Speed Limiter ou inversão de eixos no actionmaps.xml.'
      : (data.summary || '');
    if (js1Name && data.instances && data.instances['1']) {
      js1Name.textContent = data.instances['1'].product || 'Vazio / Não configurado';
    }
    if (js2Name && data.instances && data.instances['2']) {
      js2Name.textContent = data.instances['2'].product || 'Vazio / Não configurado';
    }
    if (anomaliesBox) {
      anomaliesBox.innerHTML = (data.anomalies && data.anomalies.length > 0)
        ? data.anomalies.map(a => `• ${a}`).join('<br>')
        : '✅ Nenhuma anomalia detetada! Todos os eixos e botões estão prontos.';
    }
  }

  const pathInp = document.getElementById('sc-live-path-input');
  if (pathInp && data.sc_live_dir) {
    pathInp.value = data.sc_live_dir;
  }
  syncScConsoleCmdHint();
}

function syncScConsoleCmdHint(customCmd = '') {
  const cmdEl = document.getElementById('sc-console-cmd');
  if (!cmdEl) return;
  if (customCmd) {
    cmdEl.textContent = customCmd;
    return;
  }
  const stemMap = {
    saitek_x56: 'layout_x56_sc_commander',
    warthog: 'layout_warthog_sc_commander',
    tm_t16000m: 'layout_t16000m_sc_commander',
    tm_t16000m_hosas: 'layout_hosas_sc_commander',
    tm_tca: 'layout_tca_sc_commander',
    tm_tflight: 'layout_tflight_sc_commander'
  };
  const stem = stemMap[activeHotasKit] || 'layout_warthog_sc_commander';
  cmdEl.textContent = `pp_rebindkeys ${stem}`;
}

function showScInstallStatus(ok, message) {
  const box = document.getElementById('sc-install-status-box');
  if (!box) return;
  box.classList.remove('hidden');
  box.style.borderColor = ok ? 'rgba(56, 226, 157, 0.7)' : 'rgba(255, 59, 92, 0.7)';
  box.style.color = ok ? 'var(--mil-green)' : '#ff9aa8';
  box.textContent = message || (ok ? '✅ Operação concluída.' : '⚠️ Ocorreu um erro.');
}

function onProfileInstallResult(data) {
  if (!data) return;
  playCockpitSound(data.ok ? 'chirp' : 'alert');
  if (data.sc_live_dir) {
    const pathInp = document.getElementById('sc-live-path-input');
    if (pathInp) pathInp.value = data.sc_live_dir;
  }
  if (data.stats && data.stats.console_cmd) {
    syncScConsoleCmdHint(data.stats.console_cmd);
  }
  showScInstallStatus(!!data.ok, data.message || '');
}

function browseScLivePath() {
  initAudio();
  playCockpitSound('click');
  showScInstallStatus(true, '📂 A abrir seletor de pastas do Windows...');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'browse_sc_live_path' }));
  }
}

function saveScLivePath() {
  initAudio();
  playCockpitSound('chirp');
  const val = (document.getElementById('sc-live-path-input')?.value || '').trim();
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_sc_live_path', path: val }));
  }
}

function autoDetectScLivePath() {
  initAudio();
  playCockpitSound('chirp');
  showScInstallStatus(true, '🔍 A procurar pasta StarCitizen\\LIVE em todos os discos (C:..Z:)...');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_sc_live_path', path: '' }));
  }
}

function downloadScProfileXml() {
  initAudio();
  playCockpitSound('chirp');
  const mode = document.getElementById('sc-xml-bind-mode')?.value || 'full';
  const a = document.createElement('a');
  a.href = `/api/sc/profile-xml?mode=${encodeURIComponent(mode)}`;
  a.download = '';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  showScInstallStatus(true, '⬇️ A descarregar XML do Star Citizen com todas as tuas configurações do programa!');
}

function copyScConsoleCmd() {
  initAudio();
  playCockpitSound('click');
  const txt = (document.getElementById('sc-console-cmd')?.textContent || '').trim();
  if (txt && navigator.clipboard) {
    navigator.clipboard.writeText(txt).then(() => {
      showScInstallStatus(true, `📋 Comando copiado: ${txt}\nNo Star Citizen, abre a consola (~), cola e prime Enter.`);
    }).catch(() => {});
  }
}

// Actions from UI
function manualTrigger(actionId) {
  initAudio();
  triggerShipVoiceForAction(actionId);
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'trigger_action', action_id: actionId }));
  }
}

function fixActionMaps() {
  initAudio();
  playCockpitSound('chirp');
  showScInstallStatus(true, '⏳ A reparar actionmaps.xml do Star Citizen (aceita o pedido UAC se aparecer)...');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'fix_actionmaps' }));
  }
}

function installProfile() {
  initAudio();
  playCockpitSound('chirp');
  const scPath = (document.getElementById('sc-live-path-input')?.value || '').trim();
  const bindMode = document.getElementById('sc-xml-bind-mode')?.value || 'full';
  showScInstallStatus(true, '⏳ A gerar XML com as tuas configurações e a instalar na pasta do Star Citizen (aceita o pedido UAC se aparecer)...');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'install_profile', sc_path: scPath, bind_mode: bindMode }));
  }
}

function createBackup() {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'create_backup' }));
  }
}

function requestDiagnosis() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'request_diagnosis' }));
  }
}

function populateConfig(cfg) {
  if (!cfg) return;

  // Hidrata Macros, Voz AI, Calibração de Eixos, RGB X56, Modo Único e Modo de Envio!
  if (cfg.macros && typeof cfg.macros === 'object') {
    cachedMacros = cfg.macros;
    renderMacrosList();
    populateMacroSelects();
  }
  if (cfg.voice_settings && typeof cfg.voice_settings === 'object') {
    applyVoiceSettings(cfg.voice_settings);
  }
  if (cfg.axis_calibration && typeof cfg.axis_calibration === 'object') {
    applyAxisCalibrationData(cfg.axis_calibration);
  }
  if (cfg.x56_rgb && typeof cfg.x56_rgb === 'object') {
    applyX56RgbStatus(cfg.x56_rgb);
  }
  if (cfg.sc_grpc_telemetry && typeof cfg.sc_grpc_telemetry === 'object') {
    const chkG = document.getElementById('chk-sc-grpc-enabled');
    const inpH = document.getElementById('inp-sc-grpc-host');
    const inpP = document.getElementById('inp-sc-grpc-port');
    if (chkG && cfg.sc_grpc_telemetry.enabled !== undefined) chkG.checked = !!cfg.sc_grpc_telemetry.enabled;
    if (inpH && cfg.sc_grpc_telemetry.host) inpH.value = cfg.sc_grpc_telemetry.host;
    if (inpP && cfg.sc_grpc_telemetry.port) inpP.value = cfg.sc_grpc_telemetry.port;
  }
  if (cfg.razer_chroma && typeof cfg.razer_chroma === 'object') {
    applyRazerStatus({ ...razerState, ...cfg.razer_chroma, manual_style: cfg.razer_chroma.style || razerState.manual_style });
  }
  if (cfg.philips_ambilight && typeof cfg.philips_ambilight === 'object') {
    applyAmbilightStatus({ ...ambilightState, ...cfg.philips_ambilight, manual_style: cfg.philips_ambilight.style || ambilightState.manual_style });
  }
  if (cfg.reactive_lighting && typeof cfg.reactive_lighting === 'object') {
    applyReactiveLightingStatus(cfg.reactive_lighting);
  }
  if (cfg.star_citizen_live_path) {
    const scInp = document.getElementById('sc-live-path-input');
    if (scInp && !scInp.value) scInp.value = cfg.star_citizen_live_path;
  }
  syncScConsoleCmdHint();

  if (cfg.single_mode_enabled !== undefined) {
    singleModeEnabled = !!cfg.single_mode_enabled;
    syncSingleModeUI();
  }
  if (cfg.input_send_mode) {
    applyInputModeStatus({ input_send_mode: cfg.input_send_mode });
  }
  if (cfg.button_debounce_ms !== undefined) {
    const selDeb = document.getElementById('sel-button-debounce');
    if (selDeb) {
      const valStr = String(cfg.button_debounce_ms);
      if ([...selDeb.options].some(o => o.value === valStr)) {
        selDeb.value = valStr;
      }
    }
  }

  if (cfg.slew_deadzone_percent !== undefined) {
    const sDz = document.getElementById('slider-deadzone');
    if (sDz) {
      sDz.value = cfg.slew_deadzone_percent;
      updateDeadzone(cfg.slew_deadzone_percent);
    }
  }
  if (cfg.virtual_yaw_assist !== undefined) {
    const chkYaw = document.getElementById('chk-yaw-assist');
    if (chkYaw) chkYaw.checked = cfg.virtual_yaw_assist;
  }
  if (cfg.active_profile) {
    const localProf = CLIENT_PROFILES[cfg.active_profile] || CLIENT_PROFILES.combat;
    applyProfileData(cfg.active_profile, {
      ...localProf,
      curve_type: cfg.curve_type || localProf.curve_type,
      curve_exponent: cfg.curve_exponent || localProf.curve_exponent,
      afterburner_auto_boost: cfg.afterburner_auto_boost !== undefined ? cfg.afterburner_auto_boost : localProf.afterburner_auto_boost,
      mappings: cfg.mappings || localProf.mappings
    });
  } else {
    if (cfg.curve_exponent) {
      currentExponent = cfg.curve_exponent;
      const sExp = document.getElementById('slider-exponent');
      const lExp = document.getElementById('label-exponent');
      if (sExp) sExp.value = Math.round(cfg.curve_exponent * 10);
      if (lExp) lExp.textContent = cfg.curve_exponent.toFixed(1);
    }
    if (cfg.curve_type) {
      currentCurveType = cfg.curve_type;
      const selC = document.getElementById('select-curve-type');
      if (selC) selC.value = cfg.curve_type;
    }
    drawCurveCanvas();
    if (cfg.mappings) {
      populateMatrix(cfg.mappings);
    }
  }
}

// State for Matrix Filtering & Modal Editor
let cachedMatrixMappings = {};
let matrixFilterSearch = '';
let matrixCategoryFilter = 'all';
let editingActionId = null;
let isKeyCapturing = false;

function getActionCategory(actionId) {
  if (actionId.endsWith('_SHIFT') || actionId.startsWith('S2_SHIFT') || actionId.startsWith('S1_SHIFT') || (actionId.startsWith('TMS_') && actionId.includes('SHIFT')) || (actionId.startsWith('DMS_') && actionId.includes('SHIFT')) || (actionId.startsWith('CMS_') && actionId.includes('SHIFT'))) {
    return { id: 'shift', label: 'Camada Shift S4', color: 'var(--neon-amber)' };
  }
  if (actionId.startsWith('STICK_BTN_') || actionId.startsWith('TRIM_HAT_') || actionId.startsWith('X56_STK_')) {
    return { id: 'stick', label: actionId.startsWith('X56_STK_') ? 'Manche X56' : 'Manche A-10C', color: 'var(--neon-green)' };
  }
  if (X56_GLOBAL_MODE_IDS.includes(actionId)) {
    return { id: 'throttle_base', label: 'X56 MODE (M1/M2/S1)', color: 'var(--neon-amber)' };
  }
  if (actionId.startsWith('X56_THR_')) {
    const n = parseInt(actionId.slice(8), 10);
    if ((n >= 1 && n <= 5) || (n >= 20 && n <= 33)) {
      return { id: 'throttle_grips', label: 'Punho Manete X56', color: 'var(--neon-cyan)' };
    }
    return { id: 'throttle_base', label: 'Base Manete X56', color: '#88aaff' };
  }
  if (actionId.startsWith('CHINA_') || actionId.startsWith('MIC_') || actionId.startsWith('SLEW_') || 
      actionId.startsWith('LTB_') || actionId.startsWith('VISOR_') || actionId.startsWith('SPDBRK_') || 
      actionId.startsWith('BOAT_') || actionId.startsWith('PINKY_') || actionId.startsWith('COOLIE_')) {
    return { id: 'throttle_grips', label: 'Punhos Manete', color: 'var(--neon-cyan)' };
  }
  return { id: 'throttle_base', label: 'Base Manete', color: '#88aaff' };
}

function filterMatrixTable(searchTerm) {
  matrixFilterSearch = (searchTerm || '').trim().toLowerCase();
  renderMatrixRows();
}

function setMatrixCategoryFilter(cat, btnElement) {
  matrixCategoryFilter = cat || 'all';
  document.querySelectorAll('.matrix-cat-btn').forEach(b => b.classList.remove('active'));
  if (btnElement) btnElement.classList.add('active');
  renderMatrixRows();
}

function renderMatrixRows() {
  const tbody = document.getElementById('matrix-tbody');
  const countBadge = document.getElementById('matrix-count-badge');
  if (!tbody) return;
  tbody.innerHTML = '';

  const entries = Object.entries(cachedMatrixMappings);
  let visibleCount = 0;

  for (const [id, m] of entries) {
    const cat = getActionCategory(id);

    // Apply category filter
    if (matrixCategoryFilter !== 'all' && cat.id !== matrixCategoryFilter) {
      continue;
    }

    // Apply search filter
    const keyStr = (m.key || '').toLowerCase();
    const modsStr = (m.modifiers || []).join(' ').toLowerCase();
    const descStr = (m.desc || '').toLowerCase();
    const idStr = id.toLowerCase();
    if (matrixFilterSearch) {
      const match = idStr.includes(matrixFilterSearch) || 
                    descStr.includes(matrixFilterSearch) || 
                    keyStr.includes(matrixFilterSearch) || 
                    modsStr.includes(matrixFilterSearch) ||
                    cat.label.toLowerCase().includes(matrixFilterSearch);
      if (!match) continue;
    }

    visibleCount++;
    const tr = document.createElement('tr');
    tr.style.borderBottom = '1px solid rgba(255, 255, 255, 0.05)';
    tr.style.transition = 'background 0.15s';
    tr.onmouseenter = () => { tr.style.background = 'rgba(0, 210, 255, 0.06)'; };
    tr.onmouseleave = () => { tr.style.background = ''; };

    const modsArray = normalizeModsListJS(m.modifiers);
    const hasKey = Boolean(m.key && m.key.trim());
    const hasMacro = Boolean(m.macro_id && cachedMacros[m.macro_id]);
    const hasMode = Boolean(m.mode_action && m.mode_action.trim());

    let keyBadgeHtml = '';
    if (hasMode) {
      keyBadgeHtml = `<span class="key-badge hold-pill">${_resolveModeActionLabel(m.mode_action.trim())}</span>`;
    } else if (hasMacro) {
      const mac = cachedMacros[m.macro_id];
      const loopTag = (mac.loop_mode && mac.loop_mode !== 'once') ? ' 🔁' : '';
      keyBadgeHtml = `<span class="key-badge macro-pill">${mac.icon || '⚡'} MACRO: ${mac.name || m.macro_id}${loopTag}</span>`;
    } else if (hasKey) {
      const parts = [];
      for (const mod of modsArray) {
        parts.push(`<span class="key-badge mod">${mod}</span>`);
      }
      parts.push(`<span class="key-badge">${m.key}</span>`);
      keyBadgeHtml = parts.join(' + ');
    } else if (X56_MODE_DEFAULT_LABELS[id]) {
      const lbl = singleModeEnabled ? 'Livre (Editar)' : `${X56_MODE_DEFAULT_LABELS[id]} (Padrão)`;
      keyBadgeHtml = `<span class="key-badge hold-pill">${lbl}</span>`;
    } else {
      keyBadgeHtml = `<span class="key-badge dim">Desativado / Nativo</span>`;
    }

    const pm = (m.press_mode || 'auto').toLowerCase();
    const hasLong = Boolean((m.long_key && m.long_key.trim()) || (m.long_macro_id && cachedMacros[m.long_macro_id]));
    let modeCell = pm === 'pulse'
      ? `⚡ ${m.hold_ms || 60}ms`
      : (pm === 'hold' ? '✊ Contínuo' : (hasLong ? `⏱️ Duplo (${m.hold_ms || 60}ms)` : '✊ Auto-Contínuo'));
    if ((m.rgb_color && m.rgb_color.trim()) || (m.rgb_effect && m.rgb_effect !== 'solid')) {
      const col = m.rgb_color || '#00D2FF';
      const ef = m.rgb_effect || 'solid';
      const dTxt = m.rgb_mode === 'toggle' ? 'Toggle' : (m.rgb_mode === 'while_held' || Number(m.rgb_duration_ms) === 0 ? 'Hold' : `${m.rgb_duration_ms || 1200}ms`);
      modeCell += ` <span class="rgb-action-dot" style="background:${col}; box-shadow:0 0 6px ${col};" title="RGB X56: ${ef} (${dTxt})"></span>`;
    }

    tr.innerHTML = `
      <td style="padding: 10px 12px; font-weight: bold;">
        <span style="color: var(--neon-cyan);">${id}</span><br>
        <span style="font-size: 10px; color: ${cat.color}; font-weight: normal;">${cat.label}</span>
      </td>
      <td style="padding: 10px 12px; color: #fff; font-size: 12px;">${m.desc || id}</td>
      <td style="padding: 10px 12px;">${keyBadgeHtml}</td>
      <td style="padding: 10px 12px; color: var(--neon-amber);">${modsArray.join('+') || '<span style="color:var(--text-dim)">Nenhum</span>'}</td>
      <td style="padding: 10px 12px; color: var(--text-dim);">${modeCell}</td>
      <td style="padding: 10px 12px; text-align: right; white-space: nowrap;">
        <button class="edit-btn-pill" onclick="openKeyEditorModal('${id}')" title="Editar tecla, modificadores L/R, modo e RGB">✏️ Editar</button>
        <button class="btn-secondary" style="padding: 3px 8px; font-size: 11px; margin-left: 4px;" onclick="manualTrigger('${id}')" title="Testar ação">⚡ Testar</button>
        <button class="btn-secondary" style="padding: 3px 8px; font-size: 11px; margin-left: 4px; color: var(--neon-red);" onclick="quickClearKey('${id}')" title="Limpar tecla">❌</button>
      </td>
    `;
    tbody.appendChild(tr);
  }

  if (countBadge) {
    countBadge.textContent = `${visibleCount} ${visibleCount === 1 ? 'ação' : 'ações'}`;
  }
  renderVisualMapping();
  if (typeof renderVoiceCalloutsEditor === 'function') renderVoiceCalloutsEditor();
}

function populateMatrix(mappings) {
  if (!mappings) return;
  cachedMatrixMappings = { ...mappings };
  const tagEl = document.getElementById('matrix-active-profile-tag');
  if (tagEl && CLIENT_PROFILES[currentProfile]) {
    tagEl.textContent = CLIENT_PROFILES[currentProfile].name || currentProfile;
  }
  renderMatrixRows();
}

const LR_MOD_FIELDS = [
  { id: 'modal-chk-lctrl', mod: 'LCTRL' },
  { id: 'modal-chk-rctrl', mod: 'RCTRL' },
  { id: 'modal-chk-lalt', mod: 'LALT' },
  { id: 'modal-chk-ralt', mod: 'RALT' },
  { id: 'modal-chk-lshift', mod: 'LSHIFT' },
  { id: 'modal-chk-rshift', mod: 'RSHIFT' }
];
const LR_LONG_MOD_FIELDS = [
  { id: 'modal-chk-long-lctrl', mod: 'LCTRL' },
  { id: 'modal-chk-long-rctrl', mod: 'RCTRL' },
  { id: 'modal-chk-long-lalt', mod: 'LALT' },
  { id: 'modal-chk-long-ralt', mod: 'RALT' },
  { id: 'modal-chk-long-lshift', mod: 'LSHIFT' },
  { id: 'modal-chk-long-rshift', mod: 'RSHIFT' }
];

const _heldCaptureMods = new Set();

function _readModalMods(fields) {
  const out = [];
  for (const f of fields) {
    if (document.getElementById(f.id)?.checked) out.push(f.mod);
  }
  return out;
}

function _writeModalMods(fields, modsList) {
  const norm = new Set(normalizeModsListJS(modsList));
  for (const f of fields) {
    const el = document.getElementById(f.id);
    if (el) el.checked = norm.has(f.mod);
  }
}

function toggleModalRgbInputs() {
  const chk = document.getElementById('modal-chk-rgb-temp');
  const row = document.getElementById('modal-rgb-controls-row');
  const col = document.getElementById('modal-input-rgb-color');
  const eff = document.getElementById('modal-select-rgb-effect');
  const mode = document.getElementById('modal-select-rgb-mode');
  const msInp = document.getElementById('modal-input-rgb-ms');
  const msWrap = document.getElementById('modal-rgb-ms-wrap');
  const enabled = !!chk?.checked;

  if (row) row.style.opacity = enabled ? '1' : '0.45';
  if (col) col.disabled = !enabled;
  if (eff) eff.disabled = !enabled;
  if (mode) mode.disabled = !enabled;
  if (msInp) msInp.disabled = !enabled;
  if (msWrap) msWrap.style.display = (mode && mode.value !== 'timed') ? 'none' : 'flex';
}

function setModalRgbQuick(hex) {
  const chk = document.getElementById('modal-chk-rgb-temp');
  const col = document.getElementById('modal-input-rgb-color');
  if (chk) chk.checked = true;
  if (col) col.value = hex;
  toggleModalRgbInputs();
  updateModalPreview();
}

function setModalRgbPreset(hex, effect, mode, durMs = 3000) {
  initAudio();
  playCockpitSound('chirp');
  const chk = document.getElementById('modal-chk-rgb-temp');
  const col = document.getElementById('modal-input-rgb-color');
  const eff = document.getElementById('modal-select-rgb-effect');
  const selMode = document.getElementById('modal-select-rgb-mode');
  const msInp = document.getElementById('modal-input-rgb-ms');
  if (chk) chk.checked = true;
  if (col) col.value = hex;
  if (eff) eff.value = effect || 'solid';
  if (selMode) selMode.value = mode || 'timed';
  if (msInp) msInp.value = durMs || 3000;
  toggleModalRgbInputs();
  updateModalPreview();
}

// Modal Open / Close
function openKeyEditorModal(actionId) {
  initAudio();
  playCockpitSound('chirp');
  editingActionId = actionId;
  const m = cachedMatrixMappings[actionId] || { key: '', modifiers: [], desc: actionId, hold_ms: 60 };

  document.getElementById('modal-action-id').textContent = actionId;
  document.getElementById('modal-input-desc').value = m.desc || actionId;
  document.getElementById('modal-input-key').value = m.key || '';

  _writeModalMods(LR_MOD_FIELDS, m.modifiers || []);

  const selPressMode = document.getElementById('modal-select-press-mode');
  if (selPressMode) selPressMode.value = (m.press_mode || 'auto').toLowerCase();

  const hold = (m.hold_ms !== undefined && m.hold_ms !== null && Number(m.hold_ms) > 0) ? Number(m.hold_ms) : 60;
  updateHoldDurationDisplay(hold);

  populateMacroSelects();
  populateModeActionSelect();
  const selMacro = document.getElementById('modal-select-macro');
  if (selMacro) selMacro.value = m.macro_id || '';
  const selModeAct = document.getElementById('modal-select-mode-action');
  if (selModeAct) selModeAct.value = m.mode_action || '';

  // RGB Temporário / Animado X56
  const hasRgb = Boolean((m.rgb_color && m.rgb_color.trim()) || (m.rgb_effect && m.rgb_effect !== 'solid'));
  const chkRgb = document.getElementById('modal-chk-rgb-temp');
  const inpRgb = document.getElementById('modal-input-rgb-color');
  const selRgbEff = document.getElementById('modal-select-rgb-effect');
  const selRgbMode = document.getElementById('modal-select-rgb-mode');
  const inpRgbMs = document.getElementById('modal-input-rgb-ms');
  if (chkRgb) chkRgb.checked = hasRgb;
  if (inpRgb) inpRgb.value = (m.rgb_color && m.rgb_color.trim()) ? m.rgb_color : '#FF1E2D';
  if (selRgbEff) selRgbEff.value = m.rgb_effect || 'solid';
  const durVal = (m.rgb_duration_ms !== undefined && m.rgb_duration_ms !== null) ? Number(m.rgb_duration_ms) : 3000;
  const rgbModeVal = m.rgb_mode || ((hasRgb && durVal === 0) ? 'while_held' : 'timed');
  if (selRgbMode) selRgbMode.value = ['timed', 'while_held', 'toggle'].includes(rgbModeVal) ? rgbModeVal : 'timed';
  if (inpRgbMs) inpRgbMs.value = durVal > 0 ? durVal : 3000;
  toggleModalRgbInputs();

  const longKeyEl = document.getElementById('modal-input-long-key');
  if (longKeyEl) longKeyEl.value = m.long_key || '';
  const selLongMacro = document.getElementById('modal-select-long-macro');
  if (selLongMacro) selLongMacro.value = m.long_macro_id || '';
  _writeModalMods(LR_LONG_MOD_FIELDS, m.long_modifiers || []);

  const lThresh = m.long_threshold_ms || 450;
  const lSlider = document.getElementById('modal-slider-long-threshold');
  const lDisp = document.getElementById('modal-long-threshold-display');
  if (lSlider) lSlider.value = lThresh;
  if (lDisp) lDisp.textContent = `${lThresh}ms`;
  const lHoldInput = document.getElementById('modal-input-long-hold');
  if (lHoldInput) lHoldInput.value = m.long_hold_ms || 120;

  stopKeyCapture();
  updateModalPreview();

  const modal = document.getElementById('key-editor-modal');
  if (modal) modal.classList.add('active');
}

function closeKeyEditorModal() {
  stopKeyCapture();
  const modal = document.getElementById('key-editor-modal');
  if (modal) modal.classList.remove('active');
  editingActionId = null;
}

function updateHoldDurationDisplay(val, fromNumberInput = false) {
  let num = parseInt(val, 10);
  if (isNaN(num)) num = 60;
  num = Math.max(20, Math.min(10000, num));
  const slider = document.getElementById('modal-slider-hold');
  const numInput = document.getElementById('modal-input-hold');
  const disp = document.getElementById('modal-hold-display');
  if (slider) slider.value = Math.min(3000, num);
  if (numInput && !fromNumberInput) numInput.value = num;
  if (disp) disp.textContent = `${num}ms`;
}

function updateModalPreview() {
  const key = (document.getElementById('modal-input-key')?.value || '').trim().toUpperCase();
  const macroId = (document.getElementById('modal-select-macro')?.value || '').trim();
  const modeAction = (document.getElementById('modal-select-mode-action')?.value || '').trim();
  const pressMode = (document.getElementById('modal-select-press-mode')?.value || 'auto').toLowerCase();
  const mods = _readModalMods(LR_MOD_FIELDS);
  const rgbOn = !!document.getElementById('modal-chk-rgb-temp')?.checked;
  const rgbHex = document.getElementById('modal-input-rgb-color')?.value || '';
  const rgbTag = rgbOn && rgbHex ? `  •  🌈 ${rgbHex.toUpperCase()}` : '';

  const display = document.getElementById('modal-key-display');
  if (!display) return;

  if (modeAction) {
    display.textContent = `${_resolveModeActionLabel(modeAction)}${rgbTag}`;
    display.style.color = 'var(--mil-amber)';
    return;
  }
  if (macroId && cachedMacros[macroId]) {
    const mac = cachedMacros[macroId];
    const loopTxt = (mac.loop_mode && mac.loop_mode !== 'once') ? ' [🔁 LOOP]' : '';
    display.textContent = `${mac.icon || '⚡'} MACRO: ${mac.name || macroId}${loopTxt}${rgbTag}`;
    display.style.color = '#d8b4fe';
    return;
  }
  if (!key) {
    if (editingActionId && X56_MODE_DEFAULT_LABELS[editingActionId]) {
      display.textContent = singleModeEnabled
        ? `LIVRE (clica acima p/ mapear qualquer tecla)${rgbTag}`
        : `${X56_MODE_DEFAULT_LABELS[editingActionId]} (ou define uma Tecla)${rgbTag}`;
      display.style.color = 'var(--neon-amber)';
    } else {
      display.textContent = `NENHUMA (Nativo DirectInput)${rgbTag}`;
      display.style.color = 'var(--text-dim)';
    }
    return;
  }

  const parts = [...mods, key];
  const longKey = (document.getElementById('modal-input-long-key')?.value || '').trim();
  const longMac = (document.getElementById('modal-select-long-macro')?.value || '').trim();
  const hasLong = Boolean(longKey || longMac);
  let pmHint = '';
  if (pressMode === 'hold' || (pressMode === 'auto' && !hasLong && !['MWHEEL_UP', 'MWHEEL_DOWN'].includes(key))) {
    pmHint = '  [✊ CONTÍNUO]';
  } else if (pressMode === 'pulse') {
    pmHint = '  [⚡ PULSO]';
  }

  display.textContent = parts.join(' + ') + pmHint + rgbTag;
  display.style.color = 'var(--neon-cyan)';
}

function selectMouseKey(mouseKey) {
  initAudio();
  document.getElementById('modal-input-key').value = mouseKey;
  stopKeyCapture();
  updateModalPreview();
  playCockpitSound('chirp');
}

function startKeyCapture() {
  initAudio();
  playCockpitSound('chirp');
  isKeyCapturing = true;
  _heldCaptureMods.clear();
  window._captureStartTs = Date.now();
  const box = document.getElementById('modal-key-listener-box');
  const status = document.getElementById('modal-listener-status');
  if (box) box.classList.add('listening');
  if (status) {
    status.textContent = '🔴 A OUVIR TECLADO (EX: R-ALT + K, L-CTRL + Z)... PRESSIONA AGORA OU ESC P/ CANCELAR';
    status.style.color = 'var(--neon-amber)';
  }
}

function stopKeyCapture() {
  isKeyCapturing = false;
  _heldCaptureMods.clear();
  const box = document.getElementById('modal-key-listener-box');
  const status = document.getElementById('modal-listener-status');
  if (box) box.classList.remove('listening');
  if (status) {
    status.textContent = '🖱️ Clica aqui para capturar tecla (deteta Left/Right Alt, Ctrl e Shift!) ou botão do rato';
    status.style.color = 'var(--neon-cyan)';
  }
}

const CODE_TO_LR_MOD = {
  ControlLeft: 'LCTRL',
  ControlRight: 'RCTRL',
  AltLeft: 'LALT',
  AltRight: 'RALT',
  ShiftLeft: 'LSHIFT',
  ShiftRight: 'RSHIFT'
};

const CODE_TO_SC_KEY = {
  Space: 'SPACE',
  Enter: 'ENTER',
  Backspace: 'BACKSPACE',
  Tab: 'TAB',
  CapsLock: 'CAPSLOCK',
  Insert: 'INSERT',
  Delete: 'DELETE',
  Home: 'HOME',
  End: 'END',
  PageUp: 'PGUP',
  PageDown: 'PGDN',
  ArrowUp: 'UP',
  ArrowDown: 'DOWN',
  ArrowLeft: 'LEFT',
  ArrowRight: 'RIGHT',
  Minus: 'MINUS',
  Equal: 'EQUAL',
  BracketLeft: 'LBRACKET',
  BracketRight: 'RBRACKET',
  Semicolon: 'SEMICOLON',
  Quote: 'QUOTE',
  Backquote: 'BACKQUOTE',
  Backslash: 'BACKSLASH',
  Comma: 'COMMA',
  Period: 'PERIOD',
  Slash: 'SLASH',
  NumpadAdd: 'NUM_ADD',
  NumpadSubtract: 'NUM_SUB',
  NumpadMultiply: 'NUM_MUL',
  NumpadDivide: 'NUM_DIV',
  NumpadDecimal: 'NUM_DEC',
  NumpadEnter: 'NUM_ENTER'
};

function handleGlobalKeyUp(event) {
  const lrMod = CODE_TO_LR_MOD[event.code];
  if (lrMod) _heldCaptureMods.delete(lrMod);
}

function handleGlobalKeyCapture(event) {
  const modal = document.getElementById('key-editor-modal');
  if (!modal || !modal.classList.contains('active')) return;

  if (event.key === 'Escape') {
    if (isKeyCapturing) {
      stopKeyCapture();
    } else {
      closeKeyEditorModal();
    }
    return;
  }

  if (!isKeyCapturing) return;

  event.preventDefault();
  event.stopPropagation();

  const lrMod = CODE_TO_LR_MOD[event.code];
  if (lrMod) {
    _heldCaptureMods.add(lrMod);
    _writeModalMods(LR_MOD_FIELDS, Array.from(_heldCaptureMods));
    updateModalPreview();
    return;
  }
  if (['Shift', 'Control', 'Alt', 'Meta', 'AltGraph'].includes(event.key)) {
    if (event.key === 'AltGraph') {
      _heldCaptureMods.add('RALT');
      _heldCaptureMods.delete('LCTRL');
      _writeModalMods(LR_MOD_FIELDS, Array.from(_heldCaptureMods));
      updateModalPreview();
    }
    return;
  }

  // Resolve tecla principal pelo event.code (independente de maiúsculas/acentos com Alt/Ctrl/Shift!)
  let keyName = '';
  const code = event.code || '';
  if (CODE_TO_SC_KEY[code]) {
    keyName = CODE_TO_SC_KEY[code];
  } else if (/^Key([A-Z])$/.test(code)) {
    keyName = code.slice(3);
  } else if (/^Digit([0-9])$/.test(code)) {
    keyName = code.slice(5);
  } else if (/^F([1-9]|1[0-2])$/.test(code)) {
    keyName = code;
  } else if (/^Numpad([0-9])$/.test(code)) {
    keyName = 'NUM' + code.slice(6);
  } else {
    keyName = (event.key || '').toUpperCase();
    if (keyName === ' ') keyName = 'SPACE';
  }

  // Reconstrói modificadores L/R exatos (com fallback p/ L-side se já vinham premidos antes do capture)
  const finalMods = new Set(_heldCaptureMods);
  // No Windows, AltGr dispara ctrlKey + AltRight; remove LCTRL fantasma se RALT estiver ativo
  if (finalMods.has('RALT') && !event.getModifierState?.('Control')) {
    finalMods.delete('LCTRL');
  }
  if (event.ctrlKey && !finalMods.has('LCTRL') && !finalMods.has('RCTRL') && !finalMods.has('RALT')) {
    finalMods.add('LCTRL');
  }
  if (event.altKey && !finalMods.has('LALT') && !finalMods.has('RALT')) {
    finalMods.add('LALT');
  }
  if (event.shiftKey && !finalMods.has('LSHIFT') && !finalMods.has('RSHIFT')) {
    finalMods.add('LSHIFT');
  }

  document.getElementById('modal-input-key').value = keyName;
  _writeModalMods(LR_MOD_FIELDS, Array.from(finalMods));

  stopKeyCapture();
  updateModalPreview();
  playCockpitSound('chirp');
}

function saveModalKey() {
  if (!editingActionId) return;
  initAudio();
  playCockpitSound('click');

  const key = document.getElementById('modal-input-key').value.trim().toUpperCase();
  const desc = document.getElementById('modal-input-desc').value.trim() || editingActionId;
  const numInputEl = document.getElementById('modal-input-hold');
  const holdRaw = numInputEl ? numInputEl.value : document.getElementById('modal-slider-hold').value;
  const hold = Math.max(20, Math.min(10000, parseInt(holdRaw, 10) || 60));
  const pressMode = (document.getElementById('modal-select-press-mode')?.value || 'auto').toLowerCase();
  const modeAction = (document.getElementById('modal-select-mode-action')?.value || '').trim();
  const mods = _readModalMods(LR_MOD_FIELDS);

  const rgbEnabled = !!document.getElementById('modal-chk-rgb-temp')?.checked;
  const rgbColor = rgbEnabled ? (document.getElementById('modal-input-rgb-color')?.value || '#FF1E2D').toUpperCase() : '';
  const rgbEffect = rgbEnabled ? (document.getElementById('modal-select-rgb-effect')?.value || 'solid') : 'solid';
  const rgbMode = rgbEnabled ? (document.getElementById('modal-select-rgb-mode')?.value || 'timed') : 'timed';
  const rgbDurationMs = rgbEnabled
    ? (rgbMode === 'while_held' ? 0 : Math.max(200, parseInt(document.getElementById('modal-input-rgb-ms')?.value || '3000', 10) || 3000))
    : 1200;

  const macroId = (document.getElementById('modal-select-macro')?.value || '').trim();
  const longKey = (document.getElementById('modal-input-long-key')?.value || '').trim().toUpperCase();
  const longMacroId = (document.getElementById('modal-select-long-macro')?.value || '').trim();
  const longMods = _readModalMods(LR_LONG_MOD_FIELDS);
  const longThresh = parseInt(document.getElementById('modal-slider-long-threshold')?.value || '450', 10);
  const longHold = Math.max(20, Math.min(10000, parseInt(document.getElementById('modal-input-long-hold')?.value || '120', 10) || 120));

  const entry = {
    key,
    modifiers: mods,
    desc,
    hold_ms: hold,
    press_mode: pressMode,
    mode_action: modeAction,
    rgb_color: rgbColor,
    rgb_effect: rgbEffect,
    rgb_mode: rgbMode,
    rgb_duration_ms: rgbDurationMs,
    macro_id: macroId,
    long_key: longKey,
    long_modifiers: longMods,
    long_hold_ms: longHold,
    long_macro_id: longMacroId,
    long_threshold_ms: longThresh
  };

  cachedMatrixMappings[editingActionId] = { ...entry };

  if (singleModeEnabled || X56_GLOBAL_MODE_IDS.includes(editingActionId)) {
    Object.values(CLIENT_PROFILES).forEach(p => {
      if (p && p.mappings) p.mappings[editingActionId] = { ...entry };
    });
  } else if (CLIENT_PROFILES[currentProfile]) {
    CLIENT_PROFILES[currentProfile].mappings[editingActionId] = { ...entry };
  }

  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({
      type: 'update_mapping',
      action_id: editingActionId,
      ...entry
    }));
  }

  renderMatrixRows();
  if (typeof renderVoiceCalloutsEditor === 'function') renderVoiceCalloutsEditor();
  closeKeyEditorModal();
}

function clearCurrentModalKey() {
  document.getElementById('modal-input-key').value = '';
  _writeModalMods(LR_MOD_FIELDS, []);
  _writeModalMods(LR_LONG_MOD_FIELDS, []);
  const selMacro = document.getElementById('modal-select-macro');
  if (selMacro) selMacro.value = '';
  const selModeAct = document.getElementById('modal-select-mode-action');
  if (selModeAct) selModeAct.value = '';
  const selPress = document.getElementById('modal-select-press-mode');
  if (selPress) selPress.value = 'auto';
  const chkRgb = document.getElementById('modal-chk-rgb-temp');
  if (chkRgb) chkRgb.checked = false;
  const longKey = document.getElementById('modal-input-long-key');
  if (longKey) longKey.value = '';
  const longMac = document.getElementById('modal-select-long-macro');
  if (longMac) longMac.value = '';
  toggleModalRgbInputs();
  updateModalPreview();
  saveModalKey();
}

function quickClearKey(actionId) {
  initAudio();
  playCockpitSound('click');
  if (!cachedMatrixMappings[actionId]) return;
  cachedMatrixMappings[actionId].key = '';
  cachedMatrixMappings[actionId].modifiers = [];
  cachedMatrixMappings[actionId].macro_id = '';
  cachedMatrixMappings[actionId].mode_action = '';
  cachedMatrixMappings[actionId].rgb_color = '';

  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({
      type: 'update_mapping',
      action_id: actionId,
      key: '',
      modifiers: [],
      macro_id: '',
      mode_action: '',
      rgb_color: '',
      desc: cachedMatrixMappings[actionId].desc,
      hold_ms: cachedMatrixMappings[actionId].hold_ms || 60
    }));
  }
  renderMatrixRows();
}

function testModalKey() {
  initAudio();
  playCockpitSound('chirp');
  if (editingActionId && ws && ws.readyState === WebSocket.OPEN) {
    const key = document.getElementById('modal-input-key').value.trim().toUpperCase();
    const numInputEl = document.getElementById('modal-input-hold');
    const hold = Math.max(20, Math.min(10000, parseInt(numInputEl ? numInputEl.value : document.getElementById('modal-slider-hold').value, 10) || 60));
    const mods = _readModalMods(LR_MOD_FIELDS);
    const rgbOn = !!document.getElementById('modal-chk-rgb-temp')?.checked;
    const rgbColor = rgbOn ? (document.getElementById('modal-input-rgb-color')?.value || '') : '';
    const rgbEffect = rgbOn ? (document.getElementById('modal-select-rgb-effect')?.value || 'solid') : 'solid';
    const rgbDur = rgbOn ? (parseInt(document.getElementById('modal-input-rgb-ms')?.value || '3000', 10) || 3000) : 0;
    ws.send(JSON.stringify({
      type: 'trigger_action',
      action_id: editingActionId,
      preview: true,
      key: key,
      modifiers: mods,
      hold_ms: hold,
      rgb_color: rgbColor,
      rgb_effect: rgbEffect,
      rgb_duration_ms: rgbDur
    }));
  }
}

function saveAllCurrentMappings() {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'save_all_mappings', mappings: cachedMatrixMappings }));
  }
}

function resetActiveProfileMappings() {
  if (confirm(`Tem a certeza que deseja restaurar as teclas padrão de fábrica para o modo "${CLIENT_PROFILES[currentProfile]?.name || currentProfile}"?`)) {
    initAudio();
    playCockpitSound('chirp');
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'reset_profile_mappings', profile: currentProfile }));
    }
  }
}

function onMappingUpdated(data) {
  if (data.mappings) {
    cachedMatrixMappings = { ...data.mappings };
    if (data.action_id && (singleModeEnabled || X56_GLOBAL_MODE_IDS.includes(data.action_id)) && data.mapping) {
      Object.values(CLIENT_PROFILES).forEach(p => {
        if (p && p.mappings) p.mappings[data.action_id] = { ...data.mapping };
      });
    } else if (CLIENT_PROFILES[data.profile_id]) {
      CLIENT_PROFILES[data.profile_id].mappings = { ...data.mappings };
    }
    renderMatrixRows();
  }
}

// Start WebSocket & Event Listeners on Load
window.addEventListener('DOMContentLoaded', () => {
  renderVisualMapping();
  connectWebSocket();
  document.body.addEventListener('click', initAudio, { once: true });
  window.addEventListener('keydown', handleGlobalKeyCapture, true);
  window.addEventListener('keyup', handleGlobalKeyUp, true);

  const lBox = document.getElementById('modal-key-listener-box');
  if (lBox) {
    lBox.addEventListener('wheel', (e) => {
      if (!isKeyCapturing) return;
      e.preventDefault();
      const wheelKey = e.deltaY < 0 ? 'MWHEEL_UP' : 'MWHEEL_DOWN';
      selectMouseKey(wheelKey);
    });
    lBox.addEventListener('mousedown', (e) => {
      if (!isKeyCapturing) return;
      // Avoid capturing the initial left-click that triggered startKeyCapture()
      if (Date.now() - (window._captureStartTs || 0) < 180) return;
      e.preventDefault();
      e.stopPropagation();
      const btnMap = { 0: 'MOUSE1', 1: 'MOUSE3', 2: 'MOUSE2', 3: 'MOUSE4', 4: 'MOUSE5' };
      const mapped = btnMap[e.button];
      if (mapped) {
        selectMouseKey(mapped);
      }
    });
    lBox.addEventListener('contextmenu', (e) => {
      if (isKeyCapturing) e.preventDefault();
    });
  }

  const modal = document.getElementById('key-editor-modal');
  if (modal) {
    modal.addEventListener('click', (e) => {
      if (e.target === modal) closeKeyEditorModal();
    });
  }

  setTimeout(drawCurveCanvas, 200);
});


// ==============================================================================
// FEATURE 1: MACROS & MULTI-STEP SEQUENCES STUDIO
// ==============================================================================
let cachedMacros = {
  macro_full_landing: {
    id: 'macro_full_landing',
    name: 'Aterragem Completa (ATC + Trem + VTOL + Faróis)',
    icon: '🛬',
    loop_mode: 'once',
    loop_count: 2,
    loop_delay_ms: 300,
    rgb_color: '',
    rgb_duration_ms: 1500,
    steps: [
      { key: 'N', modifiers: ['LALT'], hold_ms: 80, delay_after_ms: 450, note: 'Chamar Torre ATC' },
      { key: 'N', modifiers: [], hold_ms: 80, delay_after_ms: 350, note: 'Baixar Trem' },
      { key: 'K', modifiers: [], hold_ms: 80, delay_after_ms: 350, note: 'Ativar VTOL' },
      { key: 'L', modifiers: [], hold_ms: 80, delay_after_ms: 0, note: 'Ligar Faróis' }
    ]
  }
};
let activeMacroLoops = [];
let editingMacroId = null;
let editingMacroSteps = [];

const MACRO_LR_MODS = [
  { mod: 'LCTRL', lbl: 'LC' },
  { mod: 'RCTRL', lbl: 'RC' },
  { mod: 'LALT', lbl: 'LA' },
  { mod: 'RALT', lbl: 'RA' },
  { mod: 'LSHIFT', lbl: 'LS' },
  { mod: 'RSHIFT', lbl: 'RS' }
];

function updateMacroLoopControlsUI() {
  const mode = document.getElementById('macro-select-loop-mode')?.value || 'once';
  const cntWrap = document.getElementById('macro-loop-count-wrap');
  const dlyWrap = document.getElementById('macro-loop-delay-wrap');
  if (cntWrap) cntWrap.style.display = (mode === 'count') ? 'flex' : 'none';
  if (dlyWrap) dlyWrap.style.display = (mode !== 'once') ? 'flex' : 'none';
}

function toggleMacroRgbInputs() {
  const on = !!document.getElementById('macro-chk-rgb')?.checked;
  const col = document.getElementById('macro-input-rgb-color');
  const eff = document.getElementById('macro-select-rgb-effect');
  const ms = document.getElementById('macro-input-rgb-ms');
  if (col) col.disabled = !on;
  if (eff) eff.disabled = !on;
  if (ms) ms.disabled = !on;
}

function applyActiveLoopsStatus(loops) {
  activeMacroLoops = Array.isArray(loops) ? loops : [];
  const count = activeMacroLoops.length;
  const topBtn = document.getElementById('btn-stop-loops-top');
  const macBtn = document.getElementById('btn-stop-loops-macros');
  if (topBtn) {
    topBtn.classList.toggle('hidden', count === 0);
    topBtn.textContent = `⏹ Parar Loops (${count})`;
  }
  if (macBtn) {
    macBtn.classList.toggle('hidden', count === 0);
    macBtn.textContent = `⏹ Parar Loops (${count})`;
  }
  renderMacrosList();
}

function stopMacroLoop(macroId) {
  initAudio();
  playCockpitSound('click');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'stop_macro', macro_id: macroId }));
  }
}

function stopAllMacroLoops() {
  initAudio();
  playCockpitSound('alert');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'stop_all_macros' }));
  }
}

function renderMacrosList() {
  const cont = document.getElementById('macros-list-container');
  if (!cont) return;
  const entries = Object.values(cachedMacros);
  if (!entries.length) {
    cont.innerHTML = `<div style="font-size:12px; color:var(--text-dim); padding:10px;">Nenhuma macro criada. Clica em "+ Nova Macro".</div>`;
    return;
  }
  const runningIds = new Set(activeMacroLoops.map(l => l.macro_id));

  cont.innerHTML = entries.map(m => {
    const isRunning = runningIds.has(m.id);
    const lm = (m.loop_mode || 'once').toLowerCase();
    const loopPill = lm === 'count'
      ? `<span class="key-badge hold-pill" style="font-size:9px; padding:1px 5px; margin-left:4px;">🔁 ${m.loop_count || 2}x</span>`
      : (lm === 'toggle'
        ? `<span class="key-badge hold-pill" style="font-size:9px; padding:1px 5px; margin-left:4px;">🔁 Toggle</span>`
        : (lm === 'while_held'
          ? `<span class="key-badge hold-pill" style="font-size:9px; padding:1px 5px; margin-left:4px;">✊ Hold Loop</span>`
          : ''));
    const rgbDot = m.rgb_color
      ? `<span class="rgb-action-dot" style="background:${m.rgb_color}; box-shadow:0 0 5px ${m.rgb_color};" title="RGB Temp: ${m.rgb_color}"></span>`
      : '';
    const actionBtn = isRunning
      ? `<button class="btn-secondary" style="padding:3px 8px; font-size:11px; color:var(--mil-red); border-color:rgba(255,59,92,0.7);" onclick="stopMacroLoop('${m.id}')" title="Parar Loop">⏹</button>`
      : `<button class="btn-secondary" style="padding:3px 8px; font-size:11px;" onclick="runMacro('${m.id}')" title="Executar Macro Agora">▶</button>`;

    return `
      <div class="macro-card" style="${isRunning ? 'border-left-color: var(--mil-red); background: rgba(255,59,92,0.12);' : ''}">
        <div style="display:flex; align-items:center; gap:10px; min-width:0;">
          <span style="font-size:18px;">${m.icon || '⚡'}</span>
          <div style="min-width:0;">
            <div style="font-weight:700; font-size:13px; color:#fff; white-space:nowrap; overflow:hidden; text-overflow:ellipsis;">
              ${m.name}${loopPill}${rgbDot}
            </div>
            <div style="font-family:var(--font-mono); font-size:10.5px; color:var(--text-secondary);">
              ${(m.steps || []).length} passos • ${(m.steps || []).map(s => {
                const nm = normalizeModsListJS(s.modifiers);
                return (nm.length ? nm.join('+') + '+' : '') + s.key;
              }).join(' ➔ ')}
            </div>
          </div>
        </div>
        <div style="display:flex; gap:5px; flex-shrink:0;">
          ${actionBtn}
          <button class="edit-btn-pill" onclick="openMacroEditor('${m.id}')" title="Editar Passos & Loop">✏️</button>
          <button class="btn-secondary" style="padding:3px 7px; font-size:11px; color:var(--mil-red);" onclick="deleteMacro('${m.id}')" title="Eliminar Macro">🗑️</button>
        </div>
      </div>`;
  }).join('');

  if (!editingMacroId && entries.length > 0) {
    openMacroEditor(entries[0].id);
  }
}

function createNewMacro() {
  editingMacroId = 'macro_' + Date.now();
  editingMacroSteps = [{ key: 'N', modifiers: [], hold_ms: 80, delay_after_ms: 300, note: 'Passo 1' }];
  document.getElementById('macro-editing-id').textContent = editingMacroId;
  document.getElementById('macro-input-icon').value = '⚡';
  document.getElementById('macro-input-name').value = 'Nova Sequência Tática';
  const vEl = document.getElementById('macro-input-voice'); if (vEl) vEl.value = '';
  const lmEl = document.getElementById('macro-select-loop-mode'); if (lmEl) lmEl.value = 'once';
  const lcEl = document.getElementById('macro-input-loop-count'); if (lcEl) lcEl.value = 3;
  const ldEl = document.getElementById('macro-input-loop-delay'); if (ldEl) ldEl.value = 300;
  const rChk = document.getElementById('macro-chk-rgb'); if (rChk) rChk.checked = false;
  const rCol = document.getElementById('macro-input-rgb-color'); if (rCol) rCol.value = '#FF1E2D';
  const rEff = document.getElementById('macro-select-rgb-effect'); if (rEff) rEff.value = 'solid';
  const rMs = document.getElementById('macro-input-rgb-ms'); if (rMs) rMs.value = 2500;
  updateMacroLoopControlsUI();
  toggleMacroRgbInputs();
  renderMacroSteps();
}

function openMacroEditor(macroId) {
  const m = cachedMacros[macroId];
  if (!m) return;
  editingMacroId = m.id;
  editingMacroSteps = JSON.parse(JSON.stringify(m.steps || [])).map(s => ({
    ...s,
    modifiers: normalizeModsListJS(s.modifiers)
  }));
  const idEl = document.getElementById('macro-editing-id');
  if (idEl) idEl.textContent = m.id;
  const iconEl = document.getElementById('macro-input-icon');
  if (iconEl) iconEl.value = m.icon || '⚡';
  const nameEl = document.getElementById('macro-input-name');
  if (nameEl) nameEl.value = m.name || '';
  const voiceEl = document.getElementById('macro-input-voice');
  if (voiceEl) voiceEl.value = m.voice_text || '';
  const lmEl = document.getElementById('macro-select-loop-mode');
  if (lmEl) lmEl.value = m.loop_mode || 'once';
  const lcEl = document.getElementById('macro-input-loop-count');
  if (lcEl) lcEl.value = m.loop_count || 2;
  const ldEl = document.getElementById('macro-input-loop-delay');
  if (ldEl) ldEl.value = m.loop_delay_ms ?? 300;
  const hasRgb = Boolean((m.rgb_color && m.rgb_color.trim()) || (m.rgb_effect && m.rgb_effect !== 'solid'));
  const rChk = document.getElementById('macro-chk-rgb');
  const rCol = document.getElementById('macro-input-rgb-color');
  const rEff = document.getElementById('macro-select-rgb-effect');
  const rMs = document.getElementById('macro-input-rgb-ms');
  if (rChk) rChk.checked = hasRgb;
  if (rCol) rCol.value = (m.rgb_color && m.rgb_color.trim()) ? m.rgb_color : '#FF1E2D';
  if (rEff) rEff.value = m.rgb_effect || 'solid';
  if (rMs) rMs.value = (m.rgb_duration_ms !== undefined && m.rgb_duration_ms !== null) ? m.rgb_duration_ms : 2500;
  updateMacroLoopControlsUI();
  toggleMacroRgbInputs();
  renderMacroSteps();
}

function renderMacroSteps() {
  const cont = document.getElementById('macro-steps-container');
  if (!cont) return;
  cont.innerHTML = editingMacroSteps.map((s, idx) => {
    const normMods = normalizeModsListJS(s.modifiers);
    const modChecks = MACRO_LR_MODS.map(m =>
      `<label title="${m.mod}"><input type="checkbox" ${normMods.includes(m.mod) ? 'checked' : ''} onchange="toggleMacroStepMod(${idx}, '${m.mod}', this.checked)">${m.lbl}</label>`
    ).join('');
    return `
      <div class="macro-step-row">
        <span style="color:var(--mil-amber); font-weight:700;">#${idx + 1}</span>
        <input type="text" class="form-input" style="padding:3px 6px; font-size:11px;" value="${s.key || ''}" placeholder="Tecla/Rato" onchange="editingMacroSteps[${idx}].key = this.value.trim().toUpperCase()">
        <div class="macro-lr-mods">${modChecks}</div>
        <input type="number" class="form-input" style="padding:3px 4px; font-size:10.5px;" value="${s.hold_ms || 80}" min="20" max="10000" title="Pulso (ms)" onchange="editingMacroSteps[${idx}].hold_ms = parseInt(this.value||80,10)">
        <input type="number" class="form-input" style="padding:3px 4px; font-size:10.5px;" value="${s.delay_after_ms || 0}" min="0" max="60000" title="Pausa após passo (ms)" onchange="editingMacroSteps[${idx}].delay_after_ms = parseInt(this.value||0,10)">
        <button class="btn-secondary" style="padding:2px 5px; font-size:10px; color:var(--mil-red);" onclick="removeMacroStep(${idx})" title="Remover passo">✕</button>
      </div>`;
  }).join('');
}

function toggleMacroStepMod(idx, mod, checked) {
  const mods = new Set(normalizeModsListJS(editingMacroSteps[idx].modifiers));
  if (checked) mods.add(normalizeModJS(mod)); else mods.delete(normalizeModJS(mod));
  editingMacroSteps[idx].modifiers = Array.from(mods);
}

function addMacroStep() {
  editingMacroSteps.push({ key: 'SPACE', modifiers: [], hold_ms: 80, delay_after_ms: 250, note: '' });
  renderMacroSteps();
}

function removeMacroStep(idx) {
  editingMacroSteps.splice(idx, 1);
  renderMacroSteps();
}

function saveCurrentMacro() {
  if (!editingMacroId) editingMacroId = 'macro_' + Date.now();
  const loopMode = document.getElementById('macro-select-loop-mode')?.value || 'once';
  const loopCount = Math.max(1, parseInt(document.getElementById('macro-input-loop-count')?.value || '2', 10) || 2);
  const loopDelay = Math.max(0, parseInt(document.getElementById('macro-input-loop-delay')?.value || '300', 10) || 0);
  const rgbOn = !!document.getElementById('macro-chk-rgb')?.checked;
  const rgbColor = rgbOn ? (document.getElementById('macro-input-rgb-color')?.value || '#FF1E2D').toUpperCase() : '';
  const rgbEffect = rgbOn ? (document.getElementById('macro-select-rgb-effect')?.value || 'solid') : 'solid';
  const rgbDur = rgbOn ? Math.max(0, parseInt(document.getElementById('macro-input-rgb-ms')?.value || '2500', 10) || 0) : 1200;

  const macro = {
    id: editingMacroId,
    icon: (document.getElementById('macro-input-icon')?.value || '⚡').trim(),
    name: (document.getElementById('macro-input-name')?.value || 'Macro Personalizada').trim(),
    voice_text: (document.getElementById('macro-input-voice')?.value || '').trim(),
    loop_mode: loopMode,
    loop_count: loopCount,
    loop_delay_ms: loopDelay,
    rgb_color: rgbColor,
    rgb_effect: rgbEffect,
    rgb_duration_ms: rgbDur,
    steps: editingMacroSteps.filter(s => s.key && s.key.trim())
  };
  cachedMacros[macro.id] = macro;
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'save_macro', macro }));
  }
  playCockpitSound('chirp');
  renderMacrosList();
  populateMacroSelects();
}

function deleteMacro(macroId) {
  if (!confirm('Eliminar esta macro permanentemente?')) return;
  delete cachedMacros[macroId];
  if (editingMacroId === macroId) editingMacroId = null;
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'delete_macro', macro_id: macroId }));
  }
  renderMacrosList();
  populateMacroSelects();
}

function runMacro(macroId) {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'run_macro', macro_id: macroId }));
  }
}

function testCurrentEditorMacro() {
  saveCurrentMacro();
  if (editingMacroId) runMacro(editingMacroId);
}

function populateMacroSelects() {
  const selShort = document.getElementById('modal-select-macro');
  const selLong = document.getElementById('modal-select-long-macro');
  const entries = Object.values(cachedMacros);
  const optsShort = '<option value="">— Nenhuma Macro (Usar Tecla/Rato acima) —</option>' +
    entries.map(m => `<option value="${m.id}">${m.icon || '⚡'} ${m.name}</option>`).join('');
  const optsLong = '<option value="">— Nenhuma Macro —</option>' +
    entries.map(m => `<option value="${m.id}">${m.icon || '⚡'} ${m.name}</option>`).join('');
  if (selShort) {
    const v = selShort.value;
    selShort.innerHTML = optsShort;
    selShort.value = v;
  }
  if (selLong) {
    const v = selLong.value;
    selLong.innerHTML = optsLong;
    selLong.value = v;
  }
}

// ==============================================================================
// FEATURE 2: COMPUTADOR DE BORDO POR VOZ (SHIP AI VOICE - AEGIS / ANVIL TTS)
// ==============================================================================
let voiceSettings = { enabled: true, lang: 'en', rate: 1.05, pitch: 0.85, volume: 0.85 };
let _lastVoiceSpokenTs = 0;
let _lastVoiceText = '';

const VOICE_CALLOUTS = {
  en: {
    APU_ON: 'Systems online. Flight ready.',
    APU_OFF: 'Powering down ship systems.',
    EAC_ON: 'Master mode. Navigation.',
    EAC_OFF: 'Master mode. Standard combat.',
    RDR_ALTM_ON: 'Landing gear retracted.',
    RDR_ALTM_OFF: 'Landing gear deployed.',
    FLAPS_DN: 'VTOL thrusters engaged.',
    FLAPS_MID: 'Flight mode normal.',
    FLAPS_UP: 'Cruise control toggled.',
    BOAT_FWD: 'Quantum drive spooling.',
    BOAT_AFT: 'Weapons mode active.',
    BOAT_MID: 'Mode neutral.',
    SPDBRK_FWD: 'Cruise control engaged.',
    SPDBRK_AFT: 'Space brake engaged.',
    SPDBRK_MID: 'Cruise control disengaged.',
    PINKY_FWD: 'Exterior headlights on.',
    PINKY_AFT: 'Cabin lights toggled.',
    PINKY_MID: 'Exterior headlights off.',
    LDGHORN_PRESS: 'Requesting landing clearance.',
    AP_ENGAGE_PRESS: 'Requesting landing clearance.',
    AP_PATH: 'Exterior doors opening.',
    AP_ALT: 'Ship doors locked.',
    AP_MID: 'Exterior doors closing.',
    SHIFT_MODIFIER_ON: 'Shift layer active.',
    FUEL_L_ON: 'Thrusters online.',
    FUEL_L_OFF: 'Thrusters offline.',
    FUEL_R_ON: 'Weapons online.',
    FUEL_R_OFF: 'Weapons offline.',
    ENG_L_IGN: 'Helmet visor wiped.',
    ENG_L_MOTOR: 'Left engine offline.',
    ENG_L_NORM: 'Left engine online.',
    ENG_R_IGN: 'Warning. Ejection sequence.',
    ENG_R_MOTOR: 'Weapons offline.',
    ENG_R_NORM: 'Weapons online.',
    IDLE_L_OFF: 'Left throttle cutoff.',
    IDLE_R_OFF: 'Right throttle cutoff.',
    IDLE_L_IDLE: 'Left throttle idle ready.',
    IDLE_R_IDLE: 'Right throttle idle ready.',
    LTB_PRESS: 'Flight ready.',
    CHINA_FWD_PRESS: 'Boost engaged.',
    CHINA_AFT_PRESS: 'Reverse thrust.',
    MIC_UP_PRESS: 'Scanner mode.',
    MIC_DOWN_PRESS: 'Mining mode.',
    MIC_RIGHT_PRESS: 'External camera.',
    SLEW_PUSH_PRESS: 'Target speed matched.',
    TRIM_HAT_UP: 'Power to engines.',
    TRIM_HAT_RIGHT: 'Power to shields.',
    TRIM_HAT_LEFT: 'Power to weapons.',
    TRIM_HAT_DOWN: 'Power balanced.',
    STICK_BTN_2: 'Missile lock.',
    STICK_BTN_5: 'Master mode toggled.',
    STICK_BTN_11: 'Radar ping.',
    STICK_BTN_15: 'Noise countermeasure deployed.',
    STICK_BTN_17: 'Decoy flare deployed.',
    STICK_BTN_19: 'Panic countermeasures deployed.',
    PROF_combat: 'Combat profile loaded.',
    PROF_mining: 'Mining profile loaded.',
    PROF_cargo: 'Cargo logistics profile loaded.',
    PROF_ground: 'Ground vehicle profile loaded.',
    // Logitech G / Saitek X56 Rhino (Stick BTN 1..17 + Throttle BTN 1..36)
    X56_STK_1: 'Primary weapons.',
    X56_STK_2: 'Missile lock.',
    X56_STK_3: 'Gimbal mode toggled.',
    X56_STK_4: 'Master mode toggled.',
    X56_STK_5: 'Decoupled flight toggled.',
    X56_STK_6: 'Shift layer active.',
    X56_STK_7: 'Target locked.',
    X56_STK_8: 'Next hostile target.',
    X56_STK_9: 'Nearest hostile targeted.',
    X56_STK_10: 'Next target.',
    X56_STK_11: 'Radar ping.',
    X56_STK_12: 'Noise countermeasure deployed.',
    X56_STK_13: 'Decoy flare deployed.',
    X56_STK_14: 'Shields balanced.',
    X56_THR_1: 'Boost engaged.',
    X56_THR_2: 'Cruise control toggled.',
    X56_THR_3: 'Space brake engaged.',
    X56_THR_4: 'Reverse thrust.',
    X56_THR_5: 'Quantum drive engaged.',
    X56_THR_6: 'Systems online. Flight ready.',
    X56_THR_7: 'Powering down ship systems.',
    X56_THR_8: 'Thrusters power toggled.',
    X56_THR_9: 'Weapons power toggled.',
    X56_THR_10: 'Shields power toggled.',
    X56_THR_11: 'Requesting landing clearance.',
    X56_THR_12: 'Landing gear toggled.',
    X56_THR_13: 'Requesting landing clearance.',
    X56_THR_14: 'VTOL thrusters toggled.',
    X56_THR_15: 'Exterior headlights toggled.',
    X56_THR_16: 'Exterior doors opening.',
    X56_THR_17: 'Exterior doors closing.',
    X56_THR_18: 'Ship doors locked.',
    X56_THR_19: 'Helmet visor wiped.',
    X56_THR_20: 'Scanner mode.',
    X56_THR_21: 'External camera.',
    X56_THR_22: 'Mining mode.',
    X56_THR_23: 'Target speed matched.',
    X56_THR_24: 'Strafe up.',
    X56_THR_25: 'Strafe right.',
    X56_THR_26: 'Strafe down.',
    X56_THR_27: 'Strafe left.',
    X56_THR_28: 'Arming additional missile.',
    X56_THR_29: 'Missile salvo reset.',
    X56_THR_30: 'Speed limiter increased.',
    X56_THR_31: 'Speed limiter decreased.',
    X56_THR_32: 'Comms channel open.',
    X56_THR_33: 'Quantum navigation mode.',
    X56_THR_34: 'Mode one. Combat profile.',
    X56_THR_35: 'Mode two. Mining profile.',
    X56_THR_36: 'Mode S one. Cargo profile.'
  },
  pt: {
    APU_ON: 'Sistemas ligados. Nave pronta para voo.',
    APU_OFF: 'A desligar sistemas da nave.',
    EAC_ON: 'Modo de navegação ativado.',
    EAC_OFF: 'Modo de combate ativado.',
    RDR_ALTM_ON: 'Trem de aterragem recolhido.',
    RDR_ALTM_OFF: 'Trem de aterragem baixado.',
    FLAPS_DN: 'Propulsores VTOL ativados.',
    FLAPS_MID: 'Modo de voo normal.',
    FLAPS_UP: 'Controlo de cruzeiro alternado.',
    BOAT_FWD: 'Motor Quantum em preparação.',
    BOAT_AFT: 'Modo de armas ativo.',
    BOAT_MID: 'Modo neutro.',
    SPDBRK_FWD: 'Controlo de cruzeiro ativado.',
    SPDBRK_AFT: 'Travão espacial ativo.',
    SPDBRK_MID: 'Controlo de cruzeiro desligado.',
    PINKY_FWD: 'Faróis exteriores ligados.',
    PINKY_AFT: 'Luzes de cabine alternadas.',
    PINKY_MID: 'Faróis exteriores desligados.',
    LDGHORN_PRESS: 'A contactar torre de controlo.',
    AP_ENGAGE_PRESS: 'A contactar torre de controlo.',
    AP_PATH: 'A abrir todas as portas.',
    AP_ALT: 'Portas da nave trancadas.',
    AP_MID: 'A fechar portas exteriores.',
    SHIFT_MODIFIER_ON: 'Camada shift ativa.',
    FUEL_L_ON: 'Propulsores ligados.',
    FUEL_L_OFF: 'Propulsores desligados.',
    FUEL_R_ON: 'Armas ligadas.',
    FUEL_R_OFF: 'Armas desligadas.',
    ENG_L_IGN: 'Visor do capacete limpo.',
    ENG_L_MOTOR: 'Motor esquerdo desligado.',
    ENG_L_NORM: 'Motor esquerdo ligado.',
    ENG_R_IGN: 'Alerta. Sequência de ejeção.',
    ENG_R_MOTOR: 'Armas desligadas.',
    ENG_R_NORM: 'Armas ligadas.',
    IDLE_L_OFF: 'Corte de motor esquerdo.',
    IDLE_R_OFF: 'Corte de motor direito.',
    IDLE_L_IDLE: 'Motor esquerdo pronto.',
    IDLE_R_IDLE: 'Motor direito pronto.',
    LTB_PRESS: 'Nave pronta para voo.',
    CHINA_FWD_PRESS: 'Pós-combustão ativa.',
    CHINA_AFT_PRESS: 'Propulsão invertida.',
    MIC_UP_PRESS: 'Modo de scan.',
    MIC_DOWN_PRESS: 'Modo de mineração.',
    MIC_RIGHT_PRESS: 'Câmara exterior.',
    SLEW_PUSH_PRESS: 'Velocidade igualada ao alvo.',
    TRIM_HAT_UP: 'Energia nos propulsores.',
    TRIM_HAT_RIGHT: 'Energia nos escudos.',
    TRIM_HAT_LEFT: 'Energia nas armas.',
    TRIM_HAT_DOWN: 'Energia equilibrada.',
    STICK_BTN_2: 'Míssil armado.',
    STICK_BTN_5: 'Master mode alternado.',
    STICK_BTN_11: 'Ping de radar.',
    STICK_BTN_15: 'Campo de ruído lançado.',
    STICK_BTN_17: 'Contramedida flare lançada.',
    STICK_BTN_19: 'Salva de pânico lançada.',
    PROF_combat: 'Perfil de combate carregado.',
    PROF_mining: 'Perfil de mineração carregado.',
    PROF_cargo: 'Perfil de carga carregado.',
    PROF_ground: 'Perfil terrestre carregado.',
    // Logitech G / Saitek X56 Rhino (Stick BTN 1..17 + Throttle BTN 1..36)
    X56_STK_1: 'Armas primárias.',
    X56_STK_2: 'Míssil armado.',
    X56_STK_3: 'Modo gimbal alternado.',
    X56_STK_4: 'Master mode alternado.',
    X56_STK_5: 'Voo desacoplado alternado.',
    X56_STK_6: 'Camada shift ativa.',
    X56_STK_7: 'Alvo sob a mira selecionado.',
    X56_STK_8: 'Próximo alvo hostil.',
    X56_STK_9: 'Alvo hostil mais próximo.',
    X56_STK_10: 'Próximo alvo.',
    X56_STK_11: 'Ping de radar.',
    X56_STK_12: 'Campo de ruído lançado.',
    X56_STK_13: 'Contramedida flare lançada.',
    X56_STK_14: 'Escudos equilibrados.',
    X56_THR_1: 'Pós-combustão ativa.',
    X56_THR_2: 'Controlo de cruzeiro alternado.',
    X56_THR_3: 'Travão espacial ativo.',
    X56_THR_4: 'Propulsão invertida.',
    X56_THR_5: 'Motor Quantum ativado.',
    X56_THR_6: 'Sistemas ligados. Nave pronta para voo.',
    X56_THR_7: 'A desligar sistemas da nave.',
    X56_THR_8: 'Energia dos propulsores alternada.',
    X56_THR_9: 'Energia das armas alternada.',
    X56_THR_10: 'Energia dos escudos alternada.',
    X56_THR_11: 'A contactar torre de controlo.',
    X56_THR_12: 'Trem de aterragem alternado.',
    X56_THR_13: 'A pedir autorização de aterragem.',
    X56_THR_14: 'Propulsores VTOL alternados.',
    X56_THR_15: 'Faróis exteriores alternados.',
    X56_THR_16: 'A abrir todas as portas.',
    X56_THR_17: 'A fechar todas as portas.',
    X56_THR_18: 'Portas da nave trancadas.',
    X56_THR_19: 'Visor do capacete limpo.',
    X56_THR_20: 'Modo de scan.',
    X56_THR_21: 'Câmara exterior.',
    X56_THR_22: 'Modo de mineração.',
    X56_THR_23: 'Velocidade igualada ao alvo.',
    X56_THR_24: 'Propulsor vertical subir.',
    X56_THR_25: 'Strafe direita.',
    X56_THR_26: 'Propulsor vertical descer.',
    X56_THR_27: 'Strafe esquerda.',
    X56_THR_28: 'Mais um míssil armado.',
    X56_THR_29: 'Salva de mísseis reiniciada.',
    X56_THR_30: 'Limite de velocidade aumentado.',
    X56_THR_31: 'Limite de velocidade diminuído.',
    X56_THR_32: 'Comunicações abertas.',
    X56_THR_33: 'Modo Quantum ativado.',
    X56_THR_34: 'Modo 1. Perfil de combate.',
    X56_THR_35: 'Modo 2. Perfil de mineração.',
    X56_THR_36: 'Modo S1. Perfil de carga.'
  }
};

function applyVoiceSettings(vs) {
  if (!vs) return;
  voiceSettings = { ...voiceSettings, ...vs };
  const chk = document.getElementById('chk-voice-enabled');
  const sel = document.getElementById('select-voice-lang');
  const vol = document.getElementById('slider-voice-volume');
  const rate = document.getElementById('slider-voice-rate');
  const pitch = document.getElementById('slider-voice-pitch');
  if (chk) chk.checked = !!voiceSettings.enabled;
  if (sel) sel.value = voiceSettings.lang || 'en';
  if (vol) { vol.value = Math.round((voiceSettings.volume ?? 0.85) * 100); document.getElementById('lbl-voice-vol').textContent = vol.value + '%'; }
  if (rate) { rate.value = Math.round((voiceSettings.rate ?? 1.05) * 100); document.getElementById('lbl-voice-rate').textContent = (rate.value / 100).toFixed(2) + 'x'; }
  if (pitch) { pitch.value = Math.round((voiceSettings.pitch ?? 0.85) * 100); document.getElementById('lbl-voice-pitch').textContent = (pitch.value / 100).toFixed(2); }
}

function onVoiceSettingChanged() {
  voiceSettings = {
    enabled: !!document.getElementById('chk-voice-enabled')?.checked,
    lang: document.getElementById('select-voice-lang')?.value || 'en',
    volume: (parseInt(document.getElementById('slider-voice-volume')?.value || '85', 10)) / 100,
    rate: (parseInt(document.getElementById('slider-voice-rate')?.value || '105', 10)) / 100,
    pitch: (parseInt(document.getElementById('slider-voice-pitch')?.value || '85', 10)) / 100
  };
  applyVoiceSettings(voiceSettings);
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'save_voice_settings', voice_settings: voiceSettings }));
  }
}

function speakShipAI(text, force = false) {
  if (!('speechSynthesis' in window) || !text) return;
  if (!voiceSettings.enabled && !force) return;
  const now = Date.now();
  // Only block duplicate identical phrase within 400ms
  if (!force && text === _lastVoiceText && (now - _lastVoiceSpokenTs < 400)) return;
  _lastVoiceSpokenTs = now;
  _lastVoiceText = text;

  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    const targetLang = voiceSettings.lang === 'pt' ? 'pt' : 'en';
    utter.lang = targetLang === 'pt' ? 'pt-PT' : 'en-US';
    utter.volume = Math.max(0.1, Math.min(1.0, voiceSettings.volume ?? 0.85));
    utter.rate = Math.max(0.6, Math.min(1.6, voiceSettings.rate ?? 1.05));
    utter.pitch = Math.max(0.5, Math.min(1.5, voiceSettings.pitch ?? 0.85));

    const voices = window.speechSynthesis.getVoices();
    if (voices && voices.length) {
      const preferred = voices.find(v => v.lang.toLowerCase().startsWith(targetLang));
      if (preferred) utter.voice = preferred;
    }
    window.speechSynthesis.speak(utter);
  } catch (e) {
    // Ignore browser autoplay restrictions before first user click
  }
}

function triggerShipVoiceForAction(actionId, desc) {
  if (!voiceSettings.enabled || !actionId) return;
  const cleanId = actionId.replace(/_LONG$/, '');

  if (cleanId.startsWith('MACRO:')) {
    const mid = cleanId.slice(6);
    const mac = cachedMacros[mid];
    const msg = voiceSettings.lang === 'pt'
      ? `A executar macro ${mac ? mac.name.split('(')[0] : ''}`
      : `Executing macro ${mac ? mac.name.split('(')[0] : ''}`;
    speakShipAI(msg);
    return;
  }

  const bank = VOICE_CALLOUTS[voiceSettings.lang] || VOICE_CALLOUTS.en;
  if (bank[cleanId]) {
    speakShipAI(bank[cleanId]);
    return;
  }

  // Fallback: speak custom action description if mapped
  const m = cachedMatrixMappings[cleanId];
  const fallbackDesc = (m && m.desc) || desc || '';
  if (fallbackDesc && !cleanId.startsWith('SPDBRK_RELEASE')) {
    const shortTxt = _cleanVoiceDesc(fallbackDesc);
    if (shortTxt) speakShipAI(shortTxt);
  }
}

function announceProfileVoice(profileId) {
  if (!voiceSettings.enabled) return;
  const bank = VOICE_CALLOUTS[voiceSettings.lang] || VOICE_CALLOUTS.en;
  const key = 'PROF_' + profileId;
  if (bank[key]) speakShipAI(bank[key]);
}

function testShipVoice(actionId) {
  const bank = VOICE_CALLOUTS[voiceSettings.lang] || VOICE_CALLOUTS.en;
  speakShipAI(bank[actionId] || 'Aegis combat computer online.', true);
}

window.addEventListener('DOMContentLoaded', () => {
  renderMacrosList();
  populateMacroSelects();
});


// ==============================================================================
// MULTI-THRUSTMASTER HARDWARE CATALOG & LIVE DEVICE LIST
// ==============================================================================
let lastUpdateInfo = null;
let _didAutoUpdateCheck = false;

function renderMultiThrustmasterDevices(data) {
  if (!data) return;
  // Update sidebar pod short labels with actual detected Thrustmaster model!
  const stickLbl = document.getElementById('pod-stick-text');
  const thrLbl = document.getElementById('pod-throttle-text');
  if (stickLbl && data.stick_short && data.stick) stickLbl.textContent = data.stick_short;
  if (thrLbl && data.throttle_short && data.throttle) thrLbl.textContent = data.throttle_short;

  const detCont = document.getElementById('detected-devices-list');
  const supCont = document.getElementById('supported-tm-grid');
  const detected = data.detected_devices || [];
  const detectedPids = new Set(detected.map(d => d.pid_hex));

  if (detCont) {
    if (!detected.length) {
      detCont.innerHTML = `<div style="font-size:12px; color:var(--text-dim); padding:10px; background:rgba(5,10,16,0.6); border:1px solid rgba(255,255,255,0.06);">Nenhum joystick USB detetado neste momento. Liga o teu Thrustmaster e clica em "Re-escanear USB".</div>`;
    } else {
      detCont.innerHTML = detected.map(d => `
        <div class="macro-card" style="border-left-color: ${d.is_thrustmaster ? 'var(--mil-green)' : 'var(--sc-cyan)'};">
          <div style="min-width:0;">
            <div style="font-weight:700; font-size:13px; color:#fff;">${d.name}</div>
            <div style="font-family:var(--font-mono); font-size:10.5px; color:var(--text-secondary);">
              Slot ${d.slot} • VID ${d.vid_hex} / PID ${d.pid_hex} • ${d.btns} Botões • ${d.axes} Eixos
            </div>
          </div>
          <span class="key-badge" style="color:var(--mil-green); border-color:rgba(56,226,157,0.5); background:rgba(56,226,157,0.12);">${(d.role || 'HID').toUpperCase()}</span>
        </div>
      `).join('');
    }
  }

  if (supCont && data.supported_devices) {
    supCont.innerHTML = data.supported_devices.map(s => {
      const isOnline = detectedPids.has(s.pid_hex);
      return `
        <div style="padding:8px 10px; background:${isOnline ? 'rgba(56,226,157,0.10)' : 'rgba(6,12,19,0.65)'}; border:1px solid ${isOnline ? 'rgba(56,226,157,0.55)' : 'rgba(72,220,255,0.14)'}; display:flex; flex-direction:column; gap:3px;">
          <div style="display:flex; justify-content:space-between; align-items:center; gap:6px;">
            <strong style="font-size:12px; color:${isOnline ? 'var(--mil-green)' : '#fff'};">${isOnline ? '● ' : ''}${s.name}</strong>
            <span style="font-family:var(--font-mono); font-size:9.5px; color:var(--mil-amber);">${s.pid_hex}</span>
          </div>
          <div style="font-size:10.5px; color:var(--text-secondary);">${s.desc}</div>
          <div style="font-family:var(--font-mono); font-size:9.5px; color:var(--text-dim);">${s.buttons}B • ${s.axes} Eixos • ${(s.role||'').toUpperCase()}</div>
        </div>
      `;
    }).join('');
  }
}

// ==============================================================================
// GITHUB AUTO-UPDATER FRONTEND
// ==============================================================================
function applyGitHubConfig(cfg) {
  if (!cfg) return;
  const verEl = document.getElementById('gh-current-version');
  if (verEl && cfg.app_version) verEl.textContent = 'v' + cfg.app_version;
  const headerVerEl = document.getElementById('app-version-tag');
  if (headerVerEl && cfg.app_version) headerVerEl.textContent = 'v' + cfg.app_version;
  const repoEl = document.getElementById('gh-input-repo');
  const branchEl = document.getElementById('gh-input-branch');
  const autoEl = document.getElementById('gh-chk-autocheck');
  if (repoEl && cfg.github_repo !== undefined) repoEl.value = cfg.github_repo || '';
  if (branchEl && cfg.github_branch) branchEl.value = cfg.github_branch;
  if (autoEl && cfg.auto_check_updates !== undefined) autoEl.checked = !!cfg.auto_check_updates;
}

function saveGitHubConfig() {
  initAudio();
  playCockpitSound('chirp');
  const repo = (document.getElementById('gh-input-repo')?.value || '').trim();
  const branch = (document.getElementById('gh-input-branch')?.value || 'main').trim() || 'main';
  const autoCheck = !!document.getElementById('gh-chk-autocheck')?.checked;
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({
      type: 'save_github_config',
      github_repo: repo,
      github_branch: branch,
      auto_check_updates: autoCheck
    }));
  }
}

function checkGitHubUpdate() {
  initAudio();
  const titleEl = document.getElementById('gh-status-title');
  const msgEl = document.getElementById('gh-status-msg');
  if (titleEl) titleEl.textContent = 'A CONTACTAR GITHUB API...';
  if (msgEl) msgEl.textContent = 'A verificar releases e commits mais recentes...';
  const repo = (document.getElementById('gh-input-repo')?.value || '').trim();
  const branch = (document.getElementById('gh-input-branch')?.value || 'main').trim() || 'main';
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({
      type: 'check_github_update',
      github_repo: repo,
      github_branch: branch
    }));
  }
}

function renderGitHubUpdateStatus(data) {
  lastUpdateInfo = data;
  const card = document.getElementById('gh-update-status-card');
  const titleEl = document.getElementById('gh-status-title');
  const timeEl = document.getElementById('gh-status-time');
  const msgEl = document.getElementById('gh-status-msg');
  const logEl = document.getElementById('gh-status-changelog');
  const applyBtn = document.getElementById('btn-apply-gh-update');
  const dot = document.getElementById('nav-update-dot');

  if (timeEl) timeEl.textContent = data.checked_at || '';
  if (msgEl) msgEl.textContent = data.message || '';

  if (data.changelog && logEl) {
    logEl.style.display = 'block';
    logEl.textContent = data.changelog;
  } else if (logEl) {
    logEl.style.display = 'none';
  }

  if (data.update_available) {
    if (titleEl) { titleEl.textContent = `⬆️ NOVA ATUALIZAÇÃO DISPONÍVEL (${data.remote_version})`; titleEl.style.color = 'var(--mil-amber)'; }
    if (card) card.style.borderLeftColor = 'var(--mil-amber)';
    if (applyBtn) applyBtn.style.display = 'block';
    if (dot) dot.style.display = 'inline-block';
  } else if (data.status === 'up_to_date') {
    if (titleEl) { titleEl.textContent = '✅ PROGRAMA ATUALIZADO'; titleEl.style.color = 'var(--mil-green)'; }
    if (card) card.style.borderLeftColor = 'var(--mil-green)';
    if (applyBtn) applyBtn.style.display = 'none';
    if (dot) dot.style.display = 'none';
  } else if (data.status === 'error') {
    if (titleEl) { titleEl.textContent = '⚠️ ERRO AO VERIFICAR GITHUB'; titleEl.style.color = 'var(--mil-red)'; }
    if (card) card.style.borderLeftColor = 'var(--mil-red)';
    if (applyBtn) applyBtn.style.display = 'none';
  } else {
    if (titleEl) { titleEl.textContent = 'REPOSITÓRIO NÃO CONFIGURADO'; titleEl.style.color = 'var(--sc-cyan)'; }
    if (card) card.style.borderLeftColor = 'var(--sc-cyan)';
    if (applyBtn) applyBtn.style.display = 'none';
  }
}

function applyGitHubUpdateNow() {
  if (!lastUpdateInfo || !lastUpdateInfo.repo) return;
  if (!confirm(`Transferir e aplicar atualização de "${lastUpdateInfo.repo}"?\n(O teu config.json será automaticamente guardado em backup e preservado.)`)) return;
  initAudio();
  playCockpitSound('chirp');
  const btn = document.getElementById('btn-apply-gh-update');
  if (btn) { btn.disabled = true; btn.textContent = '⏳ A transferir e atualizar...'; }
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({
      type: 'apply_github_update',
      github_repo: lastUpdateInfo.repo,
      github_branch: lastUpdateInfo.branch || 'main',
      download_url: lastUpdateInfo.download_url || '',
      remote_sha: lastUpdateInfo.remote_sha || ''
    }));
  }
}

function onGitHubUpdateResult(res) {
  const btn = document.getElementById('btn-apply-gh-update');
  const titleEl = document.getElementById('gh-status-title');
  const msgEl = document.getElementById('gh-status-msg');
  if (btn) {
    btn.disabled = false;
    btn.textContent = '⬇️ Transferir & Aplicar Atualização do GitHub';
    if (res.success) btn.style.display = 'none';
  }
  if (titleEl) {
    titleEl.textContent = res.success ? '✅ ATUALIZAÇÃO CONCLUÍDA — REINICIA O SERVIDOR' : '❌ FALHA NA ATUALIZAÇÃO';
    titleEl.style.color = res.success ? 'var(--mil-green)' : 'var(--mil-red)';
  }
  if (msgEl) msgEl.textContent = res.message || '';
  if (res.success) {
    const dot = document.getElementById('nav-update-dot');
    if (dot) dot.style.display = 'none';
    playCockpitSound('chirp');
  }
}


// ==============================================================================
// MULTI-HOTAS REGISTRY (THRUSTMASTER FAMILY + SAITEK / LOGITECH X56 RHINO)
// + AUTOMATIC UPDATE ENGINE UI
// ==============================================================================
let activeHotasKit = 'warthog';
let cachedHotasKits = {
  warthog: {
    id: 'warthog',
    name: 'Thrustmaster HOTAS Warthog (A-10C)',
    brand: 'Thrustmaster',
    stick_label: 'MANCHE A-10C (js1 • PID 0402)',
    throttle_label: 'MANETE DUPLA (js2 • PID 0404)',
    stick_summary: '19 BOTÕES + TRIM HAT + 2 EIXOS',
    throttle_summary: '32 BOTÕES + COOLIE HAT + 5 EIXOS'
  },
  saitek_x56: {
    id: 'saitek_x56',
    name: 'Saitek / Logitech G X56 Rhino HOTAS',
    brand: 'Saitek / Logitech',
    stick_label: 'X56 RHINO STICK (PID 2221)',
    throttle_label: 'X56 RHINO THROTTLE (PID A221)',
    stick_summary: '17 BOTÕES + C-STICK + TWIST YAW + 2 HATS',
    throttle_summary: '32 BOTÕES + 7 TOGGLES + 4 ROTATIVOS + M1/M2/S1'
  },
  tm_t16000m: {
    id: 'tm_t16000m',
    name: 'Thrustmaster T.16000M FCS + TWCS',
    brand: 'Thrustmaster',
    stick_label: 'T.16000M FCS STICK (PID B10A)',
    throttle_label: 'TWCS THROTTLE (PID B687)',
    stick_summary: '16 BOTÕES (12 BASE + 4 GRIP) + POV + TWIST',
    throttle_summary: '14 BOTÕES + MINI-STICK + 3 HATS + PADDLE'
  },
  tm_tca: {
    id: 'tm_tca',
    name: 'Thrustmaster TCA Officer Pack Airbus',
    brand: 'Thrustmaster',
    stick_label: 'TCA SIDESTICK (PID 0405/0406)',
    throttle_label: 'TCA QUADRANT (PID 0407)',
    stick_summary: '17 BOTÕES + POV 8-WAY + TWIST YAW',
    throttle_summary: '17 BOTÕES + DUPLA MANETE + REVERSORES'
  },
  tm_tflight: {
    id: 'tm_tflight',
    name: 'Thrustmaster T.Flight HOTAS (X / 4 / One)',
    brand: 'Thrustmaster',
    stick_label: 'T.FLIGHT STICK (PID B108/B67B/B68D)',
    throttle_label: 'T.FLIGHT THROTTLE MODULE',
    stick_summary: 'GATILHO + R1/L1/R3 + POV + TWIST YAW',
    throttle_summary: 'ALAVANCA + ROCKER LEME + BOTÕES 5..12'
  }
};
let cachedDetectedUsb = [];
let latestUpdateDownloadUrl = '';

// Clean Tactical HUD SVG Schematics for non-Warthog kits (data URI)
function makeTacticalSvgUri(title, subtitle, accentColor, isThrottle) {
  const body = isThrottle
    ? `<rect x="35" y="120" width="230" height="125" rx="8" fill="#0d1824" stroke="${accentColor}" stroke-width="2"/>
       <rect x="65" y="38" width="75" height="90" rx="10" fill="#132333" stroke="${accentColor}" stroke-width="2"/>
       <rect x="155" y="38" width="85" height="90" rx="10" fill="#132333" stroke="${accentColor}" stroke-width="2"/>
       <circle cx="85" cy="175" r="10" fill="#1b3044" stroke="${accentColor}"/>
       <circle cx="130" cy="175" r="10" fill="#1b3044" stroke="${accentColor}"/>
       <circle cx="175" cy="175" r="10" fill="#1b3044" stroke="${accentColor}"/>
       <circle cx="220" cy="175" r="10" fill="#1b3044" stroke="${accentColor}"/>
       <rect x="60" y="205" width="180" height="22" rx="4" fill="#09111a" stroke="${accentColor}" stroke-opacity="0.5"/>`
    : `<rect x="80" y="210" width="140" height="55" rx="8" fill="#0d1824" stroke="${accentColor}" stroke-width="2"/>
       <path d="M120 210 L110 85 Q110 35 150 30 Q190 35 190 85 L180 210 Z" fill="#132333" stroke="${accentColor}" stroke-width="2"/>
       <circle cx="150" cy="70" r="18" fill="#0a141f" stroke="${accentColor}" stroke-width="2"/>
       <circle cx="122" cy="98" r="11" fill="#1b3044" stroke="${accentColor}"/>
       <circle cx="178" cy="98" r="11" fill="#1b3044" stroke="${accentColor}"/>
       <circle cx="150" cy="128" r="12" fill="#1b3044" stroke="${accentColor}"/>
       <rect x="140" y="160" width="20" height="32" rx="4" fill="#09111a" stroke="${accentColor}"/>`;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 280" width="300" height="280">
    <defs>
      <pattern id="g" width="20" height="20" patternUnits="userSpaceOnUse">
        <path d="M 20 0 L 0 0 0 20" fill="none" stroke="${accentColor}" stroke-opacity="0.12" stroke-width="1"/>
      </pattern>
    </defs>
    <rect width="300" height="280" fill="#070d14"/>
    <rect width="300" height="280" fill="url(#g)"/>
    ${body}
    <text x="150" y="22" text-anchor="middle" fill="${accentColor}" font-family="monospace" font-size="13" font-weight="bold">${title}</text>
    <text x="150" y="272" text-anchor="middle" fill="#92adb8" font-family="monospace" font-size="10">${subtitle}</text>
  </svg>`;
  return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
}

function getStickImageForKit(kitId) {
  if (kitId === 'warthog') return '/warthog_stick_526x1181.png';
  if (kitId === 'tm_t16000m' || kitId === 'tm_t16000m_hosas' || kitId === 'tm_t16000m_single') return '/t16000m_stick.png';
  if (kitId === 'saitek_x56') return '/x56_stick.png';
  if (kitId === 'tm_tca') return makeTacticalSvgUri('THRUSTMASTER TCA SIDESTICK', '17B • AIRBUS EDITION • TWIST', '#48dcff', false);
  if (kitId === 'tm_tflight') return makeTacticalSvgUri('THRUSTMASTER T.FLIGHT STICK', '12B • R1/L1/R3 • TWIST YAW', '#48dcff', false);
  return '/warthog_stick_526x1181.png';
}

function getThrottleImageForKit(kitId, leftRole = 'throttle') {
  // HOSAS (2 Joysticks — Left Hand Stick)
  if (leftRole === 'stick' || kitId === 'tm_t16000m_hosas') {
    if (kitId && kitId.startsWith('tm_t16000m')) return '/t16000m_stick_left.png';
    return getStickImageForKit(kitId);
  }
  // HOTAS (Throttle Lever)
  if (kitId === 'warthog') return '/warthog_throttle_509x455.png';
  if (kitId === 'saitek_x56') return '/x56_throttle.png';
  if (kitId === 'tm_t16000m') return makeTacticalSvgUri('THRUSTMASTER TWCS THROTTLE', '14B • S.M.A.R.T RAIL • PADDLE', '#f0a426', true);
  if (kitId === 'tm_tca') return makeTacticalSvgUri('THRUSTMASTER TCA QUADRANT', '17B • DUAL THRUST • REVERSERS', '#f0a426', true);
  if (kitId === 'tm_tflight') return makeTacticalSvgUri('THRUSTMASTER T.FLIGHT THROTTLE', 'ALAVANCA • ROCKER LEME • BTN 5-12', '#f0a426', true);
  return '/warthog_throttle_509x455.png';
}

function applyHotasInfo(data) {
  if (data.kits) cachedHotasKits = data.kits;
  if (data.detected_devices) cachedDetectedUsb = data.detected_devices;

  let stickKit = data.selected_kit || activeHotasKit || 'warthog';
  let throttleKit = stickKit;
  let leftRole = data.left_device_role || (cachedHotasKits[stickKit]?.left_role) || 'throttle';

  if (data.auto_switch && (data.detected_stick_kit || data.detected_throttle_kit || data.detected_kit)) {
    activeHotasKit = data.detected_kit || data.detected_stick_kit || data.detected_throttle_kit || activeHotasKit;
    stickKit = data.detected_stick_kit || activeHotasKit;
    throttleKit = data.detected_throttle_kit || activeHotasKit;

    // Auto-adapt single-device vs dual-device view according to what is physically connected!
    if (data.stick_connected && !data.throttle_connected) {
      setVisualMapView('stick');
    } else if (!data.stick_connected && data.throttle_connected) {
      setVisualMapView('throttle');
    } else if (data.stick_connected && data.throttle_connected) {
      setVisualMapView('both');
    }
  } else if (data.selected_kit) {
    activeHotasKit = data.selected_kit;
    stickKit = activeHotasKit;
    throttleKit = activeHotasKit;
    if (activeHotasKit === 'tm_t16000m_single') setVisualMapView('stick');
  }

  const sel = document.getElementById('vmap-kit-selector');
  if (sel && cachedHotasKits[activeHotasKit]) sel.value = activeHotasKit;

  updateVisualKitGraphics(stickKit, throttleKit, !!data.detected_stick_kit, !!data.detected_throttle_kit, leftRole);
  if (typeof syncLightingPanelForKit === 'function') syncLightingPanelForKit(activeHotasKit);
  if (typeof syncScConsoleCmdHint === 'function') syncScConsoleCmdHint();
  renderHotasKitsGrid();
  renderDetectedUsbList();
}

function selectHotasKit(kitId) {
  activeHotasKit = kitId || 'warthog';
  const sel = document.getElementById('vmap-kit-selector');
  if (sel) sel.value = activeHotasKit;

  const leftRole = (kitId === 'tm_t16000m_hosas') ? 'stick' : (kitId === 'tm_t16000m_single' ? 'none' : 'throttle');
  if (kitId === 'tm_t16000m_single') {
    setVisualMapView('stick');
  } else {
    setVisualMapView('both');
  }

  updateVisualKitGraphics(activeHotasKit, activeHotasKit, false, false, leftRole);
  if (typeof syncLightingPanelForKit === 'function') syncLightingPanelForKit(activeHotasKit, true);
  if (typeof syncScConsoleCmdHint === 'function') syncScConsoleCmdHint();
  renderHotasKitsGrid();

  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_hotas_kit', kit_id: activeHotasKit }));
  }
  playCockpitSound('chirp');
}

function updateVisualKitGraphics(stickKitId, throttleKitId, stickAuto = false, throttleAuto = false, leftRole = 'throttle') {
  const sId = stickKitId || 'warthog';
  const tId = throttleKitId || sId;
  const sKit = cachedHotasKits[sId] || cachedHotasKits.warthog;
  const tKit = cachedHotasKits[tId] || cachedHotasKits.warthog;

  const stickImg = document.getElementById('vmap-img-stick');
  const thrImg = document.getElementById('vmap-img-throttle');
  const stickTag = document.getElementById('vmap-stick-header-tag');
  const stickMode = document.getElementById('vmap-stick-mode-tag');
  const thrTag = document.getElementById('vmap-throttle-header-tag');
  const thrMode = document.getElementById('vmap-throttle-mode-tag');

  const isHosas = (leftRole === 'stick' || tId === 'tm_t16000m_hosas');
  const rightLabel = isHosas ? (sKit.stick_label.includes('DIREITO') ? sKit.stick_label : `${sKit.stick_label} (MÃO DIR.)`) : sKit.stick_label;
  const leftLabel = isHosas ? (tId === 'tm_t16000m_hosas' ? tKit.throttle_label : `${tKit.stick_label} (ESQ. / HOSAS)`) : tKit.throttle_label;
  const leftSummary = isHosas ? (tId === 'tm_t16000m_hosas' ? tKit.throttle_summary : tKit.stick_summary) : tKit.throttle_summary;

  if (stickTag) stickTag.textContent = (stickAuto ? '● AUTO: ' : '') + rightLabel;
  if (stickMode) stickMode.textContent = sKit.stick_summary;
  if (thrTag) thrTag.textContent = (throttleAuto ? '● AUTO: ' : '') + leftLabel;
  if (thrMode) thrMode.textContent = leftSummary;

  if (stickImg) stickImg.src = getStickImageForKit(sId);
  if (thrImg) thrImg.src = getThrottleImageForKit(tId, leftRole);

  // Re-renderiza a lista de botões, os pins interativos e o editor de Voz AI para o kit ativo!
  renderVisualMapping();
  if (typeof renderVoiceCalloutsEditor === 'function') renderVoiceCalloutsEditor();
}

function renderHotasKitsGrid() {
  const grid = document.getElementById('hotas-kits-grid');
  if (!grid) return;
  grid.innerHTML = Object.values(cachedHotasKits).map(k => {
    const isAct = k.id === activeHotasKit;
    return `
      <div class="glass-panel switch-card ${isAct ? 'active' : ''}" onclick="selectHotasKit('${k.id}')" style="padding: 12px;">
        <div class="switch-header">
          <div>
            <div class="switch-label">${k.name}</div>
            <div class="switch-sub">${k.brand}</div>
          </div>
          <div class="switch-status-pill">${isAct ? 'ATIVO' : 'SELECIONAR'}</div>
        </div>
        <div style="font-family: var(--font-mono); font-size: 10px; color: var(--text-secondary); line-height: 1.45;">
          <div><span style="color:var(--sc-cyan);">STICK:</span> ${k.stick_summary}</div>
          <div><span style="color:var(--mil-amber);">THROTTLE:</span> ${k.throttle_summary}</div>
        </div>
      </div>`;
  }).join('');
}

function renderDetectedUsbList() {
  const cont = document.getElementById('detected-usb-list');
  if (!cont) return;
  if (!cachedDetectedUsb || !cachedDetectedUsb.length) {
    cont.innerHTML = `<div style="font-family:var(--font-mono); font-size:11px; color:var(--text-dim); padding:8px; background:rgba(5,10,16,0.6); border:1px solid rgba(72,220,255,0.12);">Nenhum joystick USB detetado neste momento. Liga o teu Thrustmaster ou Saitek X56 e clica em "Re-escanear USB".</div>`;
    return;
  }
  cont.innerHTML = cachedDetectedUsb.map(d => `
    <div style="display:flex; justify-content:space-between; align-items:center; padding:8px 10px; background:rgba(6,12,20,0.75); border:1px solid rgba(56,226,157,0.3); border-left:3px solid var(--mil-green); font-family:var(--font-mono); font-size:11px;">
      <div>
        <div style="color:#fff; font-weight:700;">${d.model || d.name}</div>
        <div style="color:var(--text-secondary); font-size:10px;">VID_${d.vid_hex} &amp; PID_${d.pid_hex} • ${d.btns} Botões • ${d.axes} Eixos • Slot ${d.slot}</div>
      </div>
      <span class="key-badge" style="font-size:10px;">${(d.role || 'HID').toUpperCase()}</span>
    </div>
  `).join('');
}

// ---------------- AUTO-UPDATER FUNCTIONS ----------------
function applyUpdateStatus(data) {
  const pill = document.getElementById('update-version-pill');
  const box = document.getElementById('update-status-box');
  const chk = document.getElementById('chk-auto-update');
  const inp = document.getElementById('input-update-source');
  const btnApply = document.getElementById('btn-apply-update');

  if (pill && data.current_version) pill.textContent = 'v' + data.current_version;
  if (chk && data.auto_check_updates !== undefined) chk.checked = !!data.auto_check_updates;
  if (inp && data.update_source !== undefined) inp.value = data.update_source;

  latestUpdateDownloadUrl = data.download_url || '';

  if (box) {
    let html = `<div><strong>${data.message || 'Estado verificado.'}</strong></div>`;
    if (data.checked_at) html += `<div style="font-size:10px; color:var(--text-dim); margin-top:3px;">Última verificação: ${data.checked_at}</div>`;
    if (data.update_available && data.changelog) {
      html += `<div style="margin-top:6px; padding-top:6px; border-top:1px solid rgba(255,255,255,0.1); color:var(--mil-amber);">${String(data.changelog).slice(0, 300)}</div>`;
    }
    box.innerHTML = html;
    box.style.borderLeftColor = data.update_available ? 'var(--mil-amber)' : 'var(--mil-green)';
  }

  if (btnApply) {
    btnApply.style.display = data.update_available ? 'block' : 'none';
  }
}

function saveUpdateSettings() {
  const autoCheck = !!document.getElementById('chk-auto-update')?.checked;
  const source = (document.getElementById('input-update-source')?.value || '').trim();
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({
      type: 'save_update_settings',
      auto_check_updates: autoCheck,
      update_source: source
    }));
  }
}

function checkUpdatesNow() {
  initAudio();
  playCockpitSound('chirp');
  const box = document.getElementById('update-status-box');
  if (box) box.innerHTML = '⏳ A verificar atualizações...';
  const source = (document.getElementById('input-update-source')?.value || '').trim();
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'check_updates', update_source: source }));
  }
}

function applyUpdateNow() {
  if (!confirm('Criar backup ZIP de segurança e aplicar a atualização agora? (O teu config.json será preservado)')) return;
  initAudio();
  playCockpitSound('chirp');
  const box = document.getElementById('update-status-box');
  if (box) box.innerHTML = '⏳ A criar backup ZIP e transferir atualização...';
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'apply_update', download_url: latestUpdateDownloadUrl }));
  }
}

function createAppBackupNow() {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'create_app_backup' }));
  }
}

function onUpdateApplied(data) {
  const box = document.getElementById('update-status-box');
  if (box) {
    box.innerHTML = `<strong>${data.ok ? '✅' : '⚠️'} ${data.message}</strong>`;
    box.style.borderLeftColor = data.ok ? 'var(--mil-green)' : 'var(--mil-red)';
  }
}

window.addEventListener('DOMContentLoaded', () => {
  renderHotasKitsGrid();
  renderDetectedUsbList();
});


// ==============================================================================
// ==============================================================================
// INDIVIDUAL 7-AXIS ANALOG CURVES & ANTI-DRIFT CALIBRATION STUDIO (v6.5)
// ==============================================================================
const ANALOG_AXIS_META = {
  x:        { label: 'Eixo X — Roll (js1)',        short: 'STICK X (Roll)',   color: '#48dcff', defaultDz: 3  },
  y:        { label: 'Eixo Y — Pitch (js1)',       short: 'STICK Y (Pitch)',  color: '#48dcff', defaultDz: 3  },
  z:        { label: 'Eixo Z — Yaw / Twist',       short: 'STICK Z (Yaw)',    color: '#f0a426', defaultDz: 4  },
  slew_x:   { label: 'Mini-Stick Manete X (Slew)', short: 'SLEW X (Manete)',  color: '#38e29d', defaultDz: 10 },
  slew_y:   { label: 'Mini-Stick Manete Y (Slew)', short: 'SLEW Y (Manete)',  color: '#38e29d', defaultDz: 10 },
  stick_rx: { label: 'Mini-Stick Manche Rx',       short: 'MINI Rx (Manche)', color: '#c084fc', defaultDz: 10 },
  stick_ry: { label: 'Mini-Stick Manche Ry',       short: 'MINI Ry (Manche)', color: '#c084fc', defaultDz: 10 },
};
const ANALOG_AXIS_KEYS = Object.keys(ANALOG_AXIS_META);

let selectedCalAxis = 'x';
let axisCalibration = {
  x:        { curve_type: 'expo', exponent: 1.8, deadzone: 3,  center_offset: 0.0, smoothing: 10, saturation: 100, invert: false },
  y:        { curve_type: 'expo', exponent: 1.8, deadzone: 3,  center_offset: 0.0, smoothing: 10, saturation: 100, invert: false },
  z:        { curve_type: 'expo', exponent: 1.5, deadzone: 4,  center_offset: 0.0, smoothing: 15, saturation: 100, invert: false },
  slew_x:   { curve_type: 'expo', exponent: 1.6, deadzone: 10, center_offset: 0.0, smoothing: 25, saturation: 100, invert: false },
  slew_y:   { curve_type: 'expo', exponent: 1.6, deadzone: 10, center_offset: 0.0, smoothing: 25, saturation: 100, invert: false },
  stick_rx: { curve_type: 'expo', exponent: 1.6, deadzone: 10, center_offset: 0.0, smoothing: 25, saturation: 100, invert: false },
  stick_ry: { curve_type: 'expo', exponent: 1.6, deadzone: 10, center_offset: 0.0, smoothing: 25, saturation: 100, invert: false },
};
let liveAxisNorm = { x: 0, y: 0, z: 0, slew_x: 0, slew_y: 0, stick_rx: 0, stick_ry: 0 };
let smoothedAxisNorm = { x: 0, y: 0, z: 0, slew_x: 0, slew_y: 0, stick_rx: 0, stick_ry: 0 };
let _driftWizardTimer = null;

function _saveAxisCalibrationWS() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'save_axis_calibration', axis_calibration: axisCalibration }));
  }
}

function applyAxisCalibrationData(cal) {
  if (!cal) return;
  ANALOG_AXIS_KEYS.forEach(ax => {
    if (cal[ax]) axisCalibration[ax] = { ...axisCalibration[ax], ...cal[ax] };
  });
  syncAxisCalControlsUI();
  drawCurveCanvas();
  drawAnalogScopes();
  renderAllAnalogBars();
}

function selectCalibrationAxis(ax) {
  if (!axisCalibration[ax]) return;
  selectedCalAxis = ax;
  ANALOG_AXIS_KEYS.forEach(k => {
    const btn = document.getElementById('axis-tab-' + k);
    if (btn) btn.classList.toggle('active', k === ax);
  });
  const lbl = document.getElementById('cal-axis-label');
  if (lbl) lbl.textContent = (ANALOG_AXIS_META[ax]?.short || ax).toUpperCase();
  syncAxisCalControlsUI();
  drawCurveCanvas();
  renderAllAnalogBars();
}

function syncAxisCalControlsUI() {
  const cfg = axisCalibration[selectedCalAxis] || axisCalibration.x;
  const selType = document.getElementById('select-curve-type');
  const slExp = document.getElementById('slider-exponent');
  const lbExp = document.getElementById('label-exponent');
  const slDz = document.getElementById('slider-axis-deadzone');
  const lbDz = document.getElementById('label-axis-deadzone');
  const slOff = document.getElementById('slider-axis-offset');
  const lbOff = document.getElementById('label-axis-offset');
  const slSm = document.getElementById('slider-axis-smooth');
  const lbSm = document.getElementById('label-axis-smooth');
  const slSat = document.getElementById('slider-axis-saturation');
  const lbSat = document.getElementById('label-axis-saturation');
  const chkInv = document.getElementById('chk-axis-invert');

  const offVal = Number(cfg.center_offset || 0);
  if (selType) selType.value = cfg.curve_type || 'expo';
  if (slExp) slExp.value = Math.round((cfg.exponent || 1.8) * 10);
  if (lbExp) lbExp.textContent = Number(cfg.exponent || 1.8).toFixed(1);
  if (slDz) slDz.value = Math.round(cfg.deadzone ?? 3);
  if (lbDz) lbDz.textContent = Math.round(cfg.deadzone ?? 3) + '%';
  if (slOff) slOff.value = Math.round(offVal * 10);
  if (lbOff) lbOff.textContent = (offVal >= 0 ? '+' : '') + offVal.toFixed(1) + '%';
  if (slSm) slSm.value = Math.round(cfg.smoothing ?? 15);
  if (lbSm) lbSm.textContent = Math.round(cfg.smoothing ?? 15) + '%';
  if (slSat) slSat.value = Math.round(cfg.saturation ?? 100);
  if (lbSat) lbSat.textContent = Math.round(cfg.saturation ?? 100) + '%';
  if (chkInv) chkInv.checked = !!cfg.invert;
}

function onAxisCalControlChanged() {
  const cfg = axisCalibration[selectedCalAxis];
  cfg.curve_type = document.getElementById('select-curve-type')?.value || 'expo';
  cfg.exponent = parseFloat(document.getElementById('slider-exponent')?.value || '18') / 10.0;
  cfg.deadzone = parseInt(document.getElementById('slider-axis-deadzone')?.value || '3', 10);
  cfg.center_offset = parseFloat(document.getElementById('slider-axis-offset')?.value || '0') / 10.0;
  cfg.smoothing = parseInt(document.getElementById('slider-axis-smooth')?.value || '15', 10);
  cfg.saturation = parseInt(document.getElementById('slider-axis-saturation')?.value || '100', 10);
  cfg.invert = !!document.getElementById('chk-axis-invert')?.checked;

  syncAxisCalControlsUI();
  drawCurveCanvas();
  drawAnalogScopes();
  renderAllAnalogBars();
  _saveAxisCalibrationWS();
}

function applyCurvePreset(preset) {
  initAudio();
  playCockpitSound('click');
  const cfg = axisCalibration[selectedCalAxis];
  if (!cfg) return;
  if (preset === 'dogfight') {
    cfg.curve_type = 'expo'; cfg.exponent = 2.2; cfg.saturation = 100;
  } else if (preset === 'balanced') {
    cfg.curve_type = 'expo'; cfg.exponent = 1.7; cfg.saturation = 100;
  } else if (preset === 'smooth') {
    cfg.curve_type = 's_curve'; cfg.exponent = 2.0; cfg.saturation = 95;
  } else if (preset === 'linear') {
    cfg.curve_type = 'linear'; cfg.exponent = 1.0; cfg.saturation = 100;
  }
  syncAxisCalControlsUI();
  drawCurveCanvas();
  _saveAxisCalibrationWS();
  appendLog(new Date().toTimeString().slice(0, 8), `Preset Curva [${selectedCalAxis.toUpperCase()}]`, `Aplicado preset "${preset}"`);
}

function evalAxisTrimmed(normIn, cfg) {
  const off = Math.max(-0.25, Math.min(0.25, (Number(cfg?.center_offset) || 0) / 100.0));
  return Math.max(-1, Math.min(1, normIn - off));
}

function evalAxisCurve(normIn, cfg) {
  let x = evalAxisTrimmed(normIn, cfg);
  if (cfg.invert) x = -x;
  const dz = Math.max(0, Math.min(0.50, (cfg.deadzone || 0) / 100.0));
  const sat = Math.max(0.5, Math.min(1.0, (cfg.saturation || 100) / 100.0));
  const absX = Math.abs(x);
  if (absX <= dz) return 0.0;

  let t = Math.min(1.0, (absX - dz) / Math.max(0.01, sat - dz));
  const exp = cfg.exponent || 1.8;
  let mag = t;
  if (cfg.curve_type === 'expo') {
    mag = Math.pow(t, exp);
  } else if (cfg.curve_type === 's_curve') {
    mag = t < 0.5
      ? 0.5 * Math.pow(2 * t, exp)
      : 1 - 0.5 * Math.pow(2 * (1 - t), exp);
  }
  return Math.sign(x) * mag;
}

function updateLiveAxisForCalibration(data) {
  if (!data) return;
  const mapNorm = (raw) => Math.max(-1, Math.min(1, (raw - 32767.5) / 32767.5));
  if (data.stick_x !== undefined) liveAxisNorm.x = mapNorm(data.stick_x);
  if (data.stick_y !== undefined) liveAxisNorm.y = mapNorm(data.stick_y);
  if (data.stick_rz !== undefined) liveAxisNorm.z = mapNorm(data.stick_rz);
  else if (data.z !== undefined) liveAxisNorm.z = mapNorm(data.z);
  if (data.slew_x !== undefined) liveAxisNorm.slew_x = mapNorm(data.slew_x);
  if (data.slew_y !== undefined) liveAxisNorm.slew_y = mapNorm(data.slew_y);
  if (data.stick_rx !== undefined) liveAxisNorm.stick_rx = mapNorm(data.stick_rx);
  if (data.stick_ry !== undefined) liveAxisNorm.stick_ry = mapNorm(data.stick_ry);

  ANALOG_AXIS_KEYS.forEach(k => {
    const sm = Math.max(0, Math.min(0.85, (axisCalibration[k]?.smoothing || 0) / 100.0));
    const alpha = 1.0 - sm * 0.85;
    smoothedAxisNorm[k] = smoothedAxisNorm[k] + (liveAxisNorm[k] - smoothedAxisNorm[k]) * alpha;
  });

  const axesTab = document.getElementById('tab-axes');
  if (axesTab && axesTab.classList.contains('active')) {
    drawCurveCanvas();
    drawAnalogScopes();
    renderAllAnalogBars();
  }
}

function captureAxisCenterZero(axisKey) {
  const ax = axisKey || selectedCalAxis;
  const cfg = axisCalibration[ax];
  if (!cfg) return;
  initAudio();
  playCockpitSound('chirp');
  const rawPct = Math.max(-25, Math.min(25, (liveAxisNorm[ax] || 0) * 100.0));
  cfg.center_offset = Math.round(rawPct * 2) / 2;
  if (cfg.deadzone < 2) cfg.deadzone = 2;
  syncAxisCalControlsUI();
  drawCurveCanvas();
  drawAnalogScopes();
  renderAllAnalogBars();
  _saveAxisCalibrationWS();
  appendLog(new Date().toTimeString().slice(0, 8), `Centro Zero [${ax.toUpperCase()}]`, `Trim de drift definido em ${cfg.center_offset >= 0 ? '+' : ''}${cfg.center_offset.toFixed(1)}%`);
}

function zeroSelectedMiniStick() {
  const src = document.getElementById('sel-mini-scope-src')?.value || 'slew';
  const keys = src === 'stick_mini' ? ['stick_rx', 'stick_ry'] : ['slew_x', 'slew_y'];
  initAudio();
  playCockpitSound('chirp');
  keys.forEach(ax => {
    const rawPct = Math.max(-25, Math.min(25, (liveAxisNorm[ax] || 0) * 100.0));
    axisCalibration[ax].center_offset = Math.round(rawPct * 2) / 2;
    axisCalibration[ax].deadzone = Math.max(axisCalibration[ax].deadzone || 6, 6);
  });
  syncAxisCalControlsUI();
  drawCurveCanvas();
  drawAnalogScopes();
  renderAllAnalogBars();
  _saveAxisCalibrationWS();
  appendLog(new Date().toTimeString().slice(0, 8), 'Zero Drift Mini-Stick', `Eixos ${keys.join(' / ').toUpperCase()} centrados a 0.0%`);
}

function autoZeroAllAnalogSticks() {
  initAudio();
  playCockpitSound('chirp');
  let adjusted = 0;
  ANALOG_AXIS_KEYS.forEach(ax => {
    const rawPct = (liveAxisNorm[ax] || 0) * 100.0;
    if (Math.abs(rawPct) <= 25.0) {
      axisCalibration[ax].center_offset = Math.round(rawPct * 2) / 2;
      if (Math.abs(rawPct) > 0.8) {
        axisCalibration[ax].deadzone = Math.max(axisCalibration[ax].deadzone || 3, Math.min(25, Math.ceil(Math.abs(rawPct)) + 2));
      }
      adjusted++;
    }
  });
  syncAxisCalControlsUI();
  drawCurveCanvas();
  drawAnalogScopes();
  renderAllAnalogBars();
  _saveAxisCalibrationWS();
  const wiz = document.getElementById('axes-wizard-status');
  if (wiz) {
    wiz.classList.remove('hidden');
    wiz.textContent = `✅ Zero Drift Global concluído em ${adjusted} eixos analógicos! Clica em "Aplicar ao Star Citizen" para gravar no XML.`;
  }
  appendLog(new Date().toTimeString().slice(0, 8), 'Zero Drift Global', `${adjusted} analógicos centrados e compensados.`);
}

function resetAllAxisDrift() {
  initAudio();
  playCockpitSound('click');
  ANALOG_AXIS_KEYS.forEach(ax => {
    axisCalibration[ax].center_offset = 0.0;
    axisCalibration[ax].deadzone = ANALOG_AXIS_META[ax].defaultDz;
  });
  syncAxisCalControlsUI();
  drawCurveCanvas();
  drawAnalogScopes();
  renderAllAnalogBars();
  _saveAxisCalibrationWS();
}

function startDriftMeasurementWizard() {
  if (_driftWizardTimer) return;
  initAudio();
  playCockpitSound('chirp');
  const ax = selectedCalAxis;
  const btn = document.getElementById('btn-drift-wizard');
  const wiz = document.getElementById('axes-wizard-status');
  if (btn) { btn.disabled = true; btn.textContent = '⏳ A medir (solta o stick)...'; }
  if (wiz) {
    wiz.classList.remove('hidden');
    wiz.textContent = `🧪 Solta o analógico [${ANALOG_AXIS_META[ax]?.short || ax}] durante 1.5s — a medir desvio e tremor de hardware...`;
  }
  const samples = [];
  const tStart = performance.now();
  _driftWizardTimer = setInterval(() => {
    samples.push((liveAxisNorm[ax] || 0) * 100.0);
    if (performance.now() - tStart >= 1500) {
      clearInterval(_driftWizardTimer);
      _driftWizardTimer = null;
      if (btn) { btn.disabled = false; btn.textContent = '🧪 Medir Drift (1.5s)'; }
      if (!samples.length) return;
      const mean = samples.reduce((a, b) => a + b, 0) / samples.length;
      const minV = Math.min(...samples);
      const maxV = Math.max(...samples);
      const jitter = (maxV - minV) / 2.0;
      const clampedOff = Math.max(-25, Math.min(25, Math.round(mean * 2) / 2));
      const recDz = Math.min(40, Math.max(2, Math.ceil(jitter + 2.0)));
      const recSmooth = jitter > 1.5 ? Math.min(60, Math.round(jitter * 12 / 5) * 5) : axisCalibration[ax].smoothing;
      axisCalibration[ax].center_offset = clampedOff;
      axisCalibration[ax].deadzone = recDz;
      axisCalibration[ax].smoothing = recSmooth;
      syncAxisCalControlsUI();
      drawCurveCanvas();
      drawAnalogScopes();
      renderAllAnalogBars();
      _saveAxisCalibrationWS();
      if (wiz) {
        wiz.textContent = `✅ Drift calibrado em ${ANALOG_AXIS_META[ax]?.short}: Centro ${clampedOff >= 0 ? '+' : ''}${clampedOff.toFixed(1)}% • Tremor ±${jitter.toFixed(2)}% • Deadzone ${recDz}% • Smooth ${recSmooth}%`;
      }
      appendLog(new Date().toTimeString().slice(0, 8), `Wizard Anti-Drift [${ax.toUpperCase()}]`, `Trim ${clampedOff.toFixed(1)}% | DZ ${recDz}% | Smooth ${recSmooth}%`);
    }
  }, 40);
}

function autoCalibrateAxisDrift() {
  initAudio();
  playCockpitSound('chirp');
  const rawPct = (liveAxisNorm[selectedCalAxis] || 0) * 100.0;
  const clampedOff = Math.max(-25, Math.min(25, Math.round(rawPct * 2) / 2));
  const residual = Math.abs(rawPct - clampedOff);
  const recommended = Math.min(50, Math.max(3, Math.ceil(residual) + 2));
  axisCalibration[selectedCalAxis].center_offset = clampedOff;
  axisCalibration[selectedCalAxis].deadzone = recommended;
  syncAxisCalControlsUI();
  drawCurveCanvas();
  drawAnalogScopes();
  renderAllAnalogBars();
  _saveAxisCalibrationWS();
  appendLog(new Date().toTimeString().slice(0, 8), `Auto Anti-Drift [${selectedCalAxis.toUpperCase()}]`, `Trim ${clampedOff >= 0 ? '+' : ''}${clampedOff.toFixed(1)}% + Deadzone ${recommended}% (Raw: ${rawPct.toFixed(1)}%)`);
}

function applyAxisCalibrationToSC() {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'apply_axis_calibration_xml', axis_calibration: axisCalibration }));
  }
}

function _drawSingleXYScope(canvasId, rawX, rawY, cfgX, cfgY, pillId) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const w = canvas.width, h = canvas.height;
  const cx = w / 2, cy = h / 2, r = Math.min(w, h) / 2 - 12;

  ctx.clearRect(0, 0, w, h);

  // Radar rings
  ctx.strokeStyle = 'rgba(72, 220, 255, 0.14)';
  ctx.lineWidth = 1;
  [0.25, 0.5, 0.75, 1.0].forEach(f => {
    ctx.beginPath(); ctx.arc(cx, cy, r * f, 0, Math.PI * 2); ctx.stroke();
  });
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.16)';
  ctx.beginPath(); ctx.moveTo(cx - r, cy); ctx.lineTo(cx + r, cy); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(cx, cy - r); ctx.lineTo(cx, cy + r); ctx.stroke();

  // Compensated center + deadzone ellipse
  const offX = ((cfgX?.center_offset || 0) / 100.0) * r;
  const offY = ((cfgY?.center_offset || 0) / 100.0) * r;
  const dzRx = Math.max(2, ((cfgX?.deadzone || 0) / 100.0) * r);
  const dzRy = Math.max(2, ((cfgY?.deadzone || 0) / 100.0) * r);

  ctx.fillStyle = 'rgba(240, 164, 38, 0.15)';
  ctx.strokeStyle = 'rgba(240, 164, 38, 0.65)';
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.ellipse(cx + offX, cy + offY, dzRx, dzRy, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Center trim vector (when drift offset is active)
  if (Math.hypot(offX, offY) > 1.5) {
    ctx.strokeStyle = 'rgba(72, 220, 255, 0.75)';
    ctx.setLineDash([3, 2]);
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(cx + offX, cy + offY); ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = '#48dcff';
    ctx.beginPath(); ctx.arc(cx + offX, cy + offY, 2.5, 0, Math.PI * 2); ctx.fill();
  }

  // Raw hardware dot (amber)
  const rxPx = cx + Math.max(-1, Math.min(1, rawX)) * r;
  const ryPx = cy + Math.max(-1, Math.min(1, rawY)) * r;
  ctx.fillStyle = 'rgba(240, 164, 38, 0.9)';
  ctx.beginPath(); ctx.arc(rxPx, ryPx, 4, 0, Math.PI * 2); ctx.fill();

  // Compensated output dot (green)
  const outX = evalAxisCurve(rawX, cfgX);
  const outY = evalAxisCurve(rawY, cfgY);
  const oxPx = cx + outX * r;
  const oyPx = cy + outY * r;
  ctx.strokeStyle = 'rgba(56, 226, 157, 0.5)';
  ctx.lineWidth = 1.5;
  ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(oxPx, oyPx); ctx.stroke();
  ctx.fillStyle = '#38e29d';
  ctx.strokeStyle = '#ffffff';
  ctx.lineWidth = 1.6;
  ctx.beginPath(); ctx.arc(oxPx, oyPx, 5.2, 0, Math.PI * 2); ctx.fill(); ctx.stroke();

  const pill = document.getElementById(pillId);
  if (pill) {
    const outMag = Math.hypot(outX, outY) * 100.0;
    const rawMag = Math.hypot(rawX, rawY) * 100.0;
    pill.classList.remove('ok', 'warn', 'active');
    if (outMag < 0.2) {
      pill.classList.add('ok');
      pill.textContent = rawMag > 1.2 ? `🛡️ BLINDADO (${rawMag.toFixed(1)}%)` : '✅ 0.0% DRIFT';
    } else if (rawMag < 18.0) {
      pill.classList.add('warn');
      pill.textContent = `⚠️ DRIFT ${outMag.toFixed(1)}%`;
    } else {
      pill.classList.add('active');
      pill.textContent = `🕹️ ${outMag.toFixed(0)}%`;
    }
  }
}

function drawAnalogScopes() {
  _drawSingleXYScope('axes-scope-stick', smoothedAxisNorm.x, smoothedAxisNorm.y, axisCalibration.x, axisCalibration.y, 'scope-stick-drift-pill');
  const setTxt = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = (v * 100).toFixed(1) + '%'; };
  setTxt('axes-ro-sx', evalAxisCurve(smoothedAxisNorm.x, axisCalibration.x));
  setTxt('axes-ro-sy', evalAxisCurve(smoothedAxisNorm.y, axisCalibration.y));
  setTxt('axes-ro-sz', evalAxisCurve(smoothedAxisNorm.z, axisCalibration.z));

  const src = document.getElementById('sel-mini-scope-src')?.value || 'slew';
  if (src === 'stick_mini') {
    _drawSingleXYScope('axes-scope-mini', smoothedAxisNorm.stick_rx, smoothedAxisNorm.stick_ry, axisCalibration.stick_rx, axisCalibration.stick_ry, 'scope-mini-drift-pill');
    setTxt('axes-ro-mx', evalAxisCurve(smoothedAxisNorm.stick_rx, axisCalibration.stick_rx));
    setTxt('axes-ro-my', evalAxisCurve(smoothedAxisNorm.stick_ry, axisCalibration.stick_ry));
  } else {
    _drawSingleXYScope('axes-scope-mini', smoothedAxisNorm.slew_x, smoothedAxisNorm.slew_y, axisCalibration.slew_x, axisCalibration.slew_y, 'scope-mini-drift-pill');
    setTxt('axes-ro-mx', evalAxisCurve(smoothedAxisNorm.slew_x, axisCalibration.slew_x));
    setTxt('axes-ro-my', evalAxisCurve(smoothedAxisNorm.slew_y, axisCalibration.slew_y));
  }
}

function renderAllAnalogBars() {
  const wrap = document.getElementById('axes-all-bars');
  if (!wrap) return;
  wrap.innerHTML = ANALOG_AXIS_KEYS.map(ax => {
    const meta = ANALOG_AXIS_META[ax];
    const cfg = axisCalibration[ax];
    const raw = smoothedAxisNorm[ax] || 0;
    const out = evalAxisCurve(raw, cfg);
    const rawPct = raw * 100.0;
    const outPct = out * 100.0;
    const isSel = ax === selectedCalAxis;
    const hasDrift = Math.abs(outPct) > 0.2 && Math.abs(rawPct) < 18.0;
    const fillLeft = out >= 0 ? 50 : 50 + out * 50;
    const fillW = Math.abs(out) * 50;
    const trimStr = cfg.center_offset ? `Trim ${cfg.center_offset > 0 ? '+' : ''}${Number(cfg.center_offset).toFixed(1)}%` : 'Trim 0%';
    return `
      <div class="axes-bar-item ${isSel ? 'selected' : ''} ${hasDrift ? 'drifting' : ''}" onclick="selectCalibrationAxis('${ax}')">
        <div class="axes-bar-top">
          <span class="axes-bar-name" style="color:${meta.color};">${meta.short}</span>
          <span class="axes-bar-meta">DZ ${cfg.deadzone}% • ${trimStr}</span>
          <strong class="axes-bar-val ${hasDrift ? 'warn' : ''}">${hasDrift ? '⚠️ ' : ''}${outPct.toFixed(1)}%</strong>
        </div>
        <div class="axes-bipolar-track">
          <div class="axes-bipolar-center"></div>
          <div class="axes-bipolar-dz" style="left:${50 - (cfg.deadzone / 2)}%; width:${cfg.deadzone}%;"></div>
          <div class="axes-bipolar-fill" style="left:${fillLeft}%; width:${Math.max(0.8, fillW)}%; background:${hasDrift ? '#f0a426' : meta.color};"></div>
        </div>
      </div>`;
  }).join('');
}

// Bipolar (-100%..+100%) X/Y/Z & Mini-Stick Curve + Anti-Drift Trim Visualizer
function drawCurveCanvas() {
  const canvas = document.getElementById('curve-canvas');
  if (!canvas) return;
  const ctx = canvas.getContext('2d');
  const w = canvas.width;
  const h = canvas.height;
  const cfg = axisCalibration[selectedCalAxis] || axisCalibration.x;
  const accent = ANALOG_AXIS_META[selectedCalAxis]?.color || '#48dcff';

  ctx.clearRect(0, 0, w, h);

  // Subtle Grid
  ctx.strokeStyle = 'rgba(72, 220, 255, 0.11)';
  ctx.lineWidth = 1;
  for (let i = 1; i < 8; i++) {
    ctx.beginPath(); ctx.moveTo((w / 8) * i, 0); ctx.lineTo((w / 8) * i, h); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(0, (h / 8) * i); ctx.lineTo(w, (h / 8) * i); ctx.stroke();
  }

  // Center Axes
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.24)';
  ctx.beginPath(); ctx.moveTo(w / 2, 0); ctx.lineTo(w / 2, h); ctx.stroke();
  ctx.beginPath(); ctx.moveTo(0, h / 2); ctx.lineTo(w, h / 2); ctx.stroke();

  // Center Trim / Drift Offset position in canvas X
  const offFrac = Math.max(-0.25, Math.min(0.25, (Number(cfg.center_offset) || 0) / 100.0));
  const centerX = ((offFrac + 1) / 2) * w;

  // Anti-Drift Deadzone Band (centered around compensated trim!)
  const dzFrac = (cfg.deadzone || 0) / 100.0;
  const dzPx = dzFrac * (w / 2);
  if (dzPx > 0.5) {
    ctx.fillStyle = 'rgba(240, 164, 38, 0.16)';
    ctx.fillRect(centerX - dzPx, 0, dzPx * 2, h);
    ctx.strokeStyle = 'rgba(240, 164, 38, 0.6)';
    ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.moveTo(centerX - dzPx, 0); ctx.lineTo(centerX - dzPx, h); ctx.stroke();
    ctx.beginPath(); ctx.moveTo(centerX + dzPx, 0); ctx.lineTo(centerX + dzPx, h); ctx.stroke();
    ctx.setLineDash([]);
  }

  // Cyan Trim Marker if non-zero
  if (Math.abs(offFrac) > 0.002) {
    ctx.strokeStyle = 'rgba(72, 220, 255, 0.85)';
    ctx.lineWidth = 1.4;
    ctx.beginPath(); ctx.moveTo(centerX, 0); ctx.lineTo(centerX, h); ctx.stroke();
    ctx.lineWidth = 1;
  }

  // Linear reference diagonal
  ctx.strokeStyle = 'rgba(255, 255, 255, 0.14)';
  ctx.setLineDash([3, 4]);
  ctx.beginPath(); ctx.moveTo(0, h); ctx.lineTo(w, 0); ctx.stroke();
  ctx.setLineDash([]);

  // Actual Axis Curve (-1..+1)
  ctx.strokeStyle = accent;
  ctx.lineWidth = 2.6;
  ctx.shadowColor = accent;
  ctx.shadowBlur = 9;
  ctx.beginPath();
  for (let px = 0; px <= w; px += 2) {
    const nx = (px / w) * 2 - 1;
    const ny = evalAxisCurve(nx, cfg);
    const py = h / 2 - ny * (h / 2 - 8);
    if (px === 0) ctx.moveTo(px, py);
    else ctx.lineTo(px, py);
  }
  ctx.stroke();
  ctx.shadowBlur = 0;

  // Live Hardware Position Pips (Amber Raw + Green Compensated Output)
  const rawVal = smoothedAxisNorm[selectedCalAxis] || 0;
  const trimmedVal = evalAxisTrimmed(rawVal, cfg);
  const outVal = evalAxisCurve(rawVal, cfg);
  const dotX = ((rawVal + 1) / 2) * w;
  const dotY = h / 2 - outVal * (h / 2 - 8);

  // Guide crosshair to pip
  ctx.strokeStyle = 'rgba(56, 226, 157, 0.35)';
  ctx.setLineDash([2, 3]);
  ctx.beginPath(); ctx.moveTo(dotX, h / 2); ctx.lineTo(dotX, dotY); ctx.stroke();
  ctx.setLineDash([]);

  ctx.fillStyle = '#ffffff';
  ctx.strokeStyle = '#38e29d';
  ctx.lineWidth = 2.2;
  ctx.beginPath();
  ctx.arc(dotX, dotY, 5.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Update live readouts & drift badge
  const rawEl = document.getElementById('cal-live-raw');
  const trimEl = document.getElementById('cal-live-trimmed');
  const outEl = document.getElementById('cal-live-out');
  const badgeEl = document.getElementById('cal-drift-badge');
  if (rawEl) rawEl.textContent = (rawVal * 100).toFixed(1) + '%';
  if (trimEl) trimEl.textContent = (trimmedVal * 100).toFixed(1) + '%';
  if (outEl) outEl.textContent = (outVal * 100).toFixed(1) + '%';
  if (badgeEl) {
    badgeEl.classList.remove('ok', 'warn', 'active');
    if (Math.abs(outVal) < 0.001) {
      badgeEl.classList.add('ok');
      badgeEl.textContent = Math.abs(rawVal) > 0.015 ? '🛡️ DRIFT ANULADO' : '✅ ZERO DRIFT';
    } else if (Math.abs(rawVal) < 0.18) {
      badgeEl.classList.add('warn');
      badgeEl.textContent = '⚠️ DRIFT DETETADO';
    } else {
      badgeEl.classList.add('active');
      badgeEl.textContent = '🕹️ EM MOVIMENTO';
    }
  }
}

window.addEventListener('DOMContentLoaded', () => {
  syncAxisCalControlsUI();
  setTimeout(() => {
    drawCurveCanvas();
    drawAnalogScopes();
    renderAllAnalogBars();
  }, 250);
});

function minimizeToTray() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'minimize_to_tray' }));
  }
}


// ==============================================================================
// CUSTOMIZABLE SHIP AI VOICE PHRASES EDITOR (EDIT EVERY CALLOUT & MUTE TOGGLE)
// ==============================================================================
const VOICE_EVENT_LABELS = {
  APU_ON: 'APU START — Flight Ready',
  APU_OFF: 'APU OFF — Desligar Sistemas',
  EAC_ON: 'EAC ARM — Master Mode NAV',
  EAC_OFF: 'EAC OFF — Master Mode SCM',
  RDR_ALTM_ON: 'RDR ALTM NRM — Recolher Trem',
  RDR_ALTM_OFF: 'RDR ALTM DIS — Baixar Trem',
  FLAPS_DN: 'FLAPS DOWN — Modo VTOL',
  FLAPS_MID: 'FLAPS MID — Voo Normal',
  FLAPS_UP: 'FLAPS UP — Cruise Control',
  BOAT_FWD: 'BOAT FWD — Quantum Spool',
  BOAT_AFT: 'BOAT AFT — Modo Armas',
  BOAT_MID: 'BOAT MID — Neutro',
  SPDBRK_FWD: 'SPEEDBRAKE FWD — Cruise ON',
  SPDBRK_AFT: 'SPEEDBRAKE AFT — Space Brake',
  SPDBRK_MID: 'SPEEDBRAKE MID — Cruise OFF',
  PINKY_FWD: 'PINKY FWD — Faróis ON',
  PINKY_AFT: 'PINKY AFT — Luzes Cabine',
  PINKY_MID: 'PINKY MID — Faróis OFF',
  LDGHORN_PRESS: 'BTN 21 LDGH — Chamar ATC',
  AP_ENGAGE_PRESS: 'BTN 26 APENG — Chamar ATC',
  AP_PATH: 'AP PATH — Abrir Portas',
  AP_ALT: 'AP ALT — Trancar Portas',
  AP_MID: 'AP MID — Fechar Portas',
  SHIFT_MODIFIER_ON: 'S4 PINKY — Camada Shift',
  FUEL_L_ON: 'FUEL LEFT ON — Propulsores ON',
  FUEL_L_OFF: 'FUEL LEFT OFF — Propulsores OFF',
  FUEL_R_ON: 'FUEL RIGHT ON — Armas ON',
  FUEL_R_OFF: 'FUEL RIGHT OFF — Armas OFF',
  ENG_L_IGN: 'ENG L IGN — Limpar Visor',
  ENG_L_MOTOR: 'ENG L MOTOR — Motor Esq. OFF',
  ENG_L_NORM: 'ENG L NORM — Motor Esq. ON',
  ENG_R_IGN: 'ENG R IGN — Ejeção Emergência',
  ENG_R_MOTOR: 'ENG R MOTOR — Armas OFF',
  ENG_R_NORM: 'ENG R NORM — Armas ON',
  IDLE_L_OFF: 'IDLE CUTOFF ESQ — Corte Motor',
  IDLE_R_OFF: 'IDLE CUTOFF DIR — Corte Motor',
  IDLE_L_IDLE: 'IDLE READY ESQ — Motor Pronto',
  IDLE_R_IDLE: 'IDLE READY DIR — Motor Pronto',
  LTB_PRESS: 'LTB — Flight Ready / Autoland',
  CHINA_FWD_PRESS: 'CHINA FWD — Boost / Afterburner',
  CHINA_AFT_PRESS: 'CHINA AFT — Propulsão Invertida',
  MIC_UP_PRESS: 'MIC UP — Modo Scan',
  MIC_DOWN_PRESS: 'MIC DOWN — Modo Mineração',
  MIC_RIGHT_PRESS: 'MIC RIGHT — Câmara Exterior',
  SLEW_PUSH_PRESS: 'SLEW PUSH — Igualar Velocidade',
  TRIM_HAT_UP: 'TRIM UP — Energia Propulsores',
  TRIM_HAT_RIGHT: 'TRIM RIGHT — Energia Escudos',
  TRIM_HAT_LEFT: 'TRIM LEFT — Energia Armas',
  TRIM_HAT_DOWN: 'TRIM DOWN — Equilibrar Energia',
  STICK_BTN_2: 'S2 — Míssil Armado',
  STICK_BTN_5: 'S1 — Master Mode',
  STICK_BTN_11: 'DMS UP — Ping de Radar',
  STICK_BTN_15: 'CMS UP — Noise / Chaff',
  STICK_BTN_17: 'CMS DOWN — Decoy / Flare',
  STICK_BTN_19: 'CMS PUSH — Salva de Pânico',
  PROF_combat: 'PERFIL — Combate',
  PROF_mining: 'PERFIL — Mineração',
  PROF_cargo: 'PERFIL — Carga',
  PROF_ground: 'PERFIL — Terrestre'
};

function _cleanVoiceDesc(raw) {
  if (!raw) return '';
  let s = String(raw).replace(/\[.*?\]/g, '').trim();
  // Se tiver formato "SW 1 Cima (BTN 06): Flight Ready (Alt+R)", fala a ação depois de ':' em vez do nome do botão!
  const colonIdx = s.indexOf(':');
  if (colonIdx !== -1 && colonIdx < s.length - 2) {
    s = s.slice(colonIdx + 1).trim();
  }
  s = s.replace(/\([^)]*\)/g, '').trim();
  return s;
}

function getResolvedVoicePhrase(actionId) {
  const custom = (voiceSettings.custom_callouts || {})[actionId];
  if (custom !== undefined && custom !== null && String(custom).trim() !== '') {
    return String(custom).trim();
  }
  const m = (typeof cachedMatrixMappings === 'object' && cachedMatrixMappings) ? cachedMatrixMappings[actionId] : null;
  // Se o utilizador personalizou a descrição do botão no Editor de Teclas (sem o formato padrão "(BTN XX):"),
  // fala diretamente a nova descrição atribuída ao botão!
  if (m && m.desc && !/\(BTN\s+\d+\)/i.test(m.desc) && (actionId.startsWith('X56_') || actionId.startsWith('STICK_BTN_'))) {
    const cleaned = _cleanVoiceDesc(m.desc);
    if (cleaned) return cleaned;
  }
  const bank = VOICE_CALLOUTS[voiceSettings.lang] || VOICE_CALLOUTS.en;
  if (bank[actionId]) return bank[actionId];
  if (m && m.desc) return _cleanVoiceDesc(m.desc);
  return '';
}

function isVoiceEventMuted(actionId) {
  return Array.isArray(voiceSettings.muted_callouts) && voiceSettings.muted_callouts.includes(actionId);
}

function renderVoiceCalloutsEditor() {
  const cont = document.getElementById('voice-callouts-editor-list');
  if (!cont) return;
  const q = (document.getElementById('voice-callouts-search')?.value || '').trim().toLowerCase();
  const keySet = new Set();

  // Mostra primeiro os controlos do kit HOTAS ativo (ex.: Logitech G X56 Rhino ou Warthog)!
  const activeStickGroups = (typeof getActiveVisualGroups === 'function') ? getActiveVisualGroups('stick') : STICK_VISUAL_GROUPS;
  const activeThrGroups = (typeof getActiveVisualGroups === 'function') ? getActiveVisualGroups('throttle') : THROTTLE_VISUAL_GROUPS;
  if (Array.isArray(activeThrGroups)) {
    activeThrGroups.forEach(g => g.items.forEach(it => { if (!it.isAxis && it.actionId) keySet.add(it.actionId); }));
  }
  if (Array.isArray(activeStickGroups)) {
    activeStickGroups.forEach(g => g.items.forEach(it => { if (!it.isAxis && it.actionId) keySet.add(it.actionId); }));
  }

  // Adiciona eventos globais (Shift Layer, Perfis, Hats)
  ['SHIFT_MODIFIER_ON', 'PROF_combat', 'PROF_mining', 'PROF_cargo', 'PROF_ground'].forEach(k => keySet.add(k));

  // Quando não está em modo X56, inclui todos os switches Warthog; se pesquisar, inclui tudo
  if (activeHotasKit !== 'saitek_x56' || q) {
    Object.keys(VOICE_EVENT_LABELS).forEach(k => keySet.add(k));
    if (typeof cachedMatrixMappings === 'object' && cachedMatrixMappings) {
      Object.keys(cachedMatrixMappings).forEach(k => keySet.add(k));
    }
  }
  const keys = Array.from(keySet);

  const rows = [];
  for (const k of keys) {
    const m = (cachedMatrixMappings && cachedMatrixMappings[k]) || null;
    const label = VOICE_EVENT_LABELS[k] || (m && m.desc) || k;
    const phrase = getResolvedVoicePhrase(k);
    const muted = isVoiceEventMuted(k);
    const isCustom = Boolean((voiceSettings.custom_callouts || {})[k]);
    if (q && !label.toLowerCase().includes(q) && !k.toLowerCase().includes(q) && !phrase.toLowerCase().includes(q)) {
      continue;
    }
    const safePhrase = phrase.replace(/&/g, '&amp;').replace(/"/g, '&quot;');
    rows.push(`
      <div style="display:flex; align-items:center; gap:6px; padding:6px 8px; background:rgba(6,12,20,0.75); border:1px solid ${isCustom ? 'rgba(240,164,38,0.45)' : 'rgba(72,220,255,0.14)'}; opacity:${muted ? '0.45' : '1'};">
        <input type="checkbox" ${muted ? '' : 'checked'} onchange="toggleVoiceCalloutMute('${k}', !this.checked)" title="Ativar/Silenciar este aviso" style="accent-color:var(--sc-cyan); cursor:pointer;">
        <div style="flex:1; min-width:0; display:flex; flex-direction:column; gap:3px;">
          <div style="font-family:var(--font-mono); font-size:9.5px; color:${isCustom ? 'var(--mil-amber)' : 'var(--sc-cyan)'}; display:flex; justify-content:space-between;">
            <span>${label}</span>
            <span style="color:var(--text-dim);">${k}</span>
          </div>
          <input type="text" class="form-input" style="padding:3px 7px; font-size:11px; width:100%;" value="${safePhrase}" placeholder="Escreve a frase falada pela nave..." onchange="updateCustomVoiceCallout('${k}', this.value)">
        </div>
        <button class="btn-secondary" style="padding:4px 7px; font-size:11px; flex-shrink:0;" onclick="speakShipAI(getResolvedVoicePhrase('${k}'), true)" title="Ouvir esta frase">🔊</button>
      </div>
    `);
  }
  cont.innerHTML = rows.join('') || '<div style="font-size:11px; color:var(--text-dim); padding:8px;">Nenhum evento encontrado.</div>';
}

function updateCustomVoiceCallout(actionId, newText) {
  if (!voiceSettings.custom_callouts) voiceSettings.custom_callouts = {};
  const trimmed = (newText || '').trim();
  const defTxt = (VOICE_CALLOUTS[voiceSettings.lang] || VOICE_CALLOUTS.en)[actionId] || '';
  if (!trimmed || trimmed === defTxt) {
    delete voiceSettings.custom_callouts[actionId];
  } else {
    voiceSettings.custom_callouts[actionId] = trimmed;
  }
  persistVoiceSettingsNow();
  renderVoiceCalloutsEditor();
}

function toggleVoiceCalloutMute(actionId, isMuted) {
  if (!Array.isArray(voiceSettings.muted_callouts)) voiceSettings.muted_callouts = [];
  const set = new Set(voiceSettings.muted_callouts);
  if (isMuted) set.add(actionId); else set.delete(actionId);
  voiceSettings.muted_callouts = Array.from(set);
  persistVoiceSettingsNow();
  renderVoiceCalloutsEditor();
}

function resetAllVoiceCallouts() {
  if (!confirm('Restaurar todas as frases personalizadas do computador de bordo para o padrão?')) return;
  voiceSettings.custom_callouts = {};
  voiceSettings.muted_callouts = [];
  persistVoiceSettingsNow();
  renderVoiceCalloutsEditor();
  speakShipAI(voiceSettings.lang === 'pt' ? 'Frases padrão restauradas.' : 'Default voice bank restored.', true);
}

function persistVoiceSettingsNow() {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'save_voice_settings', voice_settings: voiceSettings }));
  }
}

// Override handlers to honor custom_callouts, muted_callouts, and macro.voice_text
function applyVoiceSettings(vs) {
  if (!vs) return;
  voiceSettings = {
    custom_callouts: {},
    muted_callouts: [],
    ...voiceSettings,
    ...vs
  };
  const chk = document.getElementById('chk-voice-enabled');
  const sel = document.getElementById('select-voice-lang');
  const vol = document.getElementById('slider-voice-volume');
  const rate = document.getElementById('slider-voice-rate');
  const pitch = document.getElementById('slider-voice-pitch');
  if (chk) chk.checked = !!voiceSettings.enabled;
  if (sel) sel.value = voiceSettings.lang || 'en';
  if (vol) { vol.value = Math.round((voiceSettings.volume ?? 0.85) * 100); document.getElementById('lbl-voice-vol').textContent = vol.value + '%'; }
  if (rate) { rate.value = Math.round((voiceSettings.rate ?? 1.05) * 100); document.getElementById('lbl-voice-rate').textContent = (rate.value / 100).toFixed(2) + 'x'; }
  if (pitch) { pitch.value = Math.round((voiceSettings.pitch ?? 0.85) * 100); document.getElementById('lbl-voice-pitch').textContent = (pitch.value / 100).toFixed(2); }
  renderVoiceCalloutsEditor();
}

function onVoiceSettingChanged() {
  voiceSettings = {
    ...voiceSettings,
    enabled: !!document.getElementById('chk-voice-enabled')?.checked,
    lang: document.getElementById('select-voice-lang')?.value || 'en',
    volume: (parseInt(document.getElementById('slider-voice-volume')?.value || '85', 10)) / 100,
    rate: (parseInt(document.getElementById('slider-voice-rate')?.value || '105', 10)) / 100,
    pitch: (parseInt(document.getElementById('slider-voice-pitch')?.value || '85', 10)) / 100
  };
  applyVoiceSettings(voiceSettings);
  persistVoiceSettingsNow();
}

function triggerShipVoiceForAction(actionId, desc) {
  if (!voiceSettings.enabled || !actionId) return;
  const cleanId = actionId.replace(/_LONG$/, '');
  if (isVoiceEventMuted(cleanId)) return;

  if (cleanId.startsWith('MACRO:')) {
    const mid = cleanId.slice(6);
    const mac = cachedMacros[mid];
    if (mac && mac.voice_text && mac.voice_text.trim()) {
      speakShipAI(mac.voice_text.trim());
      return;
    }
    const msg = voiceSettings.lang === 'pt'
      ? `A executar macro ${mac ? mac.name.split('(')[0] : ''}`
      : `Executing macro ${mac ? mac.name.split('(')[0] : ''}`;
    speakShipAI(msg);
    return;
  }

  const phrase = getResolvedVoicePhrase(cleanId);
  if (phrase) {
    speakShipAI(phrase);
    return;
  }

  const m = cachedMatrixMappings[cleanId];
  const fallbackDesc = (m && m.desc) || desc || '';
  if (fallbackDesc && !cleanId.startsWith('SPDBRK_RELEASE')) {
    const shortTxt = _cleanVoiceDesc(fallbackDesc);
    if (shortTxt) speakShipAI(shortTxt);
  }
}

function announceProfileVoice(profileId) {
  if (!voiceSettings.enabled) return;
  const key = 'PROF_' + profileId;
  if (isVoiceEventMuted(key)) return;
  const phrase = getResolvedVoicePhrase(key);
  if (phrase) speakShipAI(phrase);
}

function testShipVoice(actionId) {
  const phrase = getResolvedVoicePhrase(actionId) || 'Aegis combat computer online.';
  speakShipAI(phrase, true);
}

window.addEventListener('DOMContentLoaded', () => {
  renderVoiceCalloutsEditor();
});


// ==============================================================================
// LOGITECH G / SAITEK X56 RHINO RGB CONTROLLER UI (DIRECTOUTPUT)
// ==============================================================================
let x56RgbState = {
  status: 'waiting_device',
  dll_found: false,
  devices_count: 0,
  linked: true,
  stick_color: '#00D2FF',
  throttle_color: '#00D2FF',
  brightness: 80,
  profile_sync: false,
  message: 'A verificar driver Logitech DirectOutput...'
};
let lightingPanelManualOverride = false;
let lightingPanelLastKit = '';
let x56RgbSendTimer = null;

function switchLightingPanel(mode, isManual = false) {
  if (isManual) {
    lightingPanelManualOverride = true;
    initAudio();
    playCockpitSound('click');
  }
  const isX56 = (mode === 'x56');
  const pWarthog = document.getElementById('panel-warthog-leds');
  const pX56 = document.getElementById('panel-x56-rgb');
  const hdrWarthog = document.getElementById('warthog-backlight-ctrl');
  const hdrX56 = document.getElementById('x56-rgb-header-ctrl');
  const btnW = document.getElementById('btn-light-tab-warthog');
  const btnX = document.getElementById('btn-light-tab-x56');

  if (pWarthog) pWarthog.style.display = isX56 ? 'none' : 'block';
  if (pX56) pX56.style.display = isX56 ? 'flex' : 'none';
  if (hdrWarthog) hdrWarthog.style.display = isX56 ? 'none' : 'flex';
  if (hdrX56) hdrX56.style.display = isX56 ? 'flex' : 'none';
  if (btnW) btnW.classList.toggle('active', !isX56);
  if (btnX) btnX.classList.toggle('active', isX56);

  const container = document.getElementById('panel-lighting-container');
  if (!isX56 && container) {
    container.style.borderLeft = '';
  } else if (isX56) {
    renderX56RgbUI();
  }
}

function syncLightingPanelForKit(kitId, force = false) {
  if (force || kitId !== lightingPanelLastKit) {
    lightingPanelManualOverride = false;
    lightingPanelLastKit = kitId || '';
  }
  if (lightingPanelManualOverride) return;
  switchLightingPanel(kitId === 'saitek_x56' ? 'x56' : 'warthog', false);
}

function _paintRgbOrb(orbId, hex, brightness) {
  const el = document.getElementById(orbId);
  if (!el) return;
  const br = Math.max(0, Math.min(100, Number(brightness) || 0));
  if (br === 0 || (hex || '').toUpperCase() === '#000000') {
    el.style.background = '#101822';
    el.style.boxShadow = 'none';
    el.style.opacity = '0.6';
  } else {
    el.style.background = hex;
    const glowPx = Math.round(4 + (br / 100) * 14);
    el.style.boxShadow = `0 0 ${glowPx}px ${hex}`;
    el.style.opacity = String(0.35 + (br / 100) * 0.65);
  }
}

function renderX56RgbUI() {
  const st = x56RgbState;
  const thrHex = (st.throttle_color || '#00D2FF').toUpperCase();
  const stkHex = (st.stick_color || thrHex).toUpperCase();
  const br = Math.max(0, Math.min(100, parseInt(st.brightness ?? 80, 10)));
  const linked = !!st.linked;

  const pill = document.getElementById('x56-rgb-status-pill');
  if (pill) {
    if (st.status === 'ready') {
      pill.className = 'x56-rgb-pill ready';
      const bk = st.backend || 'USB HID';
      pill.textContent = `● ${bk} (${st.devices_count || 1})`;
    } else if (st.status === 'no_driver') {
      pill.className = 'x56-rgb-pill nodriver';
      pill.textContent = '● DRIVER X56 OFF';
    } else {
      pill.className = 'x56-rgb-pill waiting';
      pill.textContent = '● AGUARDANDO X56';
    }
  }

  const msgEl = document.getElementById('x56-rgb-status-msg');
  if (msgEl) {
    const ver = st.dll_version ? ` [v${st.dll_version}]` : '';
    msgEl.textContent = (st.message || '') + ver;
    msgEl.style.color = st.status === 'ready'
      ? 'var(--mil-green)'
      : (st.status === 'no_driver' ? 'var(--mil-amber)' : 'var(--text-dim)');
  }

  const uniWrap = document.getElementById('x56-rgb-unified-wrap');
  const splWrap = document.getElementById('x56-rgb-split-wrap');
  if (uniWrap) uniWrap.style.display = linked ? 'flex' : 'none';
  if (splWrap) splWrap.style.display = linked ? 'none' : 'flex';

  const inpUni = document.getElementById('x56-rgb-color-unified');
  const hexUni = document.getElementById('x56-rgb-hex-unified');
  const inpStk = document.getElementById('x56-rgb-color-stick');
  const hexStk = document.getElementById('x56-rgb-hex-stick');
  const inpThr = document.getElementById('x56-rgb-color-throttle');
  const hexThr = document.getElementById('x56-rgb-hex-throttle');

  if (inpUni && inpUni.value.toUpperCase() !== thrHex) inpUni.value = thrHex;
  if (hexUni) hexUni.textContent = thrHex;
  if (inpStk && inpStk.value.toUpperCase() !== stkHex) inpStk.value = stkHex;
  if (hexStk) hexStk.textContent = stkHex;
  if (inpThr && inpThr.value.toUpperCase() !== thrHex) inpThr.value = thrHex;
  if (hexThr) hexThr.textContent = thrHex;

  _paintRgbOrb('x56-rgb-orb-unified', thrHex, br);
  _paintRgbOrb('x56-rgb-orb-stick', stkHex, br);
  _paintRgbOrb('x56-rgb-orb-throttle', thrHex, br);

  const slBr = document.getElementById('x56-rgb-brightness');
  const lblBr = document.getElementById('x56-rgb-brightness-val');
  if (slBr && Number(slBr.value) !== br) slBr.value = br;
  if (lblBr) lblBr.textContent = br + '%';

  const chkLink = document.getElementById('x56-rgb-linked');
  const chkSync = document.getElementById('x56-rgb-profile-sync');
  if (chkLink) chkLink.checked = linked;
  if (chkSync) chkSync.checked = !!st.profile_sync;

  const selEff = document.getElementById('x56-rgb-effect');
  const slSpd = document.getElementById('x56-rgb-speed');
  const lblSpd = document.getElementById('x56-rgb-speed-val');
  if (selEff && st.effect) selEff.value = st.effect;
  if (slSpd && st.effect_speed !== undefined) slSpd.value = st.effect_speed;
  if (lblSpd && st.effect_speed !== undefined) lblSpd.textContent = String(st.effect_speed);

  // Destaca a borda esquerda e orb com a cor viva (incluindo frames de animações + overrides de ação!)
  const tempBadge = document.getElementById('x56-rgb-temp-badge');
  const activeTemp = (st.active_temp_color || '').trim().toUpperCase();
  const activeTempEff = (st.active_temp_effect || '').trim();
  const activeTempKind = (st.active_temp_kind || '').trim();
  const effShortNames = {
    solid: 'FIXO',
    breathing: '🫁 RESPIRAR',
    quantum_starlight: '🌌 QUANTUM',
    missile_lock: '🚀 MÍSSIL',
    afterburner: '🔥 CHAMA',
    radar_scan: '📡 RADAR',
    strobe: '⚡ STROBE',
    police_alert: '🚨 ALERTA',
    rainbow_nebula: '🌈 NEBULOSA'
  };
  if (tempBadge) {
    if (activeTemp || (activeTempEff && activeTempEff !== 'solid')) {
      const liveCol = (st.live_preview_color || activeTemp || '#00D2FF').toUpperCase();
      tempBadge.classList.remove('hidden');
      const kindTag = activeTempKind === 'toggle' ? ' ✕' : '';
      tempBadge.textContent = `${effShortNames[activeTempEff] || activeTemp}${kindTag}`;
      tempBadge.style.background = liveCol;
      tempBadge.style.boxShadow = `0 0 10px ${liveCol}`;
    } else {
      tempBadge.classList.add('hidden');
    }
  }
  const liveAccent = (st.live_preview_color || activeTemp || thrHex).toUpperCase();
  if (st.effect && st.effect !== 'solid') {
    _paintRgbOrb('x56-rgb-orb-unified', liveAccent, br);
  }
  const container = document.getElementById('panel-lighting-container');
  const pX56 = document.getElementById('panel-x56-rgb');
  if (container && pX56 && pX56.style.display !== 'none') {
    container.style.borderLeft = ((br > 0 || activeTemp) && liveAccent !== '#000000')
      ? `3px solid ${liveAccent}`
      : '3px solid rgba(112, 198, 226, 0.25)';
  }
}

function applyX56RgbStatus(data) {
  if (!data) return;
  x56RgbState = { ...x56RgbState, ...data };
  renderX56RgbUI();
  // Se o X56 DirectOutput estiver fisicamente ligado e o utilizador não mudou manualmente, abre logo o painel RGB
  if (data.status === 'ready' && !lightingPanelManualOverride) {
    switchLightingPanel('x56', false);
  }
}

function _sendX56RgbUpdate(payload, immediate = false) {
  const dispatch = () => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'set_x56_rgb', ...payload }));
    }
  };
  if (x56RgbSendTimer) {
    clearTimeout(x56RgbSendTimer);
    x56RgbSendTimer = null;
  }
  if (immediate) {
    dispatch();
  } else {
    x56RgbSendTimer = setTimeout(dispatch, 70);
  }
}

function onX56RgbColorInput(target, hexVal) {
  const norm = String(hexVal || '#00D2FF').toUpperCase();
  if (target === 'unified') {
    x56RgbState.throttle_color = norm;
    x56RgbState.stick_color = norm;
    if (x56RgbState.brightness === 0 && norm !== '#000000') x56RgbState.brightness = 80;
    renderX56RgbUI();
    _sendX56RgbUpdate({ color: norm, brightness: x56RgbState.brightness }, false);
  } else if (target === 'stick') {
    x56RgbState.stick_color = norm;
    if (x56RgbState.brightness === 0 && norm !== '#000000') x56RgbState.brightness = 80;
    renderX56RgbUI();
    _sendX56RgbUpdate({ stick_color: norm, brightness: x56RgbState.brightness }, false);
  } else {
    x56RgbState.throttle_color = norm;
    if (x56RgbState.brightness === 0 && norm !== '#000000') x56RgbState.brightness = 80;
    renderX56RgbUI();
    _sendX56RgbUpdate({ throttle_color: norm, brightness: x56RgbState.brightness }, false);
  }
}

function onX56RgbBrightnessInput(val) {
  const br = Math.max(0, Math.min(100, parseInt(val || '0', 10)));
  x56RgbState.brightness = br;
  renderX56RgbUI();
  _sendX56RgbUpdate({ brightness: br }, false);
}

function toggleX56RgbLinked(checked) {
  initAudio();
  playCockpitSound('click');
  x56RgbState.linked = !!checked;
  if (x56RgbState.linked) {
    x56RgbState.stick_color = x56RgbState.throttle_color;
  }
  renderX56RgbUI();
  _sendX56RgbUpdate({
    linked: x56RgbState.linked,
    stick_color: x56RgbState.stick_color,
    throttle_color: x56RgbState.throttle_color
  }, true);
}

function toggleX56RgbProfileSync(checked) {
  initAudio();
  playCockpitSound('chirp');
  x56RgbState.profile_sync = !!checked;
  renderX56RgbUI();
  _sendX56RgbUpdate({
    profile_sync: x56RgbState.profile_sync,
    log_event: true,
    preset_label: checked ? 'Auto-Sync por Perfil ATIVO' : 'Auto-Sync por Perfil DESATIVADO'
  }, true);
}

function applyX56RgbPreset(hex, forcedBrightness, label) {
  initAudio();
  playCockpitSound('chirp');
  const norm = String(hex || '#00D2FF').toUpperCase();
  const nextBr = (forcedBrightness !== null && forcedBrightness !== undefined)
    ? forcedBrightness
    : (x56RgbState.brightness > 0 ? x56RgbState.brightness : 80);

  x56RgbState.throttle_color = norm;
  x56RgbState.stick_color = norm;
  x56RgbState.brightness = nextBr;
  x56RgbState.effect = 'solid';
  renderX56RgbUI();

  _sendX56RgbUpdate({
    color: norm,
    brightness: nextBr,
    effect: 'solid',
    log_event: true,
    preset_label: label || norm
  }, true);
}

function onX56RgbEffectChange(effectVal) {
  initAudio();
  playCockpitSound('chirp');
  x56RgbState.effect = effectVal || 'solid';
  if (x56RgbState.brightness === 0 && x56RgbState.effect !== 'solid') x56RgbState.brightness = 80;
  renderX56RgbUI();
  _sendX56RgbUpdate({
    effect: x56RgbState.effect,
    brightness: x56RgbState.brightness,
    log_event: true,
    preset_label: `Modo ${x56RgbState.effect}`
  }, true);
}

function onX56RgbSpeedInput(val) {
  const spd = Math.max(1, Math.min(10, parseInt(val || '5', 10)));
  x56RgbState.effect_speed = spd;
  const lbl = document.getElementById('x56-rgb-speed-val');
  if (lbl) lbl.textContent = String(spd);
  _sendX56RgbUpdate({ effect_speed: spd }, false);
}

function applyX56RgbEffectPreset(effect, hex, label) {
  initAudio();
  playCockpitSound('chirp');
  const norm = String(hex || '#00D2FF').toUpperCase();
  const nextBr = x56RgbState.brightness > 0 ? x56RgbState.brightness : 85;
  x56RgbState.effect = effect || 'solid';
  x56RgbState.throttle_color = norm;
  x56RgbState.stick_color = norm;
  x56RgbState.brightness = nextBr;
  renderX56RgbUI();
  _sendX56RgbUpdate({
    color: norm,
    effect: x56RgbState.effect,
    brightness: nextBr,
    log_event: true,
    preset_label: label || effect
  }, true);
}

function clearX56RgbTemp() {
  initAudio();
  playCockpitSound('click');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'clear_x56_rgb_temp' }));
  }
}

function rescanX56Rgb() {
  initAudio();
  playCockpitSound('chirp');
  const msgEl = document.getElementById('x56-rgb-status-msg');
  if (msgEl) msgEl.textContent = '⏳ A procurar DirectOutput.dll e módulos Logitech X56...';
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'rescan_x56_rgb' }));
  }
}


// ==============================================================================
// v6.0 MODES MANAGER (MODO ÚNICO + MODOS PERSONALIZADOS CRIADOS À PARTE),
// INPUT GUARD (SÓ SC / LIVRE / SIMULAÇÃO) & BACKUP XML/JSON
// ==============================================================================
let singleModeEnabled = true;
let cachedModesSummary = [
  { id: 'combat', name: '⚔️ Combate / Dogfight', icon: '⚔️', is_custom: false, is_active: true },
  { id: 'mining', name: '⛏️ Mineração & Salvage', icon: '⛏️', is_custom: false, is_active: false },
  { id: 'cargo', name: '📦 Carga & Transporte', icon: '📦', is_custom: false, is_active: false },
  { id: 'ground', name: '🚜 Veículos Terrestres', icon: '🚜', is_custom: false, is_active: false }
];
let currentInputSendMode = 'sc_only';

function syncSingleModeUI() {
  const chkSide = document.getElementById('chk-single-mode');
  const chkMod = document.getElementById('modal-chk-single-mode');
  const sub = document.getElementById('single-mode-sub');
  const list = document.getElementById('sidebar-modes-list');
  const titleEl = document.getElementById('active-prof-title');

  if (chkSide) chkSide.checked = !!singleModeEnabled;
  if (chkMod) chkMod.checked = !!singleModeEnabled;
  if (sub) sub.textContent = singleModeEnabled ? 'Teclas iguais p/ tudo' : 'Multi-Modos ativo';
  if (list) list.classList.toggle('single-mode-locked', !!singleModeEnabled);
  if (titleEl) {
    if (singleModeEnabled) {
      titleEl.textContent = '🔒 Modo Único (Teclas Iguais)';
    } else {
      const cur = cachedModesSummary.find(p => p.id === currentProfile) || CLIENT_PROFILES[currentProfile];
      titleEl.textContent = cur ? cur.name : currentProfile;
    }
  }
}

function toggleSingleMode(enabled) {
  initAudio();
  playCockpitSound('chirp');
  singleModeEnabled = !!enabled;
  syncSingleModeUI();
  renderVisualMapping();
  renderMatrixRows();
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_single_mode', enabled: singleModeEnabled }));
  }
}

function applyModesState(data) {
  if (!data) return;
  if (data.single_mode_enabled !== undefined) {
    singleModeEnabled = !!data.single_mode_enabled;
  }
  if (Array.isArray(data.profiles) && data.profiles.length > 0) {
    cachedModesSummary = data.profiles;
    for (const p of cachedModesSummary) {
      if (!CLIENT_PROFILES[p.id]) {
        CLIENT_PROFILES[p.id] = {
          id: p.id,
          name: p.name,
          description: p.description || p.name,
          icon: p.icon || '🎛️',
          borderColor: p.rgb_color || '#00d2ff',
          afterburner_auto_boost: false,
          split_throttle_mode: p.split_throttle_mode || 'speed_limiter',
          slider_label: 'LIMITADOR VELOC. (Slider 1):',
          curve_type: p.curve_type || 'expo',
          curve_exponent: p.curve_exponent || 1.8,
          highlights: p.highlights || p.description || '',
          ui_cards: {},
          mappings: { ...BASE_MAPPINGS_JS }
        };
      }
    }
  }
  if (data.active_profile) {
    currentProfile = data.active_profile;
  }
  renderSidebarModes();
  renderModesManagerList();
  populateModeActionSelect();
  syncSingleModeUI();
}

function renderSidebarModes() {
  const cont = document.getElementById('sidebar-modes-list');
  if (!cont) return;
  cont.innerHTML = cachedModesSummary.map(p => {
    const shortName = String(p.name || p.id).replace(/^[^\wÀ-ÿ]+\s*/, '').split('/')[0].trim();
    const label = `${p.icon || '🎛️'} ${shortName}`;
    const isAct = p.id === currentProfile;
    return `<button id="prof-${p.id}" class="prof-pill ${isAct ? 'active' : ''}" onclick="onSidebarModeClick('${p.id}')" title="${p.name}">${label}</button>`;
  }).join('');
  cont.classList.toggle('single-mode-locked', !!singleModeEnabled);
}

function onSidebarModeClick(profileId) {
  if (singleModeEnabled) {
    if (!confirm('O Modo Único está ativo (teclas iguais para tudo). Desejas desativar o Modo Único para trocar para este modo?')) {
      return;
    }
    toggleSingleMode(false);
  }
  selectProfile(profileId);
}

function populateModeActionSelect() {
  const sel = document.getElementById('modal-select-mode-action');
  if (!sel) return;
  const curVal = sel.value;
  let html = '<option value="">— Não mudar de modo —</option>';
  html += '<option value="cycle">🔄 Ciclar Próximo Modo</option>';
  for (const p of cachedModesSummary) {
    html += `<option value="${p.id}">${p.icon || '🎛️'} Ativar Modo: ${p.name}</option>`;
  }
  sel.innerHTML = html;
  sel.value = curVal;
}

function openModesManagerModal() {
  initAudio();
  playCockpitSound('chirp');
  renderModesManagerList();
  syncSingleModeUI();
  const modal = document.getElementById('modes-manager-modal');
  if (modal) modal.classList.add('active');
}

function closeModesManagerModal() {
  const modal = document.getElementById('modes-manager-modal');
  if (modal) modal.classList.remove('active');
}

function renderModesManagerList() {
  const list = document.getElementById('modes-manager-list');
  const cloneSel = document.getElementById('new-mode-clone');
  if (cloneSel) {
    const prev = cloneSel.value;
    cloneSel.innerHTML = cachedModesSummary.map(p => `<option value="${p.id}">Clonar teclas de: ${p.name}</option>`).join('');
    if (prev && cachedModesSummary.some(p => p.id === prev)) cloneSel.value = prev;
  }
  if (!list) return;
  list.innerHTML = cachedModesSummary.map(p => {
    const isAct = p.id === currentProfile;
    const delBtn = p.is_custom
      ? `<button type="button" class="btn-secondary" style="padding:2px 7px; font-size:10.5px; color:var(--mil-red);" onclick="deleteCustomMode('${p.id}')" title="Eliminar modo personalizado">🗑️</button>`
      : `<span style="font-family:var(--font-mono); font-size:9px; color:var(--text-dim);">BASE</span>`;
    return `
      <div style="display:flex; align-items:center; justify-content:space-between; gap:8px; padding:7px 10px; background:rgba(6,12,20,0.75); border:1px solid ${isAct ? 'rgba(72,220,255,0.55)' : 'rgba(72,220,255,0.16)'};">
        <div style="display:flex; align-items:center; gap:8px; min-width:0;">
          <span style="font-size:16px;">${p.icon || '🎛️'}</span>
          <div style="min-width:0;">
            <div style="font-weight:700; font-size:12px; color:#fff;">${p.name} ${isAct ? '<span style="color:var(--mil-green); font-size:10px;">● ATIVO</span>' : ''}</div>
            <div style="font-family:var(--font-mono); font-size:9.5px; color:var(--text-dim);">ID: ${p.id}</div>
          </div>
        </div>
        <div style="display:flex; align-items:center; gap:6px; flex-shrink:0;">
          <button type="button" class="btn-secondary" style="padding:2px 8px; font-size:10.5px;" onclick="onSidebarModeClick('${p.id}'); closeModesManagerModal();">Ativar</button>
          ${delBtn}
        </div>
      </div>`;
  }).join('');
}

function createCustomModeFromModal() {
  initAudio();
  const nameEl = document.getElementById('new-mode-name');
  const iconEl = document.getElementById('new-mode-icon');
  const rgbEl = document.getElementById('new-mode-rgb');
  const cloneEl = document.getElementById('new-mode-clone');
  const name = (nameEl?.value || '').trim();
  if (!name) {
    alert('Escreve um nome para o novo modo (ex.: Salvage, FPS, Corrida).');
    return;
  }
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({
      type: 'create_mode',
      name,
      icon: (iconEl?.value || '🚀').trim() || '🚀',
      rgb_color: rgbEl?.value || '#00D2FF',
      clone_from: cloneEl?.value || 'combat',
      activate: false
    }));
  }
  if (nameEl) nameEl.value = '';
}

function deleteCustomMode(modeId) {
  if (!confirm(`Eliminar permanentemente o modo "${modeId}"?`)) return;
  initAudio();
  playCockpitSound('click');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'delete_mode', mode_id: modeId }));
  }
}

// ---------------- INPUT SEND GUARD (SC ONLY / ANYWHERE / SIMULATE) ----------------
function setInputSendMode(mode) {
  initAudio();
  playCockpitSound('chirp');
  currentInputSendMode = mode;
  applyInputModeStatus({ input_send_mode: mode });
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_input_send_mode', mode }));
  }
}

function setButtonDebounceMs(ms) {
  initAudio();
  playCockpitSound('click');
  const val = Math.max(0, Math.min(200, parseInt(ms, 10) || 0));
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_debounce_ms', debounce_ms: val }));
  }
}

function applyInputModeStatus(st) {
  if (!st) return;
  const mode = st.input_send_mode || currentInputSendMode || 'sc_only';
  currentInputSendMode = mode;

  ['sc_only', 'anywhere', 'simulate'].forEach(m => {
    const b = document.getElementById(`btn-guard-${m}`);
    if (b) {
      b.className = 'guard-pill' + (m === mode ? ` active ${m}` : '');
    }
  });

  const pill = document.getElementById('input-guard-pill');
  if (pill) {
    const fg = st.foreground_app || '';
    if (mode === 'simulate') {
      pill.className = 'mil-stamp guard-status-badge simulate';
      pill.textContent = '🧪 SIMULAÇÃO (OFF)';
      pill.title = 'Modo teste seguro: nenhuma tecla real é enviada ao Windows';
    } else if (mode === 'anywhere') {
      pill.className = 'mil-stamp guard-status-badge armed';
      pill.textContent = fg ? `📝 LIVRE (${fg})` : '📝 LIVRE (NOTEPAD)';
      pill.title = `Envia teclas para qualquer janela ativa (${fg || 'todas'})`;
    } else {
      if (st.sc_focused) {
        pill.className = 'mil-stamp guard-status-badge armed';
        pill.textContent = '🟢 SC FOCADO';
        pill.title = 'StarCitizen.exe em primeiro plano — teclas armadas!';
      } else {
        pill.className = 'mil-stamp guard-status-badge blocked';
        pill.textContent = fg ? `🛡️ PAUSADO (${fg})` : '🛡️ FORA DO SC';
        pill.title = `Teclas bloqueadas fora do Star Citizen (janela ativa: ${fg || 'desconhecida'}). Muda para "Livre" para testar no Notepad.`;
      }
    }
  }
}

// ---------------- XML BACKUP EXPORT / IMPORT (XML ONLY) ----------------
function exportBackup() {
  initAudio();
  playCockpitSound('chirp');
  const url = '/api/backup/export?fmt=xml';
  const a = document.createElement('a');
  a.href = url;
  a.download = '';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  appendLog(new Date().toTimeString().slice(0, 8), 'A exportar backup completo (XML)...', '📤 XML');
}

function triggerImportBackup() {
  initAudio();
  const inp = document.getElementById('backup-file-input');
  if (inp) {
    inp.value = '';
    inp.click();
  }
}

function handleBackupFileSelected(inputEl) {
  const file = inputEl?.files?.[0];
  if (!file) return;
  if (!String(file.name || '').toLowerCase().endsWith('.xml')) {
    alert('⚠️ Apenas ficheiros XML (.xml) são suportados para importação.');
    inputEl.value = '';
    return;
  }
  const reader = new FileReader();
  reader.onload = async () => {
    const content = String(reader.result || '');
    if (!content.trim() || !content.trim().startsWith('<')) {
      alert('⚠️ Ficheiro XML inválido ou vazio. Seleciona um ficheiro .xml válido.');
      return;
    }
    const isScXml = /<\s*(ActionMaps|ActionProfiles)\b/i.test(content);
    const confirmMsg = isScXml
      ? `Importar perfil XML do Star Citizen "${file.name}"?\nOs botões, hats e curvas de eixos do XML serão mapeados para o teu HOTAS (preservando as tuas Macros, RGB X56, Voz e Modos).`
      : `Importar backup XML "${file.name}"?\nTodas as teclas, macros, modos, RGB e voz serão restaurados.`;
    if (!confirm(confirmMsg)) {
      return;
    }
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'import_backup', content }));
    } else {
      try {
        const resp = await fetch('/api/backup/import', { method: 'POST', body: content });
        const json = await resp.json();
        onBackupImported(json);
      } catch (e) {
        alert('Erro ao importar XML: ' + e);
      }
    }
  };
  reader.readAsText(file, 'utf-8');
}

function onBackupImported(res) {
  if (!res) return;
  playCockpitSound(res.ok ? 'chirp' : 'alert');
  alert((res.ok ? '✅ ' : '⚠️ ') + (res.message || 'Backup processado.'));
}

window.addEventListener('DOMContentLoaded', () => {
  const mModal = document.getElementById('modes-manager-modal');
  if (mModal) {
    mModal.addEventListener('click', (e) => {
      if (e.target === mModal) closeModesManagerModal();
    });
  }
  renderSidebarModes();
  syncSingleModeUI();
  updateMacroLoopControlsUI();
  toggleMacroRgbInputs();
});


// ==============================================================================
// v6.1 INTERACTIVE AUTO-UPDATE CONFIRMATION PROMPT (PERGUNTA SEMPRE ANTES!)
// ==============================================================================
let latestServerUpdateData = null;
let dismissedUpdateCommitSha = '';
let isUpdateDownloading = false;

function applyUpdateStatus(data) {
  if (!data) return;
  latestServerUpdateData = data;
  latestUpdateDownloadUrl = data.download_url || '';

  const topBtn = document.getElementById('btn-check-update-top');
  if (topBtn) {
    topBtn.disabled = false;
    if (data.update_available) {
      topBtn.classList.add('has-update');
      topBtn.textContent = '⬆️ Atualizar!';
      topBtn.title = `Nova atualização disponível (${data.latest_version || ''}): ${data.changelog || ''}`;
    } else {
      topBtn.classList.remove('has-update');
      topBtn.textContent = '🔄 Update';
      topBtn.title = data.message || 'Verificar atualizações no GitHub';
    }
  }

  // Se o servidor detetou atualização nova, abre automaticamente o aviso de confirmação para o utilizador!
  const shaKey = String(data.remote_blob_sha || data.commit_sha || data.latest_version || '');
  if (data.update_available && data.prompt_user && !isUpdateDownloading) {
    if (data.manual_check || shaKey !== dismissedUpdateCommitSha) {
      openUpdatePromptModal(data);
    }
  } else if (data.manual_check && !data.update_available) {
    playCockpitSound('chirp');
    appendLog(new Date().toTimeString().slice(0, 8), data.message || 'Já estás na versão mais recente!', '✅ ATUALIZADO');
  }
}

function onTopbarUpdateClick() {
  initAudio();
  playCockpitSound('chirp');
  if (latestServerUpdateData && latestServerUpdateData.update_available) {
    openUpdatePromptModal(latestServerUpdateData);
    return;
  }
  const topBtn = document.getElementById('btn-check-update-top');
  if (topBtn) {
    topBtn.disabled = true;
    topBtn.textContent = '⏳ A ver...';
  }
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'check_updates' }));
  }
}

function openUpdatePromptModal(data) {
  const info = data || latestServerUpdateData;
  if (!info) return;
  const curEl = document.getElementById('upd-modal-current');
  const latEl = document.getElementById('upd-modal-latest');
  const logEl = document.getElementById('upd-modal-changelog');
  const stEl = document.getElementById('upd-modal-status');
  const btnGo = document.getElementById('btn-confirm-update-now');
  const btnDis = document.getElementById('btn-dismiss-update');

  if (curEl) curEl.textContent = 'v' + String(info.current_version || '6.6.2').replace(/^v/i, '');
  if (latEl) latEl.textContent = info.latest_version || 'Nova Versão';
  if (logEl) logEl.textContent = info.changelog || info.message || 'Nova compilação pronta no GitHub.';
  if (stEl) {
    stEl.textContent = '💾 Ao clicar em Atualizar Agora, o programa antigo será fechado primeiro e só depois a nova versão será descarregada e aberta (configs preservadas).';
    stEl.style.color = 'var(--text-secondary)';
  }
  if (btnGo) {
    btnGo.disabled = false;
    btnGo.textContent = '⬇️ Fechar Antigo & Atualizar Agora';
  }
  if (btnDis) btnDis.disabled = false;

  const modal = document.getElementById('update-prompt-modal');
  if (modal) modal.classList.add('active');
  playCockpitSound('chirp');
}

function dismissUpdatePrompt() {
  if (isUpdateDownloading) return;
  if (latestServerUpdateData) {
    dismissedUpdateCommitSha = String(
      latestServerUpdateData.remote_blob_sha || latestServerUpdateData.commit_sha || latestServerUpdateData.latest_version || ''
    );
  }
  const modal = document.getElementById('update-prompt-modal');
  if (modal) modal.classList.remove('active');
}

function confirmApplyUpdateNow() {
  if (!latestServerUpdateData || isUpdateDownloading) return;
  initAudio();
  playCockpitSound('chirp');
  isUpdateDownloading = true;

  const btnGo = document.getElementById('btn-confirm-update-now');
  const btnDis = document.getElementById('btn-dismiss-update');
  const stEl = document.getElementById('upd-modal-status');
  if (btnGo) { btnGo.disabled = true; btnGo.textContent = '🔴 A fechar antigo...'; }
  if (btnDis) btnDis.disabled = true;
  if (stEl) {
    stEl.textContent = '🔴 A criar backup ZIP e a fechar o programa antigo... O download e instalação começam assim que encerrar!';
    stEl.style.color = 'var(--mil-amber)';
  }

  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({
      type: 'apply_update',
      download_url: latestServerUpdateData.download_url || '',
      remote_blob_sha: latestServerUpdateData.remote_blob_sha || ''
    }));
  }
}

function onUpdateApplying(data) {
  isUpdateDownloading = true;
  const stEl = document.getElementById('upd-modal-status');
  if (stEl) {
    stEl.textContent = data?.message || '🔴 A fechar o programa antigo antes de iniciar a atualização...';
    stEl.style.color = 'var(--mil-amber)';
  }
}

function onUpdateApplied(data) {
  isUpdateDownloading = false;
  const stEl = document.getElementById('upd-modal-status');
  const btnGo = document.getElementById('btn-confirm-update-now');
  const btnDis = document.getElementById('btn-dismiss-update');

  if (stEl) {
    stEl.textContent = (data?.ok ? '✅ ' : '⚠️ ') + (data?.message || 'Processo de atualização concluído.');
    stEl.style.color = data?.ok ? 'var(--mil-green)' : 'var(--mil-red)';
  }
  if (data?.ok) {
    if (btnGo) { btnGo.disabled = true; btnGo.textContent = '🔴 A fechar & atualizar...'; }
    playCockpitSound('chirp');
    if (data?.restarting) {
      window._waitingForUpdateRestart = true;
      window._updateRestartSawDisconnect = false;
      // Fecha a janela PWA antiga (se aberta como --app); em separador normal, recarrega quando a nova versão abrir
      if (data?.closing_for_update) {
        setTimeout(() => { try { window.close(); } catch (_e) {} }, 450);
      }
      const pollStartedAt = Date.now();
      const pollNewServer = async () => {
        if (!window._waitingForUpdateRestart) return;
        try {
          const r = await fetch('/api/version?t=' + Date.now(), { cache: 'no-store' });
          if (r.ok && window._updateRestartSawDisconnect) {
            window.location.reload();
            return;
          }
        } catch (_e) {
          window._updateRestartSawDisconnect = true;
        }
        if (Date.now() - pollStartedAt < 60000) {
          setTimeout(pollNewServer, 1500);
        }
      };
      setTimeout(pollNewServer, 3000);
    }
  } else {
    if (btnGo) { btnGo.disabled = false; btnGo.textContent = '⬇️ Tentar Novamente'; }
    if (btnDis) btnDis.disabled = false;
    playCockpitSound('alert');
  }
}

window.addEventListener('DOMContentLoaded', () => {
  const uModal = document.getElementById('update-prompt-modal');
  if (uModal) {
    uModal.addEventListener('click', (e) => {
      if (e.target === uModal) dismissUpdatePrompt();
    });
  }
  syncScConsoleCmdHint();
});


// ==============================================================================
// v6.2 COMPLETE MAPPED-KEYS PDF GENERATOR (100% DE TODAS AS TECLAS MAPEADAS!)
// ==============================================================================
function _pdfEscapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function _pdfFormatBindingCell(m) {
  if (!m) return { hasAny: false, mainHtml: '<span class="pdf-code dim">Nativo SC</span>', extraHtml: '—' };
  const key = String(m.key || '').trim();
  const mods = Array.isArray(m.modifiers) ? m.modifiers.filter(Boolean) : [];
  const macroId = String(m.macro_id || '').trim();
  const modeAction = String(m.mode_action || '').trim();
  const longKey = String(m.long_key || '').trim();
  const longMods = Array.isArray(m.long_modifiers) ? m.long_modifiers.filter(Boolean) : [];
  const longMacroId = String(m.long_macro_id || '').trim();
  const rgbColor = String(m.rgb_color || '').trim();
  const rgbEffect = String(m.rgb_effect || 'solid').trim();
  const rgbMode = String(m.rgb_mode || 'timed').trim();
  const pressMode = String(m.press_mode || 'auto').trim().toLowerCase();
  const holdMs = parseInt(m.hold_ms || 60, 10) || 60;

  const mainParts = [];
  if (modeAction) {
    const modeLbl = modeAction === 'cycle' ? '🔄 Ciclar Modo' : `🎛️ Modo: ${modeAction}`;
    mainParts.push(`<span class="pdf-code mode">${_pdfEscapeHtml(modeLbl)}</span>`);
  }
  if (macroId) {
    const mac = cachedMacros?.[macroId];
    const macName = mac ? `${mac.icon || '⚡'} ${mac.name}` : macroId;
    const loopTag = mac && mac.loop_mode && mac.loop_mode !== 'once' ? ` [LOOP:${mac.loop_mode}]` : '';
    mainParts.push(`<span class="pdf-code macro">${_pdfEscapeHtml(macName + loopTag)}</span>`);
  }
  if (key) {
    const combo = mods.length ? `${mods.join(' + ')} + ${key}` : key;
    const modeTag = pressMode === 'hold'
      ? ' [HOLD]'
      : (pressMode === 'pulse' ? ` [PULSO ${holdMs}ms]` : (!longKey && !longMacroId && holdMs <= 100 ? ' [HOLD]' : ` [${holdMs}ms]`));
    mainParts.push(`<span class="pdf-code">${_pdfEscapeHtml(combo + modeTag)}</span>`);
  }

  const extraParts = [];
  if (longMacroId) {
    const lmac = cachedMacros?.[longMacroId];
    extraParts.push(`<span class="pdf-code macro">HOLD ${m.long_threshold_ms || 450}ms: ${_pdfEscapeHtml(lmac ? lmac.name : longMacroId)}</span>`);
  } else if (longKey) {
    const lcombo = longMods.length ? `${longMods.join(' + ')} + ${longKey}` : longKey;
    extraParts.push(`<span class="pdf-code amber">HOLD ${m.long_threshold_ms || 450}ms: ${_pdfEscapeHtml(lcombo)}</span>`);
  }
  if (rgbColor || (rgbEffect && rgbEffect !== 'solid')) {
    const sw = rgbColor ? `<span class="pdf-rgb-swatch" style="background:${_pdfEscapeHtml(rgbColor)};"></span>` : '';
    const rgbLabel = `${rgbColor || ''}${rgbEffect && rgbEffect !== 'solid' ? ' ' + rgbEffect : ''} (${rgbMode})`;
    extraParts.push(`${sw}<span>${_pdfEscapeHtml(rgbLabel.trim())}</span>`);
  }

  const hasAny = mainParts.length > 0 || extraParts.length > 0;
  return {
    hasAny,
    mainHtml: mainParts.length ? mainParts.join(' ') : '<span class="pdf-code dim">Nativo SC</span>',
    extraHtml: extraParts.length ? extraParts.join('<br>') : '—'
  };
}

function exportCompleteMappingsPDF() {
  initAudio();
  playCockpitSound('chirp');

  const sheet = document.getElementById('pdf-print-sheet');
  if (!sheet) {
    window.print();
    return;
  }

  const kitSelect = document.getElementById('vmap-kit-selector');
  const kitName = kitSelect && kitSelect.selectedIndex >= 0
    ? kitSelect.options[kitSelect.selectedIndex].textContent.trim()
    : (activeHotasKit || 'HOTAS');
  const modeLabel = singleModeEnabled
    ? '🔒 Modo Único (Teclas Iguais para Tudo)'
    : (cachedModesSummary.find(p => p.id === currentProfile)?.name || currentProfile);
  const verText = (document.getElementById('app-version-tag')?.textContent || 'v6.6.2').trim();
  const nowStr = new Date().toLocaleString('pt-PT');

  const thrImgSrc = document.getElementById('vmap-img-throttle')?.getAttribute('src') || '/x56_throttle.png';
  const stkImgSrc = document.getElementById('vmap-img-stick')?.getAttribute('src') || '/x56_stick.png';

  const renderedActionIds = new Set();
  let totalMappedCount = 0;

  const buildDeviceTable = (deviceRole, sectionTitle, titleClass) => {
    const groups = (typeof getActiveVisualGroups === 'function') ? (getActiveVisualGroups(deviceRole) || []) : [];
    let rowsHtml = '';
    for (const grp of groups) {
      rowsHtml += `<tr class="pdf-group-row"><td colspan="5">${_pdfEscapeHtml(grp.title)}</td></tr>`;
      for (const item of (grp.items || [])) {
        if (item.isAxis) {
          rowsHtml += `
            <tr class="pdf-row-mapped">
              <td><span class="pdf-code amber">${_pdfEscapeHtml(item.num)}</span></td>
              <td><strong>${_pdfEscapeHtml(item.name)}</strong></td>
              <td>${_pdfEscapeHtml(item.desc || '')}</td>
              <td><span class="pdf-code mode">Eixo Analógico</span></td>
              <td>Curva / Deadzone SC</td>
            </tr>`;
          continue;
        }
        const aid = item.actionId || '';
        if (aid) renderedActionIds.add(aid);
        const m = aid ? cachedMatrixMappings[aid] : null;
        const fmt = _pdfFormatBindingCell(m);
        if (fmt.hasAny) totalMappedCount += 1;
        const liveDesc = (m && m.desc) ? m.desc : (item.desc || '');
        rowsHtml += `
          <tr class="${fmt.hasAny ? 'pdf-row-mapped' : 'pdf-row-native'}">
            <td><strong>${_pdfEscapeHtml(item.num)}</strong><div style="font-size:7.5px;color:#64748b;">${_pdfEscapeHtml(aid)}</div></td>
            <td><strong>${_pdfEscapeHtml(item.name)}</strong></td>
            <td>${_pdfEscapeHtml(liveDesc)}</td>
            <td>${fmt.mainHtml}</td>
            <td>${fmt.extraHtml}</td>
          </tr>`;
      }
    }
    return `
      <div class="pdf-section">
        <div class="pdf-section-title ${titleClass}">${_pdfEscapeHtml(sectionTitle)}</div>
        <table class="pdf-table">
          <thead>
            <tr>
              <th style="width:11%;">Botão / ID</th>
              <th style="width:20%;">Controlo Físico</th>
              <th style="width:29%;">Função / Descrição</th>
              <th style="width:22%;">Tecla / Combo / Macro</th>
              <th style="width:18%;">Pressão Longa &amp; RGB</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>`;
  };

  // 1. Manete (Esquerda) e Manche (Direita)
  const throttleSection = buildDeviceTable('throttle', '1. MANETE (THROTTLE — MÃO ESQUERDA)', 'amber');
  const stickSection = buildDeviceTable('stick', '2. MANCHE (STICK — MÃO DIREITA)', '');

  // 2. TODAS as restantes teclas mapeadas em cachedMatrixMappings (Shift, Matriz, outros botões) — ZERO omissões!
  let extraRows = '';
  const extraKeys = Object.keys(cachedMatrixMappings || {}).sort();
  for (const aid of extraKeys) {
    if (renderedActionIds.has(aid)) continue;
    const m = cachedMatrixMappings[aid];
    const fmt = _pdfFormatBindingCell(m);
    if (!fmt.hasAny) continue;
    totalMappedCount += 1;
    extraRows += `
      <tr class="pdf-row-mapped">
        <td><strong>${_pdfEscapeHtml(aid)}</strong></td>
        <td>${_pdfEscapeHtml((m && m.desc) || aid)}</td>
        <td>${fmt.mainHtml}</td>
        <td>${fmt.extraHtml}</td>
      </tr>`;
  }
  const extraSection = extraRows ? `
    <div class="pdf-section">
      <div class="pdf-section-title slate">3. OUTRAS TECLAS &amp; AÇÕES MAPEADAS (MATRIZ / SHIFT / EXTRA)</div>
      <table class="pdf-table">
        <thead>
          <tr>
            <th style="width:22%;">ID da Ação</th>
            <th style="width:34%;">Descrição</th>
            <th style="width:24%;">Tecla / Combo / Macro</th>
            <th style="width:20%;">Pressão Longa &amp; RGB</th>
          </tr>
        </thead>
        <tbody>${extraRows}</tbody>
      </table>
    </div>` : '';

  // 3. Macros configuradas (com passos e loops)
  const macroList = Object.values(cachedMacros || {});
  let macrosSection = '';
  if (macroList.length > 0) {
    const macRows = macroList.map(mac => {
      const stepsTxt = (mac.steps || []).map((st, idx) => {
        const mods = (st.modifiers || []).length ? st.modifiers.join('+') + '+' : '';
        return `${idx + 1}. ${mods}${st.key || 'PAUSA'} (${st.hold_ms || 60}ms${st.delay_after_ms ? ` +${st.delay_after_ms}ms` : ''})`;
      }).join(' ➔ ');
      const loopTxt = mac.loop_mode && mac.loop_mode !== 'once'
        ? `${mac.loop_mode}${mac.loop_mode === 'count' ? ` (${mac.loop_count || 2}x)` : ''} • pausa ${mac.loop_delay_ms || 300}ms`
        : '1x (sem loop)';
      return `
        <tr class="pdf-row-mapped">
          <td><strong>${_pdfEscapeHtml((mac.icon || '⚡') + ' ' + (mac.name || mac.id))}</strong></td>
          <td><span class="pdf-code macro">${_pdfEscapeHtml(loopTxt)}</span></td>
          <td>${_pdfEscapeHtml(stepsTxt || 'Sem passos')}</td>
        </tr>`;
    }).join('');
    macrosSection = `
      <div class="pdf-section">
        <div class="pdf-section-title purple">MACROS &amp; SEQUÊNCIAS COM LOOP (${macroList.length})</div>
        <table class="pdf-table">
          <thead>
            <tr>
              <th style="width:24%;">Nome da Macro</th>
              <th style="width:20%;">Modo Loop</th>
              <th style="width:56%;">Sequência de Passos</th>
            </tr>
          </thead>
          <tbody>${macRows}</tbody>
        </table>
      </div>`;
  }

  // 4. Calibração de Eixos X / Y / Z
  const axLabels = { x: 'Eixo X — Roll (js1_x)', y: 'Eixo Y — Pitch (js1_y)', z: 'Eixo Z — Yaw / Thrust' };
  const axRows = ['x', 'y', 'z'].map(k => {
    const c = axisCalibration?.[k] || {};
    return `
      <tr class="pdf-row-mapped">
        <td><strong>${axLabels[k]}</strong></td>
        <td>${_pdfEscapeHtml(c.curve_type || 'expo')}</td>
        <td>${Number(c.exponent || 1.8).toFixed(2)}</td>
        <td>${Math.round(c.deadzone ?? 3)}%</td>
        <td>${Math.round(c.saturation ?? 100)}%</td>
        <td>${c.invert ? 'Sim (Invertido)' : 'Normal'}</td>
      </tr>`;
  }).join('');
  const axesSection = `
    <div class="pdf-section">
      <div class="pdf-section-title slate">CURVAS &amp; CALIBRAÇÃO ANTI-DRIFT DOS EIXOS (X / Y / Z)</div>
      <table class="pdf-table">
        <thead>
          <tr>
            <th>Eixo</th><th>Tipo Curva</th><th>Expoente</th><th>Deadzone</th><th>Saturação</th><th>Inversão</th>
          </tr>
        </thead>
        <tbody>${axRows}</tbody>
      </table>
    </div>`;

  sheet.innerHTML = `
    <div class="pdf-header">
      <div>
        <h1>MAPA COMPLETO DE TECLAS — SC COMMANDER</h1>
        <div class="pdf-sub">Kit Ativo: <strong>${_pdfEscapeHtml(kitName)}</strong> &nbsp;|&nbsp; Modo: <strong>${_pdfEscapeHtml(modeLabel)}</strong> &nbsp;|&nbsp; Gerado em ${_pdfEscapeHtml(nowStr)}</div>
      </div>
      <div class="pdf-meta-pills">
        <span class="pdf-meta-pill">${_pdfEscapeHtml(verText)}</span>
        <span class="pdf-meta-pill">🎯 ${totalMappedCount} Teclas/Ações Mapeadas</span>
        <span class="pdf-meta-pill">⚡ ${macroList.length} Macros</span>
      </div>
    </div>

    <div class="pdf-visual-pair">
      <div class="pdf-visual-card throttle">
        <div class="pdf-vis-title">MÃO ESQUERDA — MANETE (THROTTLE)</div>
        <img src="${_pdfEscapeHtml(thrImgSrc)}" alt="Throttle">
      </div>
      <div class="pdf-visual-card">
        <div class="pdf-vis-title">MÃO DIREITA — MANCHE (STICK)</div>
        <img src="${_pdfEscapeHtml(stkImgSrc)}" alt="Stick">
      </div>
    </div>

    ${throttleSection}
    <div class="pdf-page-break"></div>
    ${stickSection}
    ${extraSection}
    ${macrosSection}
    ${axesSection}
  `;

  // Aguarda que as imagens do PDF carreguem antes de abrir a caixa de impressão/PDF
  const imgs = Array.from(sheet.querySelectorAll('img'));
  const waits = imgs.map(img => img.complete ? Promise.resolve() : new Promise(res => {
    img.onload = res;
    img.onerror = res;
    setTimeout(res, 1200);
  }));
  Promise.all(waits).then(() => {
    setTimeout(() => window.print(), 80);
  });
}


// ==============================================================================
// v6.3 STAR CITIZEN gRPC TELEMETRY (127.0.0.1:2942) + RAZER CHROMA + PHILIPS AMBILIGHT
// ==============================================================================
const LIGHT_STYLE_OPTIONS = [
  { id: 'solid', label: '🎨 Cor Fixa' },
  { id: 'breathing', label: '🫁 Respirar' },
  { id: 'wave', label: '🌊 Onda' },
  { id: 'damage_vignette', label: '💥 Impacto / Dano' },
  { id: 'quantum_stars', label: '🌌 Quantum Estrelado' },
  { id: 'radar_sweep', label: '📡 Varredura Radar' },
  { id: 'reactor_flame', label: '🔥 Chama Reator' },
  { id: 'health_bar_fkeys', label: '❤️ Barra Vida (F1–F12)' },
  { id: 'strobe', label: '⚡ Strobe Crítico' },
  { id: 'police_emergency', label: '🚨 Emergência 2 Cores' },
  { id: 'rainbow_nebula', label: '🌈 Nebulosa RGB' }
];

let scTelemetryState = null;
let razerState = {
  enabled: true, connected: false, status: 'offline', mode: 'razer_usb', backend: 'razer_usb',
  style: 'health_bar_fkeys', manual_style: 'health_bar_fkeys', color: '#00D2FF', secondary_color: '#0044AA',
  brightness: 85, speed: 5, sync_other_devices: true, active_rule: 'Manual',
  active_keyboard_name: '', keyboard_layout: 'full', detected_keyboards: [], detected_peripherals: []
};
let ambilightState = {
  enabled: true, connected: false, status: 'offline', mode: 'auto', backend: 'auto',
  host: '', port: 1925, group_id: '1', style: 'solid', manual_style: 'solid',
  color: '#00D2FF', secondary_color: '#003388', brightness: 90, speed: 5, active_rule: 'Manual',
  detected_monitors: [], has_ambilight_monitor: false, ambilight_monitor_name: ''
};
let forceShowAmbilightManual = false;
let _lastAmbiVisibleFlag = null;
let reactiveLightingState = {
  reactive_enabled: true,
  active_rule_id: '',
  active_rule_name: 'Modo Manual',
  rules: []
};

let _razerSendTimer = null;
let _ambiSendTimer = null;
let _reactiveSendTimer = null;
let _lastRulesStructureSig = '';

function _floorTelemetry(val, fallback = 0) {
  const n = Number(val);
  return Number.isFinite(n) ? Math.floor(n) : fallback;
}

function _setBar(barId, valId, pct, defaultClass) {
  const num = Math.max(0, Math.min(100, _floorTelemetry(pct, 0)));
  const bar = document.getElementById(barId);
  const val = document.getElementById(valId);
  if (val) val.textContent = `${num}%`;
  if (bar) {
    bar.style.width = `${num}%`;
    bar.className = 'sc-bar-fill ' + (num <= 25 ? 'danger' : (num <= 50 && defaultClass === 'green' ? 'amber' : defaultClass));
  }
}

function applyScTelemetryUpdate(payload) {
  if (!payload) return;
  const t = payload.telemetry || payload;
  scTelemetryState = t;

  if (payload.reactive) {
    applyReactiveLightingStatus(payload.reactive);
  }

  const isConn = !!t.connected;
  const isSim = !!t.simulated;

  // Sidebar pod & nav indicator dot
  const pod = document.getElementById('pod-sc-grpc');
  const podTxt = document.getElementById('sc-grpc-pod-text');
  const navDot = document.getElementById('nav-sc-telem-dot');
  if (pod && podTxt) {
    pod.className = isConn ? 'pod-badge online' : (isSim ? 'pod-badge online' : 'pod-badge offline');
    podTxt.textContent = isConn ? 'gRPC 2942: LIVE' : (isSim ? 'gRPC: SIMULAÇÃO' : 'gRPC 2942: OFFLINE');
  }
  if (navDot) {
    navDot.className = 'nav-live-dot' + (isConn ? ' online' : (isSim ? ' sim' : ''));
  }

  // Header status badges
  const pill = document.getElementById('sc-grpc-pill');
  const msgEl = document.getElementById('sc-grpc-status-msg');
  const schemaEl = document.getElementById('sc-grpc-schema-badge');
  const pktsEl = document.getElementById('sc-grpc-packets-badge');
  if (pill) {
    if (isConn) {
      pill.className = 'sc-status-pill online';
      pill.textContent = '● CONECTADO (LIVE)';
    } else if (isSim) {
      pill.className = 'sc-status-pill warn';
      pill.textContent = '● SIMULAÇÃO ATIVA';
    } else if (t.status === 'disabled') {
      pill.className = 'sc-status-pill';
      pill.textContent = '● DESATIVADO';
    } else {
      pill.className = 'sc-status-pill';
      pill.textContent = '● A AGUARDAR SC';
    }
  }
  if (msgEl && t.message) msgEl.textContent = t.message;
  if (schemaEl) schemaEl.textContent = t.schema_source || t.endpoint || '127.0.0.1:2942';
  if (pktsEl) pktsEl.textContent = `${t.packets_received || 0} pkts`;

  // Environment variable GRPC_CLIENT_SERVER_ENABLED status
  const envPill = document.getElementById('sc-grpc-env-pill');
  if (envPill && t.env_var) {
    if (t.env_var.enabled) {
      envPill.className = 'sc-status-pill online';
      envPill.textContent = '✅ ENV: GRPC_CLIENT_SERVER_ENABLED=true';
    } else {
      envPill.className = 'sc-status-pill warn';
      envPill.textContent = '⚠️ ENV: DESATIVADA';
    }
  }

  // Flight & Environment (todos os valores decimais arredondados para baixo com Math.floor!)
  const fl = t.flight || {};
  const env = t.environment || {};
  const spdNum = Number(fl.speed_ms || 0);
  const spdTxt = spdNum >= 1000000 ? `${Math.floor(spdNum / 1000000)} Mm/s` : `${Math.floor(spdNum)} m/s`;
  const setText = (id, txt) => { const el = document.getElementById(id); if (el) el.textContent = txt; };
  setText('telem-speed', spdTxt);
  setText('telem-alt', `${_floorTelemetry(fl.altitude_m, 0).toLocaleString('pt-PT')} m`);
  setText('telem-hdg', `${String(_floorTelemetry(fl.heading_deg, 0)).padStart(3, '0')}°`);
  setText('telem-gforce', `${_floorTelemetry(fl.g_force, 0)} G`);
  setText('telem-temp', `${_floorTelemetry(env.external_temp_c ?? 21, 21)} °C`);
  setText('telem-rad', `${_floorTelemetry(env.radiation_level, 0)} REM`);
  setText('telem-flight-mode', `MODO: ${fl.flight_mode || 'STANDBY'}`);

  const qChip = document.getElementById('telem-quantum-chip');
  if (qChip) {
    qChip.textContent = fl.quantum_active ? '🌌 QUANTUM: ATIVO' : 'QUANTUM: OFF';
    qChip.className = 'sc-mini-chip' + (fl.quantum_active ? ' alert' : '');
  }
  const brChip = document.getElementById('telem-breathable-chip');
  if (brChip) {
    const okAtm = env.breathable_atmosphere !== false;
    brChip.textContent = okAtm ? '🌬️ O₂ ATM: SIM' : '⚠️ ATM NÃO RESPIRÁVEL';
    brChip.className = 'sc-mini-chip ' + (okAtm ? 'ok' : 'alert');
  }
  setText('telem-gravity-chip', `🌍 ${_floorTelemetry(env.gravity_g ?? 1.0, 1)} G`);

  // Ship Systems
  const sh = t.ship || {};
  setText('telem-vehicle-name', sh.in_vehicle ? (sh.vehicle_name || 'Nave / Veículo Ativo') : 'A Pé / Fora da Nave');
  _setBar('bar-telem-hull', 'val-telem-hull', sh.hull_hp_pct ?? 100, 'green');
  _setBar('bar-telem-shield', 'val-telem-shield', sh.shield_pct ?? 100, 'cyan');
  _setBar('bar-telem-fuel', 'val-telem-fuel', sh.fuel_pct ?? 100, 'amber');
  _setBar('bar-telem-qfuel', 'val-telem-qfuel', sh.quantum_fuel_pct ?? 100, 'purple');

  const setFlag = (id, on, txt) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.className = 'sc-flag-chip' + (on ? ' on' : '');
    if (txt) el.textContent = txt;
  };
  setFlag('flag-power', !!sh.power_on);
  setFlag('flag-gear', !!sh.landing_gear_down);
  setFlag('flag-lights', !!sh.lights_on);
  setFlag('flag-doors', !!sh.doors_open);
  setFlag('flag-vtol', !!sh.vtol_on);
  setFlag('flag-cm', (sh.countermeasures_decoy > 0 || sh.countermeasures_noise > 0), `🛡️ CM ${_floorTelemetry(sh.countermeasures_decoy, 0)}/${_floorTelemetry(sh.countermeasures_noise, 0)}`);

  // Player Vitals (arredondados para o valor inteiro abaixo)
  const pl = t.player || {};
  const hpVal = Math.max(0, Math.min(100, _floorTelemetry(pl.health_pct ?? 100, 100)));
  const dmgTakenPct = Math.max(0, Math.min(100, _floorTelemetry(pl.damage_taken_pct ?? (100 - hpVal), 0)));
  const o2Val = Math.max(0, Math.min(100, _floorTelemetry(pl.oxygen_pct ?? 100, 100)));
  const bodyTempRaw = Number(pl.body_temp_c ?? 36.5);
  const bodyTemp = _floorTelemetry(bodyTempRaw, 36);
  const hrBpm = Math.max(30, Math.min(200, _floorTelemetry(pl.heart_rate_bpm ?? 60, 60)));
  const intoxVal = Math.max(0, Math.min(100, _floorTelemetry(pl.intoxication_level ?? 0, 0)));
  const isDmg = !!(pl.taking_player_damage || pl.bleeding);
  const isHeal = !!pl.healing;
  const isInjured = (!isHeal) && (dmgTakenPct >= 1);

  const warnRow = document.getElementById('telem-warnings-row');
  if (warnRow) {
    const warns = Array.isArray(sh.warnings) ? sh.warnings : [];
    const badges = [];
    if (pl.taking_player_damage) {
      badges.push(`<span class="sc-mini-chip alert">🩸 DANO PESSOAL (-${dmgTakenPct}%)!</span>`);
    } else if (pl.bleeding) {
      badges.push('<span class="sc-mini-chip alert">🩸 HEMORRAGIA PESSOAL!</span>');
    } else if (isInjured) {
      badges.push(`<span class="sc-mini-chip warn">🩹 FERIMENTO PESSOAL (-${dmgTakenPct}%)</span>`);
    } else if (isHeal) {
      badges.push('<span class="sc-mini-chip ok">💚 PILOTO A CURAR</span>');
    }
    if (sh.taking_vehicle_damage) badges.push('<span class="sc-mini-chip alert">💥 DANO NO VEÍCULO!</span>');
    const warnLabels = {
      missile_lock: '🚀 MÍSSIL TRAVADO',
      hull_damage: '🛠️ DANO CASCO',
      shield_down: '🛡️ ESCUDOS EM BAIXO',
      low_fuel: '⛽ COMBUSTÍVEL BAIXO',
      master_warning: '⚠️ MASTER WARNING'
    };
    warns.forEach(w => {
      const lbl = warnLabels[String(w).toLowerCase()] || `⚠️ ${String(w).toUpperCase()}`;
      badges.push(`<span class="sc-mini-chip alert">${_pdfEscapeHtml(lbl)}</span>`);
    });
    warnRow.innerHTML = badges.length ? badges.join('') : '<span class="sc-mini-chip ok">✅ Sem alertas ativos</span>';
  }

  _setBar('bar-telem-health', 'val-telem-health', hpVal, 'green');
  _setBar('bar-telem-oxygen', 'val-telem-oxygen', o2Val, 'cyan');
  _setBar('bar-telem-hunger', 'val-telem-hunger', pl.hunger_pct ?? 100, 'amber');
  _setBar('bar-telem-thirst', 'val-telem-thirst', pl.thirst_pct ?? 100, 'cyan');
  const locMap = { ON_FOOT: '🚶 A PÉ', EVA: '👨‍🚀 EVA', SEATED: '🪑 SENTADO' };
  const locTxt = pl.crew_role ? `✈️ ${pl.crew_role}` : (locMap[pl.locomotion] || `🚶 ${pl.locomotion || 'A PÉ'}`);
  setText('telem-locomotion', locTxt);
  setText('telem-heart-rate', `💓 ${hrBpm} BPM`);
  setText('telem-body-temp', `🌡️ ${bodyTemp} °C`);
  setText('telem-balance', `${_floorTelemetry(pl.balance_auec, 0).toLocaleString('pt-PT')} aUEC`);

  const rawPre = document.getElementById('sc-grpc-raw-pre');
  if (rawPre && !rawPre.classList.contains('hidden')) {
    rawPre.textContent = JSON.stringify(t.raw_preview || {}, null, 2);
  }

  const pState = document.getElementById('telem-player-state');
  if (pState) {
    if (isDmg) {
      pState.textContent = `🩸 DANO PESSOAL (-${dmgTakenPct}%)!`;
      pState.style.color = '#ff5b77';
    } else if (isHeal) {
      pState.textContent = '💚 A CURAR';
      pState.style.color = 'var(--mil-green)';
    } else if (hpVal <= 40) {
      pState.textContent = `⚠️ CRÍTICO (-${dmgTakenPct}%)`;
      pState.style.color = '#ff5b77';
    } else if (isInjured) {
      pState.textContent = `🩹 FERIDO (-${dmgTakenPct}%)`;
      pState.style.color = 'var(--mil-amber)';
    } else {
      pState.textContent = 'NOMINAL';
      pState.style.color = '#6ef3ff';
    }
  }

  // Barra dedicada de Dano Pessoal no topo do mobiGlas HEALTH
  const dmgBanner = document.getElementById('mg-player-damage-banner');
  const dmgText = document.getElementById('mg-player-damage-text');
  const dmgPctEl = document.getElementById('mg-player-damage-pct');
  if (dmgBanner && dmgText && dmgPctEl) {
    dmgPctEl.textContent = `DANO: -${dmgTakenPct}% • HP ${hpVal}%`;
    if (isDmg) {
      dmgBanner.className = 'mg-damage-banner danger';
      dmgText.textContent = pl.bleeding ? '🩸 A RECEBER DANO / HEMORRAGIA!' : '🩸 A RECEBER DANO PESSOAL!';
    } else if (isHeal) {
      dmgBanner.className = 'mg-damage-banner heal';
      dmgText.textContent = '💚 EM RECUPERAÇÃO / CURA (LUZES DANO OFF)';
    } else if (hpVal <= 40) {
      dmgBanner.className = 'mg-damage-banner danger';
      dmgText.textContent = '⚠️ TRAUMA CRÍTICO DO PILOTO';
    } else if (isInjured) {
      dmgBanner.className = 'mg-damage-banner warn';
      dmgText.textContent = '🩹 FERIMENTO PESSOAL DETETADO';
    } else {
      dmgBanner.className = 'mg-damage-banner ok';
      dmgText.textContent = '✅ PILOTO SEM DANOS PESSOAIS';
    }
  }

  // --- MOBIGLAS HEALTH PANEL ---
  setText('mg-hp-corner', String(hpVal));
  setText('mg-val-health', `${hpVal}%`);
  setText('mg-val-bodytemp', `${bodyTemp}°C`);
  setText('mg-val-hr', `${hrBpm} bpm`);
  setText('mg-val-o2', `${o2Val}%`);
  setText('mg-val-intox', `${intoxVal}%`);
  setText('mg-actor-role-tag', pl.crew_role || pl.locomotion || 'ON_FOOT');

  const ringHp = document.getElementById('mg-ring-health');
  if (ringHp) {
    const circ = 144.51;
    ringHp.style.strokeDashoffset = String((circ * (1 - hpVal / 100)).toFixed(2));
    ringHp.style.stroke = isDmg ? '#ff2a55' : (hpVal <= 35 ? '#ff5b77' : (hpVal <= 60 ? '#ffaa22' : '#f56ca8'));
  }
  const tileHp = document.getElementById('mg-tile-health');
  if (tileHp) tileHp.classList.toggle('alert', isDmg || hpVal <= 35);

  const tempPtr = document.getElementById('mg-temp-pointer');
  if (tempPtr) {
    const normT = Math.max(0, Math.min(1, (bodyTempRaw - 33) / 8));
    const yPos = (44 - normT * 32).toFixed(1);
    tempPtr.setAttribute('y1', yPos);
    tempPtr.setAttribute('y2', yPos);
  }

  const ecgPath = document.getElementById('mg-ecg-path');
  if (ecgPath) {
    const beatSec = Math.max(0.45, Math.min(1.9, 60 / hrBpm));
    ecgPath.style.animationDuration = `${beatSec.toFixed(2)}s`;
  }

  const ringO2 = document.getElementById('mg-ring-o2');
  if (ringO2) {
    ringO2.style.strokeDashoffset = String((116 * (1 - o2Val / 100)).toFixed(2));
  }
  const tileO2 = document.getElementById('mg-tile-o2');
  if (tileO2) tileO2.classList.toggle('alert', o2Val <= 30);

  const ringIntox = document.getElementById('mg-ring-intox');
  if (ringIntox) {
    ringIntox.style.strokeDashoffset = String((116 * (1 - intoxVal / 100)).toFixed(2));
  }

  const holoStage = document.getElementById('mg-holo-stage');
  const holoStatus = document.getElementById('mg-holo-status-lbl');
  if (holoStage) {
    holoStage.classList.remove('state-damage', 'state-healing', 'state-low');
    if (isDmg) {
      holoStage.classList.add('state-damage');
      if (holoStatus) holoStatus.textContent = `STATUS: DANO -${dmgTakenPct}%`;
    } else if (isHeal) {
      holoStage.classList.add('state-healing');
      if (holoStatus) holoStatus.textContent = 'STATUS: REGENERAÇÃO';
    } else if (hpVal <= 40) {
      holoStage.classList.add('state-damage');
      if (holoStatus) holoStatus.textContent = `STATUS: CRÍTICO (-${dmgTakenPct}%)`;
    } else if (isInjured) {
      holoStage.classList.add('state-low');
      if (holoStatus) holoStatus.textContent = `STATUS: FERIDO (-${dmgTakenPct}%)`;
    } else {
      if (holoStatus) holoStatus.textContent = 'STATUS: NOMINAL';
    }
  }

  // --- MOBIGLAS ENVIRONMENT PANEL (valores arredondados para baixo com Math.floor!) ---
  const gravNum = Number(env.gravity_g ?? 1.0);
  const gravFloor = _floorTelemetry(gravNum, 1);
  const okAtmEnv = env.breathable_atmosphere !== false;
  const pressAtm = Math.max(0, Number(env.pressure_atm ?? 1.0));
  const pressHpa = Math.floor(pressAtm * 1013.25);
  const extTemp = Number(env.external_temp_c ?? 20.0);
  const extTempFloor = _floorTelemetry(extTemp, 20);
  const radVal = Math.max(0, Number(env.radiation_level ?? 0.0));
  const radFloor = _floorTelemetry(radVal, 0);

  setText('mg-env-gravity', `${gravFloor} G`);
  const atmEl = document.getElementById('mg-env-atm');
  const lungsSvg = document.getElementById('mg-env-lungs-svg');
  if (atmEl) {
    atmEl.textContent = okAtmEnv ? 'SAFE' : 'UNSAFE';
    atmEl.className = 'mg-env-val ' + (okAtmEnv ? 'safe' : 'danger');
  }
  if (lungsSvg) {
    lungsSvg.setAttribute('fill', okAtmEnv ? '#ffffff' : '#ff5b77');
  }

  setText('mg-env-pressure', `${pressHpa} HPA`);
  const arcPress = document.getElementById('mg-arc-pressure');
  if (arcPress) {
    const pFrac = Math.max(0.04, Math.min(1, pressAtm / 1.5));
    arcPress.style.strokeDashoffset = String((60 * (1 - pFrac)).toFixed(1));
  }

  const envTempEl = document.getElementById('mg-env-temp');
  if (envTempEl) {
    envTempEl.textContent = `${extTempFloor}°C`;
    envTempEl.className = 'mg-env-val' + (extTemp >= 85 || extTemp <= -85 ? ' danger' : (extTemp >= 55 || extTemp <= -30 ? ' warn' : ''));
  }
  const arcTemp = document.getElementById('mg-arc-temp');
  if (arcTemp) {
    const tFrac = Math.max(0.05, Math.min(1, (extTemp + 100) / 200));
    arcTemp.style.strokeDashoffset = String((60 * (1 - tFrac)).toFixed(1));
    const tick = document.getElementById('mg-temp-tick');
    if (tick) {
      const yTick = (50 - tFrac * 36).toFixed(1);
      tick.setAttribute('y1', yTick);
      tick.setAttribute('y2', yTick);
    }
  }

  const envRadEl = document.getElementById('mg-env-rad');
  if (envRadEl) {
    envRadEl.textContent = `${radFloor} R/s`;
    envRadEl.className = 'mg-env-val' + (radVal >= 0.5 ? ' danger' : (radVal > 0 ? ' warn' : ''));
  }
  const arcRad = document.getElementById('mg-arc-rad');
  if (arcRad) {
    const rFrac = Math.max(0.06, Math.min(1, radVal / 5.0));
    arcRad.style.strokeDashoffset = String((60 * (1 - rFrac)).toFixed(1));
  }

  const envSum = document.getElementById('mg-env-summary');
  if (envSum) {
    if (radVal >= 0.5) {
      envSum.textContent = '☢️ ALERTA RADIAÇÃO';
      envSum.style.color = '#ff5b77';
    } else if (!okAtmEnv) {
      envSum.textContent = '⚠️ SEM ATMOSFERA RESPIRÁVEL';
      envSum.style.color = '#ff5b77';
    } else if (extTemp >= 85 || extTemp <= -85) {
      envSum.textContent = '🌡️ TEMPERATURA EXTREMA';
      envSum.style.color = 'var(--mil-amber)';
    } else {
      envSum.textContent = 'ATMOSFERA ESTÁVEL';
      envSum.style.color = 'rgba(165, 226, 250, 0.85)';
    }
  }

  // Sincroniza a pré-visualização ao vivo das barras F1–F12 e 1–0 com a telemetria Star Citizen
  if (typeof updateRazerBarsPreview === 'function') {
    const inVeh = !!sh.in_vehicle;
    const pPct = inVeh ? Number(sh.hull_hp_pct ?? 100) : Number(pl.health_pct ?? 100);
    const sPct = inVeh ? Number(sh.shield_pct ?? 100) : Number(pl.oxygen_pct ?? 100);
    razerState.telemetry_bars = { primary_pct: pPct, secondary_pct: sPct };
    updateRazerBarsPreview();
  }
}

function saveScGrpcConfig() {
  const enabled = !!document.getElementById('chk-sc-grpc-enabled')?.checked;
  const host = (document.getElementById('inp-sc-grpc-host')?.value || '127.0.0.1').trim() || '127.0.0.1';
  const port = parseInt(document.getElementById('inp-sc-grpc-port')?.value || '2942', 10) || 2942;
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'set_sc_grpc_config', enabled, host, port }));
  }
}

function toggleScGrpcEnvVar(enable) {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'enable_sc_grpc_env', enable: !!enable }));
  }
}

function onScGrpcEnvResult(data) {
  if (!data) return;
  playCockpitSound(data.ok ? 'chirp' : 'alert');
  alert((data.ok ? '✅ ' : '⚠️ ') + (data.message || 'Variável atualizada.'));
}

function simulateScTelemetry(scenario) {
  initAudio();
  playCockpitSound(scenario === 'normal' || scenario === 'on_foot' ? 'chirp' : 'alert');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'simulate_sc_telemetry', scenario }));
  }
}

function toggleRawGrpcInspector() {
  const pre = document.getElementById('sc-grpc-raw-pre');
  if (!pre) return;
  pre.classList.toggle('hidden');
  if (!pre.classList.contains('hidden') && scTelemetryState) {
    pre.textContent = JSON.stringify(scTelemetryState.raw_preview || scTelemetryState, null, 2);
  }
}

// ---------------- RAZER CHROMA UI (SUPORTE UNIVERSAL) ----------------
function applyRazerStatus(data) {
  if (!data) return;
  razerState = { ...razerState, ...data };

  const pill = document.getElementById('razer-status-pill');
  const msg = document.getElementById('razer-status-msg');
  if (pill) {
    if (razerState.status === 'ready') {
      pill.className = 'sc-status-pill online';
      const bkLbl = { synapse: 'SYNAPSE SDK', hid_lamparray: 'USB LAMPARRAY', razer_usb: 'RAZER USB HID', openrgb: 'OPENRGB' }[razerState.backend] || 'RAZER ATIVO';
      pill.textContent = `● ${bkLbl}`;
    } else if (razerState.status === 'disabled') {
      pill.className = 'sc-status-pill';
      pill.textContent = '● DESATIVADO';
    } else {
      pill.className = 'sc-status-pill warn';
      pill.textContent = '● OFFLINE';
    }
  }
  if (msg && razerState.message) msg.textContent = razerState.message;

  // Mostra todos os teclados e periféricos Razer detetados via USB
  const hwBar = document.getElementById('razer-detected-hw-bar');
  if (hwBar) {
    const kbs = Array.isArray(razerState.detected_keyboards) ? razerState.detected_keyboards : [];
    const periphs = Array.isArray(razerState.detected_peripherals) ? razerState.detected_peripherals : [];
    const chips = [];
    kbs.forEach(k => {
      const lay = String(k.layout || 'full').toUpperCase();
      const leds = k.lamp_count ? ` • ${k.lamp_count} LEDs` : '';
      chips.push(`<span class="sc-hw-chip razer">⌨️ ${_pdfEscapeHtml(k.name)} [${_pdfEscapeHtml(lay)}${leds}]</span>`);
    });
    periphs.forEach(p => {
      chips.push(`<span class="sc-hw-chip">🖱️ ${_pdfEscapeHtml(p.name)}</span>`);
    });
    hwBar.innerHTML = chips.length
      ? chips.join('')
      : '<span class="sc-hw-chip">Nenhum teclado Razer USB detetado (Synapse/OpenRGB ainda podem ligar)</span>';
  }

  // Atualiza a lista de conflitos caso ainda não tenha chegado o relatório detalhado completo
  if (!rgbConflictsReport && Array.isArray(razerState.rgb_conflicts)) {
    applyRgbConflictsReport({
      scanned_at: new Date().toLocaleTimeString('pt-PT', { hour12: false }),
      total_conflicts: razerState.rgb_conflicts.length,
      conflicts: razerState.rgb_conflicts,
      summary: {
        keyboard_count: razerState.rgb_conflicts.filter(c => c.scope === 'keyboard' || c.scope === 'all' || c.scope === 'razer').length,
        joystick_count: razerState.rgb_conflicts.filter(c => c.scope === 'joystick' || c.scope === 'all').length,
        monitor_count: razerState.rgb_conflicts.filter(c => c.scope === 'monitor' || c.scope === 'all' || c.scope === 'ambilight').length,
      }
    });
  }

  const layoutHint = document.getElementById('razer-layout-hint-lbl');
  if (layoutHint) {
    const lay = razerState.keyboard_layout || 'full';
    layoutHint.textContent = (lay === '60pct' || lay === '65pct')
      ? 'Layout 60%/65%: 1–0 (Vida) • Q–P (Escudos/O₂) — Secundária toma da direita p/ esquerda'
      : 'F1–F12 (Vida: F1=0% ➔ F12=100%) • 1–0 (Escudos/O₂: 1=0% ➔ 0=100%)';
  }

  const chkEn = document.getElementById('chk-razer-enabled');
  const chkSync = document.getElementById('chk-razer-sync-all');
  const selMode = document.getElementById('sel-razer-mode');
  const selSty = document.getElementById('sel-razer-style');
  const inpCol = document.getElementById('inp-razer-color');
  const inpSec = document.getElementById('inp-razer-sec');
  const lblHex = document.getElementById('lbl-razer-hex');
  const inpFkPri = document.getElementById('inp-razer-fkeys-primary');
  const inpFkSec = document.getElementById('inp-razer-fkeys-secondary');
  const inpNrPri = document.getElementById('inp-razer-numrow-primary');
  const inpNrSec = document.getElementById('inp-razer-numrow-secondary');
  const lblFkPri = document.getElementById('lbl-razer-fkeys-pri');
  const lblFkSec = document.getElementById('lbl-razer-fkeys-sec');
  const lblNrPri = document.getElementById('lbl-razer-numrow-pri');
  const lblNrSec = document.getElementById('lbl-razer-numrow-sec');
  const slBr = document.getElementById('sl-razer-br');
  const lblBr = document.getElementById('lbl-razer-br');
  const slSpd = document.getElementById('sl-razer-spd');
  const lblSpd = document.getElementById('lbl-razer-spd');
  const ruleLbl = document.getElementById('razer-active-rule-lbl');

  const fkPri = (razerState.fkeys_primary_color || '#00E676').toUpperCase();
  const fkSec = (razerState.fkeys_secondary_color || '#FF1E2D').toUpperCase();
  const nrPri = (razerState.numrow_primary_color || '#00D2FF').toUpperCase();
  const nrSec = (razerState.numrow_secondary_color || '#FF9900').toUpperCase();

  if (chkEn) chkEn.checked = !!razerState.enabled;
  if (chkSync) chkSync.checked = !!razerState.sync_other_devices;
  if (selMode && razerState.mode) selMode.value = razerState.mode;
  if (selSty && razerState.manual_style) selSty.value = razerState.manual_style;
  if (inpCol && razerState.color && document.activeElement !== inpCol) inpCol.value = razerState.color;
  if (inpSec && razerState.secondary_color && document.activeElement !== inpSec) inpSec.value = razerState.secondary_color;
  if (lblHex) lblHex.textContent = (razerState.color || '#00D2FF').toUpperCase();
  if (inpFkPri && document.activeElement !== inpFkPri) inpFkPri.value = fkPri;
  if (inpFkSec && document.activeElement !== inpFkSec) inpFkSec.value = fkSec;
  if (inpNrPri && document.activeElement !== inpNrPri) inpNrPri.value = nrPri;
  if (inpNrSec && document.activeElement !== inpNrSec) inpNrSec.value = nrSec;
  if (lblFkPri) lblFkPri.textContent = fkPri;
  if (lblFkSec) lblFkSec.textContent = fkSec;
  if (lblNrPri) lblNrPri.textContent = nrPri;
  if (lblNrSec) lblNrSec.textContent = nrSec;
  if (slBr && document.activeElement !== slBr) slBr.value = razerState.brightness ?? 85;
  if (lblBr) lblBr.textContent = `${razerState.brightness ?? 85}%`;
  if (slSpd && document.activeElement !== slSpd) slSpd.value = razerState.speed ?? 5;
  if (lblSpd) lblSpd.textContent = String(razerState.speed ?? 5);
  if (ruleLbl) ruleLbl.textContent = `Ativo: ${razerState.active_rule || 'Manual'} (${razerState.style || 'health_bar_fkeys'})`;

  const bars = razerState.telemetry_bars || {};
  const slTestFk = document.getElementById('sl-razer-test-fkeys');
  const slTestNr = document.getElementById('sl-razer-test-numrow');
  if (slTestFk && document.activeElement !== slTestFk && typeof bars.primary_pct === 'number') {
    const pVal = Math.floor(bars.primary_pct);
    slTestFk.value = String(pVal);
    const l = document.getElementById('lbl-razer-test-fkeys');
    if (l) l.textContent = `${pVal}%`;
  }
  if (slTestNr && document.activeElement !== slTestNr && typeof bars.secondary_pct === 'number') {
    const sVal = Math.floor(bars.secondary_pct);
    slTestNr.value = String(sVal);
    const l = document.getElementById('lbl-razer-test-numrow');
    if (l) l.textContent = `${sVal}%`;
  }
  updateRazerBarsPreview();
}

function _razerBarLitCount(pct, totalKeys) {
  const n = Math.max(1, totalKeys);
  const p = Math.max(0, Math.min(100, Number(pct)));
  if (p >= 99.5) return n;
  if (p <= 0) return 0;
  return Math.max(1, Math.min(n - 1, Math.round((p / 100) * n)));
}

function updateRazerBarsPreview(override = null) {
  const strip = document.getElementById('razer-preview-strip');
  const fkRow = document.getElementById('razer-preview-fkeys');
  const nrRow = document.getElementById('razer-preview-numrow');
  const fkPctLbl = document.getElementById('razer-prev-fkeys-pct');
  const nrPctLbl = document.getElementById('razer-prev-numrow-pct');

  const style = (override?.style) || document.getElementById('sel-razer-style')?.value || razerState.style || 'health_bar_fkeys';
  const genPri = (override?.color) || (document.getElementById('inp-razer-color')?.value || razerState.color || '#00D2FF').toUpperCase();
  const genSec = (override?.secondary_color) || (document.getElementById('inp-razer-sec')?.value || razerState.secondary_color || '#0044AA').toUpperCase();
  const fkPri = (override?.fkeys_primary_color) || (document.getElementById('inp-razer-fkeys-primary')?.value || razerState.fkeys_primary_color || '#00E676').toUpperCase();
  const fkSec = (override?.fkeys_secondary_color) || (document.getElementById('inp-razer-fkeys-secondary')?.value || razerState.fkeys_secondary_color || '#FF1E2D').toUpperCase();
  const nrPri = (override?.numrow_primary_color) || (document.getElementById('inp-razer-numrow-primary')?.value || razerState.numrow_primary_color || '#00D2FF').toUpperCase();
  const nrSec = (override?.numrow_secondary_color) || (document.getElementById('inp-razer-numrow-secondary')?.value || razerState.numrow_secondary_color || '#FF9900').toUpperCase();

  const bars = razerState.telemetry_bars || { primary_pct: 100, secondary_pct: 100 };
  const pPct = Math.max(0, Math.min(100, Number(override?.primary_pct ?? bars.primary_pct ?? 100)));
  const sPct = Math.max(0, Math.min(100, Number(override?.secondary_pct ?? bars.secondary_pct ?? 100)));

  if (fkPctLbl) fkPctLbl.textContent = `❤️ ${Math.floor(pPct)}%`;
  if (nrPctLbl) nrPctLbl.textContent = `🛡️ ${Math.floor(sPct)}%`;

  if (strip) {
    if (style === 'health_bar_fkeys') {
      strip.style.background = `linear-gradient(180deg, rgba(6, 15, 26, 0.94), rgba(4, 10, 18, 0.96))`;
      strip.style.boxShadow = `0 0 18px ${fkPri}33, inset 0 0 18px ${nrPri}22`;
    } else {
      strip.style.background = `linear-gradient(90deg, ${genPri}cc, ${genSec}cc)`;
      strip.style.boxShadow = `0 0 18px ${genPri}55`;
    }
  }

  const paintRow = (rowEl, pct, priCol, secCol) => {
    if (!rowEl) return;
    const keys = rowEl.querySelectorAll('span');
    const lit = _razerBarLitCount(pct, keys.length);
    keys.forEach((kEl, idx) => {
      if (style === 'health_bar_fkeys') {
        const col = idx < lit ? priCol : secCol;
        kEl.style.background = col;
        kEl.style.borderColor = col;
        kEl.style.boxShadow = `0 0 9px ${col}aa`;
        kEl.style.color = '#ffffff';
      } else {
        kEl.style.background = 'rgba(6, 12, 20, 0.58)';
        kEl.style.borderColor = 'rgba(255, 255, 255, 0.22)';
        kEl.style.boxShadow = 'none';
        kEl.style.color = 'rgba(255, 255, 255, 0.9)';
      }
    });
  };

  paintRow(fkRow, pPct, fkPri, fkSec);
  paintRow(nrRow, sPct, nrPri, nrSec);
}

function onRazerBarTestSlider(which, rawVal) {
  const val = Math.max(0, Math.min(100, parseInt(rawVal, 10) || 0));
  if (!razerState.telemetry_bars) razerState.telemetry_bars = { primary_pct: 100, secondary_pct: 100 };
  if (which === 'primary') {
    razerState.telemetry_bars.primary_pct = val;
    const lbl = document.getElementById('lbl-razer-test-fkeys');
    if (lbl) lbl.textContent = `${val}%`;
  } else {
    razerState.telemetry_bars.secondary_pct = val;
    const lbl = document.getElementById('lbl-razer-test-numrow');
    if (lbl) lbl.textContent = `${val}%`;
  }
  const selSty = document.getElementById('sel-razer-style');
  if (selSty && selSty.value !== 'health_bar_fkeys') {
    selSty.value = 'health_bar_fkeys';
  }
  updateRazerBarsPreview({
    style: 'health_bar_fkeys',
    primary_pct: razerState.telemetry_bars.primary_pct,
    secondary_pct: razerState.telemetry_bars.secondary_pct
  });
  sendRazerSettings(false, false, {
    test_primary_pct: razerState.telemetry_bars.primary_pct,
    test_secondary_pct: razerState.telemetry_bars.secondary_pct
  });
}

function sendRazerSettings(immediate = false, logEvent = false, extraPayload = null) {
  const payload = {
    type: 'set_razer_settings',
    enabled: !!document.getElementById('chk-razer-enabled')?.checked,
    mode: document.getElementById('sel-razer-mode')?.value || 'razer_usb',
    sync_other_devices: !!document.getElementById('chk-razer-sync-all')?.checked,
    style: document.getElementById('sel-razer-style')?.value || 'health_bar_fkeys',
    color: (document.getElementById('inp-razer-color')?.value || '#00D2FF').toUpperCase(),
    secondary_color: (document.getElementById('inp-razer-sec')?.value || '#0044AA').toUpperCase(),
    fkeys_primary_color: (document.getElementById('inp-razer-fkeys-primary')?.value || '#00E676').toUpperCase(),
    fkeys_secondary_color: (document.getElementById('inp-razer-fkeys-secondary')?.value || '#FF1E2D').toUpperCase(),
    numrow_primary_color: (document.getElementById('inp-razer-numrow-primary')?.value || '#00D2FF').toUpperCase(),
    numrow_secondary_color: (document.getElementById('inp-razer-numrow-secondary')?.value || '#FF9900').toUpperCase(),
    brightness: parseInt(document.getElementById('sl-razer-br')?.value || '85', 10),
    speed: parseInt(document.getElementById('sl-razer-spd')?.value || '5', 10),
    log_event: !!logEvent,
    ...(extraPayload || {})
  };
  document.getElementById('lbl-razer-hex') && (document.getElementById('lbl-razer-hex').textContent = payload.color);
  document.getElementById('lbl-razer-fkeys-pri') && (document.getElementById('lbl-razer-fkeys-pri').textContent = payload.fkeys_primary_color);
  document.getElementById('lbl-razer-fkeys-sec') && (document.getElementById('lbl-razer-fkeys-sec').textContent = payload.fkeys_secondary_color);
  document.getElementById('lbl-razer-numrow-pri') && (document.getElementById('lbl-razer-numrow-pri').textContent = payload.numrow_primary_color);
  document.getElementById('lbl-razer-numrow-sec') && (document.getElementById('lbl-razer-numrow-sec').textContent = payload.numrow_secondary_color);
  document.getElementById('lbl-razer-br') && (document.getElementById('lbl-razer-br').textContent = `${payload.brightness}%`);
  document.getElementById('lbl-razer-spd') && (document.getElementById('lbl-razer-spd').textContent = String(payload.speed));
  updateRazerBarsPreview(payload);

  const dispatch = () => {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
  };
  if (_razerSendTimer) { clearTimeout(_razerSendTimer); _razerSendTimer = null; }
  if (immediate) dispatch(); else _razerSendTimer = setTimeout(dispatch, 65);
}

function reconnectRazer() {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'reconnect_razer' }));
  }
}

function forceRazerDirectUsbMode() {
  initAudio();
  playCockpitSound('chirp');
  const sel = document.getElementById('sel-razer-mode');
  if (sel) sel.value = 'razer_usb';
  sendRazerSettings(true, true);
}

// ---------------- SCANNER & GESTOR DE CONFLITOS RGB (TECLADOS / JOYSTICKS / MONITORES) ----------------
let rgbConflictsReport = null;

function openRgbConflictScanner() {
  switchTab('lighting');
  setTimeout(() => {
    const p = document.getElementById('sc-rgb-scanner-panel');
    if (p) p.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, 60);
}

function scanRgbConflicts(silent = false) {
  if (!silent) {
    initAudio();
    playCockpitSound('click');
    const fb = document.getElementById('sc-rgb-scanner-feedback');
    if (fb) {
      fb.className = 'sc-rgb-feedback';
      fb.textContent = '🔍 A verificar processos ativos, serviços Windows e Iluminação Dinâmica...';
    }
  }
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'scan_rgb_conflicts' }));
  }
}

function stopRgbConflict(conflictId, nameLabel, isWinSetting = false) {
  initAudio();
  const promptTxt = isWinSetting
    ? `Desativar "${nameLabel}" no Windows 11 agora?\n\nIsto define AmbientLightingEnabled = 0 para o SC COMMANDER controlar os teclados e monitores sem interferência do Windows.`
    : `Fechar / parar "${nameLabel}" agora?\n\nO SC COMMANDER vai encerrar os processos e serviços deste controlador RGB e retomar imediatamente as luzes do teclado, tapete e joystick.`;
  if (!confirm(promptTxt)) return;
  playCockpitSound('chirp');
  const fb = document.getElementById('sc-rgb-scanner-feedback');
  if (fb) {
    fb.className = 'sc-rgb-feedback';
    fb.textContent = `⏳ A desativar ${nameLabel} e a retomar controlo das luzes...`;
  }
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'stop_rgb_conflict', conflict_id: conflictId }));
  }
}

function openWinLightingSettings() {
  initAudio();
  playCockpitSound('click');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'open_win_lighting_settings' }));
  }
}

function copyRgbConflictsReport() {
  initAudio();
  playCockpitSound('chirp');
  const rep = rgbConflictsReport || { total_conflicts: 0, conflicts: [] };
  const lines = [
    `SC COMMANDER — Relatório de Controladores RGB (${rep.scanned_at || 'agora'})`,
    `Modo Administrador: ${rep.is_admin ? 'SIM' : 'NÃO'}`,
    `Total de conflitos detetados: ${rep.total_conflicts || 0}`,
    ''
  ];
  if (!rep.conflicts || !rep.conflicts.length) {
    lines.push('✅ Nenhum programa externo detetado a controlar luzes de teclados, joysticks ou monitores.');
  } else {
    rep.conflicts.forEach((c, i) => {
      const procs = Array.isArray(c.processes) && c.processes.length ? c.processes.join(', ') : (c.process || '');
      const svcs = Array.isArray(c.services) && c.services.length ? ` | Serviços: ${c.services.join(', ')}` : '';
      lines.push(`${i + 1}. [${c.scope_label || c.scope}] ${c.name} (${procs}${svcs})`);
      lines.push(`   Dica: ${c.tip}`);
    });
  }
  navigator.clipboard?.writeText(lines.join('\n')).catch(() => {});
  const fb = document.getElementById('sc-rgb-scanner-feedback');
  if (fb) {
    fb.className = 'sc-rgb-feedback ok';
    fb.textContent = '📋 Relatório copiado para a área de transferência!';
  }
}

function onRgbConflictActionResult(data) {
  if (!data) return;
  const fb = document.getElementById('sc-rgb-scanner-feedback');
  if (fb) {
    fb.className = 'sc-rgb-feedback ' + (data.ok ? 'ok' : 'err');
    fb.textContent = (data.ok ? '✅ ' : '⚠️ ') + (data.message || 'Ação concluída.');
  }
  playCockpitSound(data.ok ? 'chirp' : 'alert');
}

function applyRgbConflictsReport(report) {
  if (!report) return;
  rgbConflictsReport = report;
  const conflicts = Array.isArray(report.conflicts) ? report.conflicts : [];
  const total = conflicts.length;
  const sum = report.summary || {};
  const kbCnt = Number(sum.keyboard_count ?? conflicts.filter(c => c.scope === 'keyboard' || c.scope === 'all').length);
  const joyCnt = Number(sum.joystick_count ?? conflicts.filter(c => c.scope === 'joystick' || c.scope === 'all').length);
  const monCnt = Number(sum.monitor_count ?? conflicts.filter(c => c.scope === 'monitor' || c.scope === 'all').length);

  const panel = document.getElementById('sc-rgb-scanner-panel');
  if (panel) {
    panel.classList.toggle('has-conflicts', total > 0);
    panel.classList.toggle('all-clear', total === 0);
  }

  // Resumo compacto na aba Luzes RGB: apenas "Foram encontrados X conflitos" (clicar abre o popup!)
  const summaryTxt = total === 0
    ? '✅ Foram encontrados 0 conflitos'
    : (total === 1 ? '⚠️ Foi encontrado 1 conflito' : `⚠️ Foram encontrados ${total} conflitos`);
  const triggerBtn = document.getElementById('sc-rgb-conflicts-trigger');
  const triggerTxt = document.getElementById('sc-rgb-conflicts-summary-txt');
  const compactMsg = document.getElementById('sc-rgb-compact-msg');
  if (triggerBtn) triggerBtn.classList.toggle('has-conflicts', total > 0);
  if (triggerTxt) triggerTxt.textContent = summaryTxt;
  if (compactMsg) {
    compactMsg.textContent = `${summaryTxt} — Clica para abrir`;
    compactMsg.style.color = total > 0 ? '#ffd57a' : '#6ee7b7';
  }

  const adminPill = document.getElementById('sc-rgb-admin-pill');
  if (adminPill && typeof report.is_admin === 'boolean') {
    adminPill.className = 'sc-status-pill ' + (report.is_admin ? 'online' : 'warn');
    adminPill.textContent = report.is_admin ? '🛡️ MODO ADMIN' : '⚠️ SEM ADMIN';
    adminPill.title = report.is_admin
      ? 'A executar como Administrador (pode parar serviços RGB e usar USB HID Direto)'
      : 'Executa como Administrador para conseguir parar serviços RGB em segundo plano';
  }

  const timeEl = document.getElementById('sc-rgb-scan-time');
  if (timeEl && report.scanned_at) timeEl.textContent = `Verificado: ${report.scanned_at}`;

  const setScope = (id, label, count) => {
    const el = document.getElementById(id);
    if (!el) return;
    if (count === 0) {
      el.className = 'sc-scope-pill';
      el.textContent = `${label}: ✅ LIVRE`;
    } else {
      el.className = 'sc-scope-pill ' + (count >= 2 ? 'danger' : 'warn');
      el.textContent = `${label}: ⚠️ ${count} app${count > 1 ? 's' : ''} a competir`;
    }
  };
  setScope('sc-scope-kb', '⌨️ Teclados & Tapetes', kbCnt);
  setScope('sc-scope-joy', '🕹️ Joysticks / HOTAS', joyCnt);
  setScope('sc-scope-mon', '🖥️ Monitores Ambilight', monCnt);

  // Badge rápido no card X56 RGB quando existem conflitos
  const dashBtn = document.getElementById('dash-joystick-rgb-conflict-btn');
  if (dashBtn) {
    if (total > 0) {
      dashBtn.classList.remove('hidden');
      dashBtn.textContent = total === 1 ? '⚠️ 1 Conflito' : `⚠️ ${total} Conflitos`;
    } else {
      dashBtn.classList.add('hidden');
    }
  }

  const listEl = document.getElementById('sc-rgb-conflicts-list');
  if (!listEl) return;

  if (total === 0) {
    listEl.innerHTML = `
      <div class="sc-rgb-clear-card">
        ✅ <strong>Foram encontrados 0 conflitos!</strong> Nenhum programa ou serviço externo detetado a controlar as luzes dos teclados, tapetes, joysticks/HOTAS ou monitores. O <strong>SC COMMANDER</strong> tem controlo exclusivo.
      </div>`;
    return;
  }

  listEl.innerHTML = conflicts.map(c => {
    const isWin = c.kind === 'windows_setting' || c.id === 'windows_dynamic_lighting';
    const isRazerChroma = c.id === 'razer_chroma' || c.id === 'razer_synapse';
    const sevHigh = c.severity === 'high';
    const procList = Array.isArray(c.processes) && c.processes.length ? c.processes.join(', ') : (c.process || '');
    const svcList = Array.isArray(c.services) && c.services.length ? c.services.join(', ') : '';
    const metaParts = [];
    if (procList) metaParts.push(`Processo(s): ${procList}`);
    if (svcList) metaParts.push(`Serviço(s): ${svcList}`);
    const safeId = _pdfEscapeHtml(c.id || '');
    const safeNameJs = String(c.name || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'");
    const stopBtnLabel = isWin
      ? '⚡ Desativar no Windows'
      : (isRazerChroma ? '🛑 Fechar Apenas Chroma' : '🛑 Parar / Desativar Agora');
    const btnHtml = c.can_stop && c.id
      ? `<button type="button" class="sc-rgb-stop-btn ${isWin ? 'win' : ''}" onclick="stopRgbConflict('${safeId}', '${_pdfEscapeHtml(safeNameJs)}', ${isWin ? 'true' : 'false'})">${stopBtnLabel}</button>`
      : '';
    return `
      <div class="sc-rgb-conflict-card ${sevHigh ? 'high' : ''}">
        <div class="sc-rgb-conflict-info">
          <div class="sc-rgb-conflict-head">
            <span class="sc-mini-chip ${sevHigh ? 'alert' : 'warn'}">${_pdfEscapeHtml(c.scope_label || c.scope || 'RGB')}</span>
            <span class="sc-rgb-conflict-name">${_pdfEscapeHtml(c.name)}</span>
          </div>
          ${metaParts.length ? `<div class="sc-rgb-conflict-meta">${_pdfEscapeHtml(metaParts.join(' • '))}</div>` : ''}
          <div class="sc-rgb-conflict-tip">💡 ${_pdfEscapeHtml(c.tip || '')}</div>
        </div>
        ${btnHtml}
      </div>`;
  }).join('');
}

function openRgbConflictsModal() {
  initAudio();
  playCockpitSound('chirp');
  const modal = document.getElementById('rgb-conflicts-modal');
  if (modal) modal.classList.add('active');
  scanRgbConflicts(false);
}

function closeRgbConflictsModal() {
  const modal = document.getElementById('rgb-conflicts-modal');
  if (modal) modal.classList.remove('active');
}

// ---------------- PHILIPS AMBILIGHT / AMBIGLOW UI ----------------
function onAmbilightModeUiChange() {
  const mode = document.getElementById('sel-ambi-mode')?.value || 'auto';
  const lanRow = document.getElementById('ambi-lan-row');
  if (lanRow) {
    lanRow.style.display = (mode === 'hid_lamparray' || mode === 'openrgb') ? 'none' : 'flex';
  }
}

function _shouldShowAmbilightSection() {
  return !!(ambilightState.has_ambilight_monitor || ambilightState.connected || forceShowAmbilightManual);
}

function toggleManualAmbilightReveal() {
  forceShowAmbilightManual = !forceShowAmbilightManual;
  _syncAmbilightVisibilityUI();
}

function _syncAmbilightVisibilityUI() {
  const showAmbi = _shouldShowAmbilightSection();
  const card = document.getElementById('card-philips-ambilight');
  const grid = document.getElementById('sc-hw-lighting-grid');
  const btnManual = document.getElementById('btn-show-manual-ambilight');
  const chipsEl = document.getElementById('sc-detected-monitors-chips');

  if (card) card.style.display = showAmbi ? '' : 'none';
  if (grid) grid.classList.toggle('no-ambilight', !showAmbi);
  if (btnManual) {
    const hasHw = !!(ambilightState.has_ambilight_monitor || ambilightState.connected);
    btnManual.classList.toggle('hidden', hasHw);
    btnManual.textContent = forceShowAmbilightManual ? '➖ Ocultar Ambilight Manual' : '➕ Configurar Ambilight LAN/Hue';
  }

  if (chipsEl) {
    const mons = Array.isArray(ambilightState.detected_monitors) ? ambilightState.detected_monitors : [];
    if (!mons.length) {
      chipsEl.innerHTML = '<span class="sc-hw-chip">Nenhum monitor com Ambilight detetado (secção Ambilight ocultada automaticamente)</span>';
    } else {
      const parts = mons.map(m => {
        if (m.has_ambilight) {
          const extra = m.lamp_count ? ` • ✨ Ambiglow (${m.lamp_count} LEDs)` : ' • ✨ Ambilight/Ambiglow';
          return `<span class="sc-hw-chip ambi" title="${_pdfEscapeHtml(m.ambilight_reason || '')}">🖥️ ${_pdfEscapeHtml(m.display_name)}${extra}</span>`;
        }
        return `<span class="sc-hw-chip">🖥️ ${_pdfEscapeHtml(m.display_name)} (sem Ambilight)</span>`;
      });
      if (!ambilightState.has_ambilight_monitor && !ambilightState.connected) {
        parts.push('<span class="sc-hw-chip" style="color:var(--mil-amber); border-color:rgba(240,164,38,0.4);">Secção Ambilight oculta (monitor sem luz ambiente)</span>');
      }
      chipsEl.innerHTML = parts.join('');
    }
  }

  // Re-renderiza as regras reativas se a visibilidade do Ambilight mudou (mostra/oculta checkbox 🖥️ PH!)
  if (_lastAmbiVisibleFlag !== showAmbi) {
    _lastAmbiVisibleFlag = showAmbi;
    _lastRulesStructureSig = '';
    renderReactiveRulesList();
  }
}

function applyAmbilightStatus(data) {
  if (!data) return;
  ambilightState = { ...ambilightState, ...data };
  _syncAmbilightVisibilityUI();

  const pill = document.getElementById('ambilight-status-pill');
  const msg = document.getElementById('ambilight-status-msg');
  if (pill) {
    if (ambilightState.status === 'ready') {
      pill.className = 'sc-status-pill online';
      pill.textContent = `● ${(ambilightState.backend || 'PHILIPS').toUpperCase()} ATIVO`;
    } else if (ambilightState.status === 'disabled') {
      pill.className = 'sc-status-pill';
      pill.textContent = '● DESATIVADO';
    } else {
      pill.className = 'sc-status-pill warn';
      pill.textContent = '● A PROCURAR MONITOR';
    }
  }
  if (msg && ambilightState.message) msg.textContent = ambilightState.message;

  const chkEn = document.getElementById('chk-ambi-enabled');
  const selMode = document.getElementById('sel-ambi-mode');
  const inpHost = document.getElementById('inp-ambi-host');
  const inpPort = document.getElementById('inp-ambi-port');
  const inpGrp = document.getElementById('inp-ambi-group');
  const selSty = document.getElementById('sel-ambi-style');
  const inpCol = document.getElementById('inp-ambi-color');
  const inpSec = document.getElementById('inp-ambi-sec');
  const lblHex = document.getElementById('lbl-ambi-hex');
  const slBr = document.getElementById('sl-ambi-br');
  const lblBr = document.getElementById('lbl-ambi-br');
  const slSpd = document.getElementById('sl-ambi-spd');
  const lblSpd = document.getElementById('lbl-ambi-spd');
  const ruleLbl = document.getElementById('ambilight-active-rule-lbl');
  const bkLbl = document.getElementById('ambilight-backend-lbl');
  const bezel = document.getElementById('ambilight-preview-bezel');

  if (chkEn) chkEn.checked = !!ambilightState.enabled;
  if (selMode && ambilightState.mode) selMode.value = ambilightState.mode;
  if (inpHost && document.activeElement !== inpHost) inpHost.value = ambilightState.host || '';
  if (inpPort && document.activeElement !== inpPort) inpPort.value = ambilightState.port || 1925;
  if (inpGrp && document.activeElement !== inpGrp) inpGrp.value = ambilightState.group_id || '1';
  if (selSty && ambilightState.manual_style) selSty.value = ambilightState.manual_style;
  if (inpCol && ambilightState.color && document.activeElement !== inpCol) inpCol.value = ambilightState.color;
  if (inpSec && ambilightState.secondary_color && document.activeElement !== inpSec) inpSec.value = ambilightState.secondary_color;
  if (lblHex) lblHex.textContent = (ambilightState.color || '#00D2FF').toUpperCase();
  if (slBr && document.activeElement !== slBr) slBr.value = ambilightState.brightness ?? 90;
  if (lblBr) lblBr.textContent = `${ambilightState.brightness ?? 90}%`;
  if (slSpd && document.activeElement !== slSpd) slSpd.value = ambilightState.speed ?? 5;
  if (lblSpd) lblSpd.textContent = String(ambilightState.speed ?? 5);
  if (ruleLbl) ruleLbl.textContent = `Ativo: ${ambilightState.active_rule || 'Manual'} (${ambilightState.style || 'solid'})`;
  if (bkLbl) bkLbl.textContent = `Protocolo: ${ambilightState.backend || ambilightState.mode || 'auto'}`;
  if (bezel) {
    const c1 = ambilightState.color || '#00D2FF';
    const c2 = ambilightState.secondary_color || '#003388';
    bezel.style.background = `linear-gradient(135deg, ${c1}, ${c2})`;
    bezel.style.boxShadow = `0 0 24px ${c1}88`;
  }
  onAmbilightModeUiChange();
}

function sendAmbilightSettings(immediate = false, logEvent = false) {
  const apiKeyVal = (document.getElementById('inp-ambi-apikey')?.value || '').trim();
  const payload = {
    type: 'set_ambilight_settings',
    enabled: !!document.getElementById('chk-ambi-enabled')?.checked,
    mode: document.getElementById('sel-ambi-mode')?.value || 'auto',
    host: (document.getElementById('inp-ambi-host')?.value || '').trim(),
    port: parseInt(document.getElementById('inp-ambi-port')?.value || '1925', 10) || 1925,
    group_id: (document.getElementById('inp-ambi-group')?.value || '1').trim() || '1',
    style: document.getElementById('sel-ambi-style')?.value || 'solid',
    color: (document.getElementById('inp-ambi-color')?.value || '#00D2FF').toUpperCase(),
    secondary_color: (document.getElementById('inp-ambi-sec')?.value || '#003388').toUpperCase(),
    brightness: parseInt(document.getElementById('sl-ambi-br')?.value || '90', 10),
    speed: parseInt(document.getElementById('sl-ambi-spd')?.value || '5', 10),
    log_event: !!logEvent
  };
  if (apiKeyVal) payload.api_key = apiKeyVal;

  document.getElementById('lbl-ambi-hex') && (document.getElementById('lbl-ambi-hex').textContent = payload.color);
  document.getElementById('lbl-ambi-br') && (document.getElementById('lbl-ambi-br').textContent = `${payload.brightness}%`);
  document.getElementById('lbl-ambi-spd') && (document.getElementById('lbl-ambi-spd').textContent = String(payload.speed));
  const bezel = document.getElementById('ambilight-preview-bezel');
  if (bezel) {
    bezel.style.background = `linear-gradient(135deg, ${payload.color}, ${payload.secondary_color})`;
    bezel.style.boxShadow = `0 0 24px ${payload.color}88`;
  }

  const dispatch = () => {
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(payload));
  };
  if (_ambiSendTimer) { clearTimeout(_ambiSendTimer); _ambiSendTimer = null; }
  if (immediate) dispatch(); else _ambiSendTimer = setTimeout(dispatch, 80);
}

function rescanAmbilight() {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'rescan_ambilight' }));
  }
}

function applyQuickRazerColor(primary, secondary) {
  initAudio();
  playCockpitSound('click');
  const c1 = document.getElementById('inp-razer-color');
  const c2 = document.getElementById('inp-razer-sec');
  if (c1) c1.value = primary;
  if (c2 && secondary) c2.value = secondary;
  sendRazerSettings(true, true);
}

function applyQuickAmbiColor(primary, secondary) {
  initAudio();
  playCockpitSound('click');
  const c1 = document.getElementById('inp-ambi-color');
  const c2 = document.getElementById('inp-ambi-sec');
  if (c1) c1.value = primary;
  if (c2 && secondary) c2.value = secondary;
  sendAmbilightSettings(true, true);
}

function applyGlobalLightTheme(primary, secondary, label, forceBr) {
  initAudio();
  playCockpitSound('chirp');
  const r1 = document.getElementById('inp-razer-color');
  const r2 = document.getElementById('inp-razer-sec');
  const rBr = document.getElementById('sl-razer-br');
  if (r1) r1.value = primary;
  if (r2) r2.value = secondary || primary;
  if (typeof forceBr === 'number' && rBr) rBr.value = String(forceBr);
  sendRazerSettings(true, false);

  const a1 = document.getElementById('inp-ambi-color');
  const a2 = document.getElementById('inp-ambi-sec');
  const aBr = document.getElementById('sl-ambi-br');
  if (a1) a1.value = primary;
  if (a2) a2.value = secondary || primary;
  if (typeof forceBr === 'number' && aBr) aBr.value = String(forceBr);
  sendAmbilightSettings(true, false);

  if (typeof applyX56RgbPreset === 'function') {
    applyX56RgbPreset(primary, typeof forceBr === 'number' ? forceBr : null, label || 'Global Sync');
  }
  appendLog(new Date().toTimeString().slice(0, 8), 'Sync Global RGB & Ambilight', `Tema "${label || primary}" aplicado a Razer + Philips + X56.`);
}

function scrollToRgbScanner() {
  openRgbConflictsModal();
}

function toggleReactiveRulesPanel(forceExpand) {
  const card = document.getElementById('sc-rules-card');
  if (!card) return;
  initAudio();
  playCockpitSound('click');
  const nextCollapsed = (typeof forceExpand === 'boolean') ? !forceExpand : !card.classList.contains('mg-collapsed');
  card.classList.toggle('mg-collapsed', nextCollapsed);
  _syncReactiveRulesToggleBtn();
}

function _syncReactiveRulesToggleBtn() {
  const card = document.getElementById('sc-rules-card');
  const btn = document.getElementById('btn-toggle-reactive-rules');
  const sub = document.getElementById('sc-rules-count-sub');
  const n = (reactiveLightingState.rules || []).length;
  const isCol = !!(card && card.classList.contains('mg-collapsed'));
  const suffix = n > 0 ? ` (${n})` : '';
  if (btn) btn.textContent = isCol ? `▼ Expandir Regras${suffix}` : `▲ Recolher Regras${suffix}`;
  if (sub) sub.textContent = isCol ? `${n || 0} REGRAS • RECOLHIDO` : `${n || 0} REGRAS • EXPANDIDO`;
}

// ---------------- GLOBAL MOBIGLAS CARD MINIMIZE / EXPAND (v6.6.0) ----------------
const _MFD_COLLAPSE_STORAGE_KEY = 'sc_commander_mfd_collapsed_v66';

function _loadMfdCollapsedMap() {
  try {
    return JSON.parse(localStorage.getItem(_MFD_COLLAPSE_STORAGE_KEY) || '{}') || {};
  } catch (_) {
    return {};
  }
}

function _saveMfdCollapsedMap(map) {
  try {
    localStorage.setItem(_MFD_COLLAPSE_STORAGE_KEY, JSON.stringify(map || {}));
  } catch (_) {}
}

function toggleMfdCardCollapse(btnOrCard) {
  const card = btnOrCard?.classList && (btnOrCard.classList.contains('mg-glass-panel') || btnOrCard.classList.contains('glass-panel'))
    ? btnOrCard
    : btnOrCard?.closest?.('.mg-glass-panel, .glass-panel');
  if (!card) return;
  if (card.id === 'sc-rules-card') {
    toggleReactiveRulesPanel();
    return;
  }
  initAudio();
  playCockpitSound('click');
  const collapsed = card.classList.toggle('mg-collapsed');
  if (card.id) {
    const map = _loadMfdCollapsedMap();
    if (collapsed) map[card.id] = true;
    else delete map[card.id];
    _saveMfdCollapsedMap(map);
  }
}

function restoreMfdCardCollapseStates() {
  const map = _loadMfdCollapsedMap();
  Object.entries(map).forEach(([id, isCol]) => {
    if (!isCol || id === 'sc-rules-card') return;
    const card = document.getElementById(id);
    if (card && (card.classList.contains('mg-glass-panel') || card.classList.contains('glass-panel'))) {
      card.classList.add('mg-collapsed');
    }
  });
  _syncReactiveRulesToggleBtn();
}

// ---------------- REACTIVE RULES EDITOR (PERSONAL DAMAGE / VEHICLE DAMAGE / ETC.) ----------------
function applyReactiveLightingStatus(data) {
  if (!data) return;
  reactiveLightingState = {
    ...reactiveLightingState,
    ...data,
    rules: Array.isArray(data.rules) ? data.rules : reactiveLightingState.rules
  };

  const chk = document.getElementById('chk-reactive-master');
  if (chk) chk.checked = !!reactiveLightingState.reactive_enabled;

  const badge = document.getElementById('reactive-active-rule-badge');
  if (badge) {
    badge.textContent = `Ativa: ${reactiveLightingState.active_rule_name || 'Modo Manual'}`;
  }

  // Evita recriar DOM se o utilizador estiver a arrastar um seletor de cor; apenas destaca a linha ativa!
  const sig = JSON.stringify(reactiveLightingState.rules.map(r => [
    r.id, r.enabled, r.threshold, r.color, r.secondary_color, r.style, r.speed, r.brightness, r.targets
  ]));
  const activeTag = document.activeElement?.tagName;
  const editingInside = document.getElementById('reactive-rules-list')?.contains(document.activeElement);
  if (sig !== _lastRulesStructureSig && !(editingInside && (activeTag === 'INPUT' || activeTag === 'SELECT'))) {
    _lastRulesStructureSig = sig;
    renderReactiveRulesList();
  } else {
    document.querySelectorAll('.reactive-rule-row').forEach(row => {
      row.classList.toggle('active-now', row.dataset.ruleId === reactiveLightingState.active_rule_id);
    });
  }
}

function renderReactiveRulesList() {
  const cont = document.getElementById('reactive-rules-list');
  if (!cont) return;
  const rules = reactiveLightingState.rules || [];
  _syncReactiveRulesToggleBtn();
  if (!rules.length) {
    cont.innerHTML = '<div style="font-size:11.5px; color:var(--text-dim); padding:10px;">A carregar regras de iluminação reativa...</div>';
    return;
  }

  cont.innerHTML = rules.map((r, idx) => {
    const isAct = r.id === reactiveLightingState.active_rule_id;
    const styleOpts = LIGHT_STYLE_OPTIONS.map(opt =>
      `<option value="${opt.id}" ${opt.id === r.style ? 'selected' : ''}>${opt.label}</option>`
    ).join('');
    const thrHtml = r.has_threshold
      ? `<div style="display:flex; align-items:center; gap:3px;" title="Limiar para disparar esta regra">
           <input type="number" class="form-input" style="width:52px; padding:3px 5px; font-size:11px; text-align:right;" value="${r.threshold}" min="1" max="100" onchange="onReactiveRuleFieldChanged('${r.id}', 'threshold', Number(this.value))">
           <span style="font-family:var(--font-mono); font-size:10px; color:var(--text-dim);">${_pdfEscapeHtml(r.threshold_unit || '%')}</span>
         </div>`
      : `<span style="font-family:var(--font-mono); font-size:10px; color:var(--text-dim); text-align:center;">AUTO</span>`;
    const tgt = r.targets || {};

    return `
      <div class="reactive-rule-row ${isAct ? 'active-now' : ''} ${r.enabled ? '' : 'disabled'}" data-rule-id="${r.id}" style="border-left-color: ${r.color};">
        <div style="display:flex; flex-direction:column; align-items:center; gap:2px;">
          <input type="checkbox" ${r.enabled ? 'checked' : ''} onchange="onReactiveRuleFieldChanged('${r.id}', 'enabled', this.checked)" title="Ativar/Desativar regra" style="accent-color:var(--sc-cyan); cursor:pointer;">
          <span style="font-family:var(--font-mono); font-size:9px; color:var(--text-dim);">#${idx + 1}</span>
        </div>

        <div class="reactive-rule-meta">
          <div class="reactive-rule-name"><span>${_pdfEscapeHtml(r.icon || '⚡')}</span><span>${_pdfEscapeHtml(r.name)}</span></div>
          <div class="reactive-rule-desc">${_pdfEscapeHtml(r.description || '')}</div>
        </div>

        ${thrHtml}

        <div style="display:flex; align-items:center; gap:4px;" title="Cor Primária e Cor Secundária">
          <input type="color" class="x56-color-input" value="${r.color}" onchange="onReactiveRuleFieldChanged('${r.id}', 'color', this.value.toUpperCase())" title="Cor Primária">
          <input type="color" class="x56-color-input" value="${r.secondary_color || '#001133'}" onchange="onReactiveRuleFieldChanged('${r.id}', 'secondary_color', this.value.toUpperCase())" title="Cor Secundária">
        </div>

        <select class="form-input" style="padding:3px 6px; font-size:11px;" onchange="onReactiveRuleFieldChanged('${r.id}', 'style', this.value)">
          ${styleOpts}
        </select>

        <div style="display:flex; flex-direction:column; gap:2px; font-family:var(--font-mono); font-size:9.5px; color:var(--text-secondary);">
          <label style="display:flex; align-items:center; justify-content:space-between; gap:4px;">
            <span>☀️ ${r.brightness}%</span>
            <input type="range" min="10" max="100" value="${r.brightness}" style="width:62px;" onchange="onReactiveRuleFieldChanged('${r.id}', 'brightness', Number(this.value))">
          </label>
          <label style="display:flex; align-items:center; justify-content:space-between; gap:4px;">
            <span>⚡ V${r.speed}</span>
            <input type="range" min="1" max="10" value="${r.speed}" style="width:62px;" onchange="onReactiveRuleFieldChanged('${r.id}', 'speed', Number(this.value))">
          </label>
        </div>

        <div class="reactive-targets-wrap">
          <label class="reactive-target-chk" title="Aplicar ao Teclado Razer Chroma">
            <input type="checkbox" ${tgt.razer ? 'checked' : ''} onchange="onReactiveRuleTargetChanged('${r.id}', 'razer', this.checked)">⌨️ RZ
          </label>
          ${_shouldShowAmbilightSection() ? `<label class="reactive-target-chk" title="Aplicar ao Monitor Philips Ambilight">
            <input type="checkbox" ${tgt.ambilight ? 'checked' : ''} onchange="onReactiveRuleTargetChanged('${r.id}', 'ambilight', this.checked)">🖥️ PH
          </label>` : ''}
          <label class="reactive-target-chk" title="Aplicar ao HOTAS Logitech X56 RGB">
            <input type="checkbox" ${tgt.x56 ? 'checked' : ''} onchange="onReactiveRuleTargetChanged('${r.id}', 'x56', this.checked)">🕹️ X56
          </label>
        </div>

        <button type="button" class="btn-secondary" style="padding:4px 8px; font-size:10.5px;" onclick="previewReactiveRule('${r.id}')" title="Testar esta regra agora no teclado Razer, monitor Philips e X56">▶ Testar</button>
      </div>`;
  }).join('');
}

function _persistReactiveLightingConfig(immediate = false, logEvent = false) {
  const dispatch = () => {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({
        type: 'set_reactive_lighting_config',
        reactive_enabled: !!reactiveLightingState.reactive_enabled,
        rules: reactiveLightingState.rules,
        log_event: !!logEvent
      }));
    }
  };
  if (_reactiveSendTimer) { clearTimeout(_reactiveSendTimer); _reactiveSendTimer = null; }
  if (immediate) dispatch(); else _reactiveSendTimer = setTimeout(dispatch, 120);
}

function onReactiveMasterToggle(enabled) {
  initAudio();
  playCockpitSound('chirp');
  reactiveLightingState.reactive_enabled = !!enabled;
  _persistReactiveLightingConfig(true, true);
}

function onReactiveRuleFieldChanged(ruleId, field, value) {
  const rule = (reactiveLightingState.rules || []).find(r => r.id === ruleId);
  if (!rule) return;
  rule[field] = value;
  if (field === 'color' || field === 'enabled' || field === 'brightness' || field === 'speed') {
    _lastRulesStructureSig = '';
    renderReactiveRulesList();
  }
  _persistReactiveLightingConfig(false, false);
}

function onReactiveRuleTargetChanged(ruleId, targetKey, checked) {
  const rule = (reactiveLightingState.rules || []).find(r => r.id === ruleId);
  if (!rule) return;
  if (!rule.targets) rule.targets = { razer: true, ambilight: true, x56: false };
  rule.targets[targetKey] = !!checked;
  _persistReactiveLightingConfig(true, false);
}

function previewReactiveRule(ruleId) {
  initAudio();
  playCockpitSound('chirp');
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'preview_reactive_rule', rule_id: ruleId }));
  }
}

function resetReactiveRules() {
  if (!confirm('Restaurar todas as regras de luz reativas (danos pessoais, danos de veículos, mísseis, quantum, etc.) para as predefinições?')) return;
  initAudio();
  playCockpitSound('chirp');
  _lastRulesStructureSig = '';
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify({ type: 'reset_reactive_rules' }));
  }
}

// ==============================================================================
// INTEGRATED STAR INVENTORY (OCR AUTO-SWEEP + HOVER + THUMBNAILS + BACKEND SYNC)
// ==============================================================================
const SI_STORAGE_KEY = 'sc_commander_star_inventory_v2';
const SI_CAT_META = {
  armor:     { icon: '🛡️', label: 'Armadura' },
  weapon:    { icon: '🔫', label: 'Arma FPS' },
  ammo:      { icon: '🎯', label: 'Munição' },
  medical:   { icon: '💉', label: 'Médico' },
  ship_part: { icon: '⚙️', label: 'Comp. Nave' },
  cargo:     { icon: '📦', label: 'Carga / Loot' }
};
const SI_ZONE_LABELS = {
  EQUIPPED:  '🧍 Equipado',
  BACKPACK:  '🎒 Backpack',
  EXTERNAL:  '📦 External',
  WAREHOUSE: '🏙️ Warehouse',
  ELEVATOR:  '🟨 Elevator',
  SHIP:      '🛸 Nave',
  UNKNOWN:   '📍 Local'
};
const SI_SLOT_META = {
  undersuit:   { ph: 'UNDERSUIT',  icon: '🧍', label: 'Undersuit' },
  helmet:      { ph: 'HELMET',     icon: '🪖', label: 'Helmet' },
  visor:       { ph: 'VISOR',      icon: '🥽', label: 'Visor / Eyewear' },
  core:        { ph: 'CORE',       icon: '🛡️', label: 'Core / Peito' },
  arms:        { ph: 'ARMS',       icon: '💪', label: 'Arms' },
  legs:        { ph: 'LEGS',       icon: '🦵', label: 'Legs' },
  backpack:    { ph: 'BACKPACK',   icon: '🎒', label: 'Backpack' },
  primary1:    { ph: 'PRIMARY 1',  icon: '🔫', label: 'Primary Weapon 1' },
  primary2:    { ph: 'PRIMARY 2',  icon: '🔫', label: 'Primary Weapon 2' },
  sidearm:     { ph: 'SIDEARM',    icon: '🔫', label: 'Sidearm / Pistol' },
  multitool:   { ph: 'MULTI-TOOL', icon: '🔧', label: 'Multi-Tool' },
  knife:       { ph: 'KNIFE',      icon: '🗡️', label: 'Knife / Melee' },
  mag1:        { ph: 'MAG 1',      icon: 'M1', label: 'Magazine 1' },
  mag2:        { ph: 'MAG 2',      icon: 'M2', label: 'Magazine 2' },
  mag3:        { ph: 'MAG 3',      icon: 'M3', label: 'Magazine 3' },
  mag4:        { ph: 'MAG 4',      icon: 'M4', label: 'Magazine 4' },
  consumable1: { ph: 'MED 1',      icon: '💉', label: 'Consumable 1' },
  consumable2: { ph: 'MED 2',      icon: '💉', label: 'Consumable 2' },
  consumable3: { ph: 'MED 3',      icon: '💉', label: 'Consumable 3' },
  consumable4: { ph: 'MED 4',      icon: '💉', label: 'Consumable 4' },
  throwable1:  { ph: 'GRENADE 1',  icon: '💣', label: 'Throwable 1' },
  throwable2:  { ph: 'GRENADE 2',  icon: '💣', label: 'Throwable 2' }
};

let starInventoryState = {
  items: [],
  loadout: {},
  category: 'all',
  source_label: 'Modo Rato OCR',
  scanning: false,
  hover_active: false,
  overlay_visible: false,
  status_msg: 'Modo Rato pronto — compatível com os 2 estilos de inventário do Star Citizen.',
  ocr_backend: 'WinRT Nativo',
  overlay_hotkey: 'ctrl+f10',
  scan_hotkey: 'ctrl+f12',
  maxRenderLimit: 120,
  viewStyle: (function() { try { return localStorage.getItem('sc_si_view_style') === 'full' ? 'full' : 'quick'; } catch (_) { return 'quick'; } })(),
  quickSub: (function() { try { return localStorage.getItem('sc_si_quick_sub') === 'weapons' ? 'weapons' : 'armor'; } catch (_) { return 'armor'; } })(),
  quickBpPage: 0,
  editingItemId: null,
  editingSlotKey: null
};

function _sendSI(payload) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(payload));
    return true;
  }
  return false;
}

function applyStarInventoryServerState(data) {
  if (!data) return;
  if (Array.isArray(data.items)) starInventoryState.items = data.items;
  if (data.loadout && typeof data.loadout === 'object') starInventoryState.loadout = data.loadout;
  starInventoryState.scanning = !!data.scanning;
  starInventoryState.hover_active = !!data.hover_active;
  starInventoryState.overlay_visible = !!data.overlay_visible;
  if (data.status_msg) starInventoryState.status_msg = data.status_msg;
  if (data.source_label) starInventoryState.source_label = data.source_label;
  if (data.ocr_backend) starInventoryState.ocr_backend = data.ocr_backend;
  if (data.overlay_hotkey) starInventoryState.overlay_hotkey = data.overlay_hotkey;
  if (data.scan_hotkey) starInventoryState.scan_hotkey = data.scan_hotkey;
  if (data.catalog && typeof data.catalog === 'object') {
    starInventoryState.catalog = data.catalog;
    _renderStarInventoryCatalogSummary(data.catalog);
  }
  renderStarInventory();
}

let _siCatalogSearchTimer = null;

function _renderStarInventoryCatalogSummary(summary) {
  if (!summary) return;
  const pill = document.getElementById('si-cat-counts-pill');
  const banner = document.getElementById('si-cat-status-banner');
  const btnP4k = document.getElementById('btn-si-cat-p4k');
  const btnWiki = document.getElementById('btn-si-cat-wiki');
  const toggleBtn = document.getElementById('btn-si-toggle-catalog');

  const total = Number(summary.total || 0);
  const imgs = Number(summary.with_image || 0);
  if (pill) pill.textContent = `${total.toLocaleString('pt-PT')} ITENS • ${imgs.toLocaleString('pt-PT')} FOTOS`;
  if (toggleBtn && total > 0) {
    toggleBtn.textContent = `📚 Catálogo SC (${total.toLocaleString('pt-PT')})`;
  }
  if (banner && summary.status_msg) {
    banner.classList.remove('scanning', 'ok');
    if (summary.syncing) banner.classList.add('scanning');
    else if (total > 0) banner.classList.add('ok');
    banner.textContent = summary.status_msg;
  }
  if (btnP4k) btnP4k.disabled = !!summary.syncing;
  if (btnWiki) btnWiki.disabled = !!summary.syncing;
}

function toggleStarInventoryCatalog() {
  const drawer = document.getElementById('si-catalog-drawer');
  if (!drawer) return;
  initAudio();
  playCockpitSound('click');
  const nowHidden = drawer.classList.toggle('hidden');
  if (!nowHidden) {
    siCatalogFetchResults();
    const inp = document.getElementById('si-cat-search-input');
    if (inp) setTimeout(() => inp.focus(), 40);
  }
}

function siCatalogSyncP4k() {
  initAudio();
  playCockpitSound('chirp');
  const banner = document.getElementById('si-cat-status-banner');
  if (banner) {
    banner.className = 'si-scanner-status-banner scanning';
    banner.textContent = '🎮 A extrair catálogo oficial do Data.p4k na pasta do Star Citizen...';
  }
  _sendSI({ type: 'si_catalog_sync_p4k' });
}

function siCatalogSyncWiki() {
  initAudio();
  playCockpitSound('chirp');
  const banner = document.getElementById('si-cat-status-banner');
  if (banner) {
    banner.className = 'si-scanner-status-banner scanning';
    banner.textContent = '🌐 A sincronizar listas oficiais e imagens de starcitizen.fandom.com (Consumíveis, Armas, Armaduras, Mochilas)...';
  }
  _sendSI({ type: 'si_catalog_sync_wiki' });
}

function siEnrichMyItems() {
  initAudio();
  playCockpitSound('chirp');
  const replaceImgs = confirm(
    'Atualizar também as imagens existentes dos teus itens com as fotos limpas da Wiki?\n\n' +
    '• OK = Preenche descrições oficiais + substitui por fotos da Wiki quando disponíveis\n' +
    '• Cancelar = Mantém os teus recortes do ecrã e preenche apenas descrições e fotos em falta'
  );
  _sendSI({ type: 'si_enrich_my_items', replace_images: replaceImgs });
}

function siCatalogSearchDebounced() {
  if (_siCatalogSearchTimer) clearTimeout(_siCatalogSearchTimer);
  _siCatalogSearchTimer = setTimeout(siCatalogFetchResults, 160);
}

async function siCatalogFetchResults() {
  const grid = document.getElementById('si-catalog-grid');
  if (!grid) return;
  const q = (document.getElementById('si-cat-search-input')?.value || '').trim();
  const cat = document.getElementById('si-cat-filter-sel')?.value || 'all';
  const onlyImg = !!document.getElementById('si-cat-only-img')?.checked;
  try {
    const url = `/api/star-inventory/catalog/search?q=${encodeURIComponent(q)}&cat=${encodeURIComponent(cat)}&only_img=${onlyImg ? 'true' : 'false'}&limit=60`;
    const resp = await fetch(url, { cache: 'no-store' });
    if (!resp.ok) return;
    const data = await resp.json();
    if (data.summary) _renderStarInventoryCatalogSummary(data.summary);
    renderStarInventoryCatalog(data);
  } catch (_) {}
}

function renderStarInventoryCatalog(data) {
  const grid = document.getElementById('si-catalog-grid');
  const matchLbl = document.getElementById('si-cat-match-lbl');
  if (!grid) return;
  const items = Array.isArray(data?.items) ? data.items : [];
  const total = Number(data?.summary?.total || 0);
  const matched = Number(data?.matched || items.length);
  if (matchLbl) matchLbl.textContent = `${matched.toLocaleString('pt-PT')} encontrados`;

  if (!items.length) {
    grid.innerHTML = `
      <div class="si-empty-state" style="grid-column: 1 / -1;">
        <div style="font-size: 26px;">📚</div>
        <div style="font-family: var(--font-mono); font-size: 12px; font-weight: 700; color: #e6f7ff;">
          ${total === 0 ? 'Catálogo local ainda vazio' : 'Nenhum item corresponde à pesquisa'}
        </div>
        <div style="font-size: 11px; color: var(--text-secondary); max-width: 520px; line-height: 1.45;">
          ${total === 0
            ? 'Clica primeiro em <strong>🎮 Extrair do Jogo (Data.p4k)</strong> para carregar mais de 5.000 equipamentos oficiais da tua pasta do Star Citizen, e em <strong>🌐 Sincronizar Imagens Wiki</strong> para carregar as fotos de <em>starcitizen.fandom.com</em>!'
            : 'Tenta outro nome (ex.: Cruz, P4-AR, Morozov, MedPen, MacFlex) ou desmarca "Só com foto".'}
        </div>
      </div>`;
    return;
  }

  grid.innerHTML = items.map(it => {
    const cm = SI_CAT_META[it.category] || SI_CAT_META.cargo;
    const safeNameJs = String(it.name || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'");
    const thumbHtml = it.thumb_url
      ? `<img src="${_pdfEscapeHtml(it.thumb_url)}" loading="lazy" alt="${_pdfEscapeHtml(it.name)}" onerror="this.parentElement.textContent='${cm.icon}'">`
      : cm.icon;
    const slotBadge = (it.slot && SI_SLOT_META[it.slot])
      ? `<span class="si-reg-badge" style="color:#facc15;border-color:rgba(250,204,21,0.45);background:rgba(250,204,21,0.1);">${SI_SLOT_META[it.slot].ph}</span>`
      : '';
    const srcTag = it.source ? `<span class="si-cat-src-tag">${_pdfEscapeHtml(it.source)}</span>` : '';
    const descTxt = String(it.description || '').replace(/\n+/g, ' • ').trim();
    const resolveBtn = !it.thumb_url
      ? `<button type="button" class="btn-secondary" style="border-color:rgba(46,220,255,0.5);color:#7dd3fc;" onclick="siCatalogResolveImg('${_pdfEscapeHtml(safeNameJs)}', this)" title="Procurar foto real na Fandom Wiki / StarCitizen.tools">🔍 Foto</button>`
      : '';
    const equipBtn = it.slot
      ? `<button type="button" class="btn-secondary" style="border-color:rgba(56,226,157,0.55);color:#6ee7b7;" onclick="siCatalogAddItem('${_pdfEscapeHtml(safeNameJs)}', 'EQUIPPED', true)" title="Adicionar e equipar diretamente no slot ${SI_SLOT_META[it.slot]?.label || it.slot}">🧍 +Equipar</button>`
      : '';

    return `
      <div class="si-cat-card">
        <div class="si-cat-card-top">
          <div class="si-cat-thumb">${thumbHtml}</div>
          <div style="flex:1; min-width:0; display:flex; flex-direction:column; gap:4px;">
            <strong style="font-size: 11.5px; color: #f2fbff; line-height: 1.25; word-break: break-word;">${_pdfEscapeHtml(it.name)}</strong>
            <div style="display:flex; align-items:center; gap:4px; flex-wrap:wrap;">
              <span style="font-family:var(--font-mono); font-size:9px; color:var(--text-dim);">${cm.icon} ${cm.label}</span>
              ${slotBadge}
              ${srcTag}
            </div>
          </div>
        </div>
        ${descTxt ? `<div class="si-cat-desc" title="${_pdfEscapeHtml(descTxt)}">${_pdfEscapeHtml(descTxt)}</div>` : ''}
        <div class="si-cat-actions">
          <button type="button" class="btn-secondary" onclick="siCatalogAddItem('${_pdfEscapeHtml(safeNameJs)}', 'BACKPACK', false)" title="Adicionar à Backpack / Personal">🎒 +BP</button>
          ${equipBtn}
          <button type="button" class="btn-secondary" onclick="siCatalogAddItem('${_pdfEscapeHtml(safeNameJs)}', 'EXTERNAL', false)" title="Adicionar a External / Warehouse">📦 +Ext</button>
          ${resolveBtn}
        </div>
      </div>`;
  }).join('');
}

function siCatalogResolveImg(name, btnEl) {
  if (!name) return;
  initAudio();
  playCockpitSound('click');
  if (btnEl) {
    btnEl.disabled = true;
    btnEl.textContent = '⏳...';
  }
  _sendSI({ type: 'si_catalog_resolve_img', name });
}

function siCatalogAddItem(name, zone, equip) {
  if (!name) return;
  initAudio();
  playCockpitSound('chirp');
  _sendSI({ type: 'si_catalog_add_item', name, zone: zone || 'BACKPACK', equip: !!equip });
}

function resolveModalStarInventoryOnline() {
  const name = (document.getElementById('si-modal-name')?.value || '').trim();
  if (!name) {
    alert('Introduz primeiro o nome do item para procurar a foto e descrição oficial.');
    return;
  }
  initAudio();
  playCockpitSound('chirp');
  const btn = document.getElementById('btn-si-modal-wiki');
  if (btn) {
    btn.disabled = true;
    btn.textContent = '⏳ A procurar...';
  }
  _sendSI({
    type: 'si_catalog_resolve_img',
    name,
    item_id: starInventoryState.editingItemId || ''
  });
}

function onStarInventoryCatalogUpdated(data) {
  if (data?.summary) _renderStarInventoryCatalogSummary(data.summary);
  const drawer = document.getElementById('si-catalog-drawer');
  if (drawer && !drawer.classList.contains('hidden')) {
    siCatalogFetchResults();
  }
}

function onStarInventoryCatalogItemResolved(data) {
  if (data?.summary) _renderStarInventoryCatalogSummary(data.summary);
  const btn = document.getElementById('btn-si-modal-wiki');
  if (btn) {
    btn.disabled = false;
    btn.textContent = '🌐 Foto & Desc. Oficial';
  }
  const resolved = data?.item;
  const modal = document.getElementById('si-item-modal');
  if (modal && modal.classList.contains('active') && resolved) {
    const curName = (document.getElementById('si-modal-name')?.value || '').trim().toLowerCase();
    if (!data.item_id || data.item_id === starInventoryState.editingItemId || curName === String(data.name || '').toLowerCase()) {
      const imgBox = document.getElementById('si-modal-img-box');
      if (imgBox && resolved.thumb_url) {
        imgBox.innerHTML = `<img src="${_pdfEscapeHtml(resolved.thumb_url)}" alt="${_pdfEscapeHtml(resolved.name || '')}">`;
      }
      const descEl = document.getElementById('si-modal-desc');
      if (descEl && resolved.description && resolved.description.length > (descEl.value || '').length) {
        descEl.value = resolved.description;
      }
    }
  }
  const drawer = document.getElementById('si-catalog-drawer');
  if (drawer && !drawer.classList.contains('hidden')) {
    siCatalogFetchResults();
  }
}

function siStartAutoSweep() {
  initAudio();
  playCockpitSound('chirp');
  _sendSI({ type: 'si_start_sweep', clear_existing: false });
}

function siStartHoverScan() {
  initAudio();
  playCockpitSound('chirp');
  _sendSI({ type: 'si_start_hover' });
}

function siStopScan() {
  initAudio();
  playCockpitSound('click');
  _sendSI({ type: 'si_stop_scan' });
}

function siToggleOverlay() {
  initAudio();
  playCockpitSound('click');
  _sendSI({ type: 'si_toggle_overlay' });
}

function siImportExternalFolder() {
  initAudio();
  playCockpitSound('chirp');
  _sendSI({ type: 'si_import_folder' });
}

function siClearAllItems() {
  if (!starInventoryState.items.length) return;
  if (!confirm(`Limpar todos os ${starInventoryState.items.length} itens da lista Star Inventory?`)) return;
  initAudio();
  playCockpitSound('click');
  _sendSI({ type: 'si_clear_items' });
}

function toggleStarInventoryAddForm() {
  const f = document.getElementById('si-add-form');
  if (!f) return;
  const nowHidden = f.classList.toggle('hidden');
  f.style.display = nowHidden ? 'none' : 'grid';
  if (!nowHidden) {
    const inp = document.getElementById('si-new-name');
    if (inp) inp.focus();
  }
}

function setStarInventoryCategory(cat, btnEl) {
  starInventoryState.category = cat || 'all';
  starInventoryState.maxRenderLimit = 120;
  document.querySelectorAll('#si-cat-pills .si-cat-pill').forEach(b => b.classList.remove('active'));
  if (btnEl) btnEl.classList.add('active');
  renderStarInventory();
}

function addStarInventoryItem() {
  const nameEl = document.getElementById('si-new-name');
  const descEl = document.getElementById('si-new-desc');
  const name = (nameEl?.value || '').trim();
  if (!name) return;
  const description = (descEl?.value || '').trim();
  const item = {
    name,
    description,
    details: description ? [description] : [],
    category: document.getElementById('si-new-cat')?.value || 'cargo',
    zone: document.getElementById('si-new-loc')?.value || 'WAREHOUSE',
    quantity: Math.max(1, parseInt(document.getElementById('si-new-qty')?.value || '1', 10) || 1),
    value_auec: 0
  };
  _sendSI({ type: 'si_add_item', item });
  if (nameEl) nameEl.value = '';
  if (descEl) descEl.value = '';
  playCockpitSound('chirp');
}

function removeStarInventoryItem(itemId) {
  playCockpitSound('click');
  _sendSI({ type: 'si_remove_item', id: itemId });
}

function exportStarInventoryXml() {
  initAudio();
  playCockpitSound('chirp');
  _sendSI({ type: 'si_export_xml' });
  const a = document.createElement('a');
  a.href = '/api/star-inventory/export-xml';
  a.download = '';
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
}

function importStarInventoryXml(inputEl) {
  const file = inputEl?.files?.[0];
  if (!file) return;
  if (!String(file.name || '').toLowerCase().endsWith('.xml')) {
    alert('⚠️ Apenas ficheiros XML (.xml) são suportados para o Star Inventory.');
    inputEl.value = '';
    return;
  }
  const reader = new FileReader();
  reader.onload = () => {
    const xmlStr = String(reader.result || '').trim();
    if (!xmlStr.startsWith('<')) {
      alert('⚠️ Ficheiro XML inválido para Star Inventory.');
    } else {
      _sendSI({ type: 'si_import_xml', xml: xmlStr });
      playCockpitSound('chirp');
    }
    inputEl.value = '';
  };
  reader.readAsText(file, 'utf-8');
}

// ---------------- QUANTITY PROMPT MODAL (MODO RATO SEM QUANTIDADE DETETADA) ----------------
const _siQtyPromptQueue = [];
let _siQtyPromptActiveItem = null;

function openStarInventoryQtyPrompt(data) {
  const item = data?.item || data;
  if (!item || !item.id) return;
  if (_siQtyPromptActiveItem && _siQtyPromptActiveItem.id === item.id) return;
  if (_siQtyPromptActiveItem) {
    if (!_siQtyPromptQueue.some(q => q.item?.id === item.id)) {
      _siQtyPromptQueue.push({ item, match_method: data?.match_method || item.match_method || '' });
    }
    return;
  }
  _showStarInventoryQtyPromptItem(item, data?.match_method || item.match_method || '');
}

function _showStarInventoryQtyPromptItem(item, matchMethod) {
  const modal = document.getElementById('si-qty-prompt-modal');
  if (!modal) return;
  _siQtyPromptActiveItem = item;
  initAudio();
  playCockpitSound('chirp');

  const cm = SI_CAT_META[item.category] || SI_CAT_META.cargo;
  const thumbEl = document.getElementById('si-qty-prompt-thumb');
  const nameEl = document.getElementById('si-qty-prompt-name');
  const zoneEl = document.getElementById('si-qty-prompt-zone');
  const methEl = document.getElementById('si-qty-prompt-method');
  const inpEl = document.getElementById('si-qty-prompt-input');

  if (thumbEl) {
    thumbEl.innerHTML = item.thumb_url
      ? `<img src="${_pdfEscapeHtml(item.thumb_url)}" alt="${_pdfEscapeHtml(item.name)}" onerror="this.parentElement.textContent='${cm.icon}'">`
      : cm.icon;
  }
  if (nameEl) nameEl.textContent = item.name || 'Item';
  if (zoneEl) zoneEl.textContent = `${String(item.zone || 'BACKPACK').toUpperCase()} • ${cm.icon} ${cm.label}`;
  if (methEl) {
    const mMap = {
      'image+name': 'IDENTIFICADO POR IMAGEM + NOME • DEFINE A QUANTIDADE',
      'image': 'IDENTIFICADO PELA IMAGEM • DEFINE A QUANTIDADE',
      'name': 'IDENTIFICADO PELO NOME • DEFINE A QUANTIDADE',
    };
    methEl.textContent = mMap[matchMethod] || 'QUANTIDADE NÃO DETETADA AUTOMATICAMENTE';
  }
  if (inpEl) inpEl.value = String(Math.max(1, Number(item.quantity) || 1));

  modal.classList.add('active');
  if (inpEl) {
    setTimeout(() => { inpEl.focus(); inpEl.select(); }, 45);
  }
}

function adjustStarInventoryQtyPrompt(delta) {
  const inp = document.getElementById('si-qty-prompt-input');
  if (!inp) return;
  const cur = Math.max(1, parseInt(inp.value || '1', 10) || 1);
  inp.value = String(Math.max(1, cur + delta));
}

function setStarInventoryQtyPromptVal(n) {
  const inp = document.getElementById('si-qty-prompt-input');
  if (inp) inp.value = String(Math.max(1, Number(n) || 1));
}

function confirmStarInventoryQtyPrompt() {
  const item = _siQtyPromptActiveItem;
  const inp = document.getElementById('si-qty-prompt-input');
  const qty = Math.max(1, parseInt(inp?.value || '1', 10) || 1);
  if (item && item.id) {
    _sendSI({
      type: 'si_update_item',
      id: item.id,
      updates: { quantity: qty }
    });
  }
  initAudio();
  playCockpitSound('chirp');
  closeStarInventoryQtyPrompt();
}

function closeStarInventoryQtyPrompt() {
  const modal = document.getElementById('si-qty-prompt-modal');
  if (modal) modal.classList.remove('active');
  _siQtyPromptActiveItem = null;
  if (_siQtyPromptQueue.length > 0) {
    const next = _siQtyPromptQueue.shift();
    if (next && next.item) {
      setTimeout(() => _showStarInventoryQtyPromptItem(next.item, next.match_method), 120);
    }
  }
}

function siShowMoreItems() {
  starInventoryState.maxRenderLimit += 160;
  renderStarInventory();
}

function setStarInventoryViewStyle(style) {
  const target = (style === 'full') ? 'full' : 'quick';
  starInventoryState.viewStyle = target;
  try { localStorage.setItem('sc_si_view_style', target); } catch (_) {}
  initAudio();
  playCockpitSound('click');
  _applyStarInventoryViewChrome();
  renderStarInventory();
}

function setStarInventoryQuickSub(sub) {
  const target = (sub === 'weapons') ? 'weapons' : 'armor';
  starInventoryState.quickSub = target;
  starInventoryState.viewStyle = 'quick';
  try {
    localStorage.setItem('sc_si_quick_sub', target);
    localStorage.setItem('sc_si_view_style', 'quick');
  } catch (_) {}
  initAudio();
  playCockpitSound('click');
  _applyStarInventoryViewChrome();
}

function _applyStarInventoryViewChrome() {
  const isFull = starInventoryState.viewStyle === 'full';
  const isWeapons = starInventoryState.quickSub === 'weapons';
  const viewQuick = document.getElementById('si-view-quick');
  const viewFull = document.getElementById('si-view-full');
  const btnQuick = document.getElementById('btn-si-style-quick');
  const btnFull = document.getElementById('btn-si-style-full');
  const armorRow = document.getElementById('si-quick-armor-row');
  const weaponsRow = document.getElementById('si-quick-weapons-row');
  const railArmor = document.getElementById('si-rail-armor');
  const railWeapons = document.getElementById('si-rail-weapons');

  if (viewQuick) viewQuick.classList.toggle('hidden', isFull);
  if (viewFull) viewFull.classList.toggle('hidden', !isFull);
  if (btnQuick) btnQuick.classList.toggle('active', !isFull);
  if (btnFull) btnFull.classList.toggle('active', isFull);
  if (armorRow) armorRow.classList.toggle('hidden', isWeapons);
  if (weaponsRow) weaponsRow.classList.toggle('hidden', !isWeapons);
  if (railArmor) railArmor.classList.toggle('active', !isWeapons);
  if (railWeapons) railWeapons.classList.toggle('active', isWeapons);
}

function _getQuickBackpackItems() {
  const items = starInventoryState.items || [];
  const explicitBp = items.filter(it => String(it.zone || 'BACKPACK').toUpperCase() === 'BACKPACK');
  if (explicitBp.length > 0) return explicitBp;
  // Fallback amigável caso só existam itens importados antigos sem zona BACKPACK
  return items.filter(it => String(it.zone || '').toUpperCase() !== 'EQUIPPED');
}

function siQuickBpPage(delta) {
  const bpItems = _getQuickBackpackItems();
  const totalPages = Math.max(1, Math.ceil(bpItems.length / 6));
  const cur = starInventoryState.quickBpPage || 0;
  starInventoryState.quickBpPage = (cur + delta + totalPages) % totalPages;
  initAudio();
  playCockpitSound('click');
  _renderQuickBackpackGrid(bpItems);
}

function _resolveLoadoutItem(slotKey) {
  const lo = starInventoryState.loadout || {};
  const raw = lo[slotKey];
  if (raw && typeof raw === 'object' && raw.name) {
    if (raw.id) {
      const live = (starInventoryState.items || []).find(it => it.id === raw.id);
      if (live) return live;
    }
    return raw;
  }
  if (typeof raw === 'string' && raw.trim()) {
    const low = raw.trim().toLowerCase();
    const matched = (starInventoryState.items || []).find(it => String(it.name || '').toLowerCase() === low);
    if (matched) return matched;
    return { id: '', name: raw.trim(), thumb_url: '', stat_badge: '', category: 'armor', zone: 'EQUIPPED', slot: slotKey };
  }
  return (starInventoryState.items || []).find(
    it => String(it.zone || '').toUpperCase() === 'EQUIPPED' && String(it.slot || '').toLowerCase() === slotKey
  ) || null;
}

function _renderScLoadoutSlots() {
  document.querySelectorAll('[data-sc-slot]').forEach(el => {
    const slotKey = el.getAttribute('data-sc-slot');
    const meta = SI_SLOT_META[slotKey] || { ph: slotKey.toUpperCase(), icon: '📦', label: slotKey };
    const item = _resolveLoadoutItem(slotKey);
    const isRing = el.classList.contains('sc-ring-slot');

    if (isRing) {
      if (item) {
        const descSnip = item.description ? ` — ${String(item.description).slice(0, 120)}` : '';
        el.title = `${meta.label}: ${item.name}${item.stat_badge ? ' (' + item.stat_badge + ')' : ''}${descSnip}`;
        el.style.borderColor = '#2edcff';
        el.style.boxShadow = '0 0 14px rgba(46, 220, 255, 0.45), inset 0 0 10px rgba(46, 220, 255, 0.22)';
        if (item.thumb_url) {
          el.innerHTML = `<img src="${_pdfEscapeHtml(item.thumb_url)}" alt="${_pdfEscapeHtml(item.name)}" onerror="this.parentElement.innerHTML='<span>${meta.icon}</span>'">`;
        } else {
          el.innerHTML = `<span style="font-size:8.5px;text-align:center;line-height:1.1;padding:3px;color:#e6f9ff;word-break:break-word;">${_pdfEscapeHtml(String(item.name).slice(0, 12))}</span>`;
        }
      } else {
        el.title = `${meta.label} (vazio — clica para equipar ou usa Modo Rato)`;
        el.style.borderColor = '';
        el.style.boxShadow = '';
        el.innerHTML = `<span>${meta.icon}</span>`;
      }
      return;
    }

    if (item) {
      const cm = SI_CAT_META[item.category] || SI_CAT_META.cargo;
      const descSnip = item.description ? `\n${String(item.description).slice(0, 220)}` : '';
      el.title = `${meta.label}: ${item.name}${descSnip}`;
      el.style.borderColor = 'rgba(46, 220, 255, 0.72)';
      const imgHtml = item.thumb_url
        ? `<img src="${_pdfEscapeHtml(item.thumb_url)}" alt="${_pdfEscapeHtml(item.name)}" onerror="this.remove()">`
        : `<span style="font-size:20px;opacity:0.88;">${cm.icon}</span>`;
      const qtyHtml = (Number(item.quantity) || 1) > 1
        ? `<span class="sc-slot-qty">x ${item.quantity}</span>`
        : '';
      const statHtml = item.stat_badge
        ? `<span class="sc-slot-stat" style="bottom:15px;">${_pdfEscapeHtml(item.stat_badge)}</span>`
        : '';
      const nameHtml = `<span class="sc-slot-namebar">${_pdfEscapeHtml(item.name)}</span>`;
      el.innerHTML = `${imgHtml}${qtyHtml}${statHtml}${nameHtml}`;
    } else {
      el.title = `${meta.label} (vazio — clica para equipar ou passa o rato no jogo)`;
      el.style.borderColor = '';
      el.innerHTML = `<span class="sc-slot-ph">${meta.ph}</span>`;
    }
  });
}

function _renderQuickBackpackGrid(bpItems) {
  const bpGrid = document.getElementById('si-quick-bp-grid');
  if (!bpGrid) return;
  const pageSize = 6;
  const totalPages = Math.max(1, Math.ceil(bpItems.length / pageSize));
  if (starInventoryState.quickBpPage >= totalPages) starInventoryState.quickBpPage = 0;
  const page = starInventoryState.quickBpPage;
  const slice = bpItems.slice(page * pageSize, page * pageSize + pageSize);

  const pct = bpItems.length ? Math.min(100, Math.round((bpItems.length / 12) * 100)) : 0;
  const barEl = document.getElementById('si-quick-bp-bar');
  const pctEl = document.getElementById('si-quick-bp-pct');
  const lblEl = document.getElementById('si-quick-bp-page-lbl');
  if (barEl) barEl.style.width = `${Math.max(4, Math.round(pct * 0.44))}px`;
  if (pctEl) pctEl.textContent = `${pct}%`;
  if (lblEl) lblEl.textContent = `${String(page + 1).padStart(3, '0')} / ${String(totalPages).padStart(3, '0')}`;

  let tilesHtml = '';
  for (let i = 0; i < pageSize; i++) {
    const it = slice[i];
    if (!it) {
      tilesHtml += `<div class="sc-slot-tile" style="opacity:0.42;cursor:default;"><span class="sc-slot-ph">—</span></div>`;
      continue;
    }
    const cm = SI_CAT_META[it.category] || SI_CAT_META.cargo;
    const imgHtml = it.thumb_url
      ? `<img src="${_pdfEscapeHtml(it.thumb_url)}" loading="lazy" alt="${_pdfEscapeHtml(it.name)}" onerror="this.remove()">`
      : `<span style="font-size:22px;">${cm.icon}</span>`;
    const statHtml = it.stat_badge
      ? `<span class="sc-slot-stat" style="bottom:16px;">${_pdfEscapeHtml(it.stat_badge)}</span>`
      : '';
    const tip = `${it.name}${it.description ? '\n' + String(it.description).slice(0, 220) : ''}`;
    tilesHtml += `
      <div class="sc-slot-tile" style="border-color:rgba(46,220,255,0.42);" title="${_pdfEscapeHtml(tip)}" onclick="openStarInventoryItemModal('${_pdfEscapeHtml(it.id)}')">
        <span class="sc-slot-qty">x ${it.quantity || 1}</span>
        ${imgHtml}
        ${statHtml}
        <span class="sc-slot-namebar">${_pdfEscapeHtml(it.name)}</span>
      </div>`;
  }
  bpGrid.innerHTML = tilesHtml;
}

function _buildFullStyleTilesHtml(list, minSlots) {
  let html = '';
  const count = Math.max(minSlots, list.length);
  for (let i = 0; i < count; i++) {
    const it = list[i];
    if (!it) {
      html += `<div class="sc-slot-tile sm" style="min-height:66px;opacity:0.32;cursor:default;"></div>`;
      continue;
    }
    const cm = SI_CAT_META[it.category] || SI_CAT_META.cargo;
    const imgHtml = it.thumb_url
      ? `<img src="${_pdfEscapeHtml(it.thumb_url)}" loading="lazy" alt="${_pdfEscapeHtml(it.name)}" onerror="this.remove()">`
      : `<span style="font-size:20px;">${cm.icon}</span>`;
    const qtyNum = Number(it.quantity) || 1;
    // Estilo 2 (Imagem 3): sufixo '10x', '3x' no canto superior direito!
    const qtyHtml = qtyNum > 1
      ? `<span class="sc-slot-qty" style="left:auto;right:5px;color:#f0faff;">${qtyNum}x</span>`
      : '';
    const statHtml = it.stat_badge
      ? `<span class="sc-slot-stat" style="bottom:15px;">${_pdfEscapeHtml(it.stat_badge)}</span>`
      : '';
    const tip = `${it.name}${it.description ? '\n' + String(it.description).slice(0, 220) : ''}`;
    html += `
      <div class="sc-slot-tile sm" style="min-height:66px;border-color:rgba(110,210,240,0.4);" title="${_pdfEscapeHtml(tip)}" onclick="openStarInventoryItemModal('${_pdfEscapeHtml(it.id)}')">
        ${qtyHtml}
        ${imgHtml}
        ${statHtml}
        <span class="sc-slot-namebar">${_pdfEscapeHtml(it.name)}</span>
      </div>`;
  }
  return html;
}

function _renderFullInventoryGrids() {
  const pGrid = document.getElementById('si-full-personal-grid');
  const eGrid = document.getElementById('si-full-external-grid');
  if (!pGrid && !eGrid) return;
  const items = starInventoryState.items || [];
  const personalItems = items.filter(it => String(it.zone || 'BACKPACK').toUpperCase() === 'BACKPACK');
  const externalItems = items.filter(it => {
    const z = String(it.zone || '').toUpperCase();
    return z === 'EXTERNAL' || z === 'WAREHOUSE' || z === 'ELEVATOR' || z === 'SHIP' || z === 'UNKNOWN';
  });

  const pCap = document.getElementById('si-full-personal-cap');
  const eCap = document.getElementById('si-full-ext-cap');
  if (pCap) pCap.textContent = `${personalItems.length} ITENS`;
  if (eCap) eCap.textContent = `${externalItems.length} ITENS`;

  if (pGrid) pGrid.innerHTML = _buildFullStyleTilesHtml(personalItems, 8);
  if (eGrid) eGrid.innerHTML = _buildFullStyleTilesHtml(externalItems, 12);
}

function openStarInventoryItemModal(itemId) {
  const modal = document.getElementById('si-item-modal');
  if (!modal) return;
  const item = (starInventoryState.items || []).find(it => it.id === itemId);
  if (!item) return;

  initAudio();
  playCockpitSound('click');
  starInventoryState.editingItemId = item.id;
  starInventoryState.editingSlotKey = null;

  // Descobre se está equipado em algum slot do loadout
  let activeSlot = '';
  const lo = starInventoryState.loadout || {};
  for (const [sk, sv] of Object.entries(lo)) {
    if (sv && typeof sv === 'object' && sv.id === item.id) {
      activeSlot = sk;
      break;
    }
  }
  if (!activeSlot && String(item.zone || '').toUpperCase() === 'EQUIPPED' && item.slot) {
    activeSlot = String(item.slot);
  }

  const cm = SI_CAT_META[item.category] || SI_CAT_META.cargo;
  const heading = document.getElementById('si-modal-heading');
  const sub = document.getElementById('si-modal-sub');
  const imgBox = document.getElementById('si-modal-img-box');
  const delBtn = modal.querySelector('button[onclick="deleteModalStarInventoryItem()"]');

  if (heading) heading.textContent = item.name || 'Detalhes do Item';
  if (sub) sub.textContent = `STAR INVENTORY // ${String(item.zone || 'BACKPACK').toUpperCase()}${activeSlot ? ' • SLOT: ' + activeSlot.toUpperCase() : ''}`;
  if (imgBox) {
    imgBox.innerHTML = item.thumb_url
      ? `<img src="${_pdfEscapeHtml(item.thumb_url)}" alt="${_pdfEscapeHtml(item.name)}" onerror="this.parentElement.textContent='${cm.icon}'">`
      : cm.icon;
  }
  if (delBtn) delBtn.style.display = '';

  const nameEl = document.getElementById('si-modal-name');
  const zoneEl = document.getElementById('si-modal-zone');
  const qtyEl = document.getElementById('si-modal-qty');
  const badgeEl = document.getElementById('si-modal-badge');
  const slotEl = document.getElementById('si-modal-slot');
  const descEl = document.getElementById('si-modal-desc');

  if (nameEl) nameEl.value = item.name || '';
  if (zoneEl) zoneEl.value = String(item.zone || 'BACKPACK').toUpperCase();
  if (qtyEl) qtyEl.value = Math.max(1, Number(item.quantity) || 1);
  if (badgeEl) badgeEl.value = item.stat_badge || '';
  if (slotEl) slotEl.value = activeSlot;
  if (descEl) descEl.value = item.description || (Array.isArray(item.details) ? item.details.join('\n') : '');

  modal.classList.add('active');
}

function openSlotOrItemModal(slotKey) {
  const existing = _resolveLoadoutItem(slotKey);
  if (existing && existing.id) {
    openStarInventoryItemModal(existing.id);
    const slotEl = document.getElementById('si-modal-slot');
    if (slotEl) slotEl.value = slotKey;
    return;
  }

  const modal = document.getElementById('si-item-modal');
  if (!modal) return;
  initAudio();
  playCockpitSound('click');
  const meta = SI_SLOT_META[slotKey] || { ph: slotKey.toUpperCase(), icon: '📦', label: slotKey };
  starInventoryState.editingItemId = null;
  starInventoryState.editingSlotKey = slotKey;

  const heading = document.getElementById('si-modal-heading');
  const sub = document.getElementById('si-modal-sub');
  const imgBox = document.getElementById('si-modal-img-box');
  const delBtn = modal.querySelector('button[onclick="deleteModalStarInventoryItem()"]');

  if (heading) heading.textContent = `Equipar Slot: ${meta.label}`;
  if (sub) sub.textContent = 'ADICIONAR MANUALMENTE OU PASSAR O RATO NO JOGO (CTRL+F12)';
  if (imgBox) imgBox.innerHTML = meta.icon;
  if (delBtn) delBtn.style.display = 'none';

  const nameEl = document.getElementById('si-modal-name');
  const zoneEl = document.getElementById('si-modal-zone');
  const qtyEl = document.getElementById('si-modal-qty');
  const badgeEl = document.getElementById('si-modal-badge');
  const slotEl = document.getElementById('si-modal-slot');
  const descEl = document.getElementById('si-modal-desc');

  if (nameEl) nameEl.value = existing ? (existing.name || '') : '';
  if (zoneEl) zoneEl.value = 'EQUIPPED';
  if (qtyEl) qtyEl.value = 1;
  if (badgeEl) badgeEl.value = '';
  if (slotEl) slotEl.value = slotKey;
  if (descEl) descEl.value = '';

  modal.classList.add('active');
  if (nameEl) setTimeout(() => nameEl.focus(), 40);
}

function closeStarInventoryModal() {
  const modal = document.getElementById('si-item-modal');
  if (modal) modal.classList.remove('active');
  starInventoryState.editingItemId = null;
  starInventoryState.editingSlotKey = null;
}

function saveStarInventoryModal() {
  const name = (document.getElementById('si-modal-name')?.value || '').trim();
  if (!name) {
    alert('Introduz o nome do item.');
    return;
  }
  const slot = (document.getElementById('si-modal-slot')?.value || '').trim().toLowerCase();
  const rawZone = (document.getElementById('si-modal-zone')?.value || 'BACKPACK').trim().toUpperCase();
  const zone = slot ? 'EQUIPPED' : rawZone;
  const quantity = Math.max(1, parseInt(document.getElementById('si-modal-qty')?.value || '1', 10) || 1);
  const stat_badge = (document.getElementById('si-modal-badge')?.value || '').trim();
  const description = (document.getElementById('si-modal-desc')?.value || '').trim();

  if (starInventoryState.editingItemId) {
    _sendSI({
      type: 'si_update_item',
      id: starInventoryState.editingItemId,
      updates: { name, zone, quantity, stat_badge, slot, description }
    });
  } else {
    _sendSI({
      type: 'si_add_item',
      item: {
        name,
        description,
        details: description ? description.split('\n').filter(Boolean) : [],
        zone,
        slot,
        stat_badge,
        quantity
      }
    });
  }

  initAudio();
  playCockpitSound('chirp');
  closeStarInventoryModal();
}

function deleteModalStarInventoryItem() {
  const id = starInventoryState.editingItemId;
  if (!id) return;
  _sendSI({ type: 'si_remove_item', id });
  initAudio();
  playCockpitSound('click');
  closeStarInventoryModal();
}

function renderStarInventory() {
  const grid = document.getElementById('si-items-grid');
  if (!grid) return;

  _applyStarInventoryViewChrome();

  // Atualiza barra de controlo e estado do scanner OCR
  const isBusy = starInventoryState.scanning || starInventoryState.hover_active;
  const btnHover = document.getElementById('btn-si-hover');
  const btnStop = document.getElementById('btn-si-stop');
  const btnOv = document.getElementById('btn-si-overlay');
  const banner = document.getElementById('si-scanner-status-banner');
  const ocrBadge = document.getElementById('si-ocr-backend-badge');
  const bridgeLbl = document.getElementById('si-bridge-status');
  const scanHkLbl = document.getElementById('si-scan-hk-lbl');
  const ovHkLbl = document.getElementById('si-ov-hk-lbl');

  if (btnStop) btnStop.classList.toggle('hidden', !isBusy);
  if (btnHover) btnHover.disabled = starInventoryState.hover_active;
  if (btnOv) btnOv.style.borderColor = starInventoryState.overlay_visible ? 'rgba(56,226,157,0.8)' : '';
  if (ocrBadge) ocrBadge.textContent = `OCR: ${starInventoryState.ocr_backend || 'WinRT'}`;
  if (bridgeLbl) bridgeLbl.textContent = isBusy ? '🟡 MODO RATO ATIVO (PASSA SOBRE O ITEM)...' : `🟢 ${starInventoryState.source_label || 'MODO RATO PRONTO'}`;
  if (scanHkLbl) scanHkLbl.textContent = String(starInventoryState.scan_hotkey || 'ctrl+f12').toUpperCase();
  if (ovHkLbl) ovHkLbl.textContent = String(starInventoryState.overlay_hotkey || 'ctrl+f10').toUpperCase();
  if (banner) {
    banner.classList.remove('scanning', 'ok');
    if (isBusy) banner.classList.add('scanning');
    else if (starInventoryState.items.length > 0) banner.classList.add('ok');
    banner.textContent = starInventoryState.status_msg || 'Modo Rato pronto — compatível com os 2 estilos de inventário do Star Citizen.';
  }

  // Renderiza ambos os estilos oficiais Star Citizen (HUD Rápido + Inventário Completo)
  _renderScLoadoutSlots();
  _renderQuickBackpackGrid(_getQuickBackpackItems());
  _renderFullInventoryGrids();

  const q = (document.getElementById('si-search-input')?.value || '').trim().toLowerCase();
  const zoneFilter = document.getElementById('si-location-filter')?.value || 'all';
  const onlyReg = !!document.getElementById('si-only-registered')?.checked;
  const catFilter = starInventoryState.category || 'all';

  const filtered = starInventoryState.items.filter(it => {
    const z = String(it.zone || 'BACKPACK').toUpperCase();
    if (catFilter !== 'all' && it.category !== catFilter) return false;
    if (zoneFilter !== 'all' && z !== zoneFilter) return false;
    if (onlyReg && !it.registered_to_you) return false;
    const descTxt = it.description || (it.details || []).join(' ');
    if (q && !`${it.name} ${descTxt} ${z} ${it.category} ${it.slot || ''}`.toLowerCase().includes(q)) return false;
    return true;
  });

  const totalUnits = starInventoryState.items.reduce((acc, it) => acc + (Number(it.quantity) || 1), 0);
  const countEl = document.getElementById('si-total-count');
  const valEl = document.getElementById('si-total-value');
  const sumEl = document.getElementById('si-filter-summary');
  if (countEl) countEl.textContent = `${starInventoryState.items.length} ITENS`;
  if (valEl) valEl.textContent = `${totalUnits.toLocaleString('pt-PT')} UNID.`;
  if (sumEl) sumEl.textContent = `${filtered.length} VISÍVEIS • ${zoneFilter === 'all' ? 'TODAS AS ZONAS' : zoneFilter}`;

  if (!filtered.length) {
    grid.innerHTML = `
      <div class="si-empty-state">
        <div style="font-size: 28px;">🖱️</div>
        <div style="font-family: var(--font-mono); font-size: 12px; font-weight: 700; color: #e6f7ff;">
          ${starInventoryState.items.length ? 'Nenhum item corresponde ao filtro atual' : 'Nenhum item capturado ainda'}
        </div>
        <div style="font-size: 11px; color: var(--text-secondary); max-width: 480px; line-height: 1.45;">
          ${starInventoryState.items.length
            ? 'Altera a pesquisa ou limpa o filtro de zona/categoria para ver os restantes itens.'
            : 'Clica em <strong>🖱️ Modo Rato (CTRL+F12)</strong>, pousa o cursor sobre qualquer item no <strong>HUD Rápido</strong> ou no <strong>Inventário Completo</strong> do Star Citizen (~0.3s) para guardar automaticamente <strong>imagem</strong>, <strong>nome</strong> e <strong>descrição</strong>.'}
        </div>
      </div>`;
    return;
  }

  const limit = starInventoryState.maxRenderLimit || 120;
  const visible = filtered.slice(0, limit);
  let html = visible.map(it => {
    const cm = SI_CAT_META[it.category] || SI_CAT_META.cargo;
    const z = String(it.zone || 'BACKPACK').toUpperCase();
    const zCls = z.toLowerCase();
    const zLbl = SI_ZONE_LABELS[z] || z;
    const thumbHtml = it.thumb_url
      ? `<img src="${_pdfEscapeHtml(it.thumb_url)}" loading="lazy" alt="${_pdfEscapeHtml(it.name)}" onerror="this.parentElement.textContent='${cm.icon}'">`
      : cm.icon;
    const regHtml = it.registered_to_you ? `<span class="si-reg-badge" title="Registered To You">[R]</span>` : '';
    const statHtml = it.stat_badge ? `<span class="si-reg-badge" style="color:#b8f1ff;border-color:rgba(46,220,255,0.45);background:rgba(46,220,255,0.12);">${_pdfEscapeHtml(it.stat_badge)}</span>` : '';
    const slotTag = (z === 'EQUIPPED' && it.slot && SI_SLOT_META[it.slot])
      ? `<span class="si-reg-badge" style="color:#facc15;border-color:rgba(250,204,21,0.45);background:rgba(250,204,21,0.1);">${SI_SLOT_META[it.slot].ph}</span>`
      : '';
    const confPct = it.confidence ? `${Math.round(it.confidence * 100)}%` : '';
    const descRaw = String(it.description || (Array.isArray(it.details) ? it.details.join(' • ') : '') || '').trim();
    const descClean = descRaw.replace(/\n+/g, ' • ');
    const descHtml = descClean
      ? `<div class="si-item-desc" title="${_pdfEscapeHtml(descClean)}">${_pdfEscapeHtml(descClean)}</div>`
      : '';
    return `
      <div class="si-item-card" style="cursor:pointer;" onclick="openStarInventoryItemModal('${_pdfEscapeHtml(it.id)}')" title="Clica para inspecionar, editar descrição ou equipar num slot">
        <div style="display:flex; gap:10px; align-items:flex-start;">
          <div class="si-item-thumb-wrap">${thumbHtml}</div>
          <div style="flex:1; min-width:0; display:flex; flex-direction:column; gap:4px;">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:4px;">
              <strong style="font-size: 12px; color: #f2fbff; line-height: 1.25; word-break: break-word;">${_pdfEscapeHtml(it.name)}</strong>
              <button type="button" class="btn-secondary" style="padding:0 5px; font-size:9px; flex-shrink:0;" onclick="event.stopPropagation(); removeStarInventoryItem('${_pdfEscapeHtml(it.id)}')" title="Remover item">✕</button>
            </div>
            <div style="display:flex; align-items:center; gap:5px; flex-wrap:wrap;">
              <span class="si-zone-pill ${zCls}">${zLbl}</span>
              ${slotTag}
              ${statHtml}
              ${regHtml}
              <strong style="margin-left:auto; font-family:var(--font-mono); font-size:11px; color:var(--sc-cyan);">x${it.quantity || 1}</strong>
            </div>
          </div>
        </div>
        ${descHtml}
        <div style="display:flex; justify-content:space-between; font-family:var(--font-mono); font-size:9.5px; color:var(--text-dim); padding-top:4px; border-top:1px solid rgba(130,215,255,0.1); margin-top:auto;">
          <span>${cm.icon} ${cm.label}</span>
          <span>${confPct ? confPct + ' • ' : ''}${_pdfEscapeHtml(it.last_seen || '')}</span>
        </div>
      </div>`;
  }).join('');

  if (filtered.length > visible.length) {
    html += `
      <div style="grid-column: 1 / -1; text-align: center; padding: 8px;">
        <button type="button" class="btn-secondary" style="padding: 6px 16px; font-size: 11px;" onclick="siShowMoreItems()">
          ⬇️ Mostrar mais itens (${visible.length} de ${filtered.length})
        </button>
      </div>`;
  }
  grid.innerHTML = html;
}

window.StarInventoryBridge = {
  getState() {
    return { ...starInventoryState };
  }
};

window.addEventListener('DOMContentLoaded', () => {
  restoreMfdCardCollapseStates();
  renderStarInventory();
  if (typeof updateRazerBarsPreview === 'function') updateRazerBarsPreview();
  const siModal = document.getElementById('si-item-modal');
  if (siModal) {
    siModal.addEventListener('click', (e) => {
      if (e.target === siModal) closeStarInventoryModal();
    });
  }
  const rgbModal = document.getElementById('rgb-conflicts-modal');
  if (rgbModal) {
    rgbModal.addEventListener('click', (e) => {
      if (e.target === rgbModal) closeRgbConflictsModal();
    });
  }
  const qtyModal = document.getElementById('si-qty-prompt-modal');
  if (qtyModal) {
    qtyModal.addEventListener('click', (e) => {
      if (e.target === qtyModal) closeStarInventoryQtyPrompt();
    });
  }
  const jdiagModal = document.getElementById('joy-diag-modal');
  if (jdiagModal) {
    jdiagModal.addEventListener('click', (e) => {
      if (e.target === jdiagModal) closeJoyDiagModal();
    });
  }
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      const m = document.getElementById('si-item-modal');
      if (m && m.classList.contains('active')) closeStarInventoryModal();
      const rm = document.getElementById('rgb-conflicts-modal');
      if (rm && rm.classList.contains('active')) closeRgbConflictsModal();
      const qm = document.getElementById('si-qty-prompt-modal');
      if (qm && qm.classList.contains('active')) closeStarInventoryQtyPrompt();
      const jm = document.getElementById('joy-diag-modal');
      if (jm && jm.classList.contains('active')) closeJoyDiagModal();
    }
  });
});

// ================= JOYSTICK / X56 GHOSTING & POWER DIAGNOSTICS POPUP (v6.6.2) =================
let _joyDiagRunning = false;
let _joyDiagLastReport = null;
let _joyDiagLastSystem = null;

function _joyDiagSend(payload) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(payload));
  }
}

function _joyDiagFmtClock(sec) {
  const s = Math.max(0, Math.floor(Number(sec) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  const pad = n => String(n).padStart(2, '0');
  return h > 0 ? `${h}:${pad(m)}:${pad(r)}` : `${pad(m)}:${pad(r)}`;
}

function _joyDiagEsc(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function openJoyDiagModal() {
  initAudio();
  playCockpitSound('chirp');
  const modal = document.getElementById('joy-diag-modal');
  if (modal) modal.classList.add('active');
  _joyDiagSend({ type: 'diag_get_state' });
  if (!_joyDiagLastSystem && !_joyDiagRunning) {
    probeJoyDiagNow();
  }
}

function closeJoyDiagModal() {
  const modal = document.getElementById('joy-diag-modal');
  if (modal) modal.classList.remove('active');
}

function probeJoyDiagNow() {
  const badge = document.getElementById('jdiag-sys-badge');
  if (badge) badge.textContent = 'A ler USB/Energia...';
  _joyDiagSend({ type: 'diag_probe_now' });
}

function startJoyDiag() {
  initAudio();
  playCockpitSound('chirp');
  const mode = document.getElementById('jdiag-mode-sel')?.value || 'hands_off';
  const durMin = parseFloat(document.getElementById('jdiag-dur-sel')?.value || '5');
  _joyDiagLastReport = null;
  const repSec = document.getElementById('jdiag-report-section');
  if (repSec) repSec.classList.add('hidden');
  const footCopy = document.getElementById('jdiag-btn-copy-foot');
  if (footCopy) footCopy.classList.add('hidden');
  _joyDiagSend({ type: 'diag_start', mode, duration_min: isNaN(durMin) ? 5 : durMin });
}

function stopJoyDiag() {
  initAudio();
  playCockpitSound('click');
  const pill = document.getElementById('jdiag-status-pill');
  if (pill) {
    pill.textContent = 'A ANALISAR...';
    pill.className = 'jdiag-pill';
  }
  _joyDiagSend({ type: 'diag_stop' });
}

function _renderJoyDiagAxes(containerId, axesDetail) {
  const el = document.getElementById(containerId);
  if (!el) return;
  const entries = Object.entries(axesDetail || {});
  if (!entries.length) {
    el.innerHTML = '<span class="jdiag-dim">Sem eixos lidos ainda.</span>';
    return;
  }
  el.innerHTML = entries.map(([name, a]) => {
    const pct = Math.max(0, Math.min(100, Math.round((Number(a.val || 0) / 65535) * 100)));
    const spikes = Number(a.spikes || 0);
    const std = Number(a.std || 0);
    const mv = Number(a.mv_noise || 0);
    const cls = spikes > 0 ? 'spike' : (std >= 120 ? 'noisy' : '');
    return `<div class="jdiag-axis-row">
      <span>${_joyDiagEsc(name.toUpperCase())}</span>
      <div class="jdiag-axis-bar"><div class="jdiag-axis-fill" style="width:${pct}%"></div></div>
      <span class="jdiag-axis-meta ${cls}">±${mv.toFixed(1)}mV • ${spikes} pico${spikes === 1 ? '' : 's'}</span>
    </div>`;
  }).join('');
}

function _renderJoyDiagButtons(containerId, pressed, pov) {
  const el = document.getElementById(containerId);
  if (!el) return;
  const pills = (pressed || []).map(b => `<span class="jdiag-btn-pill">B${b}</span>`);
  if (pov !== undefined && pov !== null && pov !== 65535) {
    pills.push(`<span class="jdiag-btn-pill" style="border-color:var(--mil-amber);color:var(--mil-amber);">POV ${Math.round(pov / 100)}°</span>`);
  }
  el.innerHTML = pills.length ? pills.join('') : '<span class="jdiag-dim">Nenhum</span>';
}

function applyJoyDiagSystemProbe(sys, ctx) {
  if (!sys || typeof sys !== 'object') return;
  _joyDiagLastSystem = sys;
  const grid = document.getElementById('jdiag-sys-grid');
  const badge = document.getElementById('jdiag-sys-badge');
  if (!grid) return;

  if (ctx) {
    const sn = document.getElementById('jdiag-stick-name');
    const tn = document.getElementById('jdiag-thr-name');
    if (sn && ctx.stick_name && sn.textContent === '—') sn.textContent = ctx.stick_name;
    if (tn && ctx.throttle_name && tn.textContent === '—') tn.textContent = ctx.throttle_name;
  }

  const cards = [];

  // 1. Suspensão Seletiva USB
  const susAc = sys.suspend_ac;
  const susDc = sys.suspend_dc;
  const susWarn = susAc === 1 || susDc === 1;
  cards.push({
    cls: susWarn ? 'warn' : (susAc === 0 ? 'ok' : ''),
    k: 'Suspensão Seletiva USB (Windows)',
    v: `Corrente: ${susAc === 1 ? '⚠️ ATIVA' : (susAc === 0 ? '✅ Desativada' : '?')} | Bateria: ${susDc === 1 ? '⚠️ ATIVA' : (susDc === 0 ? '✅ Desativada' : '?')}`,
  });

  // 2. Tensões (+5V / Motherboard)
  const volts = Array.isArray(sys.voltages) ? sys.voltages : [];
  if (volts.length) {
    const low5v = volts.some(v => /5v/i.test(v.name || '') && !/5vsb/i.test(v.name || '') && v.min > 3 && v.min < 4.75);
    cards.push({
      cls: low5v ? 'crit' : 'ok',
      k: `Tensões Motherboard (${sys.voltage_source || 'WMI'})`,
      v: volts.slice(0, 5).map(v => `${v.name}: ${v.value}V (min ${v.min}V)`).join(' • '),
    });
  } else {
    cards.push({
      cls: '',
      k: 'Voltagem 5V USB / Sensores',
      v: 'O Windows não expõe 5V por porta USB (sem LibreHardwareMonitor WMI). Falhas 5V detetadas via quedas USB, bursts multi-botão e ripple ADC (±mV).',
    });
  }

  // 3. Topologia USB & Hubs + Gestão de Energia nos dispositivos
  const usbDevs = (sys.devices || []).filter(d => d && (d.cls === 'USB' || d.cls === 'HIDClass'));
  const parentMap = {};
  const pmDevices = [];
  const hubLines = [];
  usbDevs.forEach(d => {
    const reg = d.reg || {};
    if (String(reg.EnhancedPowerManagementEnabled) === '1' || String(reg.SelectiveSuspendEnabled) === '1') {
      pmDevices.push(d.bus_desc || d.name || d.id);
    }
    if (d.cls === 'USB') {
      const lbl = d.bus_desc || d.name || d.id;
      const par = d.parent_name || d.parent || '?';
      hubLines.push(`${lbl} → ${par}`);
      if (d.parent) {
        if (!parentMap[d.parent]) parentMap[d.parent] = new Set();
        parentMap[d.parent].add(lbl);
      }
    }
  });
  const shared = Object.values(parentMap).some(s => s.size >= 2);
  cards.push({
    cls: shared ? 'warn' : (hubLines.length ? 'ok' : ''),
    k: shared ? '⚠️ Topologia USB (HUB PARTILHADO!)' : 'Topologia de Portas / Hubs USB',
    v: hubLines.length ? hubLines.join('<br>') : 'Nenhum HOTAS/X56 encontrado via PnP (verifica se está ligado).',
  });

  // 4. Gestão de Energia nos Dispositivos & Re-ligações 48h
  const evs = Array.isArray(sys.usb_events) ? sys.usb_events : [];
  const recons = evs.filter(e => ['400', '410', '420', '430', '225'].includes(String(e.id))).length;
  cards.push({
    cls: recons >= 4 ? 'crit' : (pmDevices.length ? 'warn' : 'ok'),
    k: 'Gestão Energia HOTAS & Re-ligações (48h)',
    v: `Re-ligações USB (48h): <strong>${recons}</strong> ${recons >= 4 ? '⚠️' : '✅'}<br>Poupança energia no dispositivo: ${pmDevices.length ? '⚠️ ATIVA (' + pmDevices.length + ')' : '✅ Desativada / OK'}`,
  });

  // 5. Software em Conflito
  const sw = Array.isArray(sys.software) ? sys.software : [];
  cards.push({
    cls: sw.length ? 'warn' : 'ok',
    k: 'Software em Execução (Joysticks / RGB)',
    v: sw.length ? sw.join(', ') : '✅ Nenhum software concorrente detetado.',
  });

  grid.innerHTML = cards.map(c => `
    <div class="jdiag-sys-item ${c.cls}">
      <span class="jdiag-sys-k">${_joyDiagEsc(c.k)}</span>
      <div class="jdiag-sys-v">${c.v}</div>
    </div>`).join('');

  if (badge) {
    badge.textContent = `${usbDevs.length} disp. • ${sw.length} soft. • ${recons} rel. 48h`;
  }
}

function applyJoyDiagLive(d) {
  if (!d || typeof d !== 'object') return;
  _joyDiagRunning = !!d.running;

  const topBtn = document.getElementById('btn-joy-diag-top');
  if (topBtn) {
    topBtn.classList.toggle('recording', _joyDiagRunning);
    topBtn.textContent = _joyDiagRunning ? `🩺 REC ${_joyDiagFmtClock(d.elapsed)}` : '🩺 Diagnóstico';
  }

  const btnStart = document.getElementById('jdiag-btn-start');
  const btnStop = document.getElementById('jdiag-btn-stop');
  const pill = document.getElementById('jdiag-status-pill');
  const timerTxt = document.getElementById('jdiag-timer-txt');
  const prog = document.getElementById('jdiag-progress-fill');

  if (btnStart) btnStart.classList.toggle('hidden', _joyDiagRunning);
  if (btnStop) btnStop.classList.toggle('hidden', !_joyDiagRunning);
  if (pill) {
    if (_joyDiagRunning) {
      pill.textContent = d.mode === 'hands_off' ? '● REC MÃOS FORA' : '● REC INTERATIVO';
      pill.className = 'jdiag-pill rec';
    } else if (_joyDiagLastReport) {
      pill.textContent = 'CONCLUÍDO';
      pill.className = 'jdiag-pill done';
    } else {
      pill.textContent = 'PRONTO';
      pill.className = 'jdiag-pill';
    }
  }
  if (timerTxt) {
    timerTxt.textContent = d.duration > 0
      ? `${_joyDiagFmtClock(d.elapsed)} / ${_joyDiagFmtClock(d.duration)}`
      : _joyDiagFmtClock(d.elapsed);
  }
  if (prog) {
    const pct = d.duration > 0 ? Math.min(100, (Number(d.elapsed || 0) / d.duration) * 100) : (_joyDiagRunning ? 100 : 0);
    prog.style.width = `${pct.toFixed(1)}%`;
  }

  const devs = d.devices || {};
  const stk = devs.stick || {};
  const thr = devs.throttle || {};

  const totRaw = (stk.raw_presses || 0) + (thr.raw_presses || 0);
  const totShort = (stk.short || 0) + (thr.short || 0);
  const totMulti = (stk.multi || 0) + (thr.multi || 0);
  const totDrops = (stk.drops || 0) + (thr.drops || 0);
  const totDips = (stk.axis_dips || 0) + (thr.axis_dips || 0);
  const totShield = (stk.shield || 0) + (thr.shield || 0);
  const totAcc = (stk.accepted || 0) + (thr.accepted || 0);

  const setT = (id, v) => { const e = document.getElementById(id); if (e) e.textContent = v; };
  setT('jdiag-kpi-raw', String(totRaw));
  setT('jdiag-kpi-suspects', `${d.suspects || 0} eventos suspeitos`);
  setT('jdiag-kpi-short', String(totShort));
  setT('jdiag-kpi-power', `${totMulti} / ${totDrops}`);
  setT('jdiag-kpi-vdips', `${totDips} oscilações 5V nos eixos`);
  setT('jdiag-kpi-shield', `${totShield} / ${totAcc}`);

  setT('jdiag-stick-name', stk.name || 'Desconectado');
  setT('jdiag-stick-hz', stk.connected ? `${stk.hz || 0} Hz` : 'OFFLINE');
  setT('jdiag-thr-name', thr.name || 'Desconectado');
  setT('jdiag-thr-hz', thr.connected ? `${thr.hz || 0} Hz` : 'OFFLINE');

  _renderJoyDiagButtons('jdiag-stick-btns', stk.pressed, stk.pov);
  _renderJoyDiagButtons('jdiag-thr-btns', thr.pressed, thr.pov);
  _renderJoyDiagAxes('jdiag-stick-axes', stk.axes_detail);
  _renderJoyDiagAxes('jdiag-thr-axes', thr.axes_detail);

  if (d.system_ready && d.system && Object.keys(d.system).length) {
    applyJoyDiagSystemProbe(d.system);
  }

  const evs = Array.isArray(d.events) ? d.events : [];
  setT('jdiag-events-count', `${evs.length} recente${evs.length === 1 ? '' : 's'}`);
  const evBox = document.getElementById('jdiag-events-stream');
  if (evBox && evs.length) {
    const devLbl = { stick: 'MANCHE', throttle: 'MANETE' };
    evBox.innerHTML = evs.slice().reverse().map(e => {
      const bStr = (e.buttons || []).map(b => `B${b}`).join('+');
      return `<div class="jdiag-ev-row ${_joyDiagEsc(e.kind || '')}">
        <span style="color:var(--text-dim);">${_joyDiagEsc(e.t_lbl || '')}</span>
        <span style="color:var(--sc-cyan);font-weight:700;">${devLbl[e.device] || _joyDiagEsc(e.device)}</span>
        <span style="color:#fff;">${_joyDiagEsc((e.kind || '').toUpperCase())}</span>
        ${bStr ? `<span class="jdiag-btn-pill">${_joyDiagEsc(bStr)}</span>` : ''}
        <span style="color:var(--text-secondary);">${_joyDiagEsc(e.text || '')}</span>
      </div>`;
    }).join('');
  }
}

function applyJoyDiagReport(rep) {
  if (!rep || typeof rep !== 'object') return;
  _joyDiagLastReport = rep;
  _joyDiagRunning = false;

  const topBtn = document.getElementById('btn-joy-diag-top');
  if (topBtn) {
    topBtn.classList.remove('recording');
    topBtn.textContent = '🩺 Diagnóstico ✓';
  }
  const pill = document.getElementById('jdiag-status-pill');
  if (pill) {
    pill.textContent = 'DIAGNÓSTICO PRONTO';
    pill.className = 'jdiag-pill done';
  }
  const btnStart = document.getElementById('jdiag-btn-start');
  const btnStop = document.getElementById('jdiag-btn-stop');
  if (btnStart) btnStart.classList.remove('hidden');
  if (btnStop) btnStop.classList.add('hidden');

  if (rep.system && Object.keys(rep.system).length) {
    applyJoyDiagSystemProbe(rep.system, rep.meta?.context);
  }

  const sec = document.getElementById('jdiag-report-section');
  if (sec) sec.classList.remove('hidden');
  const footCopy = document.getElementById('jdiag-btn-copy-foot');
  if (footCopy) footCopy.classList.remove('hidden');

  const findings = Array.isArray(rep.findings) ? rep.findings : [];
  const mainF = findings.find(f => f.severity === 'crit' || f.severity === 'warn') || findings[0];
  const head = document.getElementById('jdiag-headline');
  if (head) {
    const sev = mainF ? mainF.severity : 'ok';
    head.className = `jdiag-headline ${sev}`;
    head.textContent = mainF
      ? `${sev === 'crit' ? '🚨 CAUSA PRINCIPAL PROVÁVEL: ' : (sev === 'warn' ? '⚠️ AVISO PRINCIPAL: ' : '✅ ')}${mainF.title} (${rep.suspects || 0} eventos suspeitos • ${rep.suspects_per_hour || 0}/h)`
      : `Diagnóstico concluído (${rep.suspects || 0} eventos suspeitos).`;
  }

  const dbBtn = document.getElementById('jdiag-btn-apply-db');
  if (dbBtn) {
    const rec = rep.recommended_debounce_ms;
    if (rec && rec > 0) {
      dbBtn.textContent = `🛡️ Aplicar Debounce Recomendado (${rec} ms)`;
      dbBtn.dataset.ms = String(rec);
      dbBtn.classList.remove('hidden');
    } else {
      dbBtn.classList.add('hidden');
    }
  }

  const tagMap = { crit: 'CRÍTICO', warn: 'AVISO', ok: 'OK', info: 'INFO' };
  const listEl = document.getElementById('jdiag-findings-list');
  if (listEl) {
    listEl.innerHTML = findings.map(f => {
      const sev = f.severity || 'info';
      const fixes = (f.fixes || []).map(x => `<li>${_joyDiagEsc(x)}</li>`).join('');
      return `<div class="jdiag-finding ${sev}">
        <div class="jdiag-finding-hdr">
          <span class="jdiag-sev-tag ${sev}">${tagMap[sev] || sev.toUpperCase()}</span>
          <span>${_joyDiagEsc(f.title)}</span>
        </div>
        <div class="jdiag-finding-ev">${_joyDiagEsc(f.evidence)}</div>
        ${fixes ? `<ol class="jdiag-finding-fixes">${fixes}</ol>` : ''}
      </div>`;
    }).join('');
  }

  const pre = document.getElementById('jdiag-report-text');
  if (pre) pre.textContent = String(rep.text || '');

  // Abre automaticamente o popup se o utilizador o tinha fechado durante um teste longo
  const modal = document.getElementById('joy-diag-modal');
  if (modal && !modal.classList.contains('active')) {
    modal.classList.add('active');
  }
}

async function copyJoyDiagReport() {
  const text = String(_joyDiagLastReport?.text || '');
  if (!text) return;
  try {
    await navigator.clipboard.writeText(text);
    const hint = document.getElementById('jdiag-footer-hint');
    if (hint) {
      hint.style.color = '#5ef2b6';
      hint.textContent = '✅ Relatório completo copiado para a área de transferência! Cola e envia para análise.';
    }
  } catch (_) {
    const pre = document.getElementById('jdiag-report-text');
    if (pre) {
      const sel = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(pre);
      sel.removeAllRanges();
      sel.addRange(range);
      document.execCommand('copy');
    }
  }
}

function downloadJoyDiagReport() {
  window.location.href = '/api/diagnostics/export';
}

function applyJoyDiagRecommendedDebounce() {
  const btn = document.getElementById('jdiag-btn-apply-db');
  const ms = parseInt(btn?.dataset?.ms || '60', 10);
  if (!ms || isNaN(ms)) return;
  _joyDiagSend({ type: 'diag_apply_debounce', ms });
  if (btn) {
    btn.textContent = `✅ Debounce ${ms} ms aplicado!`;
    btn.disabled = true;
  }
}
