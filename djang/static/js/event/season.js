(function () {
    // Сезонные темы. У <html> ставится data-season="<имя>", а оформление лежит в css/event/<имя>.css.
    // В свой сезон тема включается сама, и её можно выключить тумблером в шапке; после сезона
    // она пропадает вместе с тумблером, а сохранённый выбор забывается, чтобы в следующем году
    // сезон начался заново. Посмотреть тему вне сезона — ?<имя>=1 в адресе (без сохранения).
    // Даты — [месяц (0 — январь), день] включительно; сезон может переходить через Новый год.
    var SEASONS = [
        {
            name: 'halloween', title: 'Хэллоуин-тема', from: [9, 15], to: [10, 14],
            icon: '<path fill="#ff7a1a" d="M12 7.2c-1.1-.6-2.5-.8-3.8-.5C5 7.4 3 10.2 3 13.6S5 19.9 8.2 20.6c1.4.3 2.7 0 3.8-.6 1.1.6 2.4.9 3.8.6C19 19.9 21 17 21 13.6s-2-6.2-5.2-6.9c-1.3-.3-2.7-.1-3.8.5Z"/><path fill="none" stroke="#b34700" stroke-width="1.2" stroke-linecap="round" d="M12 8v11.5M8.6 7.6c-1.6 1.6-2 9.4 0 12.4M15.4 7.6c1.6 1.6 2 9.4 0 12.4"/><path fill="#4caf50" d="M11.3 7.4c0-2 .6-3.5 2-4.5l1.1 1c-1.1.9-1.5 2-1.5 3.5Z"/>'
        },
        {
            name: 'newyear', title: 'Новогодняя тема', from: [11, 1], to: [0, 14],
            icon: '<path fill="none" stroke="#8fd3ff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M12 12V2.7M14.6 7.8 12 5.4 9.4 7.8M12 12 3.9 7.4M9.7 7.6l-3.4 1.1.8 3.5M12 12l-8.1 4.7M7.1 11.8l-.8 3.5 3.4 1.1M12 12v9.3M9.4 16.2l2.6 2.4 2.6-2.4M12 12l8.1 4.7M14.3 16.4l3.4-1.1-.8-3.5M12 12l8.1-4.7M16.9 12.2l.8-3.5-3.4-1.1"/>'
        }
    ];

    var root = document.documentElement;
    var d = new Date(), today = d.getMonth() * 100 + d.getDate();
    function inSeason(s) {
        var from = s.from[0] * 100 + s.from[1], to = s.to[0] * 100 + s.to[1];
        return from <= to ? today >= from && today <= to : today >= from || today <= to;
    }

    var params = null;
    try { params = new URLSearchParams(location.search); } catch (e) {}
    var current = null;   // сезон, который идёт сейчас: для него есть тумблер
    var shown = null;     // тема, которая показана
    SEASONS.forEach(function (s) {
        var key = 'gs-' + s.name;
        var q = params && params.get(s.name);
        try {
            if (!inSeason(s)) {
                localStorage.removeItem(key);
                if (q === '1') shown = s;  // предпросмотр вне сезона
                return;
            }
            if (q === '1') localStorage.setItem(key, 'on');
            else if (q === '0') localStorage.setItem(key, 'off');
            else if (q === 'auto') localStorage.removeItem(key);
        } catch (e) {}
        current = s;
    });

    function pref(s) {
        try { return localStorage.getItem('gs-' + s.name); } catch (e) { return null; }
    }
    if (!shown && current && pref(current) !== 'off') shown = current;

    function setIcon(name) {
        var l = document.getElementById('siteIcon');
        if (!l) return;
        var u = (name && l.dataset[name]) || l.dataset.default;
        if (u && l.getAttribute('href') !== u) l.setAttribute('href', u);
    }

    function apply(s) {
        if (s) root.setAttribute('data-season', s.name);
        else root.removeAttribute('data-season');
        setIcon(s && s.name);
    }
    apply(shown);

    function mount() {
        setIcon(root.getAttribute('data-season'));
        if (!current || document.getElementById('seasonToggle')) return;
        var host = document.querySelector('.nav-right') || document.querySelector('.navbar');
        if (!host) return;

        var btn = document.createElement('button');
        btn.id = 'seasonToggle';
        btn.type = 'button';
        btn.className = 'season-toggle';
        btn.dataset.season = current.name;
        btn.title = current.title;
        btn.setAttribute('aria-label', current.title);
        btn.innerHTML = '<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true">' + current.icon +
            '</svg><span class="season-switch" aria-hidden="true"></span>';

        function isOn() { return root.getAttribute('data-season') === current.name; }
        function sync() { btn.setAttribute('aria-pressed', isOn() ? 'true' : 'false'); }
        btn.addEventListener('click', function () {
            var on = !isOn();
            apply(on ? current : null);
            try { localStorage.setItem('gs-' + current.name, on ? 'on' : 'off'); } catch (e) {}
            sync();
            document.dispatchEvent(new CustomEvent('gs:season'));  // снегопад и т.п. включаются и выключаются сами
        });

        host.insertBefore(btn, host.firstChild);
        sync();
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
    else mount();
})();
