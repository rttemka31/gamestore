// Свой профиль (users/profile.html): редактирование ника, описания, аватарки и баннера, разделы
// в боковом меню, поиск друзей, заявки и удаление из друзей.

// Адреса запросов о друзьях — из data-атрибутов тега <script> этого файла
const profileUrls = document.currentScript.dataset;

document.addEventListener("DOMContentLoaded", () => {
    // Выпадающее меню профиля


    // === ЛОГИКА РЕДАКТИРОВАНИЯ ПРОФИЛЯ ===
    const editBtn = document.getElementById("editBtn");
    const cancelBtn = document.getElementById("cancelBtn");
    const editActions = document.getElementById("editActions");
    const avatarOverlay = document.getElementById("avatarOverlay");
    const avatarInput = document.getElementById("avatarInput");
    const avatarPreview = document.getElementById("avatarPreview");

    // ДОБАВИТЬ: баннер
    const bannerOverlay = document.getElementById("bannerOverlay");
    const profileCard = document.getElementById("profileCard");
    const avatarRemove = document.getElementById("avatarRemove");
    const avatarClear = document.getElementById("avatarClear");

    // Кнопка «Удалить аватарку» — только в режиме правки и только когда аватарка есть
    function syncAvatarRemove() {
        avatarRemove.hidden = !profileCard.classList.contains("is-editing") || !avatarPreview.querySelector("img");
    }

    avatarRemove.addEventListener("click", () => {
        avatarClear.value = "1";
        avatarInput.value = "";
        const letter = document.createElement("span");
        letter.id = "avatarLetter";
        letter.textContent = avatarRemove.dataset.letter;
        avatarPreview.replaceChildren(letter);
        syncAvatarRemove();
    });
    const bannerInput = document.getElementById("bannerInput");
    const bannerPreview = document.getElementById("bannerPreview");

    let originalAvatarHTML = avatarPreview.innerHTML;
    // ДОБАВИТЬ: исходный фон баннера
    let originalBannerBg = bannerPreview.style.backgroundImage;

    // Ник и описание: в режиме редактирования показываем поля вместо текста
    const viewEls = document.querySelectorAll("[data-profile-view]");
    const editEls = document.querySelectorAll("[data-profile-edit]");
    function toggleTextEditing(editing) {
        viewEls.forEach(el => { el.hidden = editing; });
        editEls.forEach(el => {
            el.hidden = !editing;
            if (!editing) el.value = el.defaultValue;  // отмена возвращает прежний текст
        });
    }

    // Включение режима редактирования
    editBtn.addEventListener("click", () => {
        editBtn.style.display = "none";
        editActions.style.display = "flex";
        avatarOverlay.style.display = "flex";
        bannerOverlay.style.display = "flex"; // ДОБАВИТЬ
        profileCard.classList.add("is-editing");  // фотоаппараты на аватарке и баннере видны сразу
        syncAvatarRemove();
        toggleTextEditing(true);
        document.querySelector(".profile-edit-name")?.focus();
    });

    // Отмена редактирования
    cancelBtn.addEventListener("click", () => {
        toggleTextEditing(false);
        editBtn.style.display = "block";
        editActions.style.display = "none";
        avatarOverlay.style.display = "none";
        bannerOverlay.style.display = "none"; // ДОБАВИТЬ
        profileCard.classList.remove("is-editing");

        avatarPreview.innerHTML = originalAvatarHTML;
        avatarInput.value = "";
        avatarClear.value = "";
        syncAvatarRemove();

        // ДОБАВИТЬ: сброс баннера
        bannerPreview.style.backgroundImage = originalBannerBg;
        bannerInput.value = "";
    });

    // Оформление (рамка аватарки, фон карточки): видно в режиме правки, выбор сразу виден на карточке,
    // «Отмена» возвращает как было
    const profileDecor = document.getElementById("profileDecor");
    if (profileDecor) {
        const decorRadios = profileDecor.querySelectorAll('input[type="radio"]');
        const previewDecor = () => {
            const frame = profileDecor.querySelector('input[name="avatar_frame"]:checked');
            const cardBg = profileDecor.querySelector('input[name="card_bg"]:checked');
            if (frame) avatarPreview.classList.toggle("has-winter-frame", frame.value === "winter");
            if (cardBg) profileCard.classList.toggle("has-winter-bg", cardBg.value === "winter");
        };
        decorRadios.forEach(radio => radio.addEventListener("change", previewDecor));
        editBtn.addEventListener("click", () => { profileDecor.hidden = false; });
        cancelBtn.addEventListener("click", () => {
            profileDecor.hidden = true;
            decorRadios.forEach(radio => { radio.checked = radio.defaultChecked; });
            previewDecor();
        });
    }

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
                avatarClear.value = "";  // выбрали новую — удалять больше нечего
                syncAvatarRemove();
            },
            onCancel: () => { avatarInput.value = ''; },
        });
    });
});

