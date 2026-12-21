// Aida's two interwoven ribbons. Draw only light, leaving the host surface visible.
(() => {
  const canvas = document.querySelector("canvas[data-ribbon]");
  const ctx = canvas?.getContext("2d");
  if (!ctx) return;

  const small = canvas.dataset.ribbon === "thinking";
  const tau = 2 * Math.PI;
  const turnSeconds = 48;
  const {cos, sin} = Math;
  const motion = matchMedia("(prefers-reduced-motion: reduce)");
  const strands = small ? 40 : 108;
  const steps = small ? 100 : 260;
  const interval = 1000 / (small ? 24 : 30);
  let seed = 832;
  const random = () => (seed = seed * 16807 % 2147483647) / 2147483647;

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

  const colors = ["253,168,79", "131,155,255"];
  const lights = colors.map(spark);
  const dust = Array.from({length: small ? 35 : 455}, () => {
    const a = random() * tau, radius = 530 * Math.sqrt(random());
    return {x: radius*cos(a), y: radius*sin(a), size: random()*(small ? 7 : 2.5), a};
  });
  const paths = Array.from({length: strands}, (_, i) => {
    const color = i < strands / 2 ? 0 : 1;
    const opacity = (small ? .25 : .14) + .21*random();
    return {phase: i*tau/strands, stroke: "rgba(" + colors[color] + "," + opacity + ")",
      light: lights[color], start: random()*tau, speed: (.13 + random()*.19)*(color ? -1 : 1)};
  });

  // Sample the closed curves once. The phase of each strand advances through
  // the weave while individual highlights move along it in opposite directions.
  const arc = t => [cos(t), sin(t), cos(2*t), sin(2*t), cos(3*t), sin(3*t)];
  const samples = Array.from({length: steps}, (_, i) => arc(i*tau/steps));
  let x, y;
  function point(sample, u, v, bend) {
    const [a, b, c, d, e, f] = sample;
    const radius = 330 + 85*(e*u - f*v) + bend*(c*u + d*v);
    x = radius*a + 57*(u*a - v*b);
    y = radius*b + 98*(v*c - u*d);
  }

  function draw(seconds) {
    const size = canvas.width;
    ctx.resetTransform();
    ctx.clearRect(0, 0, size, size);
    ctx.translate(size/2, size/2);
    ctx.scale(size/1200, size/1200);
    ctx.globalCompositeOperation = "lighter";
    // Positive canvas rotation is clockwise. Both sizes share the same turn
    // rate, independently of the faster weave inside the thinking indicator.
    ctx.rotate(-.45 + tau * seconds / turnSeconds);
    const t = seconds * (small ? 1.65 : 1);
    ctx.fillStyle = "#ffd49b";
    for (const star of dust) {
      ctx.globalAlpha = .24 + .2*sin(t + 5*star.a);
      ctx.fillRect(star.x, star.y, star.size, star.size);
    }
    // Keep fine strands and sparks legible when the hero shrinks on phones.
    const compact = size < 490;
    ctx.lineWidth = small ? 4.2 : compact ? 1.85 : 1.25;
    const bend = 40 + 13*sin(t*.73);
    for (const path of paths) {
      const angle = path.phase + .27*t + .17*sin(path.phase*2 + .64*t);
      const u = cos(angle), v = sin(angle);
      ctx.globalAlpha = 1;
      ctx.beginPath();
      for (const sample of samples) {
        point(sample, u, v, bend);
        ctx.lineTo(x, y);
      }
      ctx.closePath();
      ctx.strokeStyle = path.stroke;
      ctx.stroke();
      const pulse = .5 + .5*cos(2*t + path.phase*5 + path.start);
      const r = (small ? 54 : compact ? 34 : 24) * (.8 + .48*pulse);
      point(arc(path.start + path.speed*t), u, v, bend);
      ctx.globalAlpha = .5 + .5*pulse;
      ctx.drawImage(path.light, x-r, y-r, r*2, r*2);
    }
  }

  let visible = false, frame = 0, last = 0, elapsed = 0;
  function tick(now) {
    if (now - last >= interval - 1) {
      elapsed += Math.min(now - last, 100) / 1000;
      last = now;
      draw(elapsed);
    }
    frame = requestAnimationFrame(tick);
  }

  function refresh() {
    cancelAnimationFrame(frame);
    const width = canvas.clientWidth;
    if (!visible || !width || document.hidden) return;
    const size = Math.min(1200, Math.ceil(width * Math.max(2, devicePixelRatio)));
    if (canvas.width !== size) canvas.width = canvas.height = size;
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
