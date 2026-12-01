(() => {
    'use strict';

    const $ = (id) => document.getElementById(id);
    const previewFrame = $('previewFrame');
    let config = null;
    let dirty = false;
    let toastTimer = null;

    function toast(msg) {
        const el = $('toast');
        el.textContent = msg;
        el.classList.add('visible');
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => el.classList.remove('visible'), 2400);
    }

    function getPath(obj, path) {
        return path.split('.').reduce((acc, key) => (acc == null ? undefined : acc[key]), obj);
    }

    function setPath(obj, path, value) {
        const keys = path.split('.');
        let cur = obj;
        keys.slice(0, -1).forEach((key) => {
            if (typeof cur[key] !== 'object' || cur[key] === null) cur[key] = {};
            cur = cur[key];
        });
        cur[keys[keys.length - 1]] = value;
    }

    function setDirty(flag) {
        dirty = flag;
        $('dirtyBadge').classList.toggle('hidden', !flag);
    }

    function postToPreview(msg) {
        if (previewFrame.contentWindow) {
            previewFrame.contentWindow.postMessage(msg, window.location.origin);
        }
    }

    function pushPreview() {
        if (config) postToPreview({ type: 'preview_config', config, isDraft: dirty });
    }

    async function api(url, options = {}) {
        const res = await fetch(url, options);
        if (res.status === 401) {
            $('authModal').classList.remove('hidden');
            throw new Error('Password required');
        }
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
        return data;
    }

    function refreshDerived() {
        document.querySelectorAll('[data-display]').forEach((el) => {
            const val = getPath(config, el.dataset.display);
            el.textContent = val === undefined ? '' : `${val}${el.dataset.suffix || ''}`;
        });
        const mode = getPath(config, 'banner.mode');
        $('mediaFields').classList.toggle('hidden', mode !== 'image' && mode !== 'video');
        $('gradientFields').classList.toggle('hidden', mode === 'image' || mode === 'video');
    }

    function hydrate() {
        document.querySelectorAll('[data-path]').forEach((el) => {
            const val = getPath(config, el.dataset.path);
            if (el.type === 'checkbox') el.checked = !!val;
            else el.value = val == null ? '' : String(val);
        });
        refreshDerived();
    }

    function onEdit() {
        setDirty(true);
        refreshDerived();
        pushPreview();
    }

    document.querySelectorAll('[data-path]').forEach((el) => {
        const evt = el.type === 'checkbox' || el.tagName === 'SELECT' ? 'change' : 'input';
        el.addEventListener(evt, () => {
            if (!config) return;
            let value = el.value;
            if (el.type === 'checkbox') value = el.checked;
            else if (el.dataset.type === 'number') value = Number(el.value);
            setPath(config, el.dataset.path, value);
            onEdit();
        });
    });

    async function loadUploads() {
        const list = $('uploadsList');
        try {
            const data = await api('/api/uploads');
            list.innerHTML = '';
            (data.files || []).forEach((file) => {
                const row = document.createElement('div');
                row.className = 'upload-item';
                const name = document.createElement('span');
                name.textContent = file.filename;
                name.title = file.filename;

                const use = document.createElement('button');
                use.type = 'button';
                use.className = 'btn';
                use.textContent = 'Use';
                use.addEventListener('click', () => {
                    config.banner.mediaUrl = file.url;
                    config.banner.mode = file.media_type === 'video' ? 'video' : 'image';
                    hydrate();
                    onEdit();
                });

                const del = document.createElement('button');
                del.type = 'button';
                del.className = 'btn';
                del.textContent = 'Delete';
                del.addEventListener('click', async () => {
                    try {
                        await api(`/api/uploads/${encodeURIComponent(file.filename)}`, { method: 'DELETE' });
                        loadUploads();
                    } catch (err) {
                        toast(err.message);
                    }
                });

                row.append(name, use, del);
                list.appendChild(row);
            });
        } catch (_) {
            list.innerHTML = '';
        }
    }

    $('uploadBtn').addEventListener('click', () => $('uploadInput').click());
    $('uploadInput').addEventListener('change', async (e) => {
        const file = e.target.files && e.target.files[0];
        if (!file) return;
        const form = new FormData();
        form.append('file', file);
        form.append('kind', 'banner');
        try {
            toast('Uploading...');
            const res = await api('/api/upload', { method: 'POST', body: form });
            config.banner.mediaUrl = res.url;
            config.banner.mode = res.media_type === 'video' ? 'video' : 'image';
            hydrate();
            onEdit();
            loadUploads();
            toast('Uploaded');
        } catch (err) {
            toast(`Upload failed: ${err.message}`);
        } finally {
            e.target.value = '';
        }
    });

    $('saveBtn').addEventListener('click', async () => {
        try {
            const data = await api('/api/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(config),
            });
            config = data.config;
            setDirty(false);
            hydrate();
            pushPreview();
            toast('Saved');
        } catch (err) {
            toast(`Save failed: ${err.message}`);
        }
    });

    $('resetBtn').addEventListener('click', async () => {
        if (!confirm('Reset everything to defaults?')) return;
        try {
            const data = await api('/api/config/reset', { method: 'POST' });
            config = data.config;
            setDirty(false);
            hydrate();
            pushPreview();
            toast('Reset');
        } catch (err) {
            toast(`Reset failed: ${err.message}`);
        }
    });

    $('testGreetingBtn').addEventListener('click', () => {
        postToPreview({ type: 'preview_greeting', data: { username: 'viewer', test: true } });
    });
    $('testPingBtn').addEventListener('click', () => {
        postToPreview({ type: 'preview_ping', seconds: 20 });
    });
    document.querySelectorAll('.steam-btn').forEach((btn) => {
        btn.addEventListener('click', () => postToPreview({ type: 'preview_steam', status: btn.dataset.status }));
    });

    previewFrame.addEventListener('load', () => setTimeout(pushPreview, 100));

    $('authForm').addEventListener('submit', async (e) => {
        e.preventDefault();
        $('authError').classList.add('hidden');
        try {
            await api('/api/auth/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ password: $('authPassword').value }),
            });
            $('authModal').classList.add('hidden');
            $('authPassword').value = '';
        } catch (err) {
            $('authError').textContent = err.message;
            $('authError').classList.remove('hidden');
        }
    });

    (async () => {
        try {
            const [auth, cfg] = await Promise.all([api('/api/auth/status'), api('/api/config')]);
            if (auth.auth_required && !auth.authenticated) $('authModal').classList.remove('hidden');
            config = cfg;
            hydrate();
            pushPreview();
            loadUploads();
        } catch (err) {
            toast(err.message);
        }
    })();
})();
