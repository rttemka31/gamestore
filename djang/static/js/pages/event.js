// Страница ивента «Охота за подарками» (store/event.html): распаковка наград.

// Распаковка награды: обёртка улетает, под ней — сама награда. Без JS форма просто отправится.
// Открыть можно и нажатием на обёртку, и кнопкой «Открыть подарок» под ней (она привязана к форме через form=…)
document.querySelectorAll('[data-reward] .gh-wrap').forEach(form => form.addEventListener('submit', async e => {
    e.preventDefault();
    const card = form.closest('[data-reward]');
    const buttons = [...form.elements].filter(el => el.type === 'submit');
    if (buttons.some(b => b.disabled)) return;
    buttons.forEach(b => { b.disabled = true; });
    const data = await window.gsPost(form.action, new FormData(form));
    if (data.status !== 'success') {
        buttons.forEach(b => { b.disabled = false; });
        window.gsToast(data.message || 'Не удалось открыть подарок');
        return;
    }
    card.classList.add('is-opening');
    const done = () => {
        if (!form.isConnected) return;
        form.remove();
        card.classList.remove('is-opening');
        card.classList.replace('is-ready', 'is-opened');
        card.querySelector('.gh-info-ready').hidden = true;
        card.querySelector('.gh-info-opened').hidden = false;
    };
    // animationend всплывает и от банта — ждём именно обёртку
    form.addEventListener('animationend', e => e.target === form && done());
    setTimeout(done, 900); // если анимации выключены, animationend не придёт
}));
