// Окно «Вам подарили игру» (_gift_popup.html): показ, распаковка обёрток и отметка «просмотрено».

(() => {
    const popup = document.getElementById('giftPopup');
    if (!popup || !popup.showModal) return;
    let sent = false;
    // Подарок отмечается просмотренным, когда окно закрыли любым способом или перешли в библиотеку
    const markSeen = () => {
        if (sent) return;
        sent = true;
        const body = new FormData();
        popup.querySelectorAll('[data-gift-id]').forEach(item => body.append('ids', item.dataset.giftId));
        fetch(popup.dataset.seenUrl, {
            method: 'POST', body, keepalive: true,
            headers: {'X-CSRFToken': document.querySelector('meta[name="csrf-token"]').content},
        });
    };
    popup.addEventListener('close', markSeen);
    popup.querySelectorAll('a').forEach(link => link.addEventListener('click', markSeen));
    popup.querySelector('[data-gift-popup-close]').addEventListener('click', () => popup.close());
    popup.addEventListener('click', e => { if (e.target === popup) popup.close(); });
    popup.showModal();
    popup.focus();  // иначе фокус встаёт на ник дарителя и вокруг него рисуется рамка
    // Подарок открывает сам получатель — нажатием на обёртку. При «Уменьшить анимацию» обёртки
    // не видно (style.css), поэтому подарки сразу считаются открытыми: видно и название игры
    const reduced = document.documentElement.dataset.motion === 'reduced'
        || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    popup.querySelectorAll('.gift-unwrap').forEach(wrap => {
        const open = () => wrap.classList.add('is-unwrapped');
        if (reduced) open();
        else wrap.addEventListener('click', open, {once: true});
    });
})();