document.addEventListener('DOMContentLoaded', () => {
    const navLinks = document.querySelectorAll('.settings-nav-link[data-tab]');
    const tabs = document.querySelectorAll('.profile-tab');

    function switchTab(targetHash) {
        // Убираем активные классы и скрываем все вкладки
        navLinks.forEach(link => link.classList.remove('active'));
        tabs.forEach(tab => tab.setAttribute('hidden', ''));

        // Формируем правильный селектор: '#profile' -> '#tab-profile'
        const tabId = '#tab-' + targetHash.replace('#', '');

        const activeLink = document.querySelector(`.settings-nav-link[data-tab][href="${targetHash}"]`);
        const activeTab = document.querySelector(tabId);

        if (activeLink && activeTab) {
            activeLink.classList.add('active');
            activeTab.removeAttribute('hidden');
        } else {
            // Фолбэк на первую вкладку
            if (navLinks[0]) navLinks[0].classList.add('active');
            if (tabs[0]) tabs[0].removeAttribute('hidden');
        }
    }

    // Клик по вкладкам
    navLinks.forEach(link => {
        link.addEventListener('click', (e) => {
            const hash = link.getAttribute('href');
            if (hash && hash.startsWith('#')) {
                e.preventDefault();
                history.pushState(null, null, hash);
                switchTab(hash);
            }
        });
    });

    // Обработка прямого перехода по URL с хэшем
    const initialHash = window.location.hash || '#profile';
    switchTab(initialHash);

    // Переход из меню пользователя, когда профиль уже открыт
    window.addEventListener('hashchange', () => switchTab(window.location.hash || '#profile'));
});

