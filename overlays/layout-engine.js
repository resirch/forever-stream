/**
 * Layout engine: applies the positions, styles, and texts of layout.json to the overlay elements.
 */
(function (global) {
    const ANCHOR_TRANSFORMS = {
        'center': 'translate(-50%, -50%)',
        'top-right': 'translate(-100%, 0)',
        'bottom-left': 'translate(0, -100%)',
        'bottom-right': 'translate(-100%, -100%)',
        'bottom-center': 'translate(-50%, -100%)'
    };

    function applyElementLayout(el, config, arranging) {
        const hidden = config.visible === false;
        el.style.left = `${config.x}px`;
        el.style.top = `${config.y}px`;
        el.style.transform = ANCHOR_TRANSFORMS[config.anchor] || 'none';
        el.style.display = hidden && !arranging ? 'none' : '';
        el.classList.toggle('off', hidden);
        el.style.fontSize = `${config.fontSize}px`;
        el.style.setProperty('--element-font-size', `${config.fontSize}px`);
        el.style.fontWeight = config.fontWeight;
        el.style.color = config.color;
        el.style.background = config.backgroundColor;
        el.style.padding = config.padding;
        el.style.borderRadius = `${config.borderRadius}px`;
    }

    function applyLayout(layer, layout, arranging) {
        const elements = layout.elements || {};
        const text = layout.text || {};
        layer.querySelectorAll('[data-element-id]').forEach((el) => {
            const config = elements[el.dataset.elementId];
            if (config) applyElementLayout(el, config, arranging);
        });
        layer.querySelectorAll('[data-text]').forEach((el) => {
            if (text[el.dataset.text] != null) el.textContent = text[el.dataset.text];
        });
    }

    global.LayoutEngine = { applyLayout };
})(window);
