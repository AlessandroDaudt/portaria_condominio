// --- CONFIGURAÇÃO ---
// Mesma origem do site: Nginx serve o frontend e faz proxy das rotas de API
const API_BASE_URL = '';

let SESSION = { csrf: null, user: null, gates: [] };
const IS_LOGIN_PAGE = location.pathname.endsWith('/login.html') || location.pathname === '/login' || location.pathname === '/login/';
const IS_MOBILE = /Mobi|Android|iPhone|iPad|iPod|Opera Mini|IEMobile/i.test(navigator.userAgent) || (window.innerWidth && window.innerWidth <= 768);
let OVERLAY_ACTIVE = false;
let OVERLAY_CAM_ID = null;
let OVERLAY_DELAY_MS = 1000;
let OVERLAY_TIMER = null;
let _overlayTouchStartY = null;
let _overlayTouchCurrY = null;
let _overlayHandlersBound = false;

function csrfHeaders(extra = {}) {
  return { ...extra, 'X-CSRF-Token': SESSION.csrf || '' };
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, character => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  })[character]);
}

function positiveInteger(value) {
  const parsed = Number.parseInt(value, 10);
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null;
}

function appendPhoneInput(container, value = '') {
  if (!container || container.children.length >= 10) return;
  const row = document.createElement('div');
  row.style.display = 'flex';
  row.style.gap = '6px';
  row.style.marginBottom = '6px';

  const input = document.createElement('input');
  input.type = 'tel';
  input.name = 'phone_numbers[]';
  input.value = String(value ?? '');
  input.placeholder = '(XX) XXXXX-XXXX';
  input.style.cssText = 'flex:1; padding:8px; border:1px solid #ddd; border-radius:6px;';

  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'gate-btn inline';
  button.textContent = 'Remover';
  button.setAttribute('aria-label', 'remover telefone');
  button.addEventListener('click', () => row.remove());

  row.append(input, button);
  container.appendChild(row);
}

function formatBrTime(ts) {
  try {
    if (!ts) return '';
    const d = new Date(ts);
    // Exibe no fuso de São Paulo (GMT-3)
    return d.toLocaleString('pt-BR', { timeZone: 'America/Sao_Paulo' });
  } catch {
    return String(ts || '');
  }
}

function logConsole(message, level = 'info') {
  const wrap = document.getElementById('console-output');
  if (!wrap) return;
  const ts = new Date().toLocaleTimeString();
  // Atualiza uma única linha de status (sem acumular histórico)
  const line = document.createElement('div');
  line.className = `log ${['info', 'success', 'error'].includes(level) ? level : 'info'}`;
  line.textContent = `[${ts}] ${message}`;
  wrap.replaceChildren(line);
}

document.addEventListener('DOMContentLoaded', async () => {
  if (IS_LOGIN_PAGE) {
    const form = document.getElementById('login-form');
    if (form) form.addEventListener('submit', window._loginFormHandler);
    fetch('/api/session-data', { credentials: 'include' })
      .then(response => { if (response.ok) location.href = '/'; })
      .catch(() => {});
    return;
  }

  await carregarSessaoOuRedirecionar();
  if (!SESSION.user) return;
  buildAdminMenu();

  const page = location.pathname.split('/').pop();
  if (page === 'users.html') return window._usersPageInit();
  if (page === 'logs.html') return window._logsPageInit();
  if (page === 'profile.html') return window._profilePageInit();
  if (page === 'settings.html') return window._settingsPageInit();

    // Em dispositivos móveis, mover os botões para o topo
    if (IS_MOBILE) {
      const camerasSection = document.getElementById('cameras-section');
      const gatesSection = document.getElementById('gates-section');
      if (camerasSection && gatesSection && gatesSection !== camerasSection.previousElementSibling) {
        camerasSection.parentNode.insertBefore(gatesSection, camerasSection);
      }
    }
    montarCameras();
    montarPortoes();
    const reloadBtn = document.getElementById('reload-cameras-btn');
    if (reloadBtn) {
      reloadBtn.addEventListener('click', () => {
        reloadCamerasNow();
        logConsole('Câmeras recarregadas manualmente.', 'info');
      });
    }
    // Listeners do overlay (mobile)
    const backBtn = document.getElementById('overlay-back-btn');
  if (backBtn) backBtn.addEventListener('click', closeCameraOverlay);
  logConsole('Interface pronta. Selecione um portão para acionar.', 'info');
});

