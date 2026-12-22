// Aida's two interwoven ribbons on the website, drawn as clear glass.
// Each strand is one even line on the same weave as ribbon.js, which still draws
// the thinking indicator in the app. Draw only light, leaving the host surface visible.
(() => {
  const canvas = document.querySelector('canvas[data-ribbon="hero"]');
  const ctx = canvas?.getContext("2d");
  if (!ctx) return;

  const tau = 2 * Math.PI;
  const {cos, sin, min, max, hypot} = Math;
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const interval = 1000 / 30;
  const turnSeconds = 45;     // one turn in the plane
  const tipSeconds = 23.75;   // one circle of the tip through depth
  const tip = .42;            // how far it tips, in radians
  const pace = 1.08;          // speed of the weave, sparks and signals
  const strands = 108, steps = 260;
  const levels = 22;          // brightness steps along a strand
  const camera = 2400;        // viewing distance, in the ribbon's own 1200-unit space
  const reach = 250;          // z at which light is fully near or fully far
  let seed = 832;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;

  const unit = (a, b, c) => { const l = hypot(a, b, c); return [a/l, b/l, c/l]; };
  const glint = unit(-.5, -.62, 1.6);   // halfway from viewer to lamp, high on the left
  const echo = unit(.55, .6, 1.3);      // a fainter reflection, low on the right

  // Gold and blue, each with two steps toward the light it reflects.
  const colors = [[253,168,79], [131,155,255]], bright = [[255,240,208], [222,240,255]];
  const tones = colors.map((color, k) => [0, .42, .8].map(m =>
    "rgb(" + color.map((v, j) => Math.round(v + (bright[k][j] - v)*m)) + ")"));

  // Reuse the light falloff rather than creating gradients on every frame.
  function spark(rgb) {
    const sprite = document.createElement("canvas");
    sprite.width = sprite.height = 80;
    const light = sprite.getContext("2d");
    const glow = light.createRadialGradient(40, 40, 0, 40, 40, 40);
    glow.addColorStop(0, "#fff");
    glow.addColorStop(.1, "rgba(" + rgb + ",.92)");
    glow.addColorStop(.24, "rgba(" + rgb + ",.32)");
    glow.addColorStop(1, "rgba(" + rgb + ",0)");
    light.fillStyle = glow;
    light.fillRect(0, 0, 80, 80);
    return sprite;
  }

  const lights = colors.map(spark);
  const dust = Array.from({length: 455}, () => {
    const a = random() * tau, radius = 530 * Math.sqrt(random());
    return {x: radius*cos(a), y: radius*sin(a), size: random()*2.5, a};
  });
  const paths = Array.from({length: strands}, (_, i) => {
    const color = i < strands / 2 ? 0 : 1, way = color ? -1 : 1;
    const opacity = .14 + .21*random(), start = random()*tau, speed = (.13 + random()*.19)*way;
    // A few strands carry a signal; the others hold a drifting spark.
    const signal = i % 12 === 5;
    return {phase: i*tau/strands, tones: tones[color], light: lights[color], opacity, start, way,
      signal, speed: signal ? .5*way : speed};
  });

  // The view for the current frame: turn in the plane, then tip through depth.
  let ct, st, cx, sx, cy, sy, bend;
  function rotate(a, b, c, out, at) {
    const x0 = a*ct - b*st, y0 = a*st + b*ct, z1 = y0*sx + c*cx;
    out[at] = x0*cy + z1*sy;
    out[at + 1] = y0*cx - c*sx;
    out[at + 2] = z1*cy - x0*sy;
  }

  // For a strand at weave angle w, every point of the curve is
  //   center + cos(w)*along + sin(w)*across,
  // so each frame works those out once per sample and shares them between strands.
  // The same pair, without the slide along the ribbon, gives the surface normal.
  const span = 16;
  const frameData = new Float32Array(steps * span);
  const spot = new Float32Array(span);
  function prepare(theta, out, at) {
    const a = cos(theta), b = sin(theta), c = cos(2*theta), d = sin(2*theta);
    const e = cos(3*theta), f = sin(3*theta);
    const ru = 85*e + bend*c, rv = bend*d - 85*f;                  // swing of the radius
    const lu = 85*f - bend*d + 57*a*b - 98*b*c;                    // lift toward the viewer:
    const lv = 85*e + bend*c + 57*a*a - 98*b*d;                    // zero at the ribbon's edges
    const nu = ru + 57*a*a - 98*b*d, nv = rv - 57*a*b + 98*b*c;    // swing across the ribbon
    rotate(330*a, 330*b, 0, out, at);
    rotate(ru*a + 57*a, ru*b - 98*d, lu, out, at + 3);
    rotate(rv*a - 57*b, rv*b + 98*c, lv, out, at + 6);
    const size = hypot(nu, nv) || 1;
    rotate(nu*a/size, nu*b/size, lu/size, out, at + 9);
    rotate(nv*a/size, nv*b/size, lv/size, out, at + 12);
    // Reflections fade where the ribbon pinches, too tight to hold one.
    out[at + 15] = max(0, min(1, (size - 55) / 70));
  }

  let x, y, near;
  function place(px, py, pz) {
    const lens = camera / (camera - pz);
    x = px*lens;
    y = py*lens;
    near = max(-1, min(1, pz/reach));
  }
  function point(m, at, u, v) {
    place(m[at] + u*m[at+3] + v*m[at+6], m[at+1] + u*m[at+4] + v*m[at+7],
      m[at+2] + u*m[at+5] + v*m[at+8]);
  }
  const gain = n => 1 + .64*n;

  // Glass is clear where it faces the viewer, bright at the rims, and carries slim
  // reflections. Returns a brightness level and a tone, packed as level*3 + tone.
  function glass(m, at, u, v) {
    const nx = u*m[at+9] + v*m[at+12], ny = u*m[at+10] + v*m[at+13], nz = u*m[at+11] + v*m[at+14];
    const side = nz < 0 ? -1 : 1, rim = 1 - nz*side;
    const lamp = (nx*glint[0] + ny*glint[1] + nz*glint[2])*side;
    const back = (nx*echo[0] + ny*echo[1] + nz*echo[2])*side;
    let shine = 0;
    if (lamp > .9) shine += lamp**70;
    if (back > .93) shine += .45*back**110;
    shine *= m[at+15] * (nz < 0 ? .45 : 1);
    const light = min(3, gain(near)*(.5 + 1.5*rim*rim) + 2.1*shine);
    return Math.round(light/3*levels)*3 + (shine > .5 ? 2 : shine > .16 ? 1 : 0);
  }

  const px = new Float32Array(steps), py = new Float32Array(steps), level = new Uint8Array(steps);
  function draw(seconds) {
    const size = canvas.width;
    // Positive canvas rotation is clockwise. While it turns, the direction of the tip
    // circles slowly, so every side comes toward the viewer.
    const turn = -.45 + tau*seconds/turnSeconds, around = .6 + tau*seconds/tipSeconds;
    const leanX = tip*cos(around), leanY = tip*sin(around);
    ct = cos(turn); st = sin(turn);
    cx = cos(leanX); sx = sin(leanX);
    cy = cos(leanY); sy = sin(leanY);
    const t = seconds * pace;
    bend = 40 + 13*sin(t*.73);
    for (let i = 0; i < steps; i++) prepare(i*tau/steps, frameData, i*span);

    ctx.resetTransform();
    ctx.clearRect(0, 0, size, size);
    ctx.translate(size/2, size/2);
    ctx.scale(size/1200, size/1200);
    ctx.globalCompositeOperation = "lighter";
    ctx.lineJoin = "round";
    ctx.fillStyle = "#ffd49b";
    for (const star of dust) {
      rotate(star.x, star.y, 0, spot, 0);
      place(spot[0], spot[1], spot[2]);
      ctx.globalAlpha = (.24 + .2*sin(t + 5*star.a)) * gain(near);
      ctx.fillRect(x, y, star.size, star.size);
    }

    // Keep fine strands and sparks legible when the hero shrinks on phones.
    const compact = full < 490;
    const width = compact ? 1.85 : 1.25;
    for (const path of paths) {
      const angle = path.phase + .27*t + .17*sin(path.phase*2 + .64*t);
      const u = cos(angle), v = sin(angle);
      let first = -1;
      for (let i = 0, at = 0; i < steps; i++, at += span) {
        point(frameData, at, u, v);
        px[i] = x; py[i] = y;
        level[i] = glass(frameData, at, u, v);
        if (first < 0 && i && level[i] !== level[i-1]) first = i;
      }

      // Stroke the strand as runs of equal light, starting where the light changes.
      ctx.lineWidth = width;
      let i = max(0, first), left = steps;
      while (left > 0) {
        const now = level[i];
        ctx.strokeStyle = path.tones[now % 3];
        ctx.globalAlpha = min(1, path.opacity * max(.5, Math.floor(now/3)) / levels*3);
        ctx.beginPath();
        ctx.moveTo(px[i], py[i]);
        do {
          i = (i + 1) % steps;
          left--;
          ctx.lineTo(px[i], py[i]);
        } while (left > 0 && level[i] === now);
        if (first < 0) ctx.closePath();
        ctx.stroke();
      }

      const head = path.start + path.speed*t;
      if (path.signal) {
        // A signal is its own strand, lit for a moment behind the spark.
        const parts = 24, length = .8;
        ctx.lineWidth = 1.5*width;
        ctx.strokeStyle = path.tones[1];
        for (let i = 0, x0, y0; i <= parts; i++) {
          prepare(head - path.way*length*(1 - i/parts), spot, 0);
          point(spot, 0, u, v);
          if (i) {
            ctx.globalAlpha = (i/parts)**2 * min(1, gain(near));
            ctx.beginPath();
            ctx.moveTo(x0, y0);
            ctx.lineTo(x, y);
            ctx.stroke();
          }
          x0 = x; y0 = y;
        }
      }
      const pulse = .5 + .5*cos(2*t + path.phase*5 + path.start);
      prepare(head, spot, 0);
      point(spot, 0, u, v);
      const r = (compact ? 30 : 21) * (.8 + .48*pulse) * (1 + .2*near);
      ctx.globalAlpha = min(1, (.5 + .5*pulse) * gain(near));
      ctx.drawImage(path.light, x-r, y-r, r*2, r*2);
    }
  }

  let visible = false, frame = 0, last = 0, elapsed = 0;
  // If a device cannot keep up, soften the resolution a step rather than stutter.
  let detail = 1, slow = 0, full = 1200;
  function tick(now) {
    const gap = now - last;
    if (gap >= interval - 1) {
      elapsed += min(gap, 100) / 1000;
      last = now;
      slow = gap > 60 ? slow + 1 : max(0, slow - 1);
      if (slow > 20 && detail > .6) {
        detail -= .2;
        slow = 0;
        resize();
      }
      draw(elapsed);
    }
    frame = requestAnimationFrame(tick);
  }

  function resize() {
    full = min(1200, Math.ceil(canvas.clientWidth * max(2, devicePixelRatio)));
    const size = Math.round(full * detail);
    if (canvas.width !== size) canvas.width = canvas.height = size;
  }

  function refresh() {
    cancelAnimationFrame(frame);
    if (!visible || !canvas.clientWidth || document.hidden) return;
    resize();
    draw(elapsed);
    if (!motion.matches) {
      last = performance.now();
      frame = requestAnimationFrame(tick);
    }
  }

  new IntersectionObserver(([entry]) => {
    visible = entry.isIntersecting;
    refresh();
  }).observe(canvas);
  new ResizeObserver(refresh).observe(canvas);
  motion.addEventListener("change", refresh);
  document.addEventListener("visibilitychange", refresh);
})();
