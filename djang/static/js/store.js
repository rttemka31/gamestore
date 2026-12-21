// Общие скрипты магазина: уведомления, корзина, желаемое и живой поиск.

// POST-запрос с CSRF. Анонимного пользователя отправляет на вход и возвращает обратно.
window.gsPost = async function (url, body) {
    const response = await fetch(url, {
        method: 'POST',
        body,
        headers: {
            'X-Requested-With': 'XMLHttpRequest',
            'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content,
        },
    });

    if (response.status === 401) {
        const next = window.location.pathname + window.location.search;
        window.location.href = `${document.body.dataset.loginUrl}?next=${encodeURIComponent(next)}`;
        return {status: 'login_required'};
    }

    try {
        return await response.json();
    } catch (error) {
        return {status: 'error'};
    }
};

// То же уведомление, что и у сообщений Django в base.html
window.gsToast = function (text, tag = 'error') {
    let stack = document.querySelector('.messages-stack');
    if (!stack) {
        stack = document.createElement('div');
        stack.className = 'messages-stack';
        stack.setAttribute('role', 'status');
        document.body.appendChild(stack);
    }
    const toast = document.createElement('div');
    toast.className = `message-toast ${tag}`;
    toast.textContent = text;
    stack.appendChild(toast);
    setTimeout(() => toast.remove(), 5000);
};

