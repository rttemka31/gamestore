// Кадрирование баннера профиля: окно с рамкой, перетаскиванием и масштабом, в форму уходит
// уже вырезанная картинка шириной EXPORT_WIDTH. Работает в профиле (users/profile.html)
// и в настройках (users/settings.html) — разметка окна в обоих шаблонах одинаковая.

(function () {
    const EXPORT_WIDTH = 1200; // ширина готовой обложки в пикселях

    const input = document.getElementById('bannerInput');
    const modal = document.getElementById('bannerCropModal');
    const stage = document.getElementById('bannerCropStage');
    const frame = document.getElementById('bannerCropFrame');
    const img = document.getElementById('bannerCropImg');
    const zoomSlider = document.getElementById('bannerZoom');
    const zoomInBtn = document.getElementById('zoomInBtn');
    const zoomOutBtn = document.getElementById('zoomOutBtn');
    const cancelBtn = document.getElementById('bannerCropCancel');
    const saveBtn = document.getElementById('bannerCropSave');
    const preview = document.getElementById('bannerPreview');

    if (!input || !modal) return;

    let naturalW = 0, naturalH = 0;
    let baseScale = 1; // масштаб, при котором картинка ровно закрывает РАМКУ (не всю сцену)
    let scale = 1;
    let offsetX = 0, offsetY = 0;
    let dragging = false;
    let startX = 0, startY = 0, startOffsetX = 0, startOffsetY = 0;

    input.addEventListener('change', () => {
        const file = input.files[0];
        if (!file) return;

        const reader = new FileReader();
        reader.onload = (e) => {
            img.onload = () => {
                naturalW = img.naturalWidth;
                naturalH = img.naturalHeight;
                openModal();
            };
            img.src = e.target.result;
        };
        reader.readAsDataURL(file);
    });

    function openModal() {
        modal.style.display = 'flex';

        const frameRect = frame.getBoundingClientRect();
        baseScale = Math.max(frameRect.width / naturalW, frameRect.height / naturalH);

        zoomSlider.value = 100;
        scale = baseScale;
        offsetX = 0;
        offsetY = 0;
        updateZoomFill();
        applyTransform();
    }

    function applyTransform() {
        img.style.width = naturalW * scale + 'px';
        img.style.height = naturalH * scale + 'px';

        const stageRect = stage.getBoundingClientRect();
        const frameRect = frame.getBoundingClientRect();

        const imgW = naturalW * scale;
        const imgH = naturalH * scale;

        const maxOffsetX = Math.max(0, (imgW - frameRect.width) / 2);
        const maxOffsetY = Math.max(0, (imgH - frameRect.height) / 2);
        offsetX = Math.min(maxOffsetX, Math.max(-maxOffsetX, offsetX));
        offsetY = Math.min(maxOffsetY, Math.max(-maxOffsetY, offsetY));

        const left = (stageRect.width - imgW) / 2 + offsetX;
        const top = (stageRect.height - imgH) / 2 + offsetY;
        img.style.transform = `translate(${left}px, ${top}px)`;
    }

    function setZoom(value) {
        zoomSlider.value = Math.min(300, Math.max(100, value));
        scale = baseScale * (zoomSlider.value / 100);
        updateZoomFill();
        applyTransform();
    }

    function updateZoomFill() {
        const min = Number(zoomSlider.min);
        const max = Number(zoomSlider.max);
        const pct = (zoomSlider.value - min) / (max - min) * 100;
        zoomSlider.style.background =
            `linear-gradient(to right, var(--accent, #625ff0) ${pct}%, rgba(255,255,255,.15) ${pct}%)`;
    }

    zoomSlider.addEventListener('input', () => setZoom(zoomSlider.value));
    zoomInBtn.addEventListener('click', () => setZoom(Number(zoomSlider.value) + 20));
    zoomOutBtn.addEventListener('click', () => setZoom(Number(zoomSlider.value) - 20));

    stage.addEventListener('wheel', (e) => {
        e.preventDefault();
        setZoom(Number(zoomSlider.value) + (e.deltaY < 0 ? 10 : -10));
    }, { passive: false });

    // --- Перетаскивание (мышь + тач через Pointer Events) ---
    function stopDragging(e) {
        dragging = false;
        stage.classList.remove('dragging');
        if (e && stage.hasPointerCapture && stage.hasPointerCapture(e.pointerId)) {
            stage.releasePointerCapture(e.pointerId);
        }
    }

    stage.addEventListener('pointerdown', (e) => {
        dragging = true;
        stage.classList.add('dragging');
        stage.setPointerCapture(e.pointerId);
        startX = e.clientX;
        startY = e.clientY;
        startOffsetX = offsetX;
        startOffsetY = offsetY;
    });

    stage.addEventListener('pointermove', (e) => {
        if (!dragging) return;
        offsetX = startOffsetX + (e.clientX - startX);
        offsetY = startOffsetY + (e.clientY - startY);
        applyTransform();
    });

    stage.addEventListener('pointerup', stopDragging);
    stage.addEventListener('pointercancel', stopDragging);

    window.addEventListener('blur', () => {
        if (dragging) stopDragging();
    });

    // --- Отмена ---
    cancelBtn.addEventListener('click', () => {
        modal.style.display = 'none';
        input.value = '';
    });

    // --- Сохранение: вырезаем именно то, что внутри РАМКИ ---
    saveBtn.addEventListener('click', () => {
        const stageRect = stage.getBoundingClientRect();
        const frameRect = frame.getBoundingClientRect();

        const left = (stageRect.width - naturalW * scale) / 2 + offsetX;
        const top = (stageRect.height - naturalH * scale) / 2 + offsetY;

        const frameLeftInStage = frameRect.left - stageRect.left;
        const frameTopInStage = frameRect.top - stageRect.top;

        const sx = (frameLeftInStage - left) / scale;
        const sy = (frameTopInStage - top) / scale;
        const sw = frameRect.width / scale;
        const sh = frameRect.height / scale;

        const exportHeight = Math.round(EXPORT_WIDTH * (frameRect.height / frameRect.width));

        const canvas = document.createElement('canvas');
        canvas.width = EXPORT_WIDTH;
        canvas.height = exportHeight;
        const ctx = canvas.getContext('2d');
        ctx.drawImage(img, sx, sy, sw, sh, 0, 0, EXPORT_WIDTH, exportHeight);

        canvas.toBlob((blob) => {
            const croppedFile = new File([blob], 'banner.jpg', { type: 'image/jpeg' });

            const dt = new DataTransfer();
            dt.items.add(croppedFile);
            input.files = dt.files;

            if (preview) {
                preview.style.backgroundImage = `url(${URL.createObjectURL(blob)})`;
                window.gsTintProfile?.(preview);  // профиль: подстроить оттенок карточки под новый баннер
            }

            // Настройки: сразу сохранить, не дожидаясь другого изменения в форме
            // (window.__submitAutoSaveForm и __profileForm объявляет js/pages/settings.js)
            if (window.__submitAutoSaveForm && window.__profileForm) {
                window.__submitAutoSaveForm(window.__profileForm);
            }

            modal.style.display = 'none';
        }, 'image/jpeg', 0.9);
    });
})();
