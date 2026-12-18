"use strict";

let initData = launchData;
const element = id => document.getElementById(id);
const dayDialog = element("day-dialog");
const planForm = element("plan-form");
const meetingForm = element("meeting-form");
const editForm = element("edit-form");
const overview = element("overview");
const dayStatus = element("day-status");
const calendarStatus = element("status");
const shortDate = new Intl.DateTimeFormat("ru", { day: "numeric", month: "long", timeZone: "UTC" });
const monthName = new Intl.DateTimeFormat("ru", { month: "long", timeZone: "UTC" });
const monthButton = element("month");
const yearButton = element("year");
const markers = {
  holiday: "Праздник или перенос", vacation: "Отпуск", plan: "План",
  birthday: "День рождения", anniversary: "Годовщина", meeting: "Встреча",
};
let calendar;
let selected;
let loading = false;
let saving = false;
let level = "days";
let browseYear;
let edit;
let suppressTapUntil = 0;
const monthLabels = Array.from({length: 12}, (_, index) => {
  const name = monthName.format(new Date(Date.UTC(2000, index, 1)));
  return name[0].toUpperCase() + name.slice(1);
});

async function request(url, options = {}) {
  let response;
  let data;
  try {
    response = await fetch(url, {
      ...options,
      headers: { "X-Telegram-Init-Data": initData },
    });
    data = await response.json();
  } catch {
    throw new Error("Сервер календаря недоступен. Попробуйте ещё раз.");
  }
  if (!response.ok) {
    if (response.status === 401 || response.status === 403) {
      element("app").hidden = true;
      element("dashboard").hidden = true;
      for (const dialog of document.querySelectorAll("dialog[open]")) dialog.close();
      calendarStatus.textContent = data.error;
    }
    const errors = Object.values(data.fields || {}).flat().map(error => error.message);
    throw new Error(errors.join(" ") || data.error);
  }
  return data;
}

function addItem(list, title, detail = "", editable = null) {
  const item = document.createElement("li");
  const name = document.createElement("strong");
  name.textContent = title;
  if (editable) {
    const button = document.createElement("button");
    button.className = "event-edit";
    button.setAttribute("aria-label", `Редактировать · ${title}`);
    button.append(name);
    button.addEventListener("click", () => openEditor(editable));
    item.append(button);
  } else {
    item.append(name);
  }
  if (detail) {
    const paragraph = document.createElement("p");
    paragraph.textContent = detail;
    item.append(paragraph);
  }
  list.append(item);
  return item;
}

function dayEvents(day, data = calendar) {
  const events = [];
  if (day.production) {
    const marker = day.production.kind === "weekend" ? "" : "holiday";
    events.push([marker, day.production.label]);
  }
  for (const vacation of data.vacations) {
    if (vacation.start <= day.date && day.date <= vacation.end) {
      const range = [vacation.start, vacation.end].map(date => shortDate.format(new Date(date)));
      const detail = [range.join(" — "), vacation.note].filter(Boolean).join(" · ");
      events.push(["vacation", `Отпуск · ${vacation.name}`, detail, vacation.edit]);
    }
  }
  for (const plan of data.plans.filter(plan => plan.date === day.date)) {
    const detail = [plan.done ? "Выполнено" : "", plan.time, plan.place, plan.details].filter(Boolean).join("\n");
    events.push(["plan", plan.title, detail, plan.edit]);
  }
  for (const birthday of data.birthdays.filter(person => person.date === day.date)) {
    events.push(["birthday", `День рождения · ${birthday.name}`, "", birthday.edit]);
  }
  for (const anniversary of (data.anniversaries || []).filter(item => item.date === day.date)) {
    events.push(["anniversary", anniversary.name, "", anniversary.edit]);
  }
  for (const meeting of data.meetings.filter(meeting => meeting.date === day.date)) {
    events.push(["meeting", `Встреча · ${meeting.title || meeting.place}`, [meeting.time, meeting.place && meeting.place !== meeting.title ? meeting.place : "", [meeting.author, ...meeting.people].join(", ")].filter(Boolean).join(" · "), meeting.edit]);
  }
  return events;
}