document.addEventListener('DOMContentLoaded', () => {
    const { cartUrl, libraryUrl } = document.body.dataset;

    const esc = s => String(s).replace(/[&<>"']/g, c =>
        ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));

    // ---------- Кнопки "В корзину" и переходы ----------
    function makeRedirect(btn, text, url) {
        btn.textContent = text;
        btn.classList.remove('js-add-to-cart');
        btn.classList.add('js-redirect');
        btn.dataset.url = url;
    }

    document.addEventListener('click', async e => {
        const btn = e.target.closest('.js-add-to-cart, .js-redirect');
        if (!btn) return;
        e.preventDefault();

        if (btn.classList.contains('js-redirect')) {
            window.location.href = btn.dataset.url;
            return;
        }

        btn.disabled = true;
        try {
            const data = await window.gsPost(btn.dataset.url);
            if (data.status === 'owned') {
                btn.classList.add('owned');
                // сразу на страницу этой игры в библиотеке, а не на библиотеку вообще
                const gameId = btn.dataset.gameId;
                makeRedirect(btn, 'В библиотеке ➜', gameId ? `${libraryUrl}?active=${gameId}` : libraryUrl);
            } else if (data.status === 'ok') {
                btn.classList.add('in-cart');
                makeRedirect(btn, 'В корзине ➜', cartUrl);

                // счётчик есть и в шапке, и у мобильной иконки корзины
                document.querySelectorAll('.cart-badge').forEach(badge => {
                    badge.textContent = data.cart_count;
                    badge.style.display = 'inline-block';
                });
            } else if (data.status !== 'login_required') {
                window.gsToast(data.message || 'Не удалось добавить игру в корзину');
            }
        } catch (error) {
            console.error('Ошибка добавления в корзину:', error);
            window.gsToast('Не удалось добавить игру в корзину');
        } finally {
            btn.disabled = false;
        }
    });

    // ---------- Желаемое ----------
    document.addEventListener('click', async e => {
        const btn = e.target.closest('.js-wishlist-toggle');
        if (!btn) return;
        e.preventDefault();  // кнопка может лежать внутри карточки-ссылки

        btn.disabled = true;
        try {
            const data = await window.gsPost(btn.dataset.url);
            if (data.status === 'success') {
                if (!data.in_wishlist && btn.hasAttribute('data-reload-on-remove')) {
                    window.location.reload();
                    return;
                }
                btn.classList.toggle('active', data.in_wishlist);
                btn.setAttribute('aria-pressed', data.in_wishlist);
                // сердце закрашивается через .active; у кнопки на странице игры ещё меняется подсказка
                if (btn.dataset.on) {
                    const text = data.in_wishlist ? btn.dataset.on : btn.dataset.off;
                    btn.title = text;
                    btn.setAttribute('aria-label', text);
                }
            } else if (data.status !== 'login_required') {
                window.gsToast(data.message || 'Не удалось обновить список желаемого');
            }
        } catch (error) {
            console.error('Ошибка списка желаемого:', error);
            window.gsToast('Не удалось обновить список желаемого');
        } finally {
            btn.disabled = false;
        }
    });

    // ---------- Обратный отсчёт до конца скидки ----------
    // «ещё 2 дня 5 ч», «ещё 5 ч 12 мин», «ещё 9 мин»
    const deadlines = document.querySelectorAll('.js-deadline');
    const plural = (n, one, few, many) => {
        if (n % 100 >= 11 && n % 100 <= 14) return many;
        if (n % 10 === 1) return one;
        return n % 10 >= 2 && n % 10 <= 4 ? few : many;
    };
    function tickDeadlines() {
        deadlines.forEach(el => {
            const diff = new Date(el.dataset.deadline).getTime() - Date.now();
            if (isNaN(diff)) return;
            if (diff <= 0) {
                el.textContent = 'скидка закончилась';
                return;
            }
            const days = Math.floor(diff / 86400000);
            const hours = Math.floor(diff / 3600000) % 24;
            const minutes = Math.max(1, Math.floor(diff / 60000) % 60);
            let left;
            if (days) left = `${days} ${plural(days, 'день', 'дня', 'дней')}${hours ? ` ${hours} ч` : ''}`;
            else if (hours) left = `${hours} ч ${minutes} мин`;
            else left = `${minutes} мин`;
            el.textContent = `ещё ${left}`;
        });
    }
    if (deadlines.length) {
        tickDeadlines();
        setInterval(tickDeadlines, 30000);
    }

    // ---------- «Назад»: на предыдущую страницу, если пришли с нашего сайта, иначе — по ссылке ----------
    document.addEventListener('click', e => {
        const link = e.target.closest('[data-back]');
        if (!link || e.ctrlKey || e.metaKey || e.shiftKey) return;
        let fromHere = false;
        try { fromHere = Boolean(document.referrer) && new URL(document.referrer).origin === location.origin; } catch (err) {}
        if (fromHere && history.length > 1) {
            e.preventDefault();
            history.back();
        }
    });

    // ---------- Карточка профиля в цветах баннера ----------
    // При загрузке страницы цвет уже в HTML (фильтр banner_tint). Здесь он пересчитывается
    // только после смены баннера в режиме правки — тем же способом: насыщенные пиксели
    // весят больше серых. profile.css подмешивает его к фону карточки совсем немного
    window.gsTintProfile = banner => {
        const card = banner?.closest('.profile-card');
        if (!card) return;
        const match = /url\(["']?(.*?)["']?\)/.exec(banner.style.backgroundImage || '');
        if (!match || !match[1]) {
            card.classList.remove('has-tint');
            return;
        }
        const img = new Image();
        img.onload = () => {
            const size = 24;
            const canvas = document.createElement('canvas');
            canvas.width = canvas.height = size;
            const ctx = canvas.getContext('2d', {willReadFrequently: true});
            ctx.drawImage(img, 0, 0, size, size);
            const data = ctx.getImageData(0, 0, size, size).data;
            let r = 0, g = 0, b = 0, total = 0;
            for (let i = 0; i < data.length; i += 4) {
                const weight = (Math.max(data[i], data[i + 1], data[i + 2]) - Math.min(data[i], data[i + 1], data[i + 2])) / 255 + 0.05;
                r += data[i] * weight;
                g += data[i + 1] * weight;
                b += data[i + 2] * weight;
                total += weight;
            }
            card.style.setProperty('--profile-tint', `rgb(${Math.round(r / total)}, ${Math.round(g / total)}, ${Math.round(b / total)})`);
            card.classList.add('has-tint');
        };
        img.src = match[1];
    };

    // ---------- Аватарка и баннер профиля, картинка новости открываются на весь экран ----------
    // В режиме правки нажатие по аватарке и баннеру меняет их, поэтому там просмотра нет
    document.addEventListener('click', e => {
        if (!window.gsLightbox) return;
        const img = e.target.closest('.profile-avatar img, img.news-article-image');
        if (img) {
            if (!img.closest('.is-editing')) window.gsLightbox.open([img.currentSrc || img.src]);
            return;
        }
        const banner = e.target.closest('.profile-banner');
        if (!banner || banner.closest('.is-editing') || e.target.closest('label, button')) return;
        const match = /url\(["']?(.*?)["']?\)/.exec(banner.style.backgroundImage || '');
        if (match && match[1]) window.gsLightbox.open([match[1]]);
    });

    // ---------- Отметки: лайк новости, «Полезно» / «Не полезно» у отзыва ----------
    // Аватарки последних отметивших сервер присылает готовым HTML — подменяем ими старые
    const updateVoters = (btn, html) => {
        const old = btn.closest('.vote-group')?.querySelector('.js-voters');
        if (old && html) old.outerHTML = html;
    };

    document.addEventListener('click', async e => {
        const btn = e.target.closest('.js-review-vote');
        if (!btn) return;
        const pill = btn.closest('.vote-pill');
        const buttons = pill.querySelectorAll('.js-review-vote');
        const body = new FormData();
        body.append('value', btn.dataset.value);

        buttons.forEach(b => { b.disabled = true; });
        try {
            const data = await window.gsPost(btn.dataset.url, body);
            if (data.status === 'success') {
                buttons.forEach(b => {
                    const on = data.vote === (b.dataset.value === 'up' ? 1 : -1);
                    b.classList.toggle('active', on);
                    b.setAttribute('aria-pressed', on);
                });
                pill.querySelector('.js-count').textContent = data.count;
                updateVoters(btn, data.voters_html);
            } else if (data.status !== 'login_required') {
                window.gsToast(data.message || 'Не удалось сохранить отметку');
            }
        } catch (error) {
            console.error('Ошибка отметки:', error);
            window.gsToast('Не удалось сохранить отметку');
        } finally {
            buttons.forEach(b => { b.disabled = false; });
        }
    });

    document.addEventListener('click', async e => {
        const btn = e.target.closest('.js-toggle-count');
        if (!btn) return;
        e.preventDefault();  // кнопка лежит внутри карточки-ссылки новости

        btn.disabled = true;
        try {
            const data = await window.gsPost(btn.dataset.url);
            if (data.status === 'success') {
                btn.classList.toggle('active', data.active);
                btn.setAttribute('aria-pressed', data.active);
                btn.querySelector('.js-count').textContent = data.count;
                updateVoters(btn, data.voters_html);
            } else if (data.status !== 'login_required') {
                window.gsToast(data.message || 'Не удалось сохранить отметку');
            }
        } catch (error) {
            console.error('Ошибка отметки:', error);
            window.gsToast('Не удалось сохранить отметку');
        } finally {
            btn.disabled = false;
        }
    });

    // ---------- Поля поиска: крестик очистки и кнопка лупы ----------
    // Крестик виден, пока в поле есть текст. Если страница уже отфильтрована по запросу
    // (каталог, новости), очистка сразу отправляет форму, чтобы сбросить результаты.
    document.querySelectorAll('.search-box').forEach(box => {
        const input = box.querySelector('input[type="search"]');
        const clear = box.querySelector('.clear-search-btn');
        if (!input || !clear) return;

        const sync = () => { clear.hidden = !input.value; };
        sync();
        input.addEventListener('input', sync);

        clear.addEventListener('click', () => {
            const hadQuery = input.defaultValue !== '';
            input.value = '';
            input.dispatchEvent(new Event('input', {bubbles: true}));
            input.focus();
            if (hadQuery && input.form) input.form.requestSubmit();
        });

        // Лупа у живого поиска (без формы) просто повторяет поиск
        const trigger = box.querySelector('[data-search-trigger]');
        if (trigger) {
            trigger.addEventListener('click', () => {
                input.dispatchEvent(new Event('input', {bubbles: true}));
                input.focus();
            });
        }
    });

    // ---------- Живой поиск ----------
    const searchInput = document.getElementById('game-search-input');
    const resultsDropdown = document.getElementById('search-results-dropdown');
    const clearBtn = document.getElementById('clear-search');
    if (!searchInput || !resultsDropdown || !clearBtn) return;

    let timer;
    let controller = null;

    function hideResults() {
        resultsDropdown.innerHTML = '';
        resultsDropdown.style.display = 'none';
    }

    // Название с подсвеченным совпадением: «Ter<mark>ra</mark>ria»
    function highlight(text, query) {
        const at = text.toLowerCase().indexOf(query.toLowerCase());
        if (at < 0) return esc(text);
        return esc(text.slice(0, at)) + `<mark>${esc(text.slice(at, at + query.length))}</mark>`
            + esc(text.slice(at + query.length));
    }

    function renderGame(game, query) {
        const cover = game.cover_url
            ? `<img src="${esc(game.cover_url)}" class="search-result-cover" alt="" loading="lazy">`
            : '';
        const price = Number(game.price)
            ? `${game.discount ? `<span class="badge badge-discount">-${Number(game.discount)}%</span>` : ''}
               ${game.old_price ? `<span class="old-price">${Number(game.old_price)}₴</span>` : ''}
               <span class="search-price">${Number(game.price)}₴</span>`
            : '<span class="search-price">Бесплатно</span>';
        return `
            <a href="/game/${Number(game.id)}/" class="search-result-item">
                <div class="search-cover-wrapper">${cover}</div>
                <div class="search-result-info">
                    <span class="search-title">${highlight(game.title, query)}</span>
                    ${game.genres ? `<span class="search-sub">${esc(game.genres)}</span>` : ''}
                </div>
                <div class="search-result-right">
                    <div class="search-price-block">${price}</div>
                </div>
            </a>
        `;
    }

    async function runSearch(query) {
        controller = new AbortController();
        try {
            const url = `${searchInput.dataset.searchUrl}?q=${encodeURIComponent(query)}`;
            const response = await fetch(url, {signal: controller.signal});
            const data = await response.json();
            const catalogUrl = `${searchInput.form.action}?q=${encodeURIComponent(query)}`;

            if (data.games && data.games.length > 0) {
                resultsDropdown.innerHTML = data.games.map(game => renderGame(game, query)).join('')
                    + `<a href="${esc(catalogUrl)}" class="search-results-all">Все результаты в каталоге ➜</a>`;
            } else {
                resultsDropdown.innerHTML = '<div class="search-result-item search-empty">Ничего не найдено</div>';
            }
            resultsDropdown.style.display = 'block';
        } catch (error) {
            if (error.name !== 'AbortError') console.error('Ошибка поиска:', error);
        }
    }

    searchInput.addEventListener('input', () => {
        const query = searchInput.value.trim();

        // Отменяем ожидание и прошлый запрос, чтобы старый ответ не перезаписал новый
        clearTimeout(timer);
        if (controller) controller.abort();

        if (query.length < 2) {
            hideResults();
            return;
        }
        timer = setTimeout(() => runSearch(query), 200);
    });

    document.addEventListener('click', e => {
        if (!searchInput.contains(e.target) && !resultsDropdown.contains(e.target) && !clearBtn.contains(e.target)) {
            resultsDropdown.style.display = 'none';
        }
    });
});

// ---------- Подсказки «?» ----------
// Значок .hint хранит текст в data-hint. Окошко одно на страницу и висит прямо в body: так его
// не обрезают карточки с overflow: hidden. Показ — при наведении, фокусе с клавиатуры или нажатии
// (на телефоне), скрытие — когда курсор ушёл, при прокрутке, Esc или нажатии в другом месте.
(() => {
    let bubble = null;
    let current = null;

    function place(hint) {
        const gap = 8;
        const icon = hint.getBoundingClientRect();
        const box = bubble.getBoundingClientRect();
        const left = Math.min(Math.max(gap, icon.left + icon.width / 2 - box.width / 2), window.innerWidth - box.width - gap);
        let top = icon.top - box.height - gap;
        if (top < gap) top = icon.bottom + gap;  // сверху не помещается — показываем снизу
        bubble.style.left = `${left}px`;
        bubble.style.top = `${top}px`;
    }

    function show(hint) {
        if (!bubble) {
            bubble = document.createElement('div');
            bubble.className = 'hint-bubble';
            bubble.id = 'hintBubble';
            bubble.setAttribute('role', 'tooltip');
            document.body.append(bubble);
        }
        current?.classList.remove('hint-open');
        current = hint;
        hint.classList.add('hint-open');
        bubble.replaceChildren();
        if (hint.dataset.hintTitle) {
            const title = document.createElement('div');
            title.className = 'hint-bubble-title';
            title.textContent = hint.dataset.hintTitle;
            bubble.append(title);
        }
        // Текст вида «вступление||Пункт — пояснение||…»: пункты раскладываются колонками
        const [intro, ...items] = hint.dataset.hint.split('||');
        const text = document.createElement('div');
        text.className = 'hint-bubble-text';
        text.textContent = intro;
        bubble.append(text);
        bubble.classList.toggle('hint-bubble-wide', items.length > 0);
        if (items.length) {
            const cols = document.createElement('div');
            cols.className = 'hint-bubble-cols';
            items.forEach(item => {
                const [rawHead, ...rest] = item.split(' — ');
                const col = document.createElement('div');
                const title = document.createElement('strong');
                // «{creator}Создатель» — значок роли из спрайта _role_icons.html и подпись
                const role = rawHead.match(/^\{(creator|admin|developer|user)\}/);
                const head = role ? rawHead.slice(role[0].length) : rawHead;
                if (role) {
                    const svgNS = 'http://www.w3.org/2000/svg';
                    const icon = document.createElementNS(svgNS, 'svg');
                    icon.setAttribute('class', `role-icon role-icon-${role[1]}`);
                    icon.setAttribute('aria-hidden', 'true');
                    const use = document.createElementNS(svgNS, 'use');
                    use.setAttribute('href', `#role-${role[1]}`);
                    icon.append(use);
                    title.append(icon);
                }
                title.append(head);
                col.append(title, document.createTextNode(rest.join(' — ')));
                cols.append(col);
            });
            bubble.append(cols);
        }
        bubble.classList.add('is-visible');
        place(hint);
    }

    function hide() {
        if (!current) return;
        current.classList.remove('hint-open');
        current = null;
        bubble.classList.remove('is-visible');
    }

    document.addEventListener('mouseover', e => {
        const hint = e.target.closest('.hint');
        if (hint && hint !== current) show(hint);
    });
    document.addEventListener('mouseout', e => {
        const hint = e.target.closest('.hint');
        if (hint && hint === current && document.activeElement !== hint) hide();
    });
    document.addEventListener('focusin', e => { if (e.target.matches?.('.hint')) show(e.target); });
    document.addEventListener('focusout', e => { if (e.target === current) hide(); });

    // Нажатие на значок не должно срабатывать как нажатие на ссылку или подпись вокруг него
    document.addEventListener('click', e => {
        const hint = e.target.closest('.hint');
        if (hint) {
            e.preventDefault();
            e.stopPropagation();
            show(hint);
        } else {
            hide();
        }
    }, true);
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape') hide();
        if ((e.key === 'Enter' || e.key === ' ') && e.target.matches?.('.hint')) {
            e.preventDefault();
            show(e.target);
        }
    });
    window.addEventListener('scroll', hide, {passive: true});
    window.addEventListener('resize', hide);
})();

// ---------- Обрезанный текст раскрывается по нажатию ----------
// Отзывы и описание профиля показываются в 3 строки с многоточием. Если текст не влез,
// по нажатию (или Enter) он раскрывается целиком — иначе конец длинного отзыва не прочитать.
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.review .profile-status, .profile-info .profile-status').forEach(el => {
        if (el.scrollHeight <= el.clientHeight + 2) return;
        el.classList.add('is-clamped');
        el.tabIndex = 0;
        el.title = 'Показать полностью';
    });
});