document.addEventListener('DOMContentLoaded', () => {
    const CSRF = document.querySelector('meta[name="csrf-token"]').content;
    const URLS = {
        search:  profileUrls.searchUrl,
        request: profileUrls.requestUrl,
        respond: profileUrls.respondUrl.replace('/0/', '/__ID__/'),
        remove:  profileUrls.removeUrl.replace('/0/', '/__ID__/'),
    };

    const input = document.getElementById('friendSearch');
    const dropdown = document.getElementById('friendSearchResults');
    let timer;
    let searchController = null;
    let searchSequence = 0;

    const esc = s => String(s).replace(/[&<>"']/g, c =>
        ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

    // Ник с подсвеченным совпадением с запросом
    function highlightMatch(text, query) {
        const at = text.toLowerCase().indexOf(query.toLowerCase());
        if (at < 0) return esc(text);
        return esc(text.slice(0, at)) + `<mark>${esc(text.slice(at, at + query.length))}</mark>`
            + esc(text.slice(at + query.length));
    }

    async function post(url, data = {}) {
        const r = await fetch(url, {
            method: 'POST',
            headers: {'X-CSRFToken': CSRF},
            body: new URLSearchParams(data),
        });
        let json = {};
        try { json = await r.json(); } catch (e) {}
        return json;
    }

    // ---------- Поиск ----------
    const ACTIONS = {
        none:     '<button type="button" class="friend-add-btn" data-act="add">Добавить в друзья</button>',
        sent:     '<span class="search-badge-muted">Заявка отправлена</span>',
        received: '<span class="search-badge-muted">Хочет дружить</span>',
        friends:  '<span class="search-badge-muted">Уже друзья</span>',
        blocked:  '<span class="search-badge-muted">Заблокирован</span>',
        closed:   '<span class="search-badge-muted">Не принимает заявки</span>',
    };

    input.addEventListener('input', () => {
    clearTimeout(timer);

    const q = input.value.trim();

    // Отменяем предыдущий запрос и делаем его устаревшим.
    searchSequence++;

    if (searchController) {
        searchController.abort();
        searchController = null;
    }

    if (q.length < 2) {
        dropdown.innerHTML = '';
        dropdown.style.display = 'none';
        return;
    }

    dropdown.innerHTML = `
        <div class="search-result-item search-empty">
            Поиск...
        </div>
    `;
    dropdown.style.display = 'block';

    timer = setTimeout(() => runSearch(q), 250);
});

async function runSearch(q) {
    const sequence = searchSequence;
    searchController = new AbortController();

    try {
        const r = await fetch(
            `${URLS.search}?q=${encodeURIComponent(q)}`,
            { signal: searchController.signal }
        );

        if (!r.ok) {
            throw new Error(`HTTP ${r.status}`);
        }

        const data = await r.json();

        // Не показываем результаты старого запроса.
        if (sequence !== searchSequence || input.value.trim() !== q) {
            return;
        }

        if (!data.users || data.users.length === 0) {
            dropdown.innerHTML = `
                <div class="search-result-item search-empty">
                    Никого не найдено
                </div>
            `;
            dropdown.style.display = 'block';
            return;
        }

        dropdown.innerHTML = data.users.map(u => {
            const username = esc(u.username);
            const avatar = u.avatar
                ? `<img src="${esc(u.avatar)}"
                        alt=""
                        class="search-avatar">`
                : `<div class="search-avatar-ph"
                        style="background:${esc(u.color || '#2a2a2a')}">
                        ${esc((u.username || '?').charAt(0).toUpperCase())}
                   </div>`;

            return `
                <div class="search-result-item"
                     data-username="${username}">

                    <a href="${esc(u.url)}" class="search-result-link">
                        ${avatar}

                        <div class="search-result-info">
                            <span class="search-title">${highlightMatch(u.nickname || u.username, q)}</span>
                            <span class="search-sub">@${username}</span>
                        </div>
                    </a>

                    <div class="search-result-right">
                        ${ACTIONS[u.state] || ''}
                    </div>
                </div>
            `;
        }).join('');

        dropdown.style.display = 'block';

        } catch (error) {
            if (error.name === 'AbortError') return;

            console.error('Ошибка поиска друзей:', error);

            if (sequence !== searchSequence) return;

            dropdown.innerHTML = `
                <div class="search-result-item search-empty">
                    Не удалось выполнить поиск
                </div>
            `;
            dropdown.style.display = 'block';
        }
    }

    dropdown.addEventListener('click', async e => {
        const btn = e.target.closest('[data-act="add"]');
        if (!btn) return;
        btn.disabled = true;
        const username = btn.closest('.search-result-item').dataset.username;

        const res = await post(URLS.request, {username});
        if (res.status === 'success') {
            btn.parentElement.innerHTML = ACTIONS.sent;
        } else {
            alert(res.message || 'Ошибка');
            btn.disabled = false;
        }
    });

    document.addEventListener('click', e => {
        if (!e.target.closest('.friends-search')) dropdown.style.display = 'none';
    });

    // ---------- Принять / отклонить / удалить / отменить ----------
    document.addEventListener('click', async e => {
        const btn = e.target.closest('[data-friend-action]');
        if (!btn) return;
        btn.disabled = true;

        const id = btn.dataset.id;
        const res = btn.dataset.friendAction === 'respond'
            ? await post(URLS.respond.replace('__ID__', id), {action: btn.dataset.value})
            : await post(URLS.remove.replace('__ID__', id));

        if (res.status === 'success') {
            location.reload();   // хэш #friends сохранится, вкладка останется открытой
        } else {
            alert(res.message || 'Ошибка');
            btn.disabled = false;
        }
    });
});
