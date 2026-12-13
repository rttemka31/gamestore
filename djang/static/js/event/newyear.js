(function () {
    // Снегопад новогодней темы: прозрачный холст поверх страницы (под шапкой), нажатиям не мешает.
    // Идёт только пока включена тема (data-season="newyear"); замирает в фоновой вкладке;
    // не идёт, если пользователь просил меньше движения (настройка профиля или системы).
    var root = document.documentElement;
    var canvas = null, ctx = null, flakes = [], frame = 0, last = 0, width = 0, height = 0, ratio = 1;
    var motionQuery = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : null;

    function wanted() {
        return root.getAttribute('data-season') === 'newyear'
            && root.getAttribute('data-motion') !== 'reduced'
            && !(motionQuery && motionQuery.matches);
    }

    function makeFlake(anywhere) {
        var r = 0.8 + Math.random() * 2;
        return {
            x: Math.random() * width,
            y: anywhere ? Math.random() * height : -5,
            r: r,
            speed: 18 + r * 14 + Math.random() * 10,   // пикселей в секунду: крупные падают быстрее
            sway: 10 + Math.random() * 20,
            phase: Math.random() * Math.PI * 2,
            alpha: 0.25 + Math.random() * 0.45   // полупрозрачные: текст под снегом читается
        };
    }

    function resize() {
        ratio = Math.min(window.devicePixelRatio || 1, 2);
        width = window.innerWidth;
        height = window.innerHeight;
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        // На телефоне снежинок меньше: и экран меньше, и батарею бережём
        var count = Math.min(140, Math.round(width * height / (width < 768 ? 14000 : 9000)));
        while (flakes.length < count) flakes.push(makeFlake(true));
        flakes.length = count;
    }

    function tick(now) {
        var dt = Math.min((now - last) / 1000, 0.05);
        last = now;
        ctx.clearRect(0, 0, width, height);
        ctx.fillStyle = '#ffffff';
        for (var i = 0; i < flakes.length; i++) {
            var f = flakes[i];
            f.y += f.speed * dt;
            f.phase += dt * 0.8;
            var x = f.x + Math.sin(f.phase) * f.sway;
            if (f.y - f.r > height) {
                flakes[i] = makeFlake(false);
                continue;
            }
            ctx.globalAlpha = f.alpha;
            ctx.beginPath();
            ctx.arc(x, f.y, f.r, 0, Math.PI * 2);
            ctx.fill();
        }
        frame = requestAnimationFrame(tick);
    }

    function start() {
        if (frame || document.hidden) return;
        if (!canvas) {
            canvas = document.createElement('canvas');
            canvas.className = 'ny-snow';
            canvas.setAttribute('aria-hidden', 'true');
            ctx = canvas.getContext('2d');
            window.addEventListener('resize', function () { if (canvas.isConnected) resize(); });
        }
        if (!canvas.isConnected) document.body.appendChild(canvas);
        resize();
        last = performance.now();
        frame = requestAnimationFrame(tick);
    }

    function stop(remove) {
        if (frame) cancelAnimationFrame(frame);
        frame = 0;
        if (remove && canvas && canvas.isConnected) {
            canvas.remove();
            flakes = [];
        }
    }

    function update() {
        if (wanted()) start();
        else stop(true);
    }

    document.addEventListener('visibilitychange', function () {
        if (document.hidden) stop(false);
        else update();
    });
    document.addEventListener('gs:season', update);   // тумблер темы в шапке (season.js)
    if (motionQuery && motionQuery.addEventListener) motionQuery.addEventListener('change', update);

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', update);
    else update();
})();
