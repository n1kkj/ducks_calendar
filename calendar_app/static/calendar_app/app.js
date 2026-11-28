"use strict";

const telegram = window.Telegram?.WebApp;
const element = id => document.getElementById(id);
const dayDialog = element("day-dialog");
const planForm = element("plan-form");
const meetingForm = element("meeting-form");
const dayStatus = element("day-status");
const calendarStatus = element("status");
const shortDate = new Intl.DateTimeFormat("ru", { day: "numeric", month: "long", timeZone: "UTC" });
const monthName = new Intl.DateTimeFormat("ru", { month: "long", timeZone: "UTC" });
const monthSelect = element("month");
const yearSelect = element("year");
const markers = {
  holiday: "Праздник или перенос", vacation: "Отпуск", plan: "План",
  birthday: "День рождения", anniversary: "Годовщина", meeting: "Встреча",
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
      for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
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
  for (const anniversary of (calendar.anniversaries || []).filter(item => item.date === day.date)) {
    events.push(["anniversary", anniversary.name]);
  }
  for (const meeting of calendar.meetings.filter(meeting => meeting.date === day.date)) {
    events.push(["meeting", `Встреча · ${meeting.place}`, [meeting.author, ...meeting.people].join(", ")]);
  }
  return events;
}

function showDayEvents(day) {
  const list = element("agenda");
  list.replaceChildren();
  for (const [, title, detail] of dayEvents(day)) addItem(list, title, detail);
  if (!list.children.length) addItem(list, "На этот день записей пока нет");
}

function showDayForm(form) {
  planForm.hidden = form !== planForm;
  meetingForm.hidden = form !== meetingForm;
  element("day-actions").hidden = Boolean(form);
  dayStatus.textContent = "";
  if (form) form.querySelector("input").focus();
}

function openDay(day) {
  selected = day.date;
  element("selected-date").textContent = shortDate.format(new Date(day.date));
  showDayEvents(day);
  planForm.reset();
  meetingForm.reset();
  showDayForm(null);
  element("add-meeting").hidden = selected > calendar.today || !element("people").querySelector("input");
  dayDialog.showModal();
}

function renderCalendar() {
  const first = new Date(calendar.days[0].date);
  const days = element("days");
  days.replaceChildren();
  const offset = (first.getUTCDay() + 6) % 7;
  for (let index = 0; index < offset; index++) days.append(document.createElement("span"));
  for (const day of calendar.days) {
    const events = dayEvents(day);
    const button = document.createElement("button");
    const dateLabel = shortDate.format(new Date(day.date));
    button.className = day.production || [0, 6].includes(new Date(day.date).getUTCDay())
      ? "day off" : "day";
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
    button.setAttribute("aria-haspopup", "dialog");
    button.append(badges);
    button.addEventListener("click", () => {
      if (!loading && !saving) openDay(day);
    });
    days.append(button);
  }
  const tasks = element("tasks");
  tasks.replaceChildren();
  for (const task of calendar.tasks) {
    addItem(tasks, task.done ? `✓ ${task.title}` : task.title, task.details, task.done);
  }
  if (!tasks.children.length) addItem(tasks, "На этот месяц задач пока нет");

  const people = element("people");
  people.replaceChildren();
  for (const person of calendar.members.filter(person => person.id !== calendar.member.id)) {
    const label = document.createElement("label");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.name = "people";
    input.value = person.id;
    label.append(input, person.name);
    people.append(label);
  }
}

async function renderReview(year) {
  const button = element("open-review");
  button.hidden = true;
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
  button.hidden = false;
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
    if (calendar) syncMonthSelectors();
    updateButtons();
  }
}

function syncMonthSelectors() {
  const [year, month] = calendar.month.split("-");
  const start = Math.max(1, Number(year) - 10);
  const end = Math.min(9999, Number(year) + 10);
  const years = [];
  for (let number = start; number <= end; number++) {
    years.push(new Option(String(number), String(number).padStart(4, "0")));
  }
  yearSelect.replaceChildren(...years);
  yearSelect.value = year;
  monthSelect.value = month;
}

function updateButtons() {
  const busy = loading || saving;
  element("prev").disabled = busy || !calendar || calendar.month === "0001-01";
  element("next").disabled = busy || !calendar || calendar.month === "9999-12";
  monthSelect.disabled = busy || !calendar;
  yearSelect.disabled = busy || !calendar;
  for (const form of [planForm, meetingForm]) {
    form.querySelector("button.primary").disabled = busy;
  }
}

function moveMonth(offset) {
  const date = new Date(`${calendar.month}-01`);
  date.setUTCMonth(date.getUTCMonth() + offset);
  loadMonth(date.toISOString().slice(0, 7));
}

element("prev").addEventListener("click", () => moveMonth(-1));
element("next").addEventListener("click", () => moveMonth(1));
for (let index = 0; index < 12; index++) {
  const name = monthName.format(new Date(Date.UTC(2000, index, 1)));
  monthSelect.add(new Option(name[0].toUpperCase() + name.slice(1), String(index + 1).padStart(2, "0")));
}
for (const select of [monthSelect, yearSelect]) {
  select.addEventListener("change", () => loadMonth(`${yearSelect.value}-${monthSelect.value}`));
}
element("open-tasks").addEventListener("click", () => element("tasks-dialog").showModal());
element("open-review").addEventListener("click", () => element("review-dialog").showModal());
element("add-plan").addEventListener("click", () => showDayForm(planForm));
element("add-meeting").addEventListener("click", () => showDayForm(meetingForm));

for (const button of document.querySelectorAll("[data-close]")) {
  button.addEventListener("click", () => button.closest("dialog").close());
}
for (const button of document.querySelectorAll("[data-cancel]")) {
  button.addEventListener("click", () => {
    const trigger = button.form === planForm ? "add-plan" : "add-meeting";
    showDayForm(null);
    element(trigger).focus();
  });
}
dayDialog.addEventListener("close", () => {
  element("days").querySelector(`[data-date="${selected}"]`)?.focus();
});

function handleDayForm(form, url, collection, message) {
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (loading || saving) return;
    const data = new FormData(form);
    const date = selected;
    data.set("date", date);
    saving = true;
    updateButtons();
    dayStatus.textContent = "";
    try {
      const item = await request(url, { method: "POST", body: data });
      calendar[collection].push(item);
      renderCalendar();
      if (dayDialog.open && selected === date) {
        showDayEvents(calendar.days.find(day => day.date === date));
        showDayForm(null);
        dayStatus.textContent = message;
        dayDialog.querySelector("[data-close]").focus();
      }
      if (collection === "meetings") {
        await renderReview(calendar.month.slice(0, 4)).catch(error => {
          calendarStatus.textContent = error.message;
        });
      }
    } catch (error) {
      if (dayDialog.open && selected === date) dayStatus.textContent = error.message;
    } finally {
      saving = false;
      updateButtons();
    }
  });
}
handleDayForm(planForm, "/api/plans/", "plans", "Задача сохранена.");
handleDayForm(meetingForm, "/api/meetings/", "meetings", "Встреча сохранена.");

telegram?.ready();
if (telegram?.initData) {
  loadMonth();
} else {
  calendarStatus.textContent = "Откройте календарь через кнопку меню бота в Telegram.";
}
