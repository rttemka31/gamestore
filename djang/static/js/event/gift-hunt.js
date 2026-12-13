// Новогодний ивент «Охота за подарками»: ставит коробочку на страницу и открывает её по нажатию.
(() => {
    const box = document.querySelector('.gift-hunt-box');
    if (!box) return;

    // Место задаётся долями (data-x, data-y) от области между шапкой и подвалом:
    // так коробочка не попадает на шапку и подвал при любой длине страницы
    const place = () => {
        const header = document.querySelector('.navbar');
        const footer = document.querySelector('footer');
        const top = header ? header.getBoundingClientRect().bottom + window.scrollY : 0;
        const bottom = (footer ? footer.getBoundingClientRect().top + window.scrollY : document.documentElement.scrollHeight) - box.offsetHeight - 16;
        const width = document.documentElement.clientWidth - box.offsetWidth - 16;
        box.style.top = `${Math.round(top + (bottom - top) * Number(box.dataset.y))}px`;
        box.style.left = `${Math.round(8 + width * Number(box.dataset.x))}px`;
    };

    const show = () => {
        box.hidden = false;
        place();
    };
    if (document.readyState === 'complete') show();
    else window.addEventListener('load', show);
    window.addEventListener('resize', place);

    box.addEventListener('click', async () => {
        if (box.dataset.login) {
            window.location.href = box.dataset.login;
            return;
        }
        box.disabled = true;
        const body = new URLSearchParams({token: box.dataset.token});
        const data = await window.gsPost(box.dataset.url, body);
        if (data.status !== 'success') {
            box.disabled = false;
            window.gsToast(data.message || 'Не удалось открыть подарок');
            return;
        }

        document.querySelectorAll('[data-gift-count]').forEach(el => { el.textContent = data.found; });
        window.gsToast(`Подарок найден! ${data.found} из ${data.total}`, 'success');
        if (data.reward) window.gsToast(`Новая награда: ${data.reward}`, 'success');

        box.classList.add('is-opened');
        box.addEventListener('animationend', () => box.remove(), {once: true});
        // Если анимации выключены, animationend не придёт
        setTimeout(() => box.remove(), 1200);
    });
})();
