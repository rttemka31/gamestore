// Чужой профиль (users/user_profile.html): разделы, меню «Вы друзья ▾», отмена и отправка заявки в друзья.

const userProfileUrls = document.currentScript.dataset;

document.addEventListener('DOMContentLoaded', () => {
    const links = document.querySelectorAll(
        '.profile-sidebar .settings-nav-link[data-tab]'
    );

    const profileContent = document.getElementById('public-profile');
    const friendsContent = document.getElementById('public-friends');

    function switchSection(section) {
        const showFriends = section === 'friends' && friendsContent;
        profileContent.hidden = !!showFriends;
        if (friendsContent) friendsContent.hidden = !showFriends;
        links.forEach(link => link.classList.toggle('active', link.dataset.tab === section));
    }

    links.forEach(link => {
        link.addEventListener('click', event => {
            event.preventDefault();

            const section = link.dataset.tab;
            if (!section) return;

            history.replaceState(null, '', '#' + section);
            switchSection(section);
        });
    });

    switchSection(
        window.location.hash === '#friends' ? 'friends' : 'profile'
    );
});

// Меню «Вы друзья ▾»: удаление из друзей только после подтверждения
document.addEventListener('DOMContentLoaded', () => {
    const toggle = document.getElementById('friendMenuBtn');
    const menu = document.getElementById('friendMenu');
    const remove = document.getElementById('removeFriendBtn');
    if (!toggle || !menu) return;

    menu.querySelectorAll('form[data-confirm]').forEach(form => form.addEventListener('submit', e => {
        if (!confirm(form.dataset.confirm)) e.preventDefault();
    }));

    // Окно «Ник для друга»
    const nickDialog = document.getElementById('nicknameDialog');
    document.getElementById('nicknameOpen')?.addEventListener('click', () => {
        menu.hidden = true;
        nickDialog.showModal();
        nickDialog.querySelector('input[name="nickname"]').select();
    });
    nickDialog?.querySelector('[data-dialog-close]').addEventListener('click', () => nickDialog.close());
    nickDialog?.addEventListener('click', e => { if (e.target === nickDialog) nickDialog.close(); });

    const setOpen = open => {
        menu.hidden = !open;
        toggle.setAttribute('aria-expanded', open);
    };
    toggle.addEventListener('click', () => setOpen(menu.hidden));
    document.addEventListener('click', e => {
        if (!e.target.closest('.friend-menu')) setOpen(false);
    });
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape') setOpen(false);
    });

    remove?.addEventListener('click', async () => {
        if (!confirm(`Удалить ${remove.dataset.name} из друзей?`)) return;
        remove.disabled = true;
        try {
            const r = await fetch(remove.dataset.url, {
                method: 'POST',
                headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
            });
            const res = await r.json();
            if (res.status === 'success') {
                location.reload();
                return;
            }
            alert(res.message || 'Ошибка');
        } catch (e) {
            console.error(e);
            alert('Не удалось удалить из друзей');
        }
        remove.disabled = false;
    });
});

// «Отменить» у отправленной заявки
document.addEventListener('DOMContentLoaded', () => {
    const btn = document.getElementById('cancelRequestBtn');
    if (!btn) return;
    btn.addEventListener('click', async () => {
        btn.disabled = true;
        try {
            const r = await fetch(btn.dataset.url, {
                method: 'POST',
                headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
            });
            const res = await r.json();
            if (res.status === 'success') {
                location.reload();
                return;
            }
            alert(res.message || 'Ошибка');
        } catch (e) {
            console.error(e);
            alert('Не удалось отменить заявку');
        }
        btn.disabled = false;
    });
});

document.addEventListener('DOMContentLoaded', () => {
    const btn = document.getElementById('addFriendBtn');
    if (!btn) return;

    btn.addEventListener('click', async () => {
        btn.disabled = true;

        try {
            const r = await fetch(userProfileUrls.requestUrl, {
                method: 'POST',
                headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
                body: new URLSearchParams({username: btn.dataset.username}),
            });
            const res = await r.json();

            if (res.status === 'success') {
                location.reload();   // страница покажет актуальное состояние
            } else {
                alert(res.message || 'Ошибка');
                btn.disabled = false;
            }
        } catch (e) {
            console.error(e);
            alert('Не удалось отправить заявку');
            btn.disabled = false;
        }
    });
});