document.addEventListener('click', e => {
    const el = e.target.closest('.profile-status.is-clamped');
    if (el) el.classList.toggle('is-expanded');
});

document.addEventListener('keydown', e => {
    const el = e.target.closest && e.target.closest('.profile-status.is-clamped');
    if (el && e.key === 'Enter') el.classList.toggle('is-expanded');
});

// ---------- Плавное раскрытие «Об игре» ----------
// <details class="library-about"> сам открывается и закрывается рывком, поэтому высоту текста анимируем здесь.
// Панель библиотеки подгружается позже, поэтому нажатия слушаем на всём документе. Повторное нажатие
// посреди анимации разворачивает её с того же места. При «Уменьшить анимацию» — как раньше, сразу.
document.addEventListener('click', e => {
    const details = e.target.closest('.library-about > summary')?.parentElement;
    const body = details?.querySelector('.library-about-text');
    const reduced = document.documentElement.dataset.motion === 'reduced'
        || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (!body || !body.animate || reduced) return;
    e.preventDefault();

    const closing = details.open && !details.classList.contains('is-closing');
    const now = getComputedStyle(body);
    const from = details.open
        ? {height: `${body.getBoundingClientRect().height}px`, marginTop: now.marginTop, opacity: now.opacity}
        : {height: '0px', marginTop: '0px', opacity: 0};
    body.getAnimations().forEach(animation => animation.cancel());
    details.open = true;
    details.classList.toggle('is-closing', closing);
    const to = closing
        ? {height: '0px', marginTop: '0px', opacity: 0}
        : {height: `${body.offsetHeight}px`, marginTop: getComputedStyle(body).marginTop, opacity: 1};

    body.style.overflow = 'hidden';
    const animation = body.animate([from, to], {duration: 350, easing: 'cubic-bezier(0.25, 0.8, 0.3, 1)'});
    animation.onfinish = () => {
        body.style.overflow = '';
        if (closing) details.open = false;
        details.classList.remove('is-closing');
    };
});

