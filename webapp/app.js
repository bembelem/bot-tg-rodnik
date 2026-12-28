const API = window.location.origin;
const $ = id => document.getElementById(id);

let items = [];
const selected = new Set();
const choice = { submittedBy: null, firstTime: null };
let prefill = { guardianName: null, guardianPhone: null, participants: [] };
let tgInitData = "";

// Telegram
const tg = window.Telegram?.WebApp;
if (tg && tg.initData) {
  tgInitData = tg.initData;
  tg.expand();
  tg.setHeaderColor?.("#e4f1ee");
  tg.setBackgroundColor?.("#e4f1ee");
}

$("hero").insertAdjacentHTML("afterbegin", heroArt());

const kindOf = () => items.find(e => selected.has(e.id))?.kind;
const isShift = () => kindOf() !== "event";

// Шаг 1: карточки

async function loadItems() {
  try {
    const res = await fetch(`${API}/api/shifts`);
    if (!res.ok) throw new Error(res.status);
    items = await res.json();
  } catch (e) {
    $("cards").innerHTML = `<div class="empty">Не удалось загрузить список. Попробуйте позже.</div>`;
    return;
  }
  renderCards();
}

function renderCards() {
  const wrap = $("cards");
  wrap.innerHTML = "";
  if (!items.length) {
    wrap.innerHTML = `<div class="empty">Сейчас запись закрыта. Загляните позже!</div>`;
    return;
  }
  items.forEach((e, i) => {
    const full = e.slotsLeft === 0;
    const low = e.slotsLeft !== null && e.slotsLeft <= 3;
    const card = document.createElement("article");
    card.className = "card" + (selected.has(e.id) ? " selected" : "");
    card.innerHTML = `
      <div class="card-art">${art(e.image, i)}</div>
      <div class="card-body">
        <div class="kind"></div>
        <div class="card-title"></div>
        <div class="card-meta"></div>
        <div class="card-desc"></div>
        <div class="card-foot">
          <span class="slots${full || low ? " low" : ""}"></span>
          <button class="pill" type="button"></button>
        </div>
      </div>`;
    card.querySelector(".kind").textContent =
      e.kind === "event" ? "Мероприятие" : e.withParents ? "Смена · можно с родителями" : "Смена";
    card.querySelector(".card-title").textContent = e.name;
    const meta = [e.time, e.ages, e.price ? `${e.price.toLocaleString("ru-RU")} ₽` : "Бесплатно"];
    card.querySelector(".card-meta").textContent = meta.filter(Boolean).join(" · ");
    card.querySelector(".card-desc").textContent = e.description || "";
    card.querySelector(".slots").textContent =
      full ? "Лист ожидания" : e.slotsLeft === null ? "Есть места" : `Свободно ${e.slotsLeft}`;
    const btn = card.querySelector(".pill");
    btn.textContent = selected.has(e.id) ? "✓ Выбрано" : full ? "В лист ожидания" : "Выбрать";
    btn.addEventListener("click", () => toggle(e));
    wrap.appendChild(card);
  });
  $("nextBar").classList.toggle("visible", selected.size > 0);
}

// одна заявка на одно событие: у смен с родителями своя форма
function toggle(e) {
  const was = selected.has(e.id);
  selected.clear();
  if (!was) selected.add(e.id);
  renderCards();
}

$("btnNext").addEventListener("click", () => {
  if (!selected.size) return;
  openForm();
});

// Шаг 2: форма

function show(step) {
  ["stepPick", "stepForm", "stepDone"].forEach(s => ($(s).hidden = s !== step));
  $("nextBar").classList.toggle("visible", step === "stepPick" && selected.size > 0);
  window.scrollTo({ top: step === "stepPick" ? 0 : $("hero").offsetHeight - 40, behavior: "smooth" });
}

