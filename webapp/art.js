// Картинку события выдает сервер. Если ее нет или файл не загрузился, рисуем пейзаж кодом
function art(src, i) {
  if (!src) return `<img src="img/generated/${i % 2 ? "event-painted" : "shift-painted"}.png" alt="" loading="lazy">`;
  const img = document.createElement("img");
  img.src = src;
  img.alt = "";
  img.loading = "lazy";
  img.dataset.fallback = i;
  return img.outerHTML;
}

function heroArt() {
  return `<picture class="hero-picture"><source media="(max-width: 600px)" srcset="img/generated/hero-mobile.png"><img src="img/generated/hero-painted.jpg?v=22" alt="" data-fallback="hero"></picture>`;
}

document.addEventListener("error", e => {
  const img = e.target;
  if (!(img instanceof HTMLImageElement) || img.dataset.fallback === undefined) return;
  const key = img.dataset.fallback;
  img.outerHTML = key === "hero" ? landscape(0, { key: "hero", noSky: true }) : landscape(Number(key));
}, true);

// Запасные пейзажи: три голубые палитры по кругу, коралл только акцентом
const PALETTES = [
  { sky: ["#eaf3ef", "#d3e8e2"], sun: "#f7faf4", far: "#b3d0cb", near: "#86b0aa",
    lake: "#d6ece7", hill: "#a3bf9f", trees: "#3f6158", bush: "#e07a5f" },
  { sky: ["#e4f0f2", "#c7e0e3"], sun: "#fbfdfc", far: "#9cc0c6", near: "#6f9fa6",
    lake: "#cfe6ea", hill: "#8fb39a", trees: "#2f4f4a", bush: "#d98b6f" },
  { sky: ["#eef4ee", "#dcebe4"], sun: "#fffaf2", far: "#c9dcd2", near: "#8db8ae",
    lake: "#c9e3dd", hill: "#9db893", trees: "#2f4b3f", bush: "#e3967f" },
];

function pine(x, base, h, color) {
  const w = h * 0.42;
  return `<path d="M${x} ${base - h} L${x - w / 2} ${base} L${x + w / 2} ${base} Z" fill="${color}"/>`
    + `<path d="M${x} ${base - h * 1.25} L${x - w * 0.35} ${base - h * 0.45} L${x + w * 0.35} ${base - h * 0.45} Z" fill="${color}"/>`;
}

function landscape(i, opts = {}) {
  const p = PALETTES[i % PALETTES.length];
  const id = "g" + i + (opts.key || "");
  let trees = "";
  for (let k = 0; k < 14; k++) {
    const x = 8 + k * 22 + ((k * 37 + i * 13) % 11);
    const h = 26 + ((k * 53 + i * 7) % 22);
    trees += pine(x, 158, h, p.trees);
  }
  const birds = [[70, 40], [86, 34], [210, 46], [226, 52]]
    .map(([x, y]) => `<path d="M${x} ${y} q5 -5 9 0 q4 -5 9 0" stroke="${p.trees}" stroke-width="1.6" fill="none" stroke-linecap="round"/>`)
    .join("");
  const sunX = [210, 90, 230][i % 3];
  return `<svg viewBox="0 0 300 180" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
    <defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="${p.sky[0]}"/><stop offset="1" stop-color="${p.sky[1]}"/>
    </linearGradient></defs>
    ${opts.noSky ? "" : `<rect width="300" height="180" fill="url(#${id})"/>`}
    ${opts.noSky ? "" : `<circle cx="${sunX}" cy="78" r="30" fill="${p.sun}"/>`}
    ${birds}
    <path d="M0 112 L52 70 L92 98 L140 52 L196 104 L238 74 L300 108 L300 180 L0 180 Z" fill="${p.far}"/>
    <path d="M0 126 L60 96 L118 122 L170 92 L232 124 L300 102 L300 180 L0 180 Z" fill="${p.near}"/>
    <rect y="128" width="300" height="20" fill="${p.lake}"/>
    <path d="M30 136 h40 M120 140 h30 M200 135 h50" stroke="#fff" stroke-opacity=".6" stroke-width="1.5"/>
    ${trees}
    <path d="M0 168 Q50 146 110 162 T220 158 T300 160 L300 180 L0 180 Z" fill="${p.hill}"/>
    <circle cx="44" cy="166" r="9" fill="${p.bush}"/><circle cx="262" cy="164" r="11" fill="${p.bush}"/>
  </svg>`;
}
