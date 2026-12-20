(() => {
  const $ = (id) => document.getElementById(id);
  const state = {
    user: null,
    mode: 'login',
    selected: null,
    logOffset: 0,
    filesPath: '',
    theme: localStorage.getItem('ymd_theme') || 'light',
  };
  const labels = { queued: 'в очереди', running: 'идёт', completed: 'готово', failed: 'ошибка', cancelled: 'отменено' };

  const notify = (msg, error = false) => {
    const el = $('notice');
    el.textContent = msg;
    el.classList.toggle('error', error);
    el.hidden = false;
    clearTimeout(notify._t);
    notify._t = setTimeout(() => { el.hidden = true; }, error ? 6000 : 3000);
  };

  async function api(url, options = {}) {
    const res = await fetch(url, {
      credentials: 'same-origin',
      headers: options.body ? { 'Content-Type': 'application/json' } : {},
      ...options,
    });
    const text = await res.text();
    let data = {};
    try { data = text ? JSON.parse(text) : {}; } catch { data = { detail: text }; }
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    return data;
  }

  function applyTheme() {
    document.documentElement.dataset.theme = state.theme;
    $('theme-toggle').textContent = state.theme === 'dark' ? '☀' : '◐';
  }

  function showApp(user) {
    state.user = user;
    $('auth-card').hidden = true;
    $('main-app').hidden = false;
    $('user-chip').hidden = false;
    $('user-chip').textContent = user.username;
    $('logout-btn').hidden = false;
    updateTokenBadge(user);
    loadSettings();
    refreshJobs();
    loadFiles('');
  }

  function updateTokenBadge(user) {
    const badge = $('token-state');
    badge.textContent = user.yandex_token_set ? 'Токен сохранён' : 'Токен не сохранён';
    badge.classList.toggle('ready', !!user.yandex_token_set);
    $('token-delete').hidden = !user.yandex_token_set;
  }

  async function checkAuth() {
    try {
      const user = await api('/api/auth/me');
      showApp(user);
    } catch {
      const cfg = await api('/api/auth/config');
      state.mode = cfg.users_count === 0 ? 'register' : 'login';
      $('auth-title').textContent = state.mode === 'register' ? 'Создание аккаунта' : 'Вход';
      $('auth-submit').textContent = state.mode === 'register' ? 'Создать' : 'Войти';
      $('auth-switch').textContent = state.mode === 'register' ? 'Войти' : 'Регистрация';
      $('auth-switch').hidden = !cfg.registration_enabled;
    }
  }

  async function authSubmit(e) {
    e.preventDefault();
    const payload = { username: $('auth-username').value.trim(), password: $('auth-password').value };
    try {
      const path = state.mode === 'register' ? '/api/auth/register' : '/api/auth/login';
      const user = (await api(path, { method: 'POST', body: JSON.stringify(payload) })).user;
      showApp({ ...user, yandex_token_set: false });
      notify('Добро пожаловать');
    } catch (err) { notify(err.message, true); }
  }

  function formValues() {
    return {
      url: $('url').value.trim(),
      urls_text: $('urls_text').value.trim(),
      subdir: $('subdir').value.trim(),
      quality: Number($('quality').value),
      lyrics_format: $('lyrics_format').value,
      cover_resolution: $('cover_resolution').value,
      mp3_bitrate: Number($('mp3_bitrate').value),
      delay: Number($('delay').value),
      timeout: Number($('timeout').value),
      tries: Number($('tries').value),
      retry_delay: Number($('retry_delay').value),
      path_pattern: $('path_pattern').value.trim(),
      compatibility_level: Number($('compatibility_level').value),
      skip_existing: $('skip_existing').checked,
      embed_cover: $('embed_cover').checked,
      only_music: $('only_music').checked,
      stick_to_artist: $('stick_to_artist').checked,
      unsafe_path: $('unsafe_path').checked,
      flat_folder: $('flat_folder').checked,
      convert_mp3: $('convert_mp3').checked,
    };
  }

  async function loadSettings() {
    try {
      const data = await api('/api/settings');
      const v = data.values || {};
      Object.entries(v).forEach(([key, value]) => {
        const el = $(key);
        if (!el) return;
        if (typeof value === 'boolean') el.checked = value;
        else el.value = String(value);
      });
    } catch { /* ignore */ }
  }

  function saveSettings() {
    if (!state.user) return;
    const values = formValues();
    delete values.url;
    delete values.urls_text;
    api('/api/settings', { method: 'PUT', body: JSON.stringify({ values }) }).catch(() => {});
  }

  async function saveToken() {
    const token = $('token-input').value.trim();
    if (!token) return notify('Введите токен', true);
    try {
      await api('/api/auth/token', { method: 'PUT', body: JSON.stringify({ token }) });
      $('token-input').value = '';
      const me = await api('/api/auth/me');
      updateTokenBadge(me);
      notify('Токен сохранён');
    } catch (err) { notify(err.message, true); }
  }

  async function deleteToken() {
    try {
      await api('/api/auth/token', { method: 'DELETE' });
      updateTokenBadge({ yandex_token_set: false });
      notify('Токен удалён');
    } catch (err) { notify(err.message, true); }
  }

  async function refreshJobs() {
    if (!state.user) return;
    try {
      const data = await api('/api/jobs');
      const list = $('job-list');
      if (!data.items.length) { list.innerHTML = '<div class="empty">Задач нет</div>'; return; }
      list.innerHTML = data.items.map(j => `
        <div class="job-item ${j.id === state.selected ? 'active' : ''}" data-id="${j.id}">
          <span class="job-title">${escapeHtml(j.title || j.id)}</span>
          <span class="job-meta"><span class="status-${j.status}">${labels[j.status] || j.status}</span> · ${j.done}${j.total ? '/' + j.total : ''}</span>
        </div>`).join('');
      list.querySelectorAll('[data-id]').forEach(el => el.addEventListener('click', () => selectJob(el.dataset.id)));
      if (!state.selected && data.items.length) selectJob(data.items[0].id);
    } catch (err) { if (err.message.includes('401')) location.reload(); }
  }

  async function selectJob(id) {
    state.selected = id;
    state.logOffset = 0;
    $('detail-logs').textContent = '';
    refreshJobs();
    await refreshDetail();
  }

  async function refreshDetail() {
    if (!state.selected) return;
    try {
      const j = await api(`/api/jobs/${state.selected}?log_offset=${state.logOffset}`);
      $('detail-title').textContent = j.title || j.id;
      const badge = $('detail-status');
      badge.textContent = labels[j.status] || j.status;
      badge.className = `badge status-${j.status}`;
      const pct = j.total ? Math.min(100, Math.round(j.done / j.total * 100)) : (j.status === 'completed' ? 100 : 0);
      $('detail-progress').style.width = pct + '%';
      $('detail-meta').textContent = `Обработано: ${j.done}${j.total ? ' / ' + j.total : ''} · пропущено: ${j.skipped} · ошибок: ${j.failed}${j.current ? ' · ' + j.current : ''}`;
      if (j.logs?.length) {
        $('detail-logs').textContent += ($('detail-logs').textContent && !$('detail-logs').textContent.endsWith('\n') ? '\n' : '') + j.logs.join('\n');
        const logs = $('detail-logs'); logs.scrollTop = logs.scrollHeight;
      }
      state.logOffset = j.log_offset ?? state.logOffset;
      $('job-cancel').disabled = !['queued', 'running'].includes(j.status);
    } catch { /* ignore */ }
  }

  async function submitDownload(e) {
    e.preventDefault();
    const payload = formValues();
    if (!payload.url && !payload.urls_text) return notify('Укажите ссылку или список', true);
    saveSettings();
    const btn = $('submit-btn'); btn.disabled = true; btn.textContent = 'Создание...';
    try {
      const job = await api('/api/jobs', { method: 'POST', body: JSON.stringify(payload) });
      $('url').value = ''; $('urls_text').value = '';
      await refreshJobs(); await selectJob(job.id);
      notify('Задача создана');
    } catch (err) { notify(err.message, true); }
    finally { btn.disabled = false; btn.textContent = 'Начать загрузку'; }
  }

  function escapeHtml(s) { return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
  function fmtSize(n) { if (n == null) return '—'; if (n < 1024) return n + 'Б'; if (n < 1048576) return (n/1024).toFixed(1) + 'К'; return (n/1048576).toFixed(1) + 'М'; }

  async function loadFiles(path = '') {
    if (!state.user) return;
    state.filesPath = path;
    $('crumbs').innerHTML = '<a href="#" data-path="">корень</a>' + (path ? ' / ' + path.split('/').map((p,i,arr) => `<a href="#" data-path="${escapeHtml(arr.slice(0,i+1).join('/'))}">${escapeHtml(p)}</a>`).join('/') : '');
    $('crumbs').querySelectorAll('a').forEach(a => a.addEventListener('click', e => { e.preventDefault(); loadFiles(a.dataset.path); }));
    try {
      const data = await api('/api/files?path=' + encodeURIComponent(path));
      $('file-list').innerHTML = data.items.length ? data.items.map(f => `
        <div class="file-row">
          <div class="file-name">${f.is_dir ? `<button data-dir="${escapeHtml(f.path)}">📁 ${escapeHtml(f.name)}</button>` : `♪ ${escapeHtml(f.name)}`}</div>
          <div class="file-size">${f.is_dir ? 'папка' : fmtSize(f.size)}</div>
          <div class="file-action">${f.is_dir ? '' : `<a href="/api/files/download?path=${encodeURIComponent(f.path)}">↓</a>`}</div>
        </div>`).join('') : '<div class="empty">Папка пуста</div>';
      $('file-list').querySelectorAll('[data-dir]').forEach(b => b.addEventListener('click', () => loadFiles(b.dataset.dir)));
    } catch (err) { notify(err.message, true); }
  }

  function bind() {
    applyTheme();
    $('theme-toggle').addEventListener('click', () => { state.theme = state.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem('ymd_theme', state.theme); applyTheme(); });
    $('auth-form').addEventListener('submit', authSubmit);
    $('auth-switch').addEventListener('click', async () => {
      const cfg = await api('/api/auth/config');
      if (cfg.users_count > 0 && !cfg.registration_enabled) return notify('Регистрация отключена', true);
      state.mode = state.mode === 'login' ? 'register' : 'login';
      $('auth-title').textContent = state.mode === 'register' ? 'Создание аккаунта' : 'Вход';
      $('auth-submit').textContent = state.mode === 'register' ? 'Создать' : 'Войти';
      $('auth-switch').textContent = state.mode === 'register' ? 'Войти' : 'Регистрация';
    });
    $('logout-btn').addEventListener('click', async () => { await api('/api/auth/logout', { method: 'POST' }); location.reload(); });
    $('token-save').addEventListener('click', saveToken);
    $('token-delete').addEventListener('click', deleteToken);
    $('token-show').addEventListener('click', () => { const i = $('token-input'); i.type = i.type === 'password' ? 'text' : 'password'; });
    $('download-form').addEventListener('submit', submitDownload);
    ['quality','lyrics_format','cover_resolution','mp3_bitrate','subdir','path_pattern','delay','timeout','tries','retry_delay','compatibility_level','skip_existing','embed_cover','only_music','stick_to_artist','unsafe_path','flat_folder','convert_mp3'].forEach(id => $(id).addEventListener('change', saveSettings));
    $('urls-file').addEventListener('change', async e => { const f = e.target.files[0]; if (!f) return; const t = await f.text(); $('urls_text').value = ($('urls_text').value ? $('urls_text').value + '\n' : '') + t.trim(); e.target.value = ''; });
    $('jobs-refresh').addEventListener('click', () => { refreshJobs(); refreshDetail(); });
    $('jobs-clear').addEventListener('click', async () => { if (!confirm('Очистить завершённые, отменённые и ошибочные задачи?')) return; await api('/api/jobs/clear', { method: 'DELETE', body: JSON.stringify({}) }); state.selected = null; refreshJobs(); $('detail-logs').textContent = ''; });
    $('job-cancel').addEventListener('click', async () => { if (state.selected) { await api(`/api/jobs/${state.selected}/cancel`, { method: 'POST' }); refreshJobs(); refreshDetail(); } });
    $('files-refresh').addEventListener('click', () => loadFiles(state.filesPath));
    $('files-up').addEventListener('click', () => loadFiles(state.filesPath.split('/').filter(Boolean).slice(0, -1).join('/')));
    setInterval(() => { if (state.user) { refreshJobs(); refreshDetail(); } }, 2500);
  }

  bind();
  checkAuth();
})();
