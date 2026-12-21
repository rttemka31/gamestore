// Админка, импорт из Steam: скачивание картинок занимает несколько секунд — кнопка показывает,
// что идёт работа, и не даёт отправить форму второй раз
document.querySelector('[data-steam-import]')?.addEventListener('submit', e => {
    const button = e.target.querySelector('[data-loading-text]');
    if (!button) return;
    button.value = button.dataset.loadingText;
    button.disabled = true;
});
