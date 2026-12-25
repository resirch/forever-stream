/**
 * Layout engine — applies layout.json positions and styles to overlay elements.
 */
(function (global) {
    const DEFAULT_LAYOUT = {
        version: 1,
        settings: { backgroundColor: '#0e0e10', timezone: 'America/Chicago', canvasWidth: 1920, canvasHeight: 1080 },
        elements: {},
        text: {}
    };

    function getAnchorTransform(anchor) {
        switch (anchor) {
            case 'center':
                return 'translate(-50%, -50%)';
            case 'top-right':
                return 'translate(-100%, 0)';
            case 'bottom-left':
                return 'translate(0, -100%)';
            case 'bottom-right':
                return 'translate(-100%, -100%)';
            case 'bottom-center':
                return 'translate(-50%, -100%)';
            default:
                return 'none';
        }
    }

    function applyElementLayout(el, config) {
        if (!el || !config) return;

        el.style.position = 'absolute';
        el.style.left = `${config.x}px`;
        el.style.top = `${config.y}px`;
        el.style.transform = getAnchorTransform(config.anchor || 'top-left');

        if (config.visible === false) {
            el.style.display = 'none';
        } else {
            el.style.display = '';
        }

        if (config.fontSize != null) {
            el.style.fontSize = `${config.fontSize}px`;
            el.style.setProperty('--element-font-size', `${config.fontSize}px`);
        }
        if (config.fontWeight) el.style.fontWeight = config.fontWeight;
        if (config.color) el.style.color = config.color;
        if (config.backgroundColor && config.backgroundColor !== 'transparent') {
            el.style.background = config.backgroundColor;
        } else if (config.backgroundColor === 'transparent') {
            el.style.background = 'transparent';
        }
        if (config.padding != null) el.style.padding = config.padding;
        if (config.borderRadius != null) el.style.borderRadius = `${config.borderRadius}px`;
    }

    function applyTextContent(textConfig) {
        if (!textConfig) return;

        const mappings = [
            ['local-time-label', '.local-time'],
            ['ping-instruction', '#pingInstruction'],
            ['notification', '.notification'],
            ['greeting-prefix', '.greeting-text'],
            ['recent-viewers-title', '.recent-viewers h3']
        ];

        mappings.forEach(([key, selector]) => {
            if (textConfig[key] == null) return;
            const node = document.querySelector(selector);
            if (!node) return;

            if (key === 'greeting-prefix') {
                const username = document.getElementById('greetingUsername');
                const usernameText = username ? username.textContent : '';
                node.innerHTML = `${textConfig[key]} <span id="greetingUsername">${usernameText}</span>`;
            } else if (key === 'notification') {
                const notifEl = document.querySelector('[data-element-id="notification"]');
                if (notifEl) notifEl.textContent = textConfig[key];
            } else {
                node.textContent = textConfig[key];
            }
        });
    }

    function applyLayout(layout) {
        const config = layout || DEFAULT_LAYOUT;

        if (config.settings) {
            if (config.settings.backgroundColor) {
                document.documentElement.style.background = config.settings.backgroundColor;
                document.body.style.background = config.settings.backgroundColor;
            }
            if (config.settings.timezone && global.setOverlayTimezone) {
                global.setOverlayTimezone(config.settings.timezone);
            }
        }

        if (config.elements) {
            Object.entries(config.elements).forEach(([id, elementConfig]) => {
                const el = document.querySelector(`[data-element-id="${id}"]`);
                applyElementLayout(el, elementConfig);
            });
        }

        applyTextContent(config.text);
        return config;
    }

    async function loadLayout(url) {
        const response = await fetch(url || '/api/layout');
        if (!response.ok) throw new Error(`Failed to load layout: ${response.status}`);
        return response.json();
    }

    global.LayoutEngine = {
        DEFAULT_LAYOUT,
        applyLayout,
        applyElementLayout,
        loadLayout,
        getAnchorTransform
    };
})(window);