async function carregarSessaoOuRedirecionar() {
  try {
    const resp = await fetch(`${API_BASE_URL}/api/session-data`, { credentials: 'include' });
    if (resp.status === 401) {
      if (!IS_LOGIN_PAGE) {
        window.location.href = '/login.html';
      }
      return;
    }
    const data = await resp.json();
    SESSION.user = data;
    SESSION.csrf = data && data.csrf_token ? data.csrf_token : null;
    SESSION.gates = data && Array.isArray(data.gates) ? data.gates : [];
  } catch (e) {
    console.error('Erro ao obter sessão:', e);
    window.location.href = '/login.html';
  }
}

// Constrói o menu administrativo e ações de sessão
function buildAdminMenu() {
  const menuBtn = document.getElementById('admin-menu-btn');
  if (!menuBtn) return;
  // Simplificado: sempre navegar para a página de configurações
  menuBtn.addEventListener('click', (ev) => {
    ev.preventDefault();
    ev.stopPropagation();
    window.location.href = '/settings.html';
  });
}

// ====== Páginas auxiliares (admin/users, logs, profile) ======
async function carregarListaUsuarios() {
  const cont = document.getElementById('users-table-container');
  if (!cont) return;
  cont.innerHTML = '<p>Carregando utilizadores...</p>';
  try {
    const r = await fetch(`${API_BASE_URL}/api/admin/users`, { credentials: 'include' });
    if (!r.ok) throw new Error(await r.text());
    const users = await r.json();
    let html = '<table style="width:100%; border-collapse:collapse;">';
    html += '<thead><tr>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Login</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Nome</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Email</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Telefones</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Função</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Ações</th>'+
      '</tr></thead><tbody>';
    users.forEach(u => {
      const id = positiveInteger(u.id);
      if (!id) return;
      const phones = (u.phone_numbers || []).map(escapeHtml).join(', ');
      html += `<tr>`+
        `<td style="padding:8px; border-bottom:1px solid #eee;">${escapeHtml(u.username)}</td>`+
        `<td style="padding:8px; border-bottom:1px solid #eee;">${escapeHtml(u.display_name || u.username)}</td>`+
        `<td style="padding:8px; border-bottom:1px solid #eee;">${escapeHtml(u.email1 || '-')}</td>`+
        `<td style="padding:8px; border-bottom:1px solid #eee;">${phones || '-'}</td>`+
        `<td style="padding:8px; border-bottom:1px solid #eee; color:#06b6d4;">${escapeHtml(u.role)}</td>`+
        `<td style="padding:8px; border-bottom:1px solid #eee;">`+
          `<div class="action-buttons">`+
            `<button data-action="edit" data-id="${id}" class="gate-btn">Editar</button>`+
            `${(SESSION.user && SESSION.user.user_id !== id) ? `<button data-action="del" data-id="${id}" data-username="${escapeHtml(u.username)}" class="gate-btn btn-danger">Apagar</button>`: ''}`+
          `</div>`+
        `</td>`+
      `</tr>`;
    });
    html += '</tbody></table>';
    cont.innerHTML = html;
  } catch (e) {
    cont.textContent = `Erro ao carregar utilizadores: ${e.message}`;
    cont.style.color = '#dc2626';
  }
}