function showDayEvents(day) {
  const list = element("agenda");
  list.replaceChildren();
  for (const [, title, detail, editable] of dayEvents(day)) {
    const item = addItem(list, title, detail, editable);
    if (editable?.kind !== "plan") continue;
    item.classList.add("plan-row");
    const button = document.createElement("button");
    button.type = "button";
    button.className = "secondary plan-toggle";
    button.dataset.planId = editable.id;
    button.textContent = editable.done ? "Вернуть" : "Готово";
    button.setAttribute("aria-label", `${button.textContent} · ${title}`);
    button.addEventListener("click", () => togglePlanCompletion(editable, button, day.date));
    item.append(button);
  }
  if (!list.children.length) addItem(list, "На этот день записей пока нет");
}

async function togglePlanCompletion(plan, button, date) {
  if (saving || loading) return;
  saving = true;
  button.disabled = true;
  updateButtons();
  dayStatus.textContent = "";
  const body = new FormData();
  body.set("done", String(!plan.done));
  try {
    const result = await request(`/api/plans/${plan.id}/completion/`, {method: "POST", body});
    const current = calendar.plans.find(item => item.edit.id === plan.id);
    current.done = current.edit.done = result.done;
    await loadMonth(calendar.month);
    if (dayDialog.open && selected === date) {
      showDayEvents(calendar.days.find(day => day.date === date));
      element("agenda").querySelector(`[data-plan-id="${plan.id}"]`)?.focus();
    }
  } catch (error) {
    dayStatus.textContent = error.message;
  } finally {
    saving = false;
    button.disabled = false;
    updateButtons();
  }
}

function showDayForm(form) {
  planForm.hidden = form !== planForm;
  meetingForm.hidden = form !== meetingForm;
  editForm.hidden = form !== editForm;
  element("day-actions").hidden = Boolean(form);
  dayStatus.textContent = "";
  if (form === editForm) dayDialog.querySelector("[data-close]").focus();
  else if (form) form.querySelector("input, textarea").focus();
}

function openDay(day) {
  selected = day.date;
  element("selected-date").textContent = shortDate.format(new Date(day.date));
  showDayEvents(day);
  planForm.reset();
  meetingForm.reset();
  renderMeetingPicker(element("people"), []);
  showDayForm(null);
  if (!dayDialog.open) dayDialog.showModal();
}

function monthPanel(data) {
  const first = new Date(data.days[0].date);
  const panel = makePeriodPanel(data.month, monthLabels[Number(data.month.slice(5)) - 1]);
  const days = document.createElement("div");
  days.className = "days";
  panel.append(days);
  const offset = (first.getUTCDay() + 6) % 7;
  for (let index = 0; index < offset; index++) addBlankDay(days);
  for (const day of data.days) {
    const events = dayEvents(day, data);
    const button = document.createElement("button");
    const dateLabel = shortDate.format(new Date(day.date));
    button.className = day.production || [0, 6].includes(new Date(day.date).getUTCDay())
      ? "day off" : "day";
    button.dataset.date = day.date;
    const number = document.createElement("span");
    number.className = "day-number";
    number.textContent = Number(day.date.slice(-2));
    button.append(number);
    if (day.date === data.today) button.setAttribute("aria-current", "date");
    const badges = document.createElement("span");
    badges.className = "marks";
    badges.setAttribute("aria-hidden", "true");
    const kinds = events.map(event => event[0]).filter(Boolean);
    for (const kind of kinds.slice(0, 10)) {
      const badge = document.createElement("span");
      badge.className = kind;
      badges.append(badge);
    }
    const eventLabels = [...new Set(kinds)].map(kind => markers[kind]);
    button.setAttribute("aria-label", [dateLabel, ...eventLabels].join(", "));
    button.setAttribute("aria-haspopup", "dialog");
    button.append(badges);
    button.addEventListener("click", () => {
      if (!loading && !saving && Date.now() >= suppressTapUntil) {
        calendar = panel.calendarData;
        updateStreamHeader();
        openDay(day);
      }
    });
    days.append(button);
  }
  while (days.children.length % 7) addBlankDay(days);
  const cells = [...days.children];
  for (let index = 0; index < cells.length; index += 7) {
    const week = document.createElement("div");
    week.className = "calendar-week";
    week.append(...cells.slice(index, index + 7));
    days.append(week);
  }
  panel.calendarData = data;
  mountDrawing(panel, data.month);
  return panel;
}

