(function () {
  const d = window.CARD_DATA;
  const card = document.getElementById("card");
  if (!card || !d) return;

  const esc = (value) => String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");

  if (new URLSearchParams(location.search).get("embed") === "1") {
    document.body.classList.add("embed");
  }

  const badges = d.badges.map((badge) =>
    `<span class="badge${badge.ghost ? " ghost" : ""}">${esc(badge.text)}</span>`
  ).join("");

  const exercises = d.exercises.map((ex, index) => {
    const number = String(index + 1).padStart(2, "0");
    const points = ex.points.map((point) => `<li>${esc(point)}</li>`).join("");
    return `
      <article class="exercise">
        <div class="thumb" aria-hidden="true">
          <span class="thumb-no">${number}</span>
          <span class="thumb-label">动作图 / FRAME</span>
        </div>
        <div class="exercise-body">
          <div class="exercise-top">
            <span class="num">${number}</span>
            <h2 class="name">${esc(ex.name)}</h2>
            <span class="en">${esc(ex.en)}</span>
          </div>
          <p class="goal">${esc(ex.goal)}</p>
          <p class="dose">${esc(ex.dose)}<small>${esc(ex.doseNote)}</small></p>
          <ul class="points">${points}</ul>
          <p class="advance"><b>进阶：</b>${esc(ex.advance)}</p>
        </div>
      </article>`;
  }).join("");

  const tips = d.tips.items.map((item) => `<li>${esc(item)}</li>`).join("");
  const plan = d.plan.items.map(([day, text]) =>
    `<li><span class="day">${esc(day)}</span><span>${esc(text)}</span></li>`
  ).join("");
  const levels = d.levels.items.map(([range, text]) =>
    `<li><span class="range">${esc(range)}</span><span>${esc(text)}</span></li>`
  ).join("");

  card.innerHTML = `
    <header class="masthead">
      <div class="masthead-main">
        <div class="eyebrow">${esc(d.eyebrow)}</div>
        <h1 class="title">${esc(d.title)}<br><em>${esc(d.titleAccent)}</em></h1>
        <p class="subtitle">${esc(d.subtitle)}</p>
      </div>
      <div class="badges">${badges}</div>
    </header>

    <section class="hero">
      <div class="hero-mark">${esc(d.hero.mark)}</div>
      <div class="hero-text">
        <p class="hero-quote">${esc(d.hero.quote)}</p>
        <p class="hero-note">${esc(d.hero.note)}</p>
      </div>
      <div class="hero-stat">
        <strong>${esc(d.hero.stat)}</strong>
        <small>${esc(d.hero.statLabel)}</small>
      </div>
    </section>

    <section class="exercise-grid" aria-label="六个等长动作">${exercises}</section>

    <section class="bottom">
      <div class="panel">
        <h3>${esc(d.tips.title)}</h3>
        <ul>${tips}</ul>
        ${d.tips.warn ? `<p class="warn">${esc(d.tips.warn)}</p>` : ""}
      </div>
      <div class="panel">
        <h3>${esc(d.plan.title)}</h3>
        <ul class="plan">${plan}</ul>
      </div>
      <div class="panel">
        <h3>${esc(d.levels.title)}</h3>
        <ul class="levels">${levels}</ul>
      </div>
    </section>

    <div class="notice"><b>使用声明</b><span>${esc(d.notice)}</span></div>

    <footer class="footer">
      <div>
        ${esc(d.source)}<br>
        <b>版权：</b>${esc(d.copyright)}
      </div>
      <div class="fine">
        <b>声明：</b>${esc(d.disclaimer)}
      </div>
    </footer>`;
})();