async function submitUserForm(ev) {
  ev.preventDefault();
  const f = ev.target;
  const id = f.querySelector('[name="id"]').value.trim();
  const payload = {
    username: f.querySelector('[name="username"]').disabled ? undefined : f.querySelector('[name="username"]').value.trim(),
    display_name: f.querySelector('[name="display_name"]').value.trim(),
    email1: f.querySelector('[name="email1"]').value.trim(),
    email2: f.querySelector('[name="email2"]').value.trim(),
    phone_numbers: Array.from(f.querySelectorAll('[name="phone_numbers[]"]')).map(i => i.value.trim()).filter(Boolean)
  };
  const pwd = f.querySelector('[name="password"]').value.trim();
  if (pwd) payload.password = pwd;
  const url = id ? `${API_BASE_URL}/api/admin/users/${id}` : `${API_BASE_URL}/api/admin/users`;
  try {
    const r = await fetch(url, {
      method: 'POST',
      credentials: 'include',
      headers: csrfHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload)
    });
    if (!r.ok) throw new Error(await r.text());
    alert(`Utilizador ${id ? 'atualizado' : 'criado'} com sucesso.`);
    if (document.getElementById('users-table-container')) await carregarListaUsuarios();
  } catch (e) {
    alert(`Erro ao salvar: ${e.message}`);
  }
}

async function deleteUserById(id, username) {
  if (!confirm(`Apagar utilizador '${username}'?`)) return;
  try {
    const r = await fetch(`${API_BASE_URL}/api/admin/users/${id}`, {
      method: 'DELETE',
      credentials: 'include',
      headers: csrfHeaders()
    });
    if (!r.ok) throw new Error(await r.text());
    await carregarListaUsuarios();
  } catch (e) { alert(`Erro ao apagar: ${e.message}`); }
}

async function carregarLogs() {
  const cont = document.getElementById('logs-table-container');
  if (!cont) return;
  cont.innerHTML = '<p>Carregando logs...</p>';
  try {
    const r = await fetch(`${API_BASE_URL}/api/admin/logs`, { credentials: 'include' });
    if (!r.ok) throw new Error(await r.text());
    const logs = await r.json();
    let html = '<table style="width:100%; border-collapse:collapse;">';
    html += '<thead><tr>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Data/Hora</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Utilizador</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Evento</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Descrição</th>'+
      '<th style="text-align:left; padding:8px; border-bottom:1px solid #ddd;">Imagens</th>'+
      '</tr></thead><tbody>';
    logs.forEach(l => {
      const ts = escapeHtml(formatBrTime(l.timestamp));
      const imgs = (l.attachments || []).map(fn => {
        const path = encodeURIComponent(String(fn));
        return `<a href="/snapshots/${path}" target="_blank" rel="noopener noreferrer"><img src="/snapshots/${path}" alt="snapshot" style="height:60px; border:1px solid #374151; border-radius:4px; margin-right:4px;"/></a>`;
      }).join('');
      html += `<tr>`+
        `<td style=\"padding:8px; border-bottom:1px solid #eee; color:#6b7280;\">${ts}</td>`+
        `<td style=\"padding:8px; border-bottom:1px solid #eee; font-weight:600;\">${escapeHtml(l.username)}</td>`+
        `<td style=\"padding:8px; border-bottom:1px solid #eee; color:#f59e0b;\">${escapeHtml(l.event_type)}</td>`+
        `<td style=\"padding:8px; border-bottom:1px solid #eee;\">${escapeHtml(l.description || '')}</td>`+
        `<td style=\"padding:8px; border-bottom:1px solid #eee;\">${imgs || '-'}</td>`+
      `</tr>`;
    });
    html += '</tbody></table>';
    cont.innerHTML = html;
  } catch (e) {
    cont.textContent = `Erro ao carregar logs: ${e.message}`;
    cont.style.color = '#dc2626';
  }
}

function preencherPerfil() {
  const f = document.getElementById('profile-form');
  if (!f || !SESSION.user) return;
  f.querySelector('[name="username"]').value = SESSION.user.username || '';
  f.querySelector('[name="display_name"]').value = SESSION.user.display_name || '';
  f.querySelector('[name="email1"]').value = SESSION.user.email1 || '';
  f.querySelector('[name="email2"]').value = SESSION.user.email2 || '';
  const phoneWrap = document.getElementById('profile-phones');
  phoneWrap.innerHTML = '';
  const phones = Array.isArray(SESSION.user.phone_numbers) ? SESSION.user.phone_numbers : [];
  const ph = phones.length ? phones : [''];
  ph.forEach(p => addPhoneInputProfile(p));
}