const monthStream = element("days");
let streamEpoch = 0;
const pendingPeriods = new Set();

function makePeriodPanel(period, title) {
  const panel = document.createElement("section");
  panel.className = "calendar-period";
  panel.dataset.period = period;
  const heading = document.createElement("h2");
  heading.className = "period-heading";
  heading.textContent = title;
  panel.append(heading);
  return panel;
}

function renderCalendar() {
  const existing = monthStream.querySelector(`[data-period="${calendar.month}"]`);
  if (existing) {
    clearDrawingLayers(existing);
    existing.replaceWith(monthPanel(calendar));
  } else {
    streamEpoch++;
    clearDrawingLayers(monthStream);
    monthStream.replaceChildren(monthPanel(calendar));
    monthStream.scrollTop = 0;
  }
}

function checkedAdjacentMonth(period, offset) {
  const month = new Date(`${period}-01`);
  month.setUTCMonth(month.getUTCMonth() + offset);
  return month.getUTCFullYear() >= 1 && month.getUTCFullYear() <= 9999 ? month.toISOString().slice(0, 7) : null;
}

function visiblePeriod(stream) {
  const top = stream.getBoundingClientRect().top + 8;
  return [...stream.children].find(panel => panel.getBoundingClientRect().bottom > top)
    || stream.firstElementChild;
}

function updateStreamHeader() {
  const panel = visiblePeriod(level === "days" ? monthStream : overview);
  if (!panel?.dataset.period) return;
  const period = panel.dataset.period;
  let headerPeriod = period;
  if (level === "days") {
    const weeks = panel.querySelectorAll(".calendar-week");
    const lastTwoWeeks = weeks[weeks.length - 2];
    const next = panel.nextElementSibling;
    if (lastTwoWeeks && next?.dataset.period &&
        lastTwoWeeks.getBoundingClientRect().top <= monthStream.getBoundingClientRect().top + 8) {
      headerPeriod = next.dataset.period;
    }
    monthButton.textContent = monthLabels[Number(headerPeriod.slice(5)) - 1];
  } else {
    browseYear = Number(period);
  }
  yearButton.textContent = Number(headerPeriod.slice(0, 4));
  setDrawingPeriod(period);
}

async function extendStream(stream, direction) {
  const isMonth = stream === monthStream;
  const edge = direction < 0 ? stream.firstElementChild : stream.lastElementChild;
  if (!edge?.dataset.period) return;
  const next = isMonth ? checkedAdjacentMonth(edge.dataset.period, direction) : Number(edge.dataset.period) + direction;
  if (!next || (!isMonth && (next < 1 || next > 9999))) return;
  const period = isMonth ? next : String(next).padStart(4, "0");
  if (pendingPeriods.has(period) || stream.querySelector(`[data-period="${period}"]`)) return;
  pendingPeriods.add(period);
  const epoch = streamEpoch;
  try {
    const data = isMonth ? await request(`/api/calendar/?month=${period}`) : null;
    if (epoch !== streamEpoch || !edge.isConnected) return;
    const panel = isMonth ? monthPanel(data) : yearPanel(next);
    if (direction < 0) {
      const before = stream.scrollHeight;
      stream.prepend(panel);
      stream.scrollTop += stream.scrollHeight - before;
    } else {
      stream.append(panel);
    }
    if (stream.children.length > 9) {
      const discard = direction < 0 ? stream.lastElementChild : stream.firstElementChild;
      const bounds = stream.getBoundingClientRect();
      const boundsToDiscard = discard.getBoundingClientRect();
      if (boundsToDiscard.bottom < bounds.top || boundsToDiscard.top > bounds.bottom) {
        const before = stream.scrollHeight;
        clearDrawingLayers(discard);
        discard.remove();
        if (direction > 0) stream.scrollTop -= before - stream.scrollHeight;
      }
    }
    updateStreamHeader();
  } catch (error) {
    calendarStatus.textContent = error.message;
  } finally {
    pendingPeriods.delete(period);
  }
}

for (const stream of [monthStream, overview]) {
  stream.addEventListener("scroll", () => {
    if (stream.hidden || level === "years") return;
    updateStreamHeader();
    updateButtons();
    if (stream.scrollTop < 100) extendStream(stream, -1);
    if (stream.scrollHeight - stream.scrollTop - stream.clientHeight < 180) extendStream(stream, 1);
  }, {passive: true});
}

