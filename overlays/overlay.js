(() => {
    'use strict';

    const IS_PREVIEW = new URLSearchParams(window.location.search).get('preview') === '1';
    const $ = (id) => document.getElementById(id);

    const state = {
        config: null,
        layout: null,
        steamStatus: null,
        clockSecond: null,
        arranging: false,
        audioUnlocked: false,
        greetingTimeout: null,
        pingInterval: null,
        draftActive: false,
    };

    function fitStage() {
        const scale = Math.min(window.innerWidth / 1920, window.innerHeight / 1080);
        $('stage').style.transform = scale === 1 ? 'none' : `scale(${scale})`;
    }
    window.addEventListener('resize', fitStage);
    fitStage();

    // Firefox renders in software here, so full-resolution gradients redrawn at
    // 60fps cost more than a CPU core. The gradient is drawn into a small canvas
    // that is scaled up, at a low fixed frame rate the slow motion doesn't need more than.
    const bannerMotion = (() => {
        const FPS = 15;
        const canvas = $('gradientCanvas');
        const ctx = canvas.getContext('2d');
        const SCALE = canvas.width / 1920;
        let timer = null;
        let mode = 'gradient';
        let motion = 'drift';
        let speed = 1;
        let elapsed = 0;
        let colors = { base: '#0e0e10', a: '#5c16c5', b: '#1f69ff' };

        function hexToRgba(hex, alpha) {
            const n = parseInt(hex.slice(1), 16);
            return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${alpha})`;
        }

        function drawBlob(x, y, radius, hex) {
            const g = ctx.createRadialGradient(x * SCALE, y * SCALE, 0, x * SCALE, y * SCALE, radius * SCALE);
            g.addColorStop(0, hexToRgba(hex, 0.55));
            g.addColorStop(1, hexToRgba(hex, 0));
            ctx.fillStyle = g;
            ctx.fillRect(0, 0, canvas.width, canvas.height);
        }

        function drawGradient(a, b) {
            const ys = canvas.height / SCALE / 1080;
            ctx.fillStyle = colors.base;
            ctx.fillRect(0, 0, canvas.width, canvas.height);
            drawBlob(350 + lerp(0, 700, a), (50 + lerp(0, 320, a)) * ys, 490 * lerp(1, 1.15, a), colors.a);
            drawBlob(1570 + lerp(0, -760, b), (1130 + lerp(0, -260, b)) * ys, 490 * lerp(1.1, 0.95, b), colors.b);
        }

        // Eases 0 -> 1 -> 0 over 2 * duration, like an alternating ease-in-out animation.
        const wave = (t, duration) => (1 - Math.cos((Math.PI * t) / duration)) / 2;
        const lerp = (a, b, p) => a + (b - a) * p;

        function media() {
            if (mode === 'image') return $('bannerImage');
            if (mode === 'video') return $('bannerVideo');
            return null;
        }

        function frame() {
            elapsed += (speed / FPS);
            if (mode === 'gradient') {
                drawGradient(wave(elapsed, 38), wave(elapsed, 52));
                return;
            }
            const el = media();
            if (!el) return;
            if (motion === 'drift') {
                const p = wave(elapsed, 30);
                el.style.transform = `scale(1.06) translate(${lerp(-1, 1, p)}%, ${lerp(-1, 1, p)}%)`;
            } else if (motion === 'zoom') {
                el.style.transform = `scale(${lerp(1, 1.12, wave(elapsed, 26))})`;
            } else if (motion === 'pan') {
                el.style.transform = `scale(1.2) translateX(${lerp(-6, 6, wave(elapsed, 40))}%)`;
            }
        }

        function reset() {
            $('bannerImage').style.transform = '';
            $('bannerVideo').style.transform = '';
            if (mode === 'gradient') drawGradient(wave(elapsed, 38), wave(elapsed, 52));
        }

        return {
            setHeight(stageHeight) {
                const h = Math.max(1, Math.round(stageHeight * SCALE));
                if (canvas.height !== h) {
                    canvas.height = h;
                    reset();
                }
            },
            configure(newMode, newMotion, newSpeed, newColors) {
                mode = newMode;
                motion = newMotion;
                speed = Math.max(0.25, Math.min(3, newSpeed));
                colors = newColors;
                reset();
                const animate = motion !== 'none' && (mode === 'gradient' || mode === 'image' || mode === 'video');
                if (animate && !timer) {
                    timer = setInterval(frame, 1000 / FPS);
                } else if (!animate && timer) {
                    clearInterval(timer);
                    timer = null;
                }
                if (animate) frame();
            },
        };
    })();

    function section(name) {
        return (state.config && state.config[name]) || {};
    }

    function applyConfig(cfg) {
        if (!cfg || typeof cfg !== 'object') return;
        state.config = cfg;
        const banner = cfg.banner || {};
        const card = cfg.card || {};
        const footer = cfg.footer || {};
        const layout = cfg.layout || {};
        const root = document.documentElement.style;

        const custom = isCustom();
        const topBar = !custom && layout.topBar !== false;
        const bottomBar = !custom && layout.bottomBar !== false;
        const topHeight = Number(layout.topHeight) || 96;
        const bottomHeight = Number(layout.bottomHeight) || 110;
        root.setProperty('--top-height', `${topHeight}px`);
        root.setProperty('--bottom-height', `${bottomHeight}px`);
        root.setProperty('--bar-color', layout.barColor || '#0e0e10');
        root.setProperty('--line-color', layout.lineColor || '#35353b');
        root.setProperty('--line-width', `${layout.lineWidth ?? 2}px`);
        $('topBar').classList.toggle('hidden', !topBar);
        $('bottomBar').classList.toggle('hidden', !bottomBar);
        $('topClock').classList.toggle('hidden', card.showClock === false);
        $('clockLabel').textContent = card.clockLabel ? `(${card.clockLabel})` : '';
        bannerMotion.setHeight(1080 - (topBar ? topHeight : 0) - (bottomBar ? bottomHeight : 0));

        root.setProperty('--base', banner.baseColor || '#0e0e10');
        root.setProperty('--color-a', banner.colorA || '#5c16c5');
        root.setProperty('--color-b', banner.colorB || '#1f69ff');
        root.setProperty('--dim', String(banner.dim ?? 0.25));

        const mediaUrl = (banner.mediaUrl || '').trim();
        let mode = banner.mode || 'gradient';
        if ((mode === 'image' || mode === 'video') && !mediaUrl) mode = 'gradient';
        if (custom && !cfg.customBanner) mode = 'solid';  // not shown, so don't animate it
        $('banner').className = `banner mode-${mode} motion-${banner.motion || 'drift'}`;

        const img = $('bannerImage');
        const video = $('bannerVideo');
        img.classList.toggle('hidden', mode !== 'image');
        video.classList.toggle('hidden', mode !== 'video');
        if (mode === 'image' && img.getAttribute('src') !== mediaUrl) {
            img.src = mediaUrl;
        }
        if (mode === 'video') {
            if (video.dataset.src !== mediaUrl) {
                video.dataset.src = mediaUrl;
                video.src = mediaUrl;
                video.play().catch(() => {});
            }
        } else if (video.dataset.src) {
            video.pause();
            video.removeAttribute('src');
            video.dataset.src = '';
        }

        const cardEl = $('card');
        cardEl.classList.toggle('hidden', card.enabled === false);
        cardEl.classList.remove('pos-left', 'pos-center', 'pos-right');
        cardEl.classList.add(`pos-${card.position || 'left'}`);
        $('cardClockRow').classList.toggle('hidden', card.showClock === false);
        $('cardClockLabel').textContent = card.clockLabel ? `(${card.clockLabel})` : '';

        $('greetingPrefix').textContent = section('greeting').prefix || 'Hello';

        $('footer').classList.toggle('hidden', footer.enabled === false || !(footer.text || '').trim());
        $('footer').textContent = footer.text || '';

        bannerMotion.configure(mode, banner.motion || 'drift', Number(banner.speed) || 1, {
            base: banner.baseColor || '#0e0e10',
            a: banner.colorA || '#5c16c5',
            b: banner.colorB || '#1f69ff',
        });
        applyStyle();
        renderStatus();
        updateClock(true);
    }

    function isCustom() {
        return !!state.config && state.config.style === 'custom';
    }

    // Switches between the offline screen and the freely placed elements of layout.json.
    function applyStyle() {
        const custom = isCustom();
        const stage = $('stage');
        const layer = $('customLayer');
        stage.classList.toggle('custom-style', custom);
        stage.classList.toggle('with-banner', !!(state.config && state.config.customBanner));
        layer.classList.toggle('hidden', !custom);
        layer.classList.toggle('arranging', state.arranging);
        const settings = (state.layout && state.layout.settings) || {};
        stage.style.background = custom ? settings.backgroundColor || '' : '';
        $('middle').style.background = custom ? settings.backgroundColor || '' : '';
        if (state.layout) LayoutEngine.applyLayout(layer, state.layout, state.arranging);
        if (state.arranging) showSamples();
    }

    function applyLayout(layout) {
        if (!layout || typeof layout !== 'object') return;
        state.layout = layout;
        applyStyle();
        updateClock(true);
    }

    // Example content, so that elements that are usually empty can be placed in the editor.
    function showSamples() {
        if (!$('customGreetingUsername').textContent) $('customGreetingUsername').textContent = 'ViewerName';
        const avatar = $('customGreetingAvatar');
        if (!avatar.src) avatar.src = 'data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==';
        avatar.classList.remove('hidden');
        if (!state.pingInterval) $('customPing').textContent = 'Ping Cooldown: 4:32';
        if (!$('customViewersList').childElementCount) renderViewers({ viewers: [{ username: 'viewer1' }, { username: 'viewer2' }] });
    }

    function renderViewers(data) {
        if (!data || !data.viewers) return;
        $('customViewersList').replaceChildren(...data.viewers.map((viewer) => {
            const item = document.createElement('div');
            item.className = 'custom-viewer';
            item.textContent = viewer.username;
            return item;
        }));
    }

    function renderStatus(data) {
        if (data && data.status) state.steamStatus = String(data.status).toLowerCase();
        const card = section('card');
        const status = state.steamStatus || 'offline';
        const online = status === 'online';
        const label = online ? 'online' : status.replace(/_/g, ' ');
        const title = online ? (card.onlineTitle || '') : (card.offlineTitle || '');
        const dotClass = 'status-dot' + (online ? ' online' : '');
        $('statusDot').className = dotClass;
        $('cardStatusDot').className = dotClass;
        $('statusText').textContent = label.charAt(0).toUpperCase() + label.slice(1);
        $('cardStatusText').textContent = label.toUpperCase();
        $('statusHint').textContent = title;
        $('cardTitle').textContent = title;
        if (state.steamStatus) $('customStatusText').textContent = label.charAt(0).toUpperCase() + label.slice(1);
        $('customStatusDot').classList.toggle('online', online);
        $('customPingHint').classList.toggle('visible', online || state.arranging);
    }

    function formatTime(now, timeZone, hour12) {
        const opts = {
            timeZone: timeZone || 'America/Chicago',
            hour12: !!hour12,
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
        };
        try {
            return now.toLocaleTimeString('en-US', opts);
        } catch (err) {
            delete opts.timeZone;
            return now.toLocaleTimeString('en-US', opts);
        }
    }

    // Checked four times a second so that no second is skipped, drawn once a second.
    function updateClock(force) {
        const now = new Date();
        const second = Math.floor(now.getTime() / 1000);
        if (!force && second === state.clockSecond) return;
        state.clockSecond = second;
        const card = section('card');
        if (isCustom()) {
            const settings = (state.layout && state.layout.settings) || {};
            $('customClockTime').textContent = formatTime(now, settings.timezone, false);
            return;
        }
        const text = formatTime(now, card.timezone, card.hour12);
        $('clockTime').textContent = text;
        $('cardClockTime').textContent = text;
    }
    setInterval(updateClock, 250);
    updateClock();

    function unlockAudio() {
        if (IS_PREVIEW || state.audioUnlocked) return;
        const sound = $('greetingSound');
        const p = sound.play();
        if (p) {
            p.then(() => {
                sound.pause();
                sound.currentTime = 0;
                state.audioUnlocked = true;
            }).catch(() => {});
        }
    }

    if (!IS_PREVIEW) {
        document.addEventListener('click', unlockAudio, { once: true });
        document.addEventListener('keydown', unlockAudio, { once: true });
        $('greetingSound').addEventListener('canplaythrough', unlockAudio);
        $('greetingSound').load();
    }

    function showGreeting(data) {
        const cfg = section('greeting');
        if (cfg.enabled === false || !data || !data.username) return;

        ['greeting', 'customGreeting'].forEach((id) => {
            $(`${id}Username`).textContent = data.username;
            const avatar = $(`${id}Avatar`);
            if (data.profile_picture) avatar.src = data.profile_picture;
            avatar.classList.toggle('hidden', !data.profile_picture && !(state.arranging && id === 'customGreeting'));
            $(id).classList.add('visible');
        });

        const playSound = !IS_PREVIEW && (data.test ? !!data.play_sound : true);
        const volume = Math.max(0, Math.min(1, Number(cfg.soundVolume ?? 0.2)));
        if (playSound && volume > 0) {
            const sound = $('greetingSound');
            sound.volume = volume;
            sound.currentTime = 0;
            if (!state.audioUnlocked) unlockAudio();
            const p = sound.play();
            if (p) p.catch(() => {});
        }

        clearTimeout(state.greetingTimeout);
        state.greetingTimeout = setTimeout(() => {
            $('greeting').classList.remove('visible');
            $('customGreeting').classList.remove('visible');
        }, Math.max(3, Number(cfg.durationSec) || 15) * 1000);
    }

    function startPingTimer(seconds, endsAtSeconds) {
        if (!Number(seconds) && !endsAtSeconds) return;
        const endsAt = endsAtSeconds ? endsAtSeconds * 1000 : Date.now() + Number(seconds) * 1000;
        const label = section('pingTimer').label || 'ping cooldown';
        const rows = [$('cardPingRow'), $('topPing')];
        clearInterval(state.pingInterval);
        rows.forEach((row) => row.classList.remove('hidden'));
        $('customPing').classList.add('visible');

        const tick = () => {
            const remaining = Math.max(0, Math.ceil((endsAt - Date.now()) / 1000));
            const time = `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, '0')}`;
            const text = `${label} ${time}`;
            $('cardPingText').textContent = text;
            $('topPing').textContent = `· ${text}`;
            $('customPing').textContent = `Ping Cooldown: ${time}`;
            if (remaining <= 0) {
                rows.forEach((row) => row.classList.add('hidden'));
                $('customPing').classList.remove('visible');
                clearInterval(state.pingInterval);
                state.pingInterval = null;
            }
        };
        state.pingInterval = setInterval(tick, 250);
        tick();
    }

    window.addEventListener('message', (event) => {
        if (event.origin !== window.location.origin) return;
        const msg = event.data || {};
        if (msg.type === 'preview_config' && msg.config) {
            state.draftActive = !!msg.isDraft;
            state.arranging = msg.config.style === 'custom';
            if (msg.layout) state.layout = msg.layout;
            applyConfig(msg.config);
            window.parent.postMessage({ type: 'preview_applied' }, window.location.origin);
        } else if (msg.type === 'preview_greeting') {
            showGreeting(msg.data);
        } else if (msg.type === 'preview_ping') {
            startPingTimer(msg.seconds || 20);
        } else if (msg.type === 'preview_steam') {
            renderStatus({ status: msg.status });
        }
    });

    fetch('/api/config')
        .then((res) => (res.ok ? res.json() : null))
        .then((cfg) => cfg && !state.config && applyConfig(cfg))
        .catch(() => {});

    fetch('/api/layout')
        .then((res) => (res.ok ? res.json() : null))
        .then((layout) => layout && !state.layout && applyLayout(layout))
        .catch(() => {});

    if (typeof io === 'function') {
        const socket = io();
        socket.on('config_update', (cfg) => {
            if (IS_PREVIEW && state.draftActive) return;
            applyConfig(cfg);
        });
        socket.on('layout_update', (layout) => {
            if (IS_PREVIEW && state.draftActive) return;
            applyLayout(layout);
        });
        socket.on('steam_status', renderStatus);
        socket.on('recent_viewers', renderViewers);
        socket.on('viewer_join', showGreeting);
        socket.on('ping_timer_start', (data) => data && startPingTimer(data.seconds, data.ends_at));
    }
})();