function addPhoneInputProfile(val='') {
  const phoneWrap = document.getElementById('profile-phones');
  if (!phoneWrap) return;
  appendPhoneInput(phoneWrap, val);
}

async function submitProfile(ev) {
  ev.preventDefault();
  const f = ev.target;
  const payload = {
    display_name: f.querySelector('[name="display_name"]').value.trim(),
    email1: f.querySelector('[name="email1"]').value.trim(),
    email2: f.querySelector('[name="email2"]').value.trim(),
    phone_numbers: Array.from(f.querySelectorAll('[name="phone_numbers[]"]')).map(i => i.value.trim()).filter(Boolean)
  };
  const pwd = f.querySelector('[name="password"]').value.trim();
  if (pwd) payload.password = pwd;
  try {
    const id = SESSION.user.user_id;
    const r = await fetch(`${API_BASE_URL}/api/admin/users/${id}`, {
      method: 'POST',
      credentials: 'include',
      headers: csrfHeaders({ 'Content-Type': 'application/json' }),
      body: JSON.stringify(payload)
    });
    if (!r.ok) throw new Error(await r.text());
    alert('Perfil atualizado com sucesso.');
  } catch (e) {
    alert(`Erro ao atualizar perfil: ${e.message}`);
  }
}

// helpers para páginas dedicadas
window._usersPageInit = async function () {
  if (!SESSION.user || !SESSION.user.is_admin) { location.href = '/'; return; }
  await carregarListaUsuarios();
  const createBtn = document.getElementById('create-user-btn');
  const formWrap = document.getElementById('user-editor');
  const form = document.getElementById('user-form');
  if (createBtn && formWrap && form) {
    createBtn.addEventListener('click', () => {
      form.reset();
      form.querySelector('[name="id"]').value = '';
      form.querySelector('[name="username"]').disabled = false;
      formWrap.style.display = 'block';
    });
    form.addEventListener('submit', submitUserForm);
    document.getElementById('add-phone-btn').addEventListener('click', () => {
      const list = document.getElementById('user-phones');
      appendPhoneInput(list);
    });
    document.getElementById('users-table-container').addEventListener('click', (ev) => {
      const btn = ev.target.closest('button[data-action]');
      if (!btn) return;
      const action = btn.getAttribute('data-action');
      const id = btn.getAttribute('data-id');
      if (action === 'edit') {
        fetch(`${API_BASE_URL}/api/admin/users`, { credentials: 'include' }).then(r => r.json()).then(users => {
          const u = users.find(x => String(x.id) === String(id));
          if (!u) return;
          form.reset();
          form.querySelector('[name="id"]').value = u.id;
          const un = form.querySelector('[name="username"]');
          un.value = u.username; un.disabled = false;
          form.querySelector('[name="display_name"]').value = u.display_name || '';
          form.querySelector('[name="email1"]').value = u.email1 || '';
          form.querySelector('[name="email2"]').value = u.email2 || '';
          const list = document.getElementById('user-phones');
          list.innerHTML = '';
          (u.phone_numbers || ['']).forEach(p => {
            appendPhoneInput(list, p);
          });
          formWrap.style.display = 'block';
        });
      } else if (action === 'del') {
        const username = btn.getAttribute('data-username');
        deleteUserById(id, username);
      }
    });
  }
}

window._logsPageInit = async function () {
  if (!SESSION.user || !SESSION.user.is_admin) { location.href = '/'; return; }
  await carregarLogs();
}

window._profilePageInit = async function () {
  preencherPerfil();
  const form = document.getElementById('profile-form');
  if (form) form.addEventListener('submit', submitProfile);
  const addBtn = document.getElementById('profile-add-phone-btn');
  if (addBtn) addBtn.addEventListener('click', () => addPhoneInputProfile(''));
}