function openForm() {
  const chosen = $("chosen");
  chosen.innerHTML = "";
  items.filter(e => selected.has(e.id)).forEach(e => {
    const chip = document.createElement("span");
    chip.className = "chip";
    chip.textContent = e.name;
    chosen.appendChild(chip);
  });
  $("shiftFields").hidden = !isShift();
  // родителей спрашиваем, если среди выбранных есть смена с родителями
  const family = items.filter(e => selected.has(e.id) && e.withParents);
  $("fCompanions").hidden = !family.length;
  ageHint();
  if (val("age")) checkAge();
  updateLabels();
  fillContact();
  hideBanner();
  show("stepForm");
}

function updateLabels() {
  const teen = choice.submittedBy === "participant";
  if (!isShift()) {
    $("contactLabel").textContent = "Ваши ФИО";
    $("contactName").placeholder = "Иванова Анна Сергеевна";
    $("phoneLabel").textContent = "Ваш телефон";
    $("phoneHint").textContent = "Администратор свяжется с вами, чтобы подтвердить запись.";
    return;
  }
  $("childLabel").textContent = teen ? "Ваши фамилия и имя" : "ФИО ребенка";
  $("contactLabel").textContent = "ФИО родителя";
  $("phoneLabel").textContent = "Телефон родителя";
  $("phoneHint").textContent = teen
    ? "Администратор позвонит вашему родителю, чтобы подтвердить запись."
    : "Администратор позвонит, чтобы подтвердить запись.";
  // дети из прошлых заявок только для родителя
  const kids = $("pastKids");
  kids.innerHTML = "";
  if (!teen) {
    prefill.participants.forEach(name => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip";
      b.textContent = name;
      b.addEventListener("click", () => { $("childName").value = name; clearErr("fChild"); });
      kids.appendChild(b);
    });
  }
}

let filledFrom = null;

function fillContact() {
  // для смены родитель из прошлых смен, для мероприятия сам заявитель
  const name = isShift() ? prefill.guardianName : prefill.contactName;
  const phone = isShift() ? prefill.guardianPhone : prefill.contactPhone;
  const untouched = !$("contactName").value || $("contactName").value === filledFrom;
  if (name && phone && untouched) {
    $("contactName").value = name;
    $("phone").value = formatPhone(phone.replace(/^\+7/, ""));
    filledFrom = name;
  }
  $("prefillNote").classList.toggle("visible", Boolean(name) && $("contactName").value === name);
}

async function loadPrefill() {
  if (!tgInitData) return;
  try {
    const res = await fetch(`${API}/api/prefill`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ telegramInitData: tgInitData }),
    });
    if (res.ok) prefill = await res.json();
  } catch (e) {
    // без подстановки форма тоже работает
  }
}

["submittedBy", "firstTime"].forEach(group => {
  $(group).querySelectorAll("button").forEach(btn => btn.addEventListener("click", () => {
    $(group).querySelectorAll("button").forEach(b => b.classList.toggle("on", b === btn));
    choice[group] = btn.dataset.value;
    clearErr(group === "submittedBy" ? "fSubmitter" : "fBeen");
    if (group === "submittedBy") updateLabels();
  }));
});

function formatPhone(raw) {
  const v = raw.replace(/\D/g, "").slice(0, 10);
  return [v.slice(0, 3), v.slice(3, 6), v.slice(6, 8), v.slice(8)].filter(Boolean).join(" ");
}
$("phone").addEventListener("input", function () { this.value = formatPhone(this.value); clearErr("fPhone"); });
[["childName", "fChild"], ["contactName", "fName"], ["companion2", "fCompanions"]].forEach(([id, f]) =>
  $(id).addEventListener("input", () => clearErr(f)));
$("age").addEventListener("input", checkAge);
$("contactName").addEventListener("input", () => $("prefillNote").classList.remove("visible"));
$("consent").addEventListener("change", e => $("consentBox").classList.toggle("error", !e.target.checked));

const val = id => $(id).value.trim();
const words = s => s.split(/\s+/).filter(Boolean).length;

