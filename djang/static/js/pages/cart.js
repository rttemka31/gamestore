// Корзина (store/cart.html): прокрутка остаётся на месте после удаления игры.

// 1. Отключаем стандартное восстановление скролла браузером
if ('scrollRestoration' in history) {
    history.scrollRestoration = 'manual';
}

// 2. Функция сохранения скролла (проверяем и window, и возможный контейнер)
function saveScroll() {
    const scrollY = window.scrollY || document.documentElement.scrollTop;
    sessionStorage.setItem('scrollPosition', scrollY);
}

// 3. Вешаем событие на ВСЕ кнопки в корзине (удалить, добавить, перейти)
document.addEventListener('click', (e) => {
    const target = e.target.closest('.buy-button, .btn-add-rec, .btn-buy, .remove-btn');
    if (target) {
        saveScroll();
    }
});

// 4. Восстанавливаем позицию после полной загрузки (включая картинки)
window.addEventListener('load', () => {
    const savedPosition = sessionStorage.getItem('scrollPosition');
    if (savedPosition !== null) {
        window.scrollTo({
            top: parseInt(savedPosition, 10),
            behavior: 'instant'
        });
        sessionStorage.removeItem('scrollPosition');
    }
});