// Página de Configurações
window._settingsPageInit = async function () {
  const cont = document.getElementById('settings-container');
  if (!cont) return;
  const isAdmin = !!(SESSION.user && SESSION.user.is_admin);
  let html = '';
  if (isAdmin) {
    html += `<a class=\"gate-btn\" href=\"/logs.html\" style=\"display:block; text-align:center; margin-bottom:8px;\">Ver logs de eventos</a>`;
    html += `<a class=\"gate-btn\" href=\"/users.html\" style=\"display:block; text-align:center; margin-bottom:8px;\">Gerenciar utilizadores</a>`;
  }
  html += `<a class=\"gate-btn\" href=\"/profile.html\" style=\"display:block; text-align:center; margin-bottom:8px;\">Gerenciar meu perfil</a>`;
  html += `<a class=\"gate-btn\" href=\"/\" style=\"display:block; text-align:center; margin-bottom:8px;\">Voltar ao painel</a>`;
  html += `<button id=\"settings-logout\" class=\"gate-btn\" style=\"width:100%;\">Sair</button>`;
  cont.innerHTML = html;
  const logoutBtn = document.getElementById('settings-logout');
  if (logoutBtn) {
    logoutBtn.addEventListener('click', async () => {
      try {
        await fetch(`${API_BASE_URL}/api/logout`, {
          method: 'POST',
          credentials: 'include',
          headers: csrfHeaders()
        });
      } catch {}
      window.location.href = '/login.html';
    });
  }
}

function montarCameras() {
  const container = document.getElementById('cameras-container');
  if (!container) return;
  container.innerHTML = '';

  let cameras = (SESSION.user && SESSION.user.cameras) ? SESSION.user.cameras : [];
  // Em dispositivos móveis, exibir apenas câmeras 17 (Extra) e 3 (Pátio)
  if (IS_MOBILE) {
    const allowed = new Set([17, 3]);
    cameras = cameras.filter(c => allowed.has(Number(c.id)));
  }
  if (!cameras.length) {
    container.innerHTML = '<p>Nenhuma câmera disponível para o seu usuário.</p>';
    return;
  }

  cameras.forEach((cam) => {
    const cameraId = positiveInteger(cam.id);
    if (!cameraId) return;
    const cameraDiv = document.createElement('div');
    cameraDiv.className = 'camera-item';
    const imgId = `cam-img-${cameraId}`;
    const heading = document.createElement('h3');
    heading.textContent = cam.name || `Câmera ${cameraId}`;
    const image = document.createElement('img');
    image.id = imgId;
    image.alt = `Câmera ${cameraId}`;
    image.style.cssText = 'width:100%; height:180px; object-fit:cover; border-radius:4px; background:#222;';
    cameraDiv.append(heading, image);
    container.appendChild(cameraDiv);

    const imgEl = image;
    let delayMs = 1000; // 1 FPS inicial
    const loop = () => {
      // define handlers antes de trocar o src
      imgEl.onload = () => { delayMs = 1000; setTimeout(loop, delayMs); };
      imgEl.onerror = () => { delayMs = Math.min(delayMs * 2, 15000); setTimeout(loop, delayMs); };
      imgEl.src = `/cameras/${cameraId}/snapshot.jpg?ts=${Date.now()}`;
    };
    loop();

    // Click para foco (agora também em PCs)
    imgEl.style.cursor = 'pointer';
    imgEl.addEventListener('click', () => openCameraOverlay(cameraId, cam.name));
  });
}

function reloadCamerasNow() {
  document.querySelectorAll('img[id^="cam-img-"]').forEach((img) => {
    const idPart = img.id.substring('cam-img-'.length);
    const ch = Number(idPart);
    if (!Number.isNaN(ch)) {
      img.src = `/cameras/${ch}/snapshot.jpg?ts=${Date.now()}`;
    }
  });
}