function renderMeetingPicker(container, selectedPeople) {
  const picker = document.createElement("div");
  picker.className = "guest-picker";
  renderGuestPicker(picker, calendar.meeting_options || [], selectedPeople);
  const label = document.createElement("label");
  const input = document.createElement("input");
  input.name = "new_contact";
  input.maxLength = 120;
  input.placeholder = "Имя";
  label.append("Добавить нового человека", input);
  container.replaceChildren(picker, label);
}

function renderGuestPicker(container, options, selectedPeople) {
  container.replaceChildren();
  const key = person => `${person.field}:${person.id}`;
  const names = new Map([...options, ...selectedPeople].map(person => [key(person), person]));
  const selectedIds = new Set(selectedPeople.map(key));
  if (!names.size) {
    container.textContent = "Список людей пока пуст.";
    return;
  }
  const select = document.createElement("select");
  select.setAttribute("aria-label", "Добавить человека");
  const chips = document.createElement("div");
  chips.className = "guest-chips";
  container.append(select, chips);

  function refresh() {
    select.replaceChildren(new Option("Добавить человека…", ""));
    chips.replaceChildren();
    for (const [id, {name, field, id: personId}] of names) {
      if (!selectedIds.has(id)) {
        select.add(new Option(name, id));
        continue;
      }
      const input = document.createElement("input");
      input.type = "hidden";
      input.name = field;
      input.value = personId;
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "guest-chip";
      remove.textContent = `${name} ×`;
      remove.setAttribute("aria-label", `Убрать: ${name}`);
      remove.addEventListener("click", () => {
        selectedIds.delete(id);
        refresh();
        select.focus();
      });
      chips.append(input, remove);
    }
    select.disabled = selectedIds.size === names.size;
    select.options[0].text = select.disabled ? "Все люди выбраны" : "Добавить человека…";
  }

  select.addEventListener("change", () => {
    if (names.has(select.value)) selectedIds.add(select.value);
    refresh();
  });
  refresh();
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
  calendarStatus.textContent = calendar ? "" : "Открываем календарь…";
  try {
    calendar = await request(month ? `/api/calendar/?month=${month}` : "/api/calendar/");
    calendarStatus.textContent = "";
    browseYear = Number(calendar.month.slice(0, 4));
    renderCalendar();
    renderNavigation();
    element("app").hidden = false;
    element("dashboard").hidden = false;
    renderUpcoming(calendar.upcoming || []);
    updateStreamHeader();
    extendStream(monthStream, -1);
    extendStream(monthStream, 1);
    await renderReview(calendar.month.slice(0, 4)).catch(error => {
      calendarStatus.textContent = error.message;
    });
    return !element("app").hidden;
  } catch (error) {
    calendarStatus.textContent = error.message || "Не удалось загрузить календарь.";
    return false;
  } finally {
    loading = false;
    if (calendar) renderNavigation();
    updateButtons();
  }
}

function renderUpcoming(events) {
  const list = element("upcoming-list");
  const scrollTop = list.scrollTop;
  list.replaceChildren();
  for (const item of events) {
    const date = shortDate.format(new Date(item.date));
    addItem(list, item.title, [date, item.time, item.people.join(", ")].filter(Boolean).join(" · "));
  }
  if (!events.length) addItem(list, "На ближайшие 7 дней записей нет.");
  list.scrollTop = scrollTop;
}

const highlightsByYear = new Map();
const highlightsPending = new Set();

async function loadYearHighlights(year) {
  if (highlightsByYear.has(year) || highlightsPending.has(year)) return;
  highlightsPending.add(year);
  try {
    const data = await request(`/api/year-highlights/${year}/`);
    highlightsByYear.set(year, data.days);
    const panel = overview.querySelector(`[data-period="${String(year).padStart(4, "0")}"]`);
    if (panel) {
      panel.querySelectorAll(".month-preview").forEach((preview, index) => {
        preview.replaceWith(monthPreview(year, index + 1));
      });
    }
  } catch (error) {
    calendarStatus.textContent = error.message;
  } finally {
    highlightsPending.delete(year);
  }
}

function addBlankDay(grid) {
  const blank = document.createElement("span");
  blank.className = "day-blank";
  blank.setAttribute("aria-hidden", "true");
  grid.append(blank);
}

