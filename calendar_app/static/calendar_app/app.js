"use strict";

const telegram = window.Telegram?.WebApp;
const element = id => document.getElementById(id);
const form = element("meeting-form");
const calendarStatus = element("status");
const meetingStatus = element("meeting-status");
const shortDate = new Intl.DateTimeFormat("ru", { day: "numeric", month: "long", timeZone: "UTC" });
const monthName = new Intl.DateTimeFormat("ru", { month: "long", year: "numeric", timeZone: "UTC" });
const markers = {
  holiday: "Праздник или перенос", vacation: "Отпуск", plan: "План",
  birthday: "День рождения", meeting: "Встреча",
};
let calendar;
let selected;
let loading = false;
let saving = false;

async function request(url, options = {}) {
  let response;
  let data;
  try {
    response = await fetch(url, {
      ...options,
      headers: { "X-Telegram-Init-Data": telegram.initData },
    });
    data = await response.json();
  } catch {
    throw new Error("Сервер календаря недоступен. Попробуйте ещё раз.");
  }
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      element("app").hidden = true;
      element("member").textContent = "";
      calendarStatus.textContent = data.error;
    }
    const errors = Object.values(data.fields || {}).flat().map(error => error.message);
    throw new Error(errors.join(" ") || data.error);
  }
  return data;
}

function addItem(list, title, detail = "", done = false) {
  const item = document.createElement("li");
  const name = document.createElement("strong");
  name.textContent = title;
  if (done) name.className = "done";
  item.append(name);
  if (detail) {
    const paragraph = document.createElement("p");
    paragraph.textContent = detail;
    item.append(paragraph);
  }
  list.append(item);
}

function dayEvents(day) {
  const events = [];
  if (day.production) {
    const marker = day.production.kind === "weekend" ? "" : "holiday";
    events.push([marker, day.production.label]);
  }
  for (const vacation of calendar.vacations) {
    if (vacation.start <= day.date && day.date <= vacation.end) {
      const range = [vacation.start, vacation.end].map(date => shortDate.format(new Date(date)));
      const detail = [range.join(" — "), vacation.note].filter(Boolean).join(" · ");
      events.push(["vacation", `Отпуск · ${vacation.name}`, detail]);
    }
  }
  for (const plan of calendar.plans.filter(plan => plan.date === day.date)) {
    events.push(["plan", plan.title, plan.details]);
  }
  for (const birthday of calendar.birthdays.filter(person => person.date === day.date)) {
    events.push(["birthday", `День рождения · ${birthday.name}`]);
  }
  for (const meeting of calendar.meetings.filter(meeting => meeting.date === day.date)) {
    events.push(["meeting", `Встреча · ${meeting.place}`, [meeting.author, ...meeting.people].join(", ")]);
  }
  return events;
}

function selectDay(day, events) {
  selected = day.date;
  for (const button of element("days").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.date === selected));
  }
  element("selected-date").textContent = shortDate.format(new Date(day.date));
  const list = element("agenda");
  list.replaceChildren();
  for (const [, title, detail] of events) addItem(list, title, detail);
  if (!list.children.length) addItem(list, "На этот день записей пока нет");
  form.elements.date.value = selected <= calendar.today ? selected : calendar.today;
}