function renderOverlayGates() {
  const cont = document.getElementById('overlay-gates-container');
  if (!cont) return;
  cont.innerHTML = '';
  const gates = [ { id: 1, name: 'Portão de Pedestres' }, { id: 2, name: 'Portão de veiculos' } ];
  gates.forEach(g => {
    const div = document.createElement('div');
    div.className = 'controle-item';
    const button = document.createElement('button');
    button.className = 'gate-btn';
    button.dataset.gateId = String(g.id);
    button.textContent = g.name;
    div.appendChild(button);
    cont.appendChild(div);
  });
  cont.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('button[data-gate-id]');
    if (!btn) return;
    const gateId = Number(btn.getAttribute('data-gate-id'));
    const label = gateId === 1 ? 'Portão de Pedestres' : (gateId === 2 ? 'Portão de veiculos' : `Portão ${gateId}`);
    logConsole(`Comando de abertura enviado para ${label}...`, 'info');
    btn.disabled = true;
    try { await abrirPortao(gateId); } finally { setTimeout(() => { btn.disabled = false; }, 3000); }
  });
}

function openCameraOverlay(camId, camName) {
  const overlay = document.getElementById('camera-overlay');
  const img = document.getElementById('overlay-camera-img');
  if (!overlay || !img) return;
  OVERLAY_ACTIVE = true;
  OVERLAY_CAM_ID = camId;
  OVERLAY_DELAY_MS = 500; // começa mais responsivo no foco
  renderOverlayGates();
  overlay.classList.add('active');
  bindOverlayGestures();
  const loop = () => {
    if (!OVERLAY_ACTIVE) return;
    img.onload = () => { OVERLAY_DELAY_MS = 1000; OVERLAY_TIMER = setTimeout(loop, OVERLAY_DELAY_MS); };
    img.onerror = () => { OVERLAY_DELAY_MS = Math.min(OVERLAY_DELAY_MS * 2, 8000); OVERLAY_TIMER = setTimeout(loop, OVERLAY_DELAY_MS); };
    img.src = `/cameras/${OVERLAY_CAM_ID}/snapshot.jpg?ts=${Date.now()}`;
  };
  loop();
}

function closeCameraOverlay() {
  const overlay = document.getElementById('camera-overlay');
  const img = document.getElementById('overlay-camera-img');
  if (!overlay || !img) return;
  OVERLAY_ACTIVE = false;
  if (OVERLAY_TIMER) { clearTimeout(OVERLAY_TIMER); OVERLAY_TIMER = null; }
  img.removeAttribute('src');
  unbindOverlayGestures();
  overlay.style.transform = '';
  overlay.style.transition = '';
  overlay.classList.remove('active');
}

function bindOverlayGestures() {
  if (_overlayHandlersBound) return;
  const overlay = document.getElementById('camera-overlay');
  if (!overlay) return;
  const onStart = (ev) => {
    if (!ev.touches || ev.touches.length !== 1) return;
    _overlayTouchStartY = ev.touches[0].clientY;
    _overlayTouchCurrY = _overlayTouchStartY;
    overlay.style.transition = 'none';
  };
  const onMove = (ev) => {
    if (_overlayTouchStartY == null) return;
    const y = ev.touches && ev.touches[0] ? ev.touches[0].clientY : _overlayTouchCurrY;
    _overlayTouchCurrY = y;
    const dy = Math.max(0, y - _overlayTouchStartY);
    if (dy > 5) {
      overlay.style.transform = `translateY(${Math.min(dy, window.innerHeight * 0.8)}px)`;
    }
  };
  const onEnd = () => {
    if (_overlayTouchStartY == null) return;
    const dy = Math.max(0, (_overlayTouchCurrY || _overlayTouchStartY) - _overlayTouchStartY);
    _overlayTouchStartY = null;
    _overlayTouchCurrY = null;
    overlay.style.transition = 'transform 160ms ease-out';
    if (dy > 120) {
      overlay.style.transform = 'translateY(100%)';
      setTimeout(() => { closeCameraOverlay(); }, 150);
    } else {
      overlay.style.transform = 'translateY(0)';
      setTimeout(() => { overlay.style.transform = ''; overlay.style.transition = ''; }, 170);
    }
  };
  overlay.addEventListener('touchstart', onStart, { passive: true });
  overlay.addEventListener('touchmove', onMove, { passive: true });
  overlay.addEventListener('touchend', onEnd, { passive: true });
  overlay.addEventListener('touchcancel', onEnd, { passive: true });
  _overlayHandlersBound = { onStart, onMove, onEnd };
}

