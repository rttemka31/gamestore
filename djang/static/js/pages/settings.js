// Настройки (users/settings.html): разделы в боковом меню, автосохранение форм, аватарка,
// вид сайта (цвет, шрифт, скругления — сразу видно на странице), уведомления о сохранении.

document.addEventListener('DOMContentLoaded', () => {
    // В режиме «Только я» настройка библиотеки не действует, поэтому переключатель заблокирован
    const visibility = document.getElementById('profile_visibility');
    const rows = ['showLibraryRow', 'showWishlistRow', 'allowRequestsRow'].map(id => document.getElementById(id));
    const hint = document.getElementById('showLibraryHint');

    visibility.addEventListener('change', () => {
        const isPrivate = visibility.value === 'private';
        rows.forEach(row => { row.inert = isPrivate; });
        hint.textContent = isPrivate
            ? 'Профиль виден только вам, поэтому библиотека тоже скрыта'
            : 'Другие пользователи увидят список ваших игр и избранное';
    });
});

document.addEventListener('DOMContentLoaded', () => {
    const saveStatus = document.querySelector('.save-status');
    const autoSaveForms = document.querySelectorAll('#profileForm, #appearanceForm, #catalogForm, #privacyForm');
    let statusTimeout;

    function showStatus(text, isError = false) {
        if (!saveStatus) return;
        saveStatus.textContent = text;
        saveStatus.classList.toggle('error', isError);
        saveStatus.classList.add('show');

        clearTimeout(statusTimeout);
        setTimeout(() => {
            saveStatus.classList.remove('show');
        }, 3000);
    }

    // Автосохранение форм через AJAX
    function submitAutoSaveForm(form) {
        const formData = new FormData(form);
        fetch(form.action, {
            method: 'POST',
            body: formData,
            headers: {
                'X-Requested-With': 'XMLHttpRequest'
            }
        })
        .then(res => res.json())
        .then(data => {
            if (data.status === 'success') {
                showStatus('Изменения сохранены');
            } else {
                showStatus(data.message || 'Ошибка сохранения', true);
            }
        })
        .catch(() => showStatus('Ошибка сети', true));
    }

    let debounceTimer;
    autoSaveForms.forEach(form => {
        form.addEventListener('change', (e) => {
            if (e.target.type !== 'file') {
                submitAutoSaveForm(form);
            }
        });

        form.addEventListener('input', (e) => {
            // Файлы (аватар, баннер) отправляются после кропа, а не сразу при выборе
            const isText = (e.target.tagName === 'INPUT' && e.target.type !== 'file') || e.target.tagName === 'TEXTAREA';
            if (isText) {
                clearTimeout(debounceTimer);
                debounceTimer = setTimeout(() => submitAutoSaveForm(form), 800);
            }
        });
    });

    // Загрузка фото/баннера
    const avatarInput = document.getElementById('avatarInput');
    const bannerInput = document.getElementById('bannerInput');
    const profileForm = document.getElementById('profileForm');
    window.__submitAutoSaveForm = submitAutoSaveForm;
    window.__profileForm = profileForm;

    const avatarPreview = document.getElementById('avatarPreview');
    const avatarRemove = document.getElementById('avatarRemove');
    const avatarClear = document.getElementById('avatarClear');
    // Удаление аватарки сохраняется сразу, как и остальные поля профиля
    avatarRemove?.addEventListener('click', () => {
        if (!confirm('Удалить аватарку?')) return;
        avatarInput.value = '';
        avatarClear.value = '1';
        submitAutoSaveForm(profileForm);  // данные формы собираются сразу, поэтому флаг можно снять
        avatarClear.value = '';
        const letter = document.createElement('span');
        letter.id = 'avatarLetter';
        letter.textContent = avatarRemove.dataset.letter;
        avatarPreview.replaceChildren(letter);
        avatarRemove.hidden = true;
    });
    if (avatarInput) {
        // Выбранную аватарку сначала кадрируем в круглой рамке, в форму уходит уже вырезанный квадрат
        avatarInput.addEventListener('change', () => {
            const file = avatarInput.files && avatarInput.files[0];
            if (!file) return;
            window.gsAvatarCrop.open(file, {
                onDone: (cropped, url) => {
                    const files = new DataTransfer();
                    files.items.add(cropped);
                    avatarInput.files = files.files;

                    const img = new Image();
                    img.id = 'avatarImg';
                    img.alt = '';
                    img.src = url;
                    avatarPreview.replaceChildren(img);
                    if (avatarRemove) avatarRemove.hidden = false;
                    submitAutoSaveForm(profileForm);
                },
                onCancel: () => { avatarInput.value = ''; },
            });
        });
    }

    const navLinks = document.querySelectorAll('.settings-nav-link');
    const sections = document.querySelectorAll('.settings-card');

    // Подсвечиваем раздел, до которого дочитали. Выбранный кликом пункт держится, пока пользователь сам не прокрутит
    let clickedId = null;

    function updateActiveLink() {
        let current = sections[0];
        sections.forEach(section => {
            if (section.getBoundingClientRect().top <= window.innerHeight * 0.3) current = section;
        });
        // Нижние разделы короткие и не доезжают до верха экрана
        if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2) {
            current = sections[sections.length - 1];
        }

        const id = clickedId || current.id;
        navLinks.forEach(link => link.classList.toggle('active', link.getAttribute('href') === `#${id}`));
    }

    navLinks.forEach(link => {
        link.addEventListener('click', () => {
            clickedId = link.getAttribute('href').slice(1);
            updateActiveLink();
        });
    });

    ['wheel', 'touchmove', 'keydown'].forEach(type => {
        window.addEventListener(type, () => { clickedId = null; }, { passive: true });
    });

    window.addEventListener('scroll', updateActiveLink, { passive: true });
    updateActiveLink();

    // Выбор акцентного цвета
    const colorDots = document.querySelectorAll('.color-dot');
    const accentInput = document.getElementById('accentColorInput');
    const appearanceForm = document.getElementById('appearanceForm');

    colorDots.forEach(dot => {
        dot.addEventListener('click', () => {
            colorDots.forEach(d => d.classList.remove('active'));
            dot.classList.add('active');
            const selectedColor = dot.getAttribute('data-color');

            accentInput.value = selectedColor;

            // Обновляем все акцентные переменные "на лету"
            document.documentElement.style.setProperty('--accent', selectedColor);
            document.documentElement.style.setProperty('--accent-color', selectedColor);
            document.documentElement.style.setProperty('--accent-hover', selectedColor + 'cc');

            submitAutoSaveForm(appearanceForm);
        });
    });

    // Выключение блюра на лету
    const disableBlurToggle = document.getElementById('disableBlurToggle');
    if (disableBlurToggle) {
        disableBlurToggle.addEventListener('change', (e) => {
            document.body.classList.toggle('no-blur', e.target.checked);
        });
    }

    // Смена дизайна на лету: стили Liquid Glass включаются атрибутом data-design на <html>
    const liquidGlassToggle = document.getElementById('liquidGlassToggle');
    if (liquidGlassToggle) {
        liquidGlassToggle.addEventListener('change', (e) => {
            if (e.target.checked) {
                document.documentElement.dataset.design = 'glass';
            } else {
                delete document.documentElement.dataset.design;
            }
        });
    }

    // Уменьшение анимации на лету
    const reduceMotionToggle = document.getElementById('reduceMotionToggle');
    if (reduceMotionToggle) {
        reduceMotionToggle.addEventListener('change', (e) => {
            if (e.target.checked) {
                document.documentElement.dataset.motion = 'reduced';
            } else {
                delete document.documentElement.dataset.motion;
            }
        });
    }

    // Счетчики символов
    function setupCounter(inputId, counterId, maxLen) {
        const input = document.getElementById(inputId);
        const counter = document.getElementById(counterId);
        if (!input || !counter) return;

        const update = () => {
            counter.textContent = `${input.value.length} / ${maxLen}`;
        };
        input.addEventListener('input', update);
        update();
    }
    setupCounter('username', 'NameCounter', 24);
    setupCounter('bio', 'bioCounter', 150);

    // Форма смены пароля
    const passwordForm = document.getElementById('passwordForm');
    if (passwordForm) {
        passwordForm.addEventListener('submit', (e) => {
            e.preventDefault();
            const formData = new FormData(passwordForm);
            fetch(passwordForm.action, {
                method: 'POST',
                body: formData,
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === 'success') {
                    showStatus(data.message || 'Пароль изменён');
                    passwordForm.reset();
                } else {
                    showStatus(data.message || 'Ошибка', true);
                }
            })
            .catch(() => showStatus('Ошибка сети', true));
        });
    }

    // Выход на других устройствах
    const sessionsForm = document.getElementById('sessionsForm');
    if (sessionsForm) {
        sessionsForm.addEventListener('submit', (e) => {
            e.preventDefault();
            fetch(sessionsForm.action, {
                method: 'POST',
                body: new FormData(sessionsForm),
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            })
            .then(res => res.json())
            .then(data => {
                showStatus(data.message || 'Ошибка', data.status !== 'success');
                if (data.status === 'success') {
                    document.querySelectorAll('.device-item:not(.device-item-current)').forEach(item => item.remove());
                    syncDevices();
                }
            })
            .catch(() => showStatus('Ошибка сети', true));
        });
    }

    // Выход на одном устройстве
    function syncDevices() {
        const others = document.querySelectorAll('.device-item:not(.device-item-current)').length;
        if (sessionsForm) sessionsForm.hidden = others === 0;
        const empty = document.querySelector('.device-empty');
        if (empty) empty.hidden = others > 0;
    }

    document.querySelectorAll('[data-device-logout]').forEach(btn => {
        btn.addEventListener('click', () => {
            const item = btn.closest('.device-item');
            const body = new FormData(sessionsForm);
            body.set('form', 'logout_device');
            body.set('device', item.dataset.device);
            btn.disabled = true;
            fetch(sessionsForm.action, {
                method: 'POST',
                body,
                headers: { 'X-Requested-With': 'XMLHttpRequest' }
            })
            .then(res => res.json())
            .then(data => {
                showStatus(data.message || 'Ошибка', data.status !== 'success');
                // «Уже завершён» — тоже повод убрать строку
                item.remove();
                syncDevices();
            })
            .catch(() => {
                btn.disabled = false;
                showStatus('Ошибка сети', true);
            });
        });
    });
});

document.addEventListener('DOMContentLoaded', () => {
    const form = document.getElementById('appearanceForm');
    const sliders = [
        ['fontSizeSlider',   'font'],
        ['radiusSizeSlider', 'radius'],
    ];

    function fill(el) {
        const pct = (el.value - el.min) / (el.max - el.min) * 100;
        el.style.background =
            `linear-gradient(to right, var(--accent) ${pct}%, rgba(255,255,255,.15) ${pct}%)`;
    }

    sliders.forEach(([id, key]) => {
        const el = document.getElementById(id);
        if (!el) return;
        fill(el);

        el.addEventListener('input', () => {
            document.documentElement.dataset[key] = el.value; // мгновенный предпросмотр
            fill(el);
        });

        el.addEventListener('change', () => {
            fetch(form.action, { method: 'POST', body: new FormData(form) });
        });
    });
});