// ---------- Просмотр картинок на весь экран ----------
// window.gsLightbox.open(urls, index). Любая ссылка или картинка с data-lightbox="группа" и
// data-original открывает просмотр по нажатию; стрелки листают картинки той же группы.
(() => {
    let box, img, counter, urls = [], index = 0, lastFocus = null;

    function build() {
        box = document.createElement('div');
        box.className = 'lightbox';
        box.hidden = true;
        box.setAttribute('role', 'dialog');
        box.setAttribute('aria-modal', 'true');
        box.setAttribute('aria-label', 'Просмотр картинки');
        box.innerHTML = `
            <button type="button" class="lightbox-btn lightbox-close" aria-label="Закрыть">×</button>
            <button type="button" class="lightbox-btn lightbox-prev" aria-label="Предыдущая">‹</button>
            <img class="lightbox-img" alt="">
            <button type="button" class="lightbox-btn lightbox-next" aria-label="Следующая">›</button>
            <div class="lightbox-counter" aria-live="polite"></div>`;
        document.body.append(box);
        img = box.querySelector('.lightbox-img');
        counter = box.querySelector('.lightbox-counter');

        box.querySelector('.lightbox-close').addEventListener('click', close);
        box.querySelector('.lightbox-prev').addEventListener('click', () => show(index - 1));
        box.querySelector('.lightbox-next').addEventListener('click', () => show(index + 1));
        // нажатие по тёмному фону вокруг картинки закрывает просмотр
        box.addEventListener('click', e => { if (e.target === box) close(); });

        // на телефоне — листание свайпом
        let startX = null;
        box.addEventListener('touchstart', e => { startX = e.touches[0].clientX; }, {passive: true});
        box.addEventListener('touchend', e => {
            if (startX === null) return;
            const dx = e.changedTouches[0].clientX - startX;
            if (Math.abs(dx) > 50) show(index + (dx < 0 ? 1 : -1));
            startX = null;
        });
    }

    function show(i) {
        index = (i + urls.length) % urls.length;
        img.src = urls[index];
        const several = urls.length > 1;
        counter.textContent = several ? `${index + 1} / ${urls.length}` : '';
        box.querySelectorAll('.lightbox-prev, .lightbox-next').forEach(btn => { btn.hidden = !several; });
    }

    function open(list, start = 0) {
        if (!list.length) return;
        if (!box) build();
        urls = list;
        lastFocus = document.activeElement;
        box.hidden = false;
        document.body.style.overflow = 'hidden';
        show(start);
        box.querySelector('.lightbox-close').focus();
    }

    function close() {
        if (!box || box.hidden) return;
        box.hidden = true;
        img.removeAttribute('src');
        document.body.style.overflow = '';
        lastFocus?.focus?.();
    }

    document.addEventListener('keydown', e => {
        if (!box || box.hidden) return;
        if (e.key === 'Escape') close();
        else if (e.key === 'ArrowLeft') show(index - 1);
        else if (e.key === 'ArrowRight') show(index + 1);
    });

    // Ссылки-миниатюры (например, скриншоты в библиотеке)
    document.addEventListener('click', e => {
        const item = e.target.closest('a[data-lightbox]');
        if (!item) return;
        e.preventDefault();
        // Неприятный скриншот: первое нажатие только снимает размытие, второе открывает просмотр
        const hidden = el => el.dataset.sensitive && !el.classList.contains('is-revealed');
        if (hidden(item)) {
            item.classList.add('is-revealed');
            item.setAttribute('aria-label', 'Открыть скриншот на весь экран');
            return;
        }
        const group = [...document.querySelectorAll(`a[data-lightbox="${item.dataset.lightbox}"]`)].filter(el => !hidden(el));
        open(group.map(el => el.dataset.original), group.indexOf(item));
    });

    window.gsLightbox = {open, close};
})();

