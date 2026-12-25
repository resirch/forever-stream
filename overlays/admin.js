(() => {
    'use strict';

    const $ = (id) => document.getElementById(id);
    const previewFrame = $('previewFrame');
    let config = null;
    let layout = null;
    let selectedId = null;
    let configDirty = false;
    let layoutDirty = false;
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

    function setDirty(changes) {
        if ('config' in changes) configDirty = changes.config;
        if ('layout' in changes) layoutDirty = changes.layout;
        $('dirtyBadge').classList.toggle('hidden', !configDirty && !layoutDirty);
    }

    function postToPreview(msg) {
        if (previewFrame.contentWindow) {
            previewFrame.contentWindow.postMessage(msg, window.location.origin);
        }
    }

    function pushPreview() {
        if (config) postToPreview({ type: 'preview_config', config, layout, isDraft: configDirty || layoutDirty });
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
        const custom = config.style === 'custom';
        document.querySelectorAll('[data-style]').forEach((el) => {
            el.classList.toggle('hidden', el.dataset.style !== config.style);
        });
        $('bannerGroup').classList.toggle('hidden', custom && !config.customBanner);
        $('dragLayer').classList.toggle('hidden', !custom);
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
        document.querySelectorAll('[data-layout]').forEach((el) => {
            el.value = getPath(layout, el.dataset.layout) || '';
        });
        refreshDerived();
        renderElements();
        renderProperties();
    }

    function onEdit() {
        setDirty({ config: true });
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

    // ---- Custom layout: element list, properties, and dragging in the preview ----

    const ANCHORS = ['top-left', 'center', 'top-right', 'bottom-left', 'bottom-right', 'bottom-center'];
    const WEIGHTS = [['normal', 'Normal'], ['600', 'Semi-bold'], ['bold', 'Bold']];
    const TEXT_KEYS = {
        'notification': ['notification', 'Text'],
        'steam-status': ['ping-instruction', 'Text when Steam is online'],
        'clock': ['local-time-label', 'Clock label'],
        'greeting': ['greeting-prefix', 'Prefix'],
        'recent-viewers': ['recent-viewers-title', 'Title'],
    };

    function onLayoutEdit() {
        setDirty({ layout: true });
        pushPreview();
    }

    function selectElement(id) {
        selectedId = id;
        renderElements();
        renderProperties();
        placeBoxes();
    }

    function renderElements() {
        $('elementList').replaceChildren(...Object.entries(layout.elements).map(([id, cfg]) => {
            const li = document.createElement('li');
            li.classList.toggle('selected', id === selectedId);
            li.classList.toggle('off', cfg.visible === false);
            const name = document.createElement('span');
            name.textContent = cfg.label || id;
            const toggle = document.createElement('button');
            toggle.type = 'button';
            toggle.className = 'btn';
            toggle.textContent = cfg.visible === false ? 'Show' : 'Hide';
            toggle.addEventListener('click', (e) => {
                e.stopPropagation();
                cfg.visible = cfg.visible === false;
                renderElements();
                onLayoutEdit();
            });
            li.append(name, toggle);
            li.addEventListener('click', () => selectElement(id));
            return li;
        }));
    }

    function field(label, input) {
        const wrap = document.createElement('label');
        wrap.className = 'field';
        const span = document.createElement('span');
        span.textContent = label;
        wrap.append(span, input);
        return wrap;
    }

    function control(tag, attrs, value, onInput) {
        const el = document.createElement(tag);
        Object.assign(el, attrs);
        el.value = value == null ? '' : String(value);
        el.addEventListener('input', () => {
            onInput(el.value);
            onLayoutEdit();
        });
        return el;
    }

    function select(options, value, onInput) {
        const el = document.createElement('select');
        options.forEach(([val, text]) => el.add(new Option(text, val)));
        if (!options.some(([val]) => val === String(value))) el.add(new Option(value, value));
        el.value = String(value);
        el.addEventListener('change', () => {
            onInput(el.value);
            onLayoutEdit();
        });
        return el;
    }

    function pair(...children) {
        const row = document.createElement('div');
        row.className = 'pair';
        row.append(...children);
        return row;
    }

    function renderProperties() {
        const panel = $('propertiesPanel');
        const title = document.createElement('h3');
        title.textContent = 'Selected element';
        const cfg = selectedId && layout.elements[selectedId];
        if (!cfg) {
            const hint = document.createElement('span');
            hint.textContent = 'Select an element in the list or in the preview.';
            panel.replaceChildren(title, hint);
            return;
        }
        const number = (key, attrs = {}) => control('input', { type: 'number', name: key, step: 'any', ...attrs }, cfg[key], (v) => {
            if (v !== '' && Number.isFinite(Number(v))) cfg[key] = Number(v);
        });
        const hex = (value) => (/^#[0-9a-f]{6}$/i.test(value) ? value : '#0e0e10');
        const background = control('input', { type: 'color', name: 'backgroundColor' }, hex(cfg.backgroundColor), (v) => {
            cfg.backgroundColor = v;
            clear.checked = false;
        });
        const clear = document.createElement('input');
        clear.type = 'checkbox';
        clear.checked = cfg.backgroundColor === 'transparent';
        clear.addEventListener('change', () => {
            cfg.backgroundColor = clear.checked ? 'transparent' : background.value;
            onLayoutEdit();
        });
        const clearLabel = document.createElement('label');
        clearLabel.className = 'check';
        clearLabel.append(clear, 'No background');

        const parts = [
            title,
            field('Name in this list', control('input', { type: 'text', name: 'label', maxLength: 60 }, cfg.label, (v) => {
                cfg.label = v;
                renderElements();
            })),
            pair(field('X', number('x', { min: 0, max: 1920 })), field('Y', number('y', { min: 0, max: 1080 }))),
            field('Anchor', select(ANCHORS.map((a) => [a, a]), cfg.anchor, (v) => { cfg.anchor = v; })),
            pair(field('Font size', number('fontSize', { min: 1, max: 400 })), field('Corner radius', number('borderRadius', { min: 0 }))),
            field('Font weight', select(WEIGHTS, cfg.fontWeight, (v) => { cfg.fontWeight = v; })),
            pair(
                field('Text color', control('input', { type: 'color', name: 'color' }, hex(cfg.color), (v) => { cfg.color = v; })),
                field('Background', background),
            ),
            clearLabel,
            field('Padding', control('input', { type: 'text', name: 'padding' }, cfg.padding, (v) => { cfg.padding = v; })),
        ];
        if (TEXT_KEYS[selectedId]) {
            const [key, label] = TEXT_KEYS[selectedId];
            parts.push(field(label, control('textarea', { name: 'text', maxLength: 300 }, layout.text[key], (v) => { layout.text[key] = v; })));
        }
        panel.replaceChildren(...parts);
    }

    // Boxes lie over the preview and follow the elements as the overlay really draws them.
    function placeBoxes() {
        const doc = previewFrame.contentDocument;
        if (!doc || !layout || !config || config.style !== 'custom') return;
        const boxes = [];
        doc.querySelectorAll('[data-element-id]').forEach((el) => {
            const id = el.dataset.elementId;
            const rect = el.getBoundingClientRect();
            const box = $('dragLayer').querySelector(`[data-id="${id}"]`) || document.createElement('div');
            box.dataset.id = id;
            box.title = layout.elements[id] ? layout.elements[id].label : id;
            box.className = `drag-box${id === selectedId ? ' selected' : ''}`;
            box.style.left = `${rect.left}px`;
            box.style.top = `${rect.top}px`;
            box.style.width = `${rect.width}px`;
            box.style.height = `${rect.height}px`;
            boxes.push(box);
        });
        boxes.forEach((box) => {
            if (!box.parentElement) $('dragLayer').append(box);
        });
    }

    $('dragLayer').addEventListener('pointerdown', (e) => {
        const box = e.target.closest('.drag-box');
        if (!box) {
            selectElement(null);
            return;
        }
        if (e.button !== 0) return;
        e.preventDefault();
        const cfg = layout.elements[box.dataset.id];
        const start = { px: e.clientX, py: e.clientY, x: cfg.x, y: cfg.y };
        const scale = $('dragLayer').clientWidth / 1920;
        const clamp = (value, max) => Math.round(Math.max(0, Math.min(max, value)));
        selectElement(box.dataset.id);
        box.setPointerCapture(e.pointerId);
        const move = (ev) => {
            cfg.x = clamp(start.x + (ev.clientX - start.px) / scale, 1920);
            cfg.y = clamp(start.y + (ev.clientY - start.py) / scale, 1080);
            const panel = $('propertiesPanel');
            panel.querySelector('[name="x"]').value = cfg.x;
            panel.querySelector('[name="y"]').value = cfg.y;
            onLayoutEdit();
        };
        const stop = () => {
            box.removeEventListener('pointermove', move);
            box.removeEventListener('pointerup', stop);
            box.removeEventListener('pointercancel', stop);
        };
        box.addEventListener('pointermove', move);
        box.addEventListener('pointerup', stop);
        box.addEventListener('pointercancel', stop);
    });

    document.querySelectorAll('[data-layout]').forEach((el) => {
        el.addEventListener('input', () => {
            setPath(layout, el.dataset.layout, el.value);
            onLayoutEdit();
        });
    });

    window.addEventListener('message', (event) => {
        if (event.origin === window.location.origin && event.data && event.data.type === 'preview_applied') placeBoxes();
    });
    new ResizeObserver(() => requestAnimationFrame(placeBoxes)).observe($('previewBox'));

    // The lowest zoom step fits the preview to the window.
    $('zoomSlider').addEventListener('input', (e) => {
        const zoom = Number(e.target.value);
        const fit = zoom === Number(e.target.min);
        $('previewBox').classList.toggle('zoomed', !fit);
        $('previewBox').style.width = fit ? '' : `${(1920 * zoom) / 100}px`;
        $('zoomLabel').textContent = fit ? 'Fit' : `${zoom}%`;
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
            const post = (url, body) => api(url, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            // The layout goes first, so that switching the style shows the new one right away.
            if (layoutDirty) layout = (await post('/api/layout', layout)).layout;
            config = (await post('/api/config', config)).config;
            setDirty({ config: false, layout: false });
            hydrate();
            pushPreview();
            toast('Saved');
        } catch (err) {
            toast(`Save failed: ${err.message}`);
        }
    });

    $('resetBtn').addEventListener('click', async () => {
        const custom = config.style === 'custom';
        const question = custom ? 'Reset the custom layout to its defaults?' : 'Reset everything except the custom layout to defaults?';
        if (!confirm(question)) return;
        try {
            if (custom) {
                layout = (await api('/api/layout/reset', { method: 'POST' })).layout;
                setDirty({ layout: false });
            } else {
                config = (await api('/api/config/reset', { method: 'POST' })).config;
                setDirty({ config: false });
            }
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
            const [auth, cfg, saved] = await Promise.all([api('/api/auth/status'), api('/api/config'), api('/api/layout')]);
            if (auth.auth_required && !auth.authenticated) $('authModal').classList.remove('hidden');
            config = cfg;
            layout = saved;
            hydrate();
            pushPreview();
            loadUploads();
        } catch (err) {
            toast(err.message);
        }
    })();
})();