// то же правило, что normalize_name на сервере: только буквы, пробел, дефис и апостроф
const NAME_WORD = /^[A-Za-zА-Яа-яЁё]+(?:[-'’][A-Za-zА-Яа-яЁё]+)*$/;
const capitalize = p =>
  (p === p.toLowerCase() || p === p.toUpperCase() ? p.toLowerCase() : p).replace(/^./, c => c.toUpperCase());
const normalizeName = raw => {
  const parts = raw.trim().split(/\s+/).filter(Boolean);
  if (!parts.length || !parts.every(w => NAME_WORD.test(w))) return null;
  return parts.map(w => w.split("-").map(capitalize).join("-")).join(" ");
};
// фамилия и имя: допустимые символы и хотя бы два слова
const isFullName = raw => {
  const name = normalizeName(raw);
  return Boolean(name) && words(name) >= 2;
};
// при выходе из поля сразу показываем исправленное написание
["childName", "contactName", "companion2"].forEach(id =>
  $(id).addEventListener("blur", () => {
    const name = normalizeName(val(id));
    if (name) $(id).value = name;
  }));
const clearErr = f => $(f).classList.remove("error");

const fits = (e, age) => (e.ageMin == null || age >= e.ageMin) && (e.ageMax == null || age <= e.ageMax);

// текст ошибки возраста или пустая строка, если подходит
function ageProblem() {
  const raw = val("age");
  if (!raw) return "Укажите возраст";
  const age = Number(raw);
  if (!Number.isInteger(age) || age < 1 || age > 99) return "Возраст числом от 1 до 99";
  const bad = items.find(e => selected.has(e.id) && !fits(e, age));
  return bad ? `«${bad.name}» для участников ${bad.ages}. С этим возрастом записаться нельзя.` : "";
}

function checkAge() {
  const problem = ageProblem();
  $("ageErr").textContent = problem;
  // пустое поле подсвечиваем только при отправке
  if (val("age")) $("fAge").classList.toggle("error", Boolean(problem));
  return !problem;
}

function ageHint() {
  const limits = items.filter(e => selected.has(e.id) && e.ages).map(e => e.ages);
  $("ageHint").textContent = limits.length ? `Возраст для выбранного: ${[...new Set(limits)].join(", ")}` : "";
}

function check(ok, field) {
  $(field).classList.toggle("error", !ok);
  return ok;
}

function validate() {
  const ok = [
    check(isFullName(val("contactName")), "fName"),
    check(val("phone").replace(/\D/g, "").length === 10, "fPhone"),
  ];
  if (isShift()) {
    ok.push(
      check(choice.submittedBy !== null, "fSubmitter"),
      check(isFullName(val("childName")), "fChild"),
      check(!ageProblem(), "fAge") && checkAge(),
      check(choice.firstTime !== null, "fBeen"),
      check($("fCompanions").hidden || !val("companion2") || isFullName(val("companion2")), "fCompanions"),
    );
  }
  const consent = $("consent").checked;
  $("consentBox").classList.toggle("error", !consent);
  const valid = ok.every(Boolean) && consent;
  if (!valid) document.querySelector(".error")?.scrollIntoView({ behavior: "smooth", block: "center" });
  return valid;
}

// на семейной смене едут родитель из контакта и второй, если вписан
const companions = () => [val("contactName"), val("companion2")].filter(Boolean);

function payload() {
  const base = {
    guardianPhone: "+7" + val("phone").replace(/\D/g, ""),
    consent: $("consent").checked,
    shiftIds: [...selected],
    telegramInitData: tgInitData || undefined,
  };
  if (!isShift()) {
    return { ...base, submittedBy: "participant", participantName: val("contactName") };
  }
  return {
    ...base,
    submittedBy: choice.submittedBy,
    participantName: val("childName"),
    age: Number(val("age")),
    firstTime: choice.firstTime === "true",
    guardianName: val("contactName"),
    companions: $("fCompanions").hidden ? [] : companions(),
  };
}

const banner = msg => { $("banner").textContent = msg; $("banner").classList.add("visible"); };
const hideBanner = () => $("banner").classList.remove("visible");
const nameOf = id => items.find(e => e.id === id)?.name || `№${id}`;

$("btnSubmit").addEventListener("click", async () => {
  if (!validate()) return;
  hideBanner();
  const btn = $("btnSubmit");
  btn.disabled = true;
  btn.textContent = "Отправляем…";
  const body = payload();
  try {
    const res = await fetch(`${API}/api/register`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.status === 429) {
      const error = await res.json();
      throw new Error(error.detail || "Слишком много попыток. Попробуйте позже.");
    }
    if (!res.ok) throw new Error("Не удалось отправить заявку. Проверьте поля.");
    const data = await res.json();
    const failed = data.results.filter(r => !r.ok).map(r => `${nameOf(r.shiftId)}: ${r.message}`).join("\n");
    if (!data.success) { banner(failed || "Заявку не удалось принять."); return; }
    const waitlisted = data.results.some(r => r.ok && r.waitlist);
    done(body, failed, waitlisted);
  } catch (e) {
    banner(e.message || "Не удалось отправить заявку. Попробуйте еще раз.");
  } finally {
    btn.disabled = false;
    btn.textContent = "Отправить заявку";
  }
});

// Шаг 3: готово

function done(body, failed, waitlisted = false) {
  let text;
  if (waitlisted) {
    text = "Свободные места уже заняты, поэтому ваша заявка добавлена в лист ожидания. Если место освободится, администратор свяжется с вами.";
  } else if (!isShift()) {
    text = "Администратор свяжется с вами, чтобы подтвердить запись.";
  } else if (body.firstTime) {
    text = "Ожидайте подтверждения или звонка администратора для подтверждения записи.";
  } else {
    text = "Дальше: анкета и заявление (бланки на сайте лагеря), сканы на rodniknew@mail.ru, затем взнос. Администратор позвонит родителю для подтверждения.";
  }
  if (failed) text += "\n\nНе приняты:\n" + failed;
  $("doneText").textContent = text;
  $("doneArt").innerHTML = art(items.find(e => selected.has(e.id))?.image, 1);
  show("stepDone");
}

$("btnBack").addEventListener("click", () => show("stepPick"));

$("btnAgain").addEventListener("click", async () => {
  // контакт и согласие обычно те же, участника и выбор начинаем заново
  ["childName", "age"].forEach(id => ($(id).value = ""));
  choice.firstTime = null;
  $("firstTime").querySelectorAll("button").forEach(b => b.classList.remove("on"));
  selected.clear();
  await loadPrefill();
  await loadItems();
  show("stepPick");
});

loadPrefill();
loadItems();

// Сообщить об ошибке
const bugPanel = $("bugPanel");
const bugStatus = $("bugStatus");

$("btnBugOpen")?.addEventListener("click", () => {
  bugPanel.hidden = !bugPanel.hidden;
  bugStatus.textContent = "";
  bugStatus.classList.remove("err");
  if (!bugPanel.hidden) bugPanel.scrollIntoView({ behavior: "smooth", block: "center" });
});

$("btnBugClose")?.addEventListener("click", () => { bugPanel.hidden = true; });

$("btnBugSend")?.addEventListener("click", async () => {
  const message = ($("bugText").value || "").trim();
  const contact = ($("bugContact").value || "").trim();
  bugStatus.classList.remove("err");
  if (message.length < 5) {
    bugStatus.classList.add("err");
    bugStatus.textContent = "Опишите проблему чуть подробнее (хотя бы 5 символов).";
    return;
  }
  const btn = $("btnBugSend");
  btn.disabled = true;
  btn.textContent = "Отправляем…";
  try {
    const res = await fetch(`${API}/api/bug-report`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message,
        contact: contact || undefined,
        telegramInitData: tgInitData || undefined,
      }),
    });
    if (!res.ok) throw new Error();
    $("bugText").value = "";
    bugStatus.textContent = "✅ Спасибо! Сообщение отправлено.";
  } catch {
    bugStatus.classList.add("err");
    bugStatus.textContent = "Не удалось отправить. Попробуйте позже.";
  } finally {
    btn.disabled = false;
    btn.textContent = "Отправить";
  }
});
