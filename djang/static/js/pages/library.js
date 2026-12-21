// Библиотека (store/library.html): список игр слева, карточка выбранной игры, запуск и остановка,
// время в игре, метка «Новое», экран запуска, избранное.

document.addEventListener('DOMContentLoaded', () => {
    const detailView = document.getElementById('gameDetailView');
    if (!detailView) return;

    const sidebarItems = document.querySelectorAll('.sidebar-item');
    const detailCover = document.getElementById('detailCover');
    const detailTitle = document.getElementById('detailTitle');
    const detailBody = document.getElementById('detailBody');
    const detailIcon = document.getElementById('detailIcon');
    const deleteGameForm = document.getElementById('deleteGameForm');
    const settingsBtn = document.getElementById('settingsBtn');
    const dropdownMenu = document.getElementById('dropdownMenu');
    const lastPlayedText = document.querySelector('.last-played-text');

    const playBtn = document.getElementById('playBtn');
    const runningStatus = document.getElementById('runningStatus');
    const runningTimer = document.getElementById('runningTimer');
    const stopBtn = document.getElementById('stopBtn');

    const overlay = document.getElementById('launchOverlay');
    const launchBackdrop = document.getElementById('launchBackdrop');
    const launchIcon = document.getElementById('launchIcon');
    const launchTitle = document.getElementById('launchTitle');
    const launchStep = document.getElementById('launchStep');
    const launchBar = document.getElementById('launchBar');
    const launchNote = document.getElementById('launchNote');
    const launchCancel = document.getElementById('launchCancel');

    const LAUNCH_STEPS = [[0, 'Подготовка…'], [35, 'Проверка файлов…'], [70, 'Запуск игры…']];
    const LAUNCH_DURATION = 2400;

    // Запущенная игра: время сеанса считаем от момента, присланного сервером
    let running = detailView.dataset.runningGame
        ? {gameId: detailView.dataset.runningGame, startedAt: Date.now() - Number(detailView.dataset.runningSeconds) * 1000}
        : null;
    let currentItem = null;
    let timerId = null;
    let launchTimer = null;

    const itemById = id => document.querySelector(`.sidebar-item[data-game-id="${id}"]`);
    const titleOf = id => itemById(id)?.dataset.title || '';

    function formatClock(ms) {
        const total = Math.max(0, Math.floor(ms / 1000));
        const pad = n => String(n).padStart(2, '0');
        return `${Math.floor(total / 3600)}:${pad(Math.floor(total / 60) % 60)}:${pad(total % 60)}`;
    }

    // Время в игре меняется и на открытой панели, и в её шаблоне, чтобы не сброситься при переключении игр
    function setPlaytime(gameId, text) {
        const template = document.getElementById(`game-panel-${gameId}`);
        template?.content.querySelector('[data-playtime]')?.replaceChildren(text);
        if (currentItem?.dataset.gameId === String(gameId)) {
            detailBody.querySelector('[data-playtime]')?.replaceChildren(text);
        }
    }

    function renderActionState() {
        const gameId = currentItem?.dataset.gameId;
        const isRunning = Boolean(running && running.gameId === gameId);

        playBtn.hidden = isRunning;
        runningStatus.hidden = !isRunning;
        stopBtn.hidden = !isRunning;
        sidebarItems.forEach(item => item.classList.toggle('is-running', Boolean(running && item.dataset.gameId === running.gameId)));

        clearInterval(timerId);
        if (isRunning) {
            const tick = () => { runningTimer.textContent = formatClock(Date.now() - running.startedAt); };
            tick();
            timerId = setInterval(tick, 1000);
        }
    }

    function loadGameData(item) {
        if (!item) return;
        currentItem = item;

        sidebarItems.forEach(el => el.classList.remove('active'));
        item.classList.add('active');

        const gameId = item.dataset.gameId;
        detailTitle.textContent = item.dataset.title;
        detailCover.src = item.dataset.cover || '';
        detailIcon.src = item.dataset.icon || '';
        detailIcon.style.display = item.dataset.icon ? 'block' : 'none';

        const panel = document.getElementById(`game-panel-${gameId}`);
        if (panel) detailBody.innerHTML = panel.innerHTML;
        if (deleteGameForm) deleteGameForm.action = item.dataset.removeUrl;

        const favToggleBtn = document.getElementById('favToggleBtn');
        if (favToggleBtn) {
            favToggleBtn.dataset.favToggle = gameId;
            window.gsSyncFavorites();
        }

        lastPlayedText.textContent = item.dataset.lastPlayed || 'Ещё не запускалась';
        renderActionState();
        markSeen(item);
    }

    // Новую игру открыли — снимаем метку «Новое» и обновляем счётчик у «Библиотеки» в шапке
    async function markSeen(item) {
        if (!item.hasAttribute('data-new')) return;
        item.removeAttribute('data-new');
        item.querySelector('.sidebar-new')?.remove();
        try {
            const data = await window.gsPost(item.dataset.seenUrl);
            if (data.status !== 'success') return;
            document.querySelectorAll('[data-library-badge]').forEach(badge => {
                badge.textContent = data.new_count;
                badge.title = `Новых игр: ${data.new_count}`;
                badge.hidden = !data.new_count;
            });
            document.querySelectorAll('[data-library-badge-dot]').forEach(dot => { dot.hidden = !data.new_count; });
        } catch (error) {
            console.error('Не удалось отметить игру просмотренной:', error);
        }
    }

    // --- Экран запуска ---
    function closeOverlay() {
        clearInterval(launchTimer);
        launchTimer = null;
        overlay.hidden = true;
        document.body.classList.remove('launch-open');
        playBtn.focus();
    }

    function openOverlay(item) {
        const other = running && running.gameId !== item.dataset.gameId ? titleOf(running.gameId) : '';

        launchBackdrop.style.backgroundImage = item.dataset.cover ? `url("${item.dataset.cover}")` : '';
        launchIcon.src = item.dataset.icon || '';
        launchTitle.textContent = item.dataset.title;
        launchNote.hidden = !other;
        launchNote.textContent = other ? `${other} будет закрыта, время в ней сохранится.` : '';
        launchCancel.hidden = false;
        launchBar.style.width = '0%';
        launchStep.textContent = LAUNCH_STEPS[0][1];

        overlay.hidden = false;
        document.body.classList.add('launch-open');
        launchCancel.focus();

        const startedAt = Date.now();
        launchTimer = setInterval(() => {
            const percent = Math.min(100, (Date.now() - startedAt) / LAUNCH_DURATION * 100);
            launchBar.style.width = `${percent}%`;
            launchStep.textContent = LAUNCH_STEPS.filter(([from]) => percent >= from).pop()[1];
            if (percent >= 100) {
                clearInterval(launchTimer);
                launchTimer = null;
                finishLaunch(item);
            }
        }, 60);
    }

    async function finishLaunch(item) {
        launchCancel.hidden = true;
        let data;
        try {
            data = await window.gsPost(item.dataset.launchUrl);
        } catch (error) {
            data = {status: 'error'};
        }
        if (data.status === 'login_required') return;
        if (data.status !== 'success') {
            closeOverlay();
            window.gsToast('Не удалось запустить игру');
            return;
        }

        (data.closed || []).forEach(game => setPlaytime(game.game_id, game.playtime_display));
        running = {gameId: item.dataset.gameId, startedAt: Date.now() - data.session_seconds * 1000};
        item.dataset.lastPlayed = data.last_played_display;
        if (currentItem === item) lastPlayedText.textContent = data.last_played_display;

        launchStep.textContent = 'Приятной игры!';
        renderActionState();
        setTimeout(closeOverlay, 700);
    }

    playBtn.addEventListener('click', e => {
        e.preventDefault();
        if (currentItem && overlay.hidden) openOverlay(currentItem);
    });

    launchCancel.addEventListener('click', closeOverlay);
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && !overlay.hidden && launchTimer) closeOverlay();
    });

    stopBtn.addEventListener('click', async () => {
        if (!running) return;
        const item = itemById(running.gameId);
        stopBtn.disabled = true;
        try {
            const data = await window.gsPost(item.dataset.stopUrl);
            if (data.status === 'success') {
                running = null;
                setPlaytime(data.game_id, data.playtime_display);
                renderActionState();
                window.gsToast(`Сеанс: ${data.session_display}. Всего в игре: ${data.playtime_display}`, 'success');
            } else if (data.status !== 'login_required') {
                window.gsToast('Не удалось закрыть игру');
            }
        } catch (error) {
            window.gsToast('Не удалось закрыть игру');
        } finally {
            stopBtn.disabled = false;
        }
    });

    sidebarItems.forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            loadGameData(item);
        });
    });

    // Клик по игре в избранном открывает её так же, как в общем списке
    document.addEventListener('click', (e) => {
        const row = e.target.closest('.fav-row');
        if (!row || e.target.closest('[data-fav-toggle]')) return;
        loadGameData(itemById(row.dataset.favId));
    });

    if (settingsBtn && dropdownMenu) {
        settingsBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            dropdownMenu.classList.toggle('show');
        });

        document.addEventListener('click', () => {
            dropdownMenu.classList.remove('show');
        });
    }

    loadGameData(document.querySelector('.sidebar-item.active') || sidebarItems[0]);
});
