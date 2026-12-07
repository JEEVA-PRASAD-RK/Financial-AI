(() => {
  if (document.getElementById('finace-cursor-reflection')) return;
  // Touch screens have no cursor to follow: skip the effect (saves battery).
  if (window.matchMedia('(hover: none), (pointer: coarse)').matches) return;

  const style = document.createElement('style');
  style.textContent = `
    .finace-cursor-reflection{position:fixed;top:0;left:0;z-index:2;width:0;height:0;opacity:0;pointer-events:none;transition:opacity .35s ease}
    .finace-cursor-reflection::before,.finace-cursor-reflection::after{position:absolute;top:0;left:0;width:clamp(160px,24vw,300px);height:clamp(160px,24vw,300px);border-radius:50%;content:"";filter:blur(7px);transform:translate(-50%,-50%);transition:opacity .3s ease}
    .finace-cursor-reflection::before{background:radial-gradient(ellipse 34% 27% at 38% 38%,rgba(203,213,225,.025),transparent 100%),radial-gradient(circle at 50% 50%,rgba(226,232,240,.055),transparent 70%)}
    .finace-cursor-reflection::after{background:radial-gradient(ellipse 34% 27% at 38% 38%,rgba(203,213,225,.025),transparent 100%),radial-gradient(circle at 50% 50%,rgba(248,250,252,.075),transparent 70%);opacity:0}
    html[data-theme="light"] .finace-cursor-reflection::before{opacity:0}
    html[data-theme="light"] .finace-cursor-reflection::after{opacity:1}
    .finace-cursor-reflection.is-visible{opacity:1}
    @media(prefers-reduced-motion:reduce){.finace-cursor-reflection,.finace-cursor-reflection::before,.finace-cursor-reflection::after{transition:none}}
  `;
  document.head.appendChild(style);

  const reflection = document.createElement('div');
  reflection.className = 'finace-cursor-reflection';
  reflection.id = 'finace-cursor-reflection';
  reflection.setAttribute('aria-hidden', 'true');
  document.body.appendChild(reflection);

  let currentX = 0;
  let currentY = 0;
  let targetX = 0;
  let targetY = 0;
  let animationFrame = 0;
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

  function drawReflection() {
    animationFrame = 0;
    currentX += (targetX - currentX) * 0.16;
    currentY += (targetY - currentY) * 0.16;
    reflection.style.transform = `translate3d(${currentX}px,${currentY}px,0)`;
    if (Math.abs(targetX - currentX) > 0.5 || Math.abs(targetY - currentY) > 0.5) {
      animationFrame = window.requestAnimationFrame(drawReflection);
    }
  }

  window.addEventListener('pointermove', event => {
    if (event.pointerType === 'touch') return;
    targetX = event.clientX;
    targetY = event.clientY;

    if (!reflection.classList.contains('is-visible')) {
      currentX = targetX;
      currentY = targetY;
      reflection.style.transform = `translate3d(${currentX}px,${currentY}px,0)`;
    }
    reflection.classList.add('is-visible');

    if (reduceMotion.matches) {
      currentX = targetX;
      currentY = targetY;
      reflection.style.transform = `translate3d(${currentX}px,${currentY}px,0)`;
    } else if (!animationFrame) {
      animationFrame = window.requestAnimationFrame(drawReflection);
    }
  }, { passive: true });

  window.addEventListener('pointerout', event => {
    if (!event.relatedTarget) reflection.classList.remove('is-visible');
  });
})();
