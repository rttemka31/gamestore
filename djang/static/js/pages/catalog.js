// Каталог (store/catalog.html): фильтры жанров и сортировка.

document.addEventListener('DOMContentLoaded', () => {
    // «Ещё N жанров» / «Свернуть»: список не растягивает боковую панель на несколько экранов
    const genreGroup = document.getElementById('genreFilters');
    const genreMore = document.getElementById('genreMore');
    const extra = genreGroup ? genreGroup.querySelectorAll('.filter-option-extra').length : 0;
    if (genreMore && extra) {
        const render = () => {
            const open = genreGroup.classList.contains('show-all');
            genreMore.textContent = open ? 'Свернуть ▴' : `Ещё ${extra} ▾`;
            genreMore.setAttribute('aria-expanded', open);
        };
        genreMore.hidden = false;
        genreMore.addEventListener('click', () => {
            genreGroup.classList.toggle('show-all');
            render();
        });
        render();
    }

    const form = document.getElementById('catalogForm');
    const sidebar = document.getElementById('catalogSidebar');

    const desktop = window.matchMedia('(min-width: 901px)');

    // Фильтры применяются сразу; поиск — по Enter
    form.addEventListener('change', e => {
        if (e.target.type !== 'search') form.submit();
    });

    // На телефоне панель свёрнута, пока фильтры не выбраны; на компьютере открыта всегда
    function syncSidebar() {
        sidebar.open = desktop.matches || Boolean(sidebar.dataset.hasFilters);
    }
    syncSidebar();
    desktop.addEventListener('change', syncSidebar);
});
