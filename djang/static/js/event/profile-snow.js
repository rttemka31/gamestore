// Снегопад над баннером профиля — награда «Охоты за подарками» за 20 подарков.
// Нарочно не похож на снег новогодней темы (там белые точки по всей странице): здесь ледяные кристаллы
// с шестью лучами в цвете зимней рамки, три слоя глубины, порывы ветра, блики на гранях,
// а снежинки разлетаются от курсора. Тают, не долетев до края баннера.
// Идёт независимо от новогодней темы; не идёт, если пользователь просил меньше движения.
// Кнопка со снежинкой в углу баннера выключает снег у того, кто смотрит профиль, — на всех профилях
// и запоминается в браузере. Владелец награды может убрать снег у всех в «Моих наградах» на странице ивента.
(() => {
    const canvas = document.querySelector('[data-profile-snow]');
    if (!canvas) return;
    const reduced = document.documentElement.dataset.motion === 'reduced'
        || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduced) {
        canvas.remove();
        return;
    }
    const OFF_KEY = 'gs-profile-snow-off';
    let enabled = true;
    try { enabled = localStorage.getItem(OFF_KEY) !== '1'; } catch (e) { /* хранилище закрыто — снег идёт */ }

    const ctx = canvas.getContext('2d');
    const card = canvas.parentElement;
    // Цвет льда — токен --winter-frame из style.css: снег в тон рамке и фону карточки
    const ice = getComputedStyle(canvas).getPropertyValue('--winter-frame').trim() || '#fff';
    let width = 0, height = 0, ratio = 1, flakes = [], last = 0, time = 0, frame = 0, onScreen = true;

    // ===== Картинки снежинок: рисуются один раз, потом только копируются с поворотом =====
    const SPRITE = 64;
    const sprite = draw => {
        const c = document.createElement('canvas');
        c.width = c.height = SPRITE;
        const g = c.getContext('2d');
        g.translate(SPRITE / 2, SPRITE / 2);
        draw(g);
        return c;
    };

    // Кристалл: шесть лучей, на каждом — веточки под 60° (at — где на луче, len — длина, в долях луча)
    const ARM = 24;
    const crystal = (branches, plate) => sprite(g => {
        g.strokeStyle = ice;
        g.lineWidth = 3.4;
        g.lineCap = 'round';
        g.shadowColor = ice;
        g.shadowBlur = 5;
        g.beginPath();
        for (let k = 0; k < 6; k++) {
            const a = k * Math.PI / 3;
            const ux = Math.sin(a), uy = -Math.cos(a);
            g.moveTo(0, 0);
            g.lineTo(ux * ARM, uy * ARM);
            for (const [at, len] of branches) {
                for (const side of [-1, 1]) {
                    const b = a + side * Math.PI / 3;
                    g.moveTo(ux * at * ARM, uy * at * ARM);
                    g.lineTo(ux * at * ARM + Math.sin(b) * len * ARM, uy * at * ARM - Math.cos(b) * len * ARM);
                }
            }
            if (plate) {  // шестиугольная пластинка в центре
                const b = a + Math.PI / 3;
                g.moveTo(ux * plate * ARM, uy * plate * ARM);
                g.lineTo(Math.sin(b) * plate * ARM, -Math.cos(b) * plate * ARM);
            }
        }
        g.stroke();
    });
    const crystals = [
        crystal([[0.45, 0.38], [0.72, 0.24]]),
        crystal([[0.6, 0.3]], 0.3),
        crystal([[0.35, 0.2], [0.6, 0.28], [0.85, 0.16]]),
    ];
    // Дальние снежинки — размытые пятнышки, как не в фокусе
    const bokeh = sprite(g => {
        const r = SPRITE / 2;
        const grad = g.createRadialGradient(0, 0, 0, 0, 0, r);
        grad.addColorStop(0, ice);
        grad.addColorStop(0.35, ice);
        grad.addColorStop(1, 'transparent');
        g.fillStyle = grad;
        g.fillRect(-r, -r, SPRITE, SPRITE);
    });
    // Блик: четырёхлучевая искра, вспыхивает, когда грань кристалла «ловит свет»
    const glint = sprite(g => {
        g.fillStyle = ice;
        g.shadowColor = ice;
        g.shadowBlur = 8;
        for (const a of [0, Math.PI / 2]) {
            g.save();
            g.rotate(a);
            g.beginPath();
            g.moveTo(0, -26);
            g.quadraticCurveTo(2, 0, 0, 26);
            g.quadraticCurveTo(-2, 0, 0, -26);
            g.fill();
            g.restore();
        }
    });

    // ===== Слои глубины: дальние мелкие и медленные, ближние крупные, быстрые, сильнее слушаются ветра =====
    const LAYERS = [
        { share: 0.45, size: [2.8, 5], speed: [8, 13], alpha: [0.3, 0.5], spin: 0, wind: 0.35 },
        { share: 0.38, size: [6.7, 10], speed: [15, 22], alpha: [0.55, 0.8], spin: 0.5, wind: 0.7 },
        { share: 0.17, size: [12.3, 18], speed: [24, 34], alpha: [0.8, 1], spin: 0.8, wind: 1 },
    ];
    const between = ([a, b]) => a + Math.random() * (b - a);
    const pickLayer = () => {
        let roll = Math.random();
        for (const layer of LAYERS) {
            roll -= layer.share;
            if (roll < 0) return layer;
        }
        return LAYERS[0];
    };

    // Снежинка тает на своей высоте: начинает бледнеть где-то в нижней половине баннера и плавно исчезает,
    // а не обрывается у его края. Сверху она так же плавно проявляется
    const FADE_IN = 24;  // px: за столько пикселей падения снежинка проявляется
    const makeFlake = anywhere => {
        const layer = pickLayer();
        const size = between(layer.size);
        const meltAt = height * (0.35 + Math.random() * 0.4);
        return {
            layer,
            size,
            image: layer.spin ? crystals[Math.floor(Math.random() * crystals.length)] : bokeh,
            x: Math.random() * width,
            y: anywhere ? Math.random() * (meltAt + height * 0.3) : -size,
            speed: between(layer.speed),
            alpha: between(layer.alpha),
            angle: Math.random() * Math.PI * 2,
            spin: (Math.random() * 2 - 1) * layer.spin,
            sway: 5 + Math.random() * 10,
            phase: Math.random() * Math.PI * 2,
            vx: 0,  // толчок от курсора, со временем затухает
            vy: 0,
            twirl: 0,  // и раскрутка от него же
            meltAt,
            // успевает растаять до нижнего края баннера, где холст обрезается
            meltLength: Math.min(height * (0.2 + Math.random() * 0.15), height - meltAt),
        };
    };

    const visibility = f => {
        const fadeIn = Math.min(1, Math.max(0, (f.y + f.size) / FADE_IN));
        const melt = 1 - Math.max(0, (f.y - f.meltAt) / f.meltLength);
        return Math.max(0, Math.min(fadeIn, melt)) ** 1.5;  // степень — тает мягче в начале и быстрее в конце
    };

    // Ветер: медленно меняется, а иногда налетает порыв (высокая степень синуса — редкие короткие всплески)
    const windAt = t => 7 * Math.sin(t * 0.23) + 4 * Math.sin(t * 0.61 + 1.3)
        + 26 * Math.sin(t * 0.11) ** 9;

    // ===== Курсор: снежинки рядом с ним разлетаются и закручиваются =====
    const REACH = 80;   // px: радиус, в котором курсор «дует»
    const PUSH = 900;   // px/с²: сила толчка у самого курсора
    const pointer = { x: 0, y: 0, active: false };
    card.addEventListener('pointermove', event => {
        const box = canvas.getBoundingClientRect();
        pointer.x = event.clientX - box.left;
        pointer.y = event.clientY - box.top;
        pointer.active = pointer.y < height + REACH / 2;
    });
    card.addEventListener('pointerleave', () => { pointer.active = false; });

    const resize = () => {
        ratio = Math.min(window.devicePixelRatio || 1, 2);
        width = canvas.clientWidth;
        height = canvas.clientHeight;
        canvas.width = Math.round(width * ratio);
        canvas.height = Math.round(height * ratio);
        const count = Math.round(width * height / 2600);
        while (flakes.length < count) flakes.push(makeFlake(true));
        flakes.length = count;
    };

    const tick = now => {
        const dt = Math.min((now - last) / 1000 || 0, 0.05);
        last = now;
        time += dt;
        const wind = windAt(time);
        const damp = Math.exp(-2.5 * dt);

        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        ctx.clearRect(0, 0, width, height);
        for (const f of flakes) {
            if (pointer.active) {
                const dx = f.x - pointer.x, dy = f.y - pointer.y;
                const dist = Math.hypot(dx, dy);
                if (dist < REACH && dist > 0.5) {
                    const force = (1 - dist / REACH) * PUSH * f.layer.wind * dt;
                    f.vx += dx / dist * force;
                    f.vy += dy / dist * force * 0.6;  // вверх-вниз толкаем слабее: снег всё-таки падает
                    f.twirl += (dx > 0 ? 1 : -1) * force * 0.02;
                }
            }
            f.vx *= damp;
            f.vy *= damp;
            f.twirl *= damp;
            f.x += (wind * f.layer.wind + f.vx) * dt;
            f.y += (f.speed + f.vy) * dt;
            f.angle += (f.spin + f.twirl) * dt;
            f.phase += dt * 0.9;
            // Ветром унесло за край — появляется с другой стороны
            if (f.x < -20) f.x += width + 40;
            else if (f.x > width + 20) f.x -= width + 40;

            if (f.y > f.meltAt + f.meltLength) {
                Object.assign(f, makeFlake(false));
                continue;
            }
            const seen = visibility(f);
            if (seen <= 0) continue;

            const x = f.x + Math.sin(f.phase) * f.sway;
            const size = f.size * (0.6 + 0.4 * seen);  // тающая снежинка ещё и уменьшается
            const cos = Math.cos(f.angle) * ratio, sin = Math.sin(f.angle) * ratio;
            ctx.setTransform(cos, sin, -sin, cos, x * ratio, f.y * ratio);
            ctx.globalAlpha = f.alpha * seen;
            ctx.drawImage(f.image, -size / 2, -size / 2, size, size);

            // Блик на крупных кристаллах: короткая вспышка, когда грань повернулась «к свету»
            if (f.layer === LAYERS[2]) {
                const shine = Math.max(0, Math.sin(f.angle * 3 + time * 0.8 + f.phase)) ** 14;
                if (shine > 0.03) {
                    ctx.globalCompositeOperation = 'lighter';
                    ctx.globalAlpha = shine * seen;
                    ctx.setTransform(ratio, 0, 0, ratio, x * ratio, f.y * ratio);
                    ctx.drawImage(glint, -size * 0.75, -size * 0.75, size * 1.5, size * 1.5);
                    ctx.globalCompositeOperation = 'source-over';
                }
            }
        }
        ctx.globalAlpha = 1;
        frame = requestAnimationFrame(tick);
    };

    // Рисуем, только пока снег включён, баннер виден и вкладка открыта
    const update = () => {
        const run = enabled && onScreen && !document.hidden;
        if (run && !frame) {
            last = performance.now();
            frame = requestAnimationFrame(tick);
        } else if (!run && frame) {
            cancelAnimationFrame(frame);
            frame = 0;
        }
    };

    // Выключенный снег сначала плавно гаснет (opacity в profile.css), и только потом перестаёт рисоваться
    const toggle = document.querySelector('[data-profile-snow-toggle]');
    const setEnabled = on => {
        enabled = on;
        canvas.classList.toggle('is-off', !on);
        if (toggle) {
            toggle.setAttribute('aria-pressed', String(on));
            toggle.title = on ? 'Выключить снег' : 'Включить снег';
        }
        if (on) update();
    };
    canvas.addEventListener('transitionend', update);
    if (toggle) {
        toggle.hidden = false;
        toggle.addEventListener('click', () => {
            setEnabled(!enabled);
            try {
                if (enabled) localStorage.removeItem(OFF_KEY);
                else localStorage.setItem(OFF_KEY, '1');
            } catch (e) { /* не запомнится — выключено до перезагрузки страницы */ }
        });
    }
    setEnabled(enabled);

    resize();
    window.addEventListener('resize', resize);
    document.addEventListener('visibilitychange', update);
    if ('IntersectionObserver' in window) {
        new IntersectionObserver(([entry]) => {
            onScreen = entry.isIntersecting;
            update();
        }).observe(canvas);
    }
    update();
})();