function unbindOverlayGestures() {
  if (!_overlayHandlersBound) return;
  const overlay = document.getElementById('camera-overlay');
  if (!overlay) return;
  overlay.removeEventListener('touchstart', _overlayHandlersBound.onStart);
  overlay.removeEventListener('touchmove', _overlayHandlersBound.onMove);
  overlay.removeEventListener('touchend', _overlayHandlersBound.onEnd);
  overlay.removeEventListener('touchcancel', _overlayHandlersBound.onEnd);
  _overlayHandlersBound = false;
}

function montarPortoes() {
  const container = document.getElementById('portas-container');
  if (!container) return;
  container.innerHTML = '';

  const gates = SESSION.gates && SESSION.gates.length ? SESSION.gates : [
    { id: 1, name: 'Portão 1' },
    { id: 2, name: 'Portão 2' }
  ];

  gates.forEach((gate) => {
    const gateId = positiveInteger(gate.id);
    if (!gateId) return;
    const div = document.createElement('div');
    div.className = 'controle-item';
    const label = gateId === 1
      ? 'Portão de Pedestres'
      : (gateId === 2 ? 'Portão de veiculos' : (gate.name || `Portão ${gateId}`));
    const button = document.createElement('button');
    button.className = 'gate-btn';
    button.dataset.gateId = String(gateId);
    button.textContent = label;
    div.appendChild(button);
    container.appendChild(div);
  });

  container.addEventListener('click', async (ev) => {
    const btn = ev.target.closest('button[data-gate-id]');
    if (!btn) return;
    const gateId = Number(btn.getAttribute('data-gate-id'));
    const label = gateId === 1 ? 'Portão de Pedestres' : (gateId === 2 ? 'Portão de veiculos' : `Portão ${gateId}`);
    // Mensagem imediata: comando enviado
    logConsole(`Comando de abertura enviado para ${label}...`, 'info');
    // evita acionamentos repetidos acidentais
    btn.disabled = true;
    try { await abrirPortao(gateId); } finally { setTimeout(() => { btn.disabled = false; }, 3000); }
  });
}

async function abrirPortao(gateId) {
  try {
    const resp = await fetch(`${API_BASE_URL}/gate/${gateId}`, {
      method: 'POST',
      credentials: 'include',
      headers: csrfHeaders()
    });
    if (!resp.ok) {
      const txt = await resp.text();
      logConsole(`Falha ao acionar portão ${gateId}: ${resp.status} ${txt}`, 'error');
      return;
    }
    logConsole(`Portão ${gateId} acionado com sucesso.`, 'success');
  } catch (e) {
    console.error('Erro ao abrir portão:', e);
    logConsole('Erro ao acionar portão (ver console do navegador).', 'error');
  }
}

// Login submit (usado por login.html)
async function realizarLogin(username, password, remember) {
  const resp = await fetch(`${API_BASE_URL}/api/login`, {
    method: 'POST',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      'X-Requested-With': 'XMLHttpRequest'
    },
    body: JSON.stringify({ username, password, remember_me: !!remember })
  });
  return resp;
}

window._loginFormHandler = async function (ev) {
  ev.preventDefault();
  const form = ev.target;
  const u = form.querySelector('input[name="username"]').value;
  const p = form.querySelector('input[name="password"]').value;
  const r = form.querySelector('input[name="remember"]')?.checked;
  const msgEl = document.getElementById('login-message');
  if (msgEl) { msgEl.textContent = ''; msgEl.style.color = '#b91c1c'; }
  try {
    const resp = await realizarLogin(u, p, r);
    if (!resp.ok) {
      const msg = await resp.text();
      if (msgEl) { msgEl.textContent = msg || 'Credenciais inválidas.'; }
      return;
    }
    if (msgEl) { msgEl.style.color = '#166534'; msgEl.textContent = 'Login efetuado com sucesso. Redirecionando...'; }
    window.location.href = '/';
  } catch (e) {
    if (msgEl) { msgEl.textContent = 'Erro ao efetuar login.'; }
  }
};