// ---------- Индикатор загрузки картинок и видео ----------
// Пока картинка не загрузилась, CSS рисует под ней белый индикатор. Здесь отмечаем загруженные
// (класс is-loaded), чтобы индикатор не просвечивал сквозь прозрачные PNG, и показываем его
// поверх видео, когда оно останавливается на подгрузку.
(() => {
    const done = el => el.classList.add('is-loaded');
    const isVideo = el => el.tagName === 'VIDEO';

    // load и error не всплывают, поэтому слушаем на фазе перехвата
    document.addEventListener('load', e => { if (e.target.tagName === 'IMG') done(e.target); }, true);
    document.addEventListener('error', e => {
        if (e.target.tagName === 'IMG') done(e.target);
        if (e.target.tagName === 'SOURCE') done(e.target.parentElement);  // видео не загрузилось
    }, true);
    document.addEventListener('loadedmetadata', e => { if (isVideo(e.target)) done(e.target); }, true);

    // Что успело загрузиться до запуска скрипта (в том числе из кэша)
    document.querySelectorAll('img').forEach(img => { if (img.complete && img.getAttribute('src')) done(img); });
    document.querySelectorAll('video').forEach(video => { if (video.readyState >= 1) done(video); });

    // Скрипт сменил картинку (обложка в библиотеке, галерея игры) — снова ждём загрузки
    new MutationObserver(changes => changes.forEach(c => c.target.classList.remove('is-loaded')))
        .observe(document.body, {subtree: true, attributes: true, attributeFilter: ['src']});

    document.addEventListener('waiting', e => {
        if (isVideo(e.target)) e.target.parentElement.classList.add('is-buffering');
    }, true);
    ['playing', 'pause', 'canplay', 'ended'].forEach(type => document.addEventListener(type, e => {
        if (isVideo(e.target)) e.target.parentElement.classList.remove('is-buffering');
    }, true));
})();

// ---------- Аватары ----------
// Если файл аватара пропал с сервера, вместо пустого кружка или подписи картинки показываем первую букву имени
(() => {
    const showLetter = img => {
        const letter = document.createElement('span');
        letter.textContent = img.dataset.letter;
        if (img.className) letter.className = img.className;
        if (img.id === 'avatarImg') letter.id = 'avatarLetter';
        img.replaceWith(letter);
    };
    // события error у картинок не всплывают, поэтому слушаем на этапе перехвата
    document.addEventListener('error', e => {
        if (e.target instanceof HTMLImageElement && e.target.dataset.letter) showLetter(e.target);
    }, true);
    // картинки, которые не загрузились ещё до этого скрипта
    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('img[data-letter]').forEach(img => {
            if (img.complete && !img.naturalWidth) showLetter(img);
        });
    });
})();
