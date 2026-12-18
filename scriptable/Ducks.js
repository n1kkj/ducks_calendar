// Scriptable • Календарь Лакиных. Запустите вручную для настройки.
const endpoint = "https://91.107.127.150/api/widget/";
const storage = "ducks.calendar.v1";
const months = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split(" ");
const weekdays = "Воскресенье Понедельник Вторник Среда Четверг Пятница Суббота".split(" ");
const small = config.widgetFamily === "small";
const red = "#ff453a";
const gray = "#aaaab2";

async function setup() {
  const saved = Keychain.contains(storage) ? JSON.parse(Keychain.get(storage)) : null;
  if (config.runsInWidget) return saved;
  const form = new Alert();
  form.title = "Календарь Лакиных";
  form.message = "Введите имя бота и личный ключ виджета. Токен бота здесь не нужен.";
  form.addTextField("Имя бота без @", saved ? saved.bot : "");
  form.addSecureTextField(saved ? "Пусто — оставить ключ" : "Ключ виджета", "");
  form.addAction("Проверить и сохранить");
  form.addCancelAction("Отмена");
  if (await form.presentAlert() < 0) return saved;
  const bot = form.textFieldValue(0).trim().replace(/^@/, "");
  const key = form.textFieldValue(1).trim() || (saved && saved.key);
  if (!/^[a-z0-9_]+$/i.test(bot) || !/^[a-zA-Z0-9_-]{43}$/.test(key)) {
    throw new Error("Проверьте имя бота и ключ виджета.");
  }
  return {bot, key};
}

function label(stack, value, size, color, bold = false) {
  const text = stack.addText(value);
  text.font = bold ? Font.boldSystemFont(size) : Font.mediumSystemFont(size);
  text.textColor = new Color(color);
  text.lineLimit = 1;
  text.minimumScaleFactor = 0.8;
}

async function main() {
  const user = await setup();
  const widget = new ListWidget();
  widget.backgroundColor = new Color("#000000");
  widget.setPadding(14, 15, 14, 15);
  let message = "Запустите скрипт в Scriptable";
  let meetings = [];
  if (user) {
    widget.url = "https://t.me/" + user.bot + "?startapp";
    const request = new Request(endpoint);
    request.headers = {Authorization: "Bearer " + user.key};
    request.timeoutInterval = 8;
    request.onRedirect = () => null;
    try {
      const data = await request.loadJSON();
      if (!Array.isArray(data.meetings)) throw new Error();
      meetings = data.meetings;
      message = "На неделю встреч нет";
      if (!config.runsInWidget) Keychain.set(storage, JSON.stringify(user));
    } catch {
      message = request.response && request.response.statusCode === 401
        ? "Проверьте ключ виджета" : "Сервер недоступен";
    }
  }

  // Дата по Москве (UTC+3), независимо от часового пояса телефона.
  const now = new Date(Date.now() + 3 * 3600000);
  const today = now.toISOString().slice(0, 10);
  const nextDay = Date.parse(today + "T00:00:00+03:00") + 86400000;
  widget.refreshAfterDate = new Date(Math.min(Date.now() + 30 * 60000, nextDay));
  const row = widget.addStack();
  row.centerAlignContent();
  const date = row.addStack();
  date.layoutVertically();
  label(date, months[now.getUTCMonth()].toUpperCase(), 14, red, true);
  label(date, String(now.getUTCDate()), small ? 48 : 56, "#ffffff", true);
  if (!small) label(date, weekdays[now.getUTCDay()], 12, gray);
  row.addSpacer();
  if (small) widget.addSpacer();
  const list = (small ? widget : row).addStack();
  list.layoutVertically();
  if (!small) list.size = new Size(172, 0);
  if (!meetings.length) label(list, message, 13, gray);
  for (const [index, item] of meetings.slice(0, small ? 1 : 3).entries()) {
    if (index) list.addSpacer(6);
    const day = item.date === today ? "Сегодня" : item.date.slice(5).split("-").reverse().join(".");
    label(list, [day, item.time].filter(Boolean).join(" · "), 11, red);
    label(list, item.title, 14, "#ffffff", true);
  }
  Script.setWidget(widget);
  if (!config.runsInWidget) await widget.presentMedium();
}

await main();
Script.complete();