function changeLevel(nextLevel) {
  if (loading || saving) return;
  if (level === "days") {
    const current = visiblePeriod(monthStream)?.dataset.period;
    if (current) browseYear = Number(current.slice(0, 4));
  }
  level = nextLevel;
  renderNavigation();
  updateButtons();
}

function showMonth(month) {
  level = "days";
  loadMonth(month);
}

function monthPreview(year, month) {
  const first = new Date(`${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-01`);
  const last = new Date(first);
  last.setUTCMonth(last.getUTCMonth() + 1, 0);
  const offset = (first.getUTCDay() + 6) % 7;
  const preview = document.createElement("span");
  preview.className = "month-preview";
  preview.setAttribute("aria-hidden", "true");
  for (let index = 0; index < 42; index++) {
    const cell = document.createElement("span");
    const day = index - offset + 1;
    if (day > 0 && day <= last.getUTCDate()) {
      cell.textContent = day;
      const date = first.toISOString().slice(0, 8) + String(day).padStart(2, "0");
      if (index % 7 >= 5) cell.classList.add("off");
      for (const kind of highlightsByYear.get(year)?.[date] || []) cell.classList.add(kind);
      if (date === calendar.today) cell.classList.add("today");
    }
    preview.append(cell);
  }
  return preview;
}

function yearPanel(year) {
  const period = String(year).padStart(4, "0");
  const panel = makePeriodPanel(period, year);
  const grid = document.createElement("div");
  grid.className = "year-grid";
  monthLabels.forEach((label, index) => {
    const button = document.createElement("button");
    button.textContent = label;
    button.className = "month-tile";
    button.append(monthPreview(year, index + 1));
    button.addEventListener("click", () => {
      if (Date.now() >= suppressTapUntil) showMonth(`${period}-${String(index + 1).padStart(2, "0")}`);
    });
    grid.append(button);
  });
  panel.append(grid);
  mountDrawing(panel, period);
  loadYearHighlights(year);
  return panel;
}

function renderNavigation() {
  const isDays = level === "days";
  const yearStart = Math.floor((browseYear - 1) / 12) * 12 + 1;
  monthStream.hidden = !isDays;
  element("weekdays").hidden = !isDays;
  element("dashboard").dataset.level = level;
  overview.hidden = isDays;
  monthButton.hidden = !isDays;
  drawingToggle.hidden = level === "years";
  drawingTools.hidden = level === "years" || !drawingEnabled;
  if (isDays) {
    updateStreamHeader();
    return;
  }
  if (level === "months") {
    const period = String(browseYear).padStart(4, "0");
    if (overview.querySelector(`[data-period="${period}"]`)) {
      updateStreamHeader();
      return;
    }
    streamEpoch++;
    clearDrawingLayers(overview);
    overview.replaceChildren(yearPanel(browseYear));
    overview.scrollTop = 0;
    updateStreamHeader();
    extendStream(overview, -1);
    extendStream(overview, 1);
    return;
  }
  streamEpoch++;
  clearDrawingLayers(overview);
  overview.replaceChildren();
  yearButton.textContent = `${yearStart}–${Math.min(yearStart + 11, 9999)}`;
  const grid = document.createElement("div");
  grid.className = "year-grid";
  for (let year = yearStart; year <= Math.min(yearStart + 11, 9999); year++) {
    const button = document.createElement("button");
    button.textContent = year;
    button.addEventListener("click", () => {
      browseYear = year;
      changeLevel("months");
    });
    grid.append(button);
  }
  overview.append(grid);
}

function updateButtons() {
  const busy = loading || saving;
  const yearStart = Math.floor((browseYear - 1) / 12) * 12 + 1;
  element("prev").disabled = busy || !calendar || (
    level === "days" ? calendar.month === "0001-01" : (level === "years" ? yearStart : browseYear) <= 1
  );
  element("next").disabled = busy || !calendar || (
    level === "days" ? calendar.month === "9999-12" : (level === "years" ? yearStart + 11 : browseYear) >= 9999
  );
  monthButton.disabled = busy || !calendar;
  yearButton.disabled = busy || !calendar;
  for (const form of [planForm, meetingForm, editForm]) {
    form.querySelector("button.primary").disabled = busy;
  }
}