function renderCalendar() {
  element("member").textContent = calendar.member.name;
  const first = new Date(calendar.days[0].date);
  element("month").textContent = monthName.format(first);
  const days = element("days");
  days.replaceChildren();
  const offset = (first.getUTCDay() + 6) % 7;
  for (let index = 0; index < offset; index++) days.append(document.createElement("span"));
  for (const day of calendar.days) {
    const events = dayEvents(day);
    const button = document.createElement("button");
    const dateLabel = shortDate.format(new Date(day.date));
    button.className = day.production ? "day off" : "day";
    button.dataset.date = day.date;
    button.textContent = Number(day.date.slice(-2));
    if (day.date === calendar.today) button.setAttribute("aria-current", "date");
    const badges = document.createElement("span");
    badges.className = "marks";
    badges.setAttribute("aria-hidden", "true");
    const kinds = [...new Set(events.map(event => event[0]).filter(Boolean))];
    for (const kind of kinds) {
      const badge = document.createElement("span");
      badge.className = kind;
      badges.append(badge);
    }
    button.setAttribute("aria-label", [dateLabel, ...kinds.map(kind => markers[kind])].join(", "));
    button.append(badges);
    button.addEventListener("click", () => selectDay(day, events));
    days.append(button);
  }
  const initial = calendar.days.find(day => day.date === selected)
    || calendar.days.find(day => day.date === calendar.today) || calendar.days[0];
  form.elements.date.max = calendar.today;
  selectDay(initial, dayEvents(initial));
  const { country, year, available } = calendar.production;
  element("production").textContent = available
    ? `Производственный календарь · ${country} ${year}`
    : `Производственный календарь для этого месяца недоступен (подключён ${country} ${year}).`;

  const tasks = element("tasks");
  tasks.replaceChildren();
  for (const task of calendar.tasks) {
    addItem(tasks, task.done ? `✓ ${task.title}` : task.title, task.details, task.done);
  }
  if (!tasks.children.length) addItem(tasks, "На этот месяц задач пока нет");

  const people = element("people");
  const checked = new Set(new FormData(form).getAll("people"));
  people.replaceChildren();
  for (const person of calendar.members.filter(person => person.id !== calendar.member.id)) {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.name = "people";
    input.value = person.id;
    input.checked = checked.has(input.value);
    label.append(input, person.name);
    people.append(label);
  }
  if (!people.children.length) people.textContent = "Добавьте других участников через администратора.";
}

async function renderReview(year) {
  const section = element("review");
  section.hidden = true;
  const review = await request(`/api/review/?year=${year}`);
  if (!review.available) return;
  element("review-heading").textContent = `Итоги ${year} года`;
  element("total").textContent = `Встреч за год: ${review.total}`;
  for (const [id, entries] of [["places", review.places], ["review-people", review.people]]) {
    const list = element(id);
    list.replaceChildren();
    for (const entry of entries) addItem(list, entry.name, `Встреч: ${entry.count}`);
    if (!list.children.length) addItem(list, "Записей пока нет");
  }
  section.hidden = false;
}

async function loadMonth(month = "") {
  loading = true;
  updateButtons();
  calendarStatus.textContent = "";
  try {
    calendar = await request(month ? `/api/calendar/?month=${month}` : "/api/calendar/");
    renderCalendar();
    element("app").hidden = false;
    await renderReview(calendar.month.slice(0, 4));
  } catch (error) {
    calendarStatus.textContent = error.message || "Не удалось загрузить календарь.";
  } finally {
    loading = false;
    updateButtons();
  }
}

function updateButtons() {
  const busy = loading || saving;
  element("prev").disabled = busy || !calendar || calendar.month === "0001-01";
  element("next").disabled = busy || !calendar || calendar.month === "9999-12";
  element("save").disabled = busy || !element("people").querySelector("input");
}

function moveMonth(offset) {
  const date = new Date(`${calendar.month}-01`);
  date.setUTCMonth(date.getUTCMonth() + offset);
  loadMonth(date.toISOString().slice(0, 7));
}

element("prev").addEventListener("click", () => moveMonth(-1));
element("next").addEventListener("click", () => moveMonth(1));
form.addEventListener("submit", async event => {
  event.preventDefault();
  if (loading || saving) return;
  const data = new FormData(form);
  saving = true;
  updateButtons();
  meetingStatus.textContent = "";
  try {
    const meeting = await request("/api/meetings/", { method: "POST", body: data });
    form.reset();
    selected = meeting.date;
    await loadMonth(meeting.date.slice(0, 7));
    meetingStatus.textContent = "Встреча сохранена.";
  } catch (error) {
    meetingStatus.textContent = error.message || "Не удалось сохранить встречу.";
  } finally {
    saving = false;
    updateButtons();
  }
});

telegram?.ready();
if (telegram?.initData) {
  loadMonth();
} else {
  calendarStatus.textContent = "Откройте календарь через кнопку меню бота в Telegram.";
}
