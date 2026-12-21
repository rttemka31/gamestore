// Главная (store/index.html): обратный отсчёт до смены игры недели.

const nextRotation = document.currentScript.dataset.nextRotation;

const target = new Date(nextRotation).getTime();

function pad(n) {
    return String(n).padStart(2, '0');
}

function updateTimer() {
    const daysEl = document.getElementById('days');
    const hoursEl = document.getElementById('hours');
    const minutesEl = document.getElementById('minutes');

    if (!daysEl || !hoursEl || !minutesEl || isNaN(target)) {
        return;
    }

    const diff = target - Date.now();

    if (diff <= 0) {
        // Время вышло — перезагружаем страницу за новой игрой недели. Только один раз на
        // каждую смену: если часы компьютера спешат, сервер ещё отдаст старую игру,
        // и без этой проверки страница перезагружалась бы каждую секунду
        clearInterval(timerId);
        let reloaded = null;
        try { reloaded = sessionStorage.getItem('gs-featured-reload'); } catch (e) {}
        if (reloaded !== String(target)) {
            try { sessionStorage.setItem('gs-featured-reload', String(target)); } catch (e) {}
            setTimeout(() => location.reload(), 2000);
        }
        return;
    }

    daysEl.innerText = Math.floor(diff / 86400000);
    hoursEl.innerText = pad(Math.floor((diff % 86400000) / 3600000));
    minutesEl.innerText = pad(Math.floor((diff % 3600000) / 60000));
}

const timerId = setInterval(updateTimer, 1000);
updateTimer();

// Трейлер игры недели: если задержать курсор на карточке ~1.2 с, поверх обложки тихо
// запускается трейлер; курсор ушёл — видео гаснет и встаёт на паузу. Только там, где есть
// наведение мышью, и не при «Уменьшить анимацию»
const featured = document.querySelector('.featured');
const trailer = featured && featured.querySelector('.featured-trailer');
const canHover = window.matchMedia('(hover: hover)').matches;
const reduced = document.documentElement.dataset.motion === 'reduced';
if (trailer && canHover && !reduced) {
    let hoverTimer = null;
    featured.addEventListener('mouseenter', () => {
        hoverTimer = setTimeout(() => {
            if (!trailer.src) trailer.src = trailer.dataset.src;
            trailer.play()
                .then(() => trailer.classList.add('is-playing'))
                .catch(() => {});
        }, 1200);
    });
    featured.addEventListener('mouseleave', () => {
        clearTimeout(hoverTimer);
        trailer.classList.remove('is-playing');
        trailer.pause();
    });
}