function moveMonth(offset) {
  if (loading || saving) return;
  if (level === "years") {
    browseYear = Math.max(1, Math.min(9999, Math.floor((browseYear - 1) / 12) * 12 + 1 + offset * 12));
    renderNavigation();
    updateButtons();
    return;
  }
  const stream = level === "days" ? monthStream : overview;
  const current = visiblePeriod(stream);
  if (!current) return;
  const next = offset < 0 ? current.previousElementSibling : current.nextElementSibling;
  if (next) {
    next.scrollIntoView({block: "start"});
    updateStreamHeader();
  } else {
    extendStream(stream, offset).then(() => {
      const panel = offset < 0 ? current.previousElementSibling : current.nextElementSibling;
      panel?.scrollIntoView({block: "start"});
      updateStreamHeader();
    });
  }
}

element("prev").addEventListener("click", () => moveMonth(-1));
element("next").addEventListener("click", () => moveMonth(1));
monthButton.addEventListener("click", () => changeLevel("months"));
yearButton.addEventListener("click", () => changeLevel(level === "years" ? "months" : "years"));
element("open-review").addEventListener("click", () => element("review-dialog").showModal());
const statsDialog = element("meeting-stats-dialog");
const statsPerson = element("meeting-stats-person");
const statsCount = element("meeting-stats-count");
const statsList = element("meeting-stats-list");
let statsMeetings = [];
let statsRequest = 0;

function renderMeetingStats() {
  const meetings = statsPerson.value
    ? statsMeetings.filter(meeting => meeting.attendees.includes(statsPerson.value)) : statsMeetings;
  statsCount.textContent = statsPerson.value ? `Встреч: ${meetings.length}` : "";
  statsList.replaceChildren();
  for (const meeting of meetings) {
    addItem(statsList, meeting.title, [shortDate.format(new Date(meeting.date)), meeting.time].filter(Boolean).join(" · "));
  }
  if (!meetings.length) addItem(statsList, "Встреч пока нет.");
}

statsPerson.addEventListener("change", renderMeetingStats);
element("open-meeting-stats").addEventListener("click", async () => {
  const generation = ++statsRequest;
  statsPerson.replaceChildren(new Option("Все люди", ""));
  statsPerson.disabled = true;
  statsCount.textContent = "Загружаем встречи…";
  statsList.replaceChildren();
  statsDialog.showModal();
  try {
    const data = await request("/api/meeting-stats/2027/");
    if (generation !== statsRequest) return;
    statsMeetings = data.meetings;
    for (const person of data.people) statsPerson.add(new Option(person.name, person.id));
    statsPerson.disabled = false;
    renderMeetingStats();
  } catch (error) {
    if (generation === statsRequest) statsCount.textContent = error.message;
  }
});
element("add-plan").addEventListener("click", () => showDayForm(planForm));
element("add-meeting").addEventListener("click", () => showDayForm(meetingForm));

for (const button of document.querySelectorAll("[data-close]")) {
  button.addEventListener("click", () => button.closest("dialog").close());
}
for (const button of document.querySelectorAll("[data-cancel]")) {
  button.addEventListener("click", () => {
    const trigger = button.form === planForm ? "add-plan" : "add-meeting";
    showDayForm(null);
    if (button.form === editForm) dayDialog.querySelector("[data-close]").focus();
    else element(trigger).focus();
  });
}
dayDialog.addEventListener("close", () => {
  element("days").querySelector(`[data-date="${selected}"]`)?.focus();
});

for (const shade of document.querySelectorAll(".dialog-shade")) {
  shade.addEventListener("click", () => shade.closest("dialog").close());
}

