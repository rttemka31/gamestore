// Снегопад над баннером профиля — награда «Охоты за подарками» за 20 подарков.
// Идёт независимо от новогодней темы; не идёт, если пользователь просил меньше движения.
(() => {
    const canvas = document.querySelector('[data-profile-snow]');
    if (!canvas) return;
    const reduced = document.documentElement.dataset.motion === 'reduced'
        || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) {
        canvas.remove();
        return;
    }

    const ctx = canvas.getContext('2d');
    let width = 0, height = 0, flakes = [], last = 0;

    // Снежинка тает на своей высоте: начинает бледнеть где-то в нижней половине баннера и плавно исчезает,
    // а не обрывается у его края. Сверху она так же плавно проявляется
    const FADE_IN = 24;  // px: за столько пикселей падения снежинка проявляется
    const makeFlake = anywhere => {
        const r = 0.8 + Math.random() * 1.8;
        const meltAt = height * (0.35 + Math.random() * 0.4);
        return {
            x: Math.random() * width,
            y: anywhere ? Math.random() * (meltAt + height * 0.3) : -4,
            r,
            speed: 14 + r * 12,
            sway: 8 + Math.random() * 14,
            phase: Math.random() * Math.PI * 2,
            alpha: 0.45 + Math.random() * 0.45,
            meltAt,
            // успевает растаять до нижнего края баннера, где холст обрезается
            meltLength: Math.min(height * (0.2 + Math.random() * 0.15), height - meltAt),
        };
    };

    const visibility = f => {
        const fadeIn = Math.min(1, Math.max(0, (f.y + 4) / FADE_IN));
        const melt = 1 - Math.max(0, (f.y - f.meltAt) / f.meltLength);
        return Math.max(0, Math.min(fadeIn, melt)) ** 1.5;  // степень — тает мягче в начале и быстрее в конце
    };

    const resize = () => {
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        width = canvas.clientWidth;
        height = canvas.clientHeight;
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        const count = Math.round(width * height / 2500);
        while (flakes.length < count) flakes.push(makeFlake(true));
        flakes.length = count;
    };

    const tick = time => {
        const dt = Math.min((time - last) / 1000 || 0, 0.05);
        last = time;
        ctx.clearRect(0, 0, width, height);
        ctx.fillStyle = '#fff';
        for (const f of flakes) {
            f.y += f.speed * dt;
            f.phase += dt;
            const seen = visibility(f);
            if (f.y > f.meltAt + f.meltLength || f.y > height + 4) {
                Object.assign(f, makeFlake(false));
                continue;
            }
            if (seen <= 0) continue;
            ctx.globalAlpha = f.alpha * seen;
            ctx.beginPath();
            // Тающая снежинка ещё и чуть уменьшается
            ctx.arc(f.x + Math.sin(f.phase) * f.sway, f.y, f.r * (0.6 + 0.4 * seen), 0, Math.PI * 2);
            ctx.fill();
        }
        if (!document.hidden) requestAnimationFrame(tick);
    };

    resize();
    window.addEventListener('resize', resize);
    document.addEventListener('visibilitychange', () => {
        if (!document.hidden) requestAnimationFrame(t => { last = t; tick(t); });
    });
    requestAnimationFrame(tick);
})();
