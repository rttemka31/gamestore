// Страница игры (store/game_detail.html): окно «Подарить другу», плеер трейлера, просмотр картинок
// на весь экран и размытие неприятного контента.

// Окно «Подарить другу»: закрывается кнопкой, клавишей Esc и нажатием мимо окна
(() => {
    const dialog = document.getElementById('giftDialog');
    const open = document.getElementById('giftOpen');
    if (!dialog || !open) return;
    open.addEventListener('click', () => dialog.showModal());
    dialog.querySelectorAll('[data-gift-close]').forEach(btn => btn.addEventListener('click', () => dialog.close()));
    dialog.addEventListener('click', e => { if (e.target === dialog) dialog.close(); });

    // «Вручить позже» показывает поле даты; без галочки подарок приходит сразу
    const later = document.getElementById('giftLater');
    const deliverAt = document.getElementById('giftDeliverAt');
    if (later && deliverAt) {
        later.addEventListener('change', () => {
            deliverAt.hidden = !later.checked;
            deliverAt.required = later.checked;
            if (later.checked) deliverAt.focus();
            else deliverAt.value = '';
        });
    }
})();

// Кнопки плеера показываем, когда видео подгрузило данные: иначе поверх нашего индикатора
// загрузки крутится ещё и встроенный спиннер браузера
(() => {
    const video = document.getElementById('mainVideo');
    if (!video) return;
    const showControls = () => { video.controls = true; };
    if (video.readyState >= 1) showControls();
    else {
        video.addEventListener('loadedmetadata', showControls, {once: true});
        // Ошибка загрузки приходит на <source>, а не на само видео
        video.querySelector('source')?.addEventListener('error', showControls, {once: true});
    }
})();

// Нажатие на большую картинку открывает её на весь экран; листать можно все картинки ленты
// Неприятный контент: кадр размыт, пока посетитель сам не нажмёт «Показать»;
// открытый один раз остаётся открытым (и в ленте миниатюр) до перезагрузки страницы
const mediaBox = document.querySelector('.main-image-box');
const sensitiveCover = document.getElementById('sensitiveCover');
const isHiddenMedia = el => Boolean(el && el.dataset.sensitive && !el.classList.contains('is-revealed'));

function applySensitive(element) {
    const hidden = isHiddenMedia(element);
    mediaBox.classList.toggle('is-sensitive', hidden);
    sensitiveCover.hidden = !hidden;
    if (hidden) document.getElementById('sensitiveKind').textContent = element.dataset.sensitive;
    return hidden;
}

document.getElementById('sensitiveShow').addEventListener('click', () => {
    const active = document.querySelector('.thumbnails-list .active');
    if (active) active.classList.add('is-revealed');
    applySensitive(active);
});

document.getElementById('currentImage')?.addEventListener('click', () => {
    const items = [...document.querySelectorAll('.thumbnails-list [data-lightbox="game"]')]
        .filter(item => !isHiddenMedia(item));
    if (!items.length) return;
    const active = items.findIndex(item => item.classList.contains('active'));
    window.gsLightbox.open(items.map(item => item.dataset.original), Math.max(0, active));
});

// Лента миниатюр без полосы прокрутки: если кадры не влезают, у края, где есть ещё, лента гаснет и
// появляется стрелка (has-prev / has-next, стили — в game.css). Стрелка листает на ширину ленты без
// одного кадра, чтобы крайний не терялся из вида; выбранный кадр докручивается из-под гаснущего края
(() => {
    const scroller = document.querySelector('.thumbs-scroller');
    const list = scroller?.querySelector('.thumbnails-list');
    if (!list) return;
    const EDGE = 64;  // px: ширина гаснущего края, как --fade-prev / --fade-next
    const behavior = () => (document.documentElement.dataset.motion === 'reduced'
        || window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth');

    const update = () => {
        const max = list.scrollWidth - list.clientWidth;
        scroller.classList.toggle('has-prev', list.scrollLeft > 2);
        scroller.classList.toggle('has-next', list.scrollLeft < max - 2);
    };
    const page = direction => {
        const step = list.clientWidth - (list.firstElementChild?.offsetWidth || 0);
        list.scrollBy({left: direction * Math.max(step, 80), behavior: behavior()});
    };
    const reveal = thumb => {
        const box = list.getBoundingClientRect();
        const rect = thumb.getBoundingClientRect();
        let delta = 0;
        if (rect.left < box.left + EDGE) delta = rect.left - box.left - EDGE;
        else if (rect.right > box.right - EDGE) delta = rect.right - box.right + EDGE;
        if (delta) list.scrollBy({left: delta, behavior: behavior()});
    };

    scroller.querySelector('.thumbs-arrow.is-prev').addEventListener('click', () => page(-1));
    scroller.querySelector('.thumbs-arrow.is-next').addEventListener('click', () => page(1));
    list.addEventListener('click', e => {
        const thumb = e.target.closest('.thumb');
        if (thumb) reveal(thumb);
    });
    list.addEventListener('scroll', update, {passive: true});
    new ResizeObserver(update).observe(list);
    update();
})();

function showImage(src, element) {
    const video = document.getElementById('mainVideo');
    const img = document.getElementById('currentImage');

    if (video) {
        video.pause();
        // Opera оставляет свою кнопку «Видео в отдельном окне» на месте спрятанного видео,
        // и та уезжает влево. Новый, ещё не запущенный элемент вместо проигранного её убирает;
        // место, где остановились, запоминаем, чтобы трейлер продолжился с него
        const fresh = video.cloneNode(true);
        fresh.dataset.time = video.currentTime;
        fresh.style.display = 'none';
        video.replaceWith(fresh);
    }

    if (img) {
        img.src = src;
        img.style.display = 'block';
    }

    document.querySelectorAll('.thumb').forEach(thumb => thumb.classList.remove('active'));
    if (element) element.classList.add('active');
    applySensitive(element);
}

function showVideo(element) {
    const video = document.getElementById('mainVideo');
    const img = document.getElementById('currentImage');

    if (img) {
        img.style.display = 'none';
    }

    document.querySelectorAll('.thumb').forEach(thumb => thumb.classList.remove('active'));
    if (element) element.classList.add('active');
    // Неоткрытый неприятный трейлер не запускается: сначала «Показать»
    const hidden = applySensitive(element);

    if (video) {
        video.style.display = 'block';
        if (video.dataset.time) {
            // Время можно выставить только после загрузки сведений о видео
            const time = Number(video.dataset.time);
            delete video.dataset.time;
            if (video.readyState >= 1) video.currentTime = time;
            else video.addEventListener('loadedmetadata', () => { video.currentTime = time; }, {once: true});
        }
        if (!hidden) {
            video.play().catch(error => {
                console.log("Автовоспроизведение было предотвращено браузером:", error);
            });
        }
    }
}