let pinchStart = 0;
let pinchScale = 1;
function touchDistance(touches) {
  return Math.hypot(touches[0].clientX - touches[1].clientX, touches[0].clientY - touches[1].clientY);
}
const calendarCard = element("app");
calendarCard.addEventListener("touchstart", event => {
  if (!drawingEnabled && event.touches.length === 2 && event.target.closest(".calendar-stream, .overview")) {
    pinchStart = touchDistance(event.touches);
    pinchScale = 1;
  }
}, {passive: true});
calendarCard.addEventListener("touchmove", event => {
  if (pinchStart && event.touches.length === 2) {
    if (event.cancelable) event.preventDefault();
    pinchScale = touchDistance(event.touches) / pinchStart;
  }
}, {passive: false});
calendarCard.addEventListener("touchend", event => {
  if (!pinchStart || event.touches.length >= 2) return;
  pinchStart = 0;
  suppressTapUntil = Date.now() + 350;
  if (loading || saving) return;
  if (pinchScale < .84 && level !== "years") changeLevel(level === "days" ? "months" : "years");
  if (pinchScale > 1.18 && level === "years") changeLevel("months");
  else if (pinchScale > 1.18 && level === "months") {
    showMonth(`${String(browseYear).padStart(4, "0")}-${calendar.month.slice(5)}`);
  }
});
calendarCard.addEventListener("touchcancel", () => {
  pinchStart = 0;
});

const EDIT_LABELS = {
  date: ["Дата", "date"], time: ["Время (необязательно)", "time"], title: ["Задача", "text", 200], details: ["Подробности", "textarea"],
  name: ["Имя или название", "text", 120], month: ["Месяц", "number", 12], day: ["День", "number", 31],
  birthday: ["Дата рождения", "date"], place: ["Место", "text", 160],
  start: ["Начало", "date"], end: ["Конец", "date"], note: ["Комментарий", "text", 200],
};

function openEditor(item) {
  if (saving || loading) return;
  edit = item;
  element("edit-done-option").hidden = item.kind !== "plan";
  element("edit-done").checked = Boolean(item.done);
  element("delete-event").hidden = !["plan", "meeting"].includes(item.kind);
  element("delete-confirmation").hidden = true;
  const fields = element("edit-fields");
  fields.replaceChildren();
  for (const [key, value] of Object.entries(item.fields)) {
    if (key === "contacts") continue;
    if (key === "people" || key === "guests") {
      if (key === "people" && !value.length) continue;
      const group = document.createElement("fieldset");
      const legend = document.createElement("legend");
      legend.textContent = key === "guests" ? "С кем" : "Участники старой записи";
      const picker = document.createElement("div");
      picker.className = "guest-picker";
      if (key === "guests") {
        const selectedPeople = [
          ...value.map(person => ({...person, field: "guests"})),
          ...(item.fields.contacts || []).map(person => ({...person, field: "contacts"})),
        ];
        renderMeetingPicker(picker, selectedPeople);
      } else {
        const legacy = value.map(person => ({...person, field: "people"}));
        renderGuestPicker(picker, legacy, legacy);
      }
      group.append(legend, picker);
      fields.append(group);
      continue;
    }
    const [caption, type, limit] = EDIT_LABELS[key];
    const fieldLabel = item.kind === "plan" && key === "place" ? "Адрес" : caption;
    const label = document.createElement("label");
    const input = document.createElement(type === "textarea" ? "textarea" : "input");
    if (type !== "textarea") input.type = type;
    input.name = key;
    input.value = value ?? "";
    input.required = !["details", "note", "place", "time"].includes(key) && !(item.kind === "meeting" && key === "title");
    if (type === "number") {
      input.min = 1;
      input.max = limit;
    }
    if (type === "text") input.maxLength = limit;
    label.append(item.kind === "meeting" && key === "title" ? "Название встречи" : fieldLabel, input);
    fields.append(label);
  }
  showDayForm(editForm);
}

editForm.addEventListener("submit", async event => {
  event.preventDefault();
  if (loading || saving) return;
  const data = new FormData(editForm);
  if (edit.kind === "plan") data.set("done", String(element("edit-done").checked));
  const day = data.get("date") || selected;
  saving = true;
  updateButtons();
  dayStatus.textContent = "";
  try {
    await request(`/api/events/${edit.kind}/${edit.id}/`, {method: "POST", body: data});
    highlightsByYear.clear();
    const refreshed = await loadMonth(day.slice(0, 7));
    if (dayDialog.open) {
      const updatedDay = refreshed && calendar.days.find(item => item.date === day);
      if (updatedDay) {
        openDay(updatedDay);
        dayDialog.querySelector("[data-close]").focus();
      }
      if (!updatedDay) showDayForm(null);
      dayStatus.textContent = refreshed ? "Изменения сохранены." : "Изменения сохранены. Откройте день заново, чтобы обновить список.";
    }
  } catch (error) {
    dayStatus.textContent = error.message;
  } finally {
    saving = false;
    updateButtons();
  }
});

