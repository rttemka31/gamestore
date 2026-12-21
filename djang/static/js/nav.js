// Меню-«бургер» шапки на телефонах и планшетах (до 1100px, как в style.css): открывается кнопкой ☰, закрывается по Esc,
// по нажатию мимо меню, при переходе по ссылке и при расширении окна до размеров компьютера.
document.addEventListener('DOMContentLoaded', () => {
    const header = document.querySelector('.navbar');
    const toggle = header && header.querySelector('.nav-toggle');
    if (!toggle) return;

    const setOpen = open => {
        header.classList.toggle('menu-open', open);
        toggle.setAttribute('aria-expanded', String(open));
        toggle.setAttribute('aria-label', open ? 'Закрыть меню' : 'Открыть меню');
    };
    const isOpen = () => header.classList.contains('menu-open');

    toggle.addEventListener('click', e => {
        e.stopPropagation();
        setOpen(!isOpen());
    });

    document.addEventListener('click', e => {
        if (isOpen() && !header.contains(e.target)) setOpen(false);
    });

    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && isOpen()) {
            setOpen(false);
            toggle.focus();
        }
    });

    header.addEventListener('click', e => {
        const link = e.target.closest('.nav-links a, .nav-right a');
        if (link && !link.matches('#userMenuBtn')) setOpen(false);
    });

    window.matchMedia('(min-width: 1101px)').addEventListener('change', e => {
        if (e.matches) setOpen(false);
    });
});

// Меню пользователя под ником в шапке: открывается по нажатию, закрывается нажатием мимо него
document.addEventListener('DOMContentLoaded', () => {
    const userMenuBtn = document.getElementById('userMenuBtn');
    const userDropdownMenu = document.getElementById('userDropdownMenu');

    if (userMenuBtn && userDropdownMenu) {
        // Клик по имени пользователя
        userMenuBtn.addEventListener('click', (e) => {
            e.preventDefault();  // Запрещаем переход по ссылке
            e.stopPropagation(); // Чтобы клик не уходил на document
            userDropdownMenu.classList.toggle('show');
        });

        // Закрываем меню при клике в любое другое место
        document.addEventListener('click', (e) => {
            if (!userDropdownMenu.contains(e.target) && !userMenuBtn.contains(e.target)) {
                userDropdownMenu.classList.remove('show');
            }
        });
    }
});

// «На телефоне» в меню пользователя: окно со ссылкой на сайт и кнопкой «Копировать».
// Ссылку даёт сервер (views.site_link): если сайт открыт на этом компьютере, он ищет адрес Cloudflare Tunnel
document.addEventListener('DOMContentLoaded', () => {
    const openBtn = document.getElementById('phoneLinkBtn');
    const dialog = document.getElementById('phoneLinkDialog');
    if (!openBtn || !dialog) return;

    // Окно лежит в шапке, а на телефоне шапка с меню скрывается целиком — вместе с окном.
    // Поэтому переносим его в конец страницы
    document.body.append(dialog);

    const input = document.getElementById('phoneLinkInput');
    const copyBtn = document.getElementById('phoneLinkCopy');
    const note = document.getElementById('phoneLinkNote');

    openBtn.addEventListener('click', async (e) => {
        e.preventDefault();
        document.getElementById('userDropdownMenu')?.classList.remove('show');
        input.value = 'Ищу ссылку…';
        copyBtn.disabled = true;
        copyBtn.textContent = 'Копировать';
        note.hidden = true;
        dialog.showModal();
        try {
            const response = await fetch(openBtn.dataset.url, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
            const data = await response.json();
            input.value = data.url;
            note.hidden = data.public;
        } catch {
            input.value = location.origin + '/';  // сервер не ответил — хотя бы текущий адрес
        }
        copyBtn.disabled = false;
        input.select();
    });

    copyBtn.addEventListener('click', async () => {
        input.select();
        try {
            await navigator.clipboard.writeText(input.value);
        } catch {
            document.execCommand('copy');  // буфер обмена недоступен (сайт открыт не по HTTPS) — старый способ
        }
        copyBtn.textContent = 'Скопировано ✓';
    });

    dialog.querySelector('[data-dialog-close]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });
});

// Кнопка «Установить» в шапке: приложения пока нет — короткая плашка об этом
document.addEventListener('DOMContentLoaded', function () {
    const installBtn = document.querySelector('.install-btn');
    const toast = document.getElementById('installToast');
    let toastTimeout;

    if (installBtn && toast) {
        installBtn.addEventListener('click', function (e) {
            e.preventDefault();

            // Сбрасываем таймер, если нажмут несколько раз подряд
            clearTimeout(toastTimeout);

            // Показываем плашку
            toast.classList.add('show');

            // Прячем через 3 секунды
            toastTimeout = setTimeout(() => {
                toast.classList.remove('show');
            }, 3000);
        });
    }
});