element("delete-event").addEventListener("click", () => {
  element("delete-confirmation").hidden = false;
  element("cancel-delete").focus();
});
element("cancel-delete").addEventListener("click", () => {
  element("delete-confirmation").hidden = true;
  element("delete-event").focus();
});
element("confirm-delete").addEventListener("click", async () => {
  if (saving || loading) return;
  saving = true;
  updateButtons();
  dayStatus.textContent = "";
  try {
    await request(`/api/events/${edit.kind}/${edit.id}/`, {method: "DELETE"});
    const key = edit.kind === "plan" ? "plans" : "meetings";
    calendar[key] = calendar[key].filter(item => item.edit.id !== edit.id);
    renderCalendar();
    await loadMonth(calendar.month);
    if (dayDialog.open) {
      openDay(calendar.days.find(day => day.date === selected));
      dayStatus.textContent = "Запись удалена.";
      dayDialog.querySelector("[data-close]").focus();
    }
  } catch (error) {
    dayStatus.textContent = error.message;
  } finally {
    saving = false;
    updateButtons();
  }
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
      const refreshed = await loadMonth(calendar.month);
      if (!refreshed && !element("app").hidden) {
        calendar[collection].push(item);
        renderCalendar();
      }
      if (dayDialog.open && selected === date) {
        showDayEvents(calendar.days.find(day => day.date === date));
        showDayForm(null);
        dayStatus.textContent = message;
        dayDialog.querySelector("[data-close]").focus();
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

function preferDesktopWindow(telegram) {
  if (!telegram?.initData || !telegram.isVersionAtLeast?.("8.0") || !telegram.exitFullscreen) return;
  const platform = telegram.platform;
  const desktopApp = ["tdesktop", "macos", "unigram"].includes(platform);
  const mobileBrowser = /Android|iPhone|iPad|Mobile/i.test(navigator.userAgent)
    || (/Macintosh/.test(navigator.userAgent) && navigator.maxTouchPoints > 1);
  const desktopWeb = ["web", "weba", "webk", "webz"].includes(platform) && !mobileBrowser;
  if (!desktopApp && !desktopWeb) return;
  if (telegram.isFullscreen) {
    telegram.exitFullscreen();
    return;
  }
  if (!telegram.onEvent || !telegram.offEvent) return;
  const exitOnLaunch = () => {
    if (telegram.isFullscreen) {
      telegram.offEvent("fullscreenChanged", exitOnLaunch);
      telegram.exitFullscreen();
    }
  };
  telegram.onEvent("fullscreenChanged", exitOnLaunch);
  setTimeout(() => telegram.offEvent("fullscreenChanged", exitOnLaunch), 2000);
}

function startCalendar() {
  const telegram = window.Telegram?.WebApp;
  initData = initData || telegram?.initData;
  if (!initData) {
    clearTimeout(launchTimer);
    calendarStatus.textContent = "Откройте календарь через кнопку меню бота в Telegram.";
    return;
  }
  loadMonth().finally(() => clearTimeout(launchTimer));
}

function configureTelegram() {
  const telegram = window.Telegram?.WebApp;
  if (!telegram) return;
  try {
    preferDesktopWindow(telegram);
    if (telegram.isVersionAtLeast?.("7.7")) telegram.disableVerticalSwipes?.();
  } catch {
    console.warn("Не удалось настроить окно Telegram.");
  }
}

// Даже async-скрипт задерживает событие load, которого может ждать WebView.
function loadTelegramSdk() {
  const script = document.createElement("script");
  script.src = "https://telegram.org/js/telegram-web-app.js";
  script.onload = () => {
    signalReady();
    configureTelegram();
    if (!initData) startCalendar();
  };
  script.onerror = () => {
    if (!initData) {
      clearTimeout(launchTimer);
      calendarStatus.textContent = "Не удалось подключиться к Telegram. Откройте календарь заново через бота.";
    }
  };
  document.head.append(script);
}

if (window.Telegram?.WebApp) {
  configureTelegram();
  startCalendar();
} else if (inTelegram) {
  if (launchData) startCalendar();
  window.addEventListener("load", loadTelegramSdk, {once: true});
} else {
  clearTimeout(launchTimer);
}
