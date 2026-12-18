"use strict";

// Telegram передаёт подписанную строку в URL запуска. Проверяет её только сервер.
const launchData = new URLSearchParams(location.hash.slice(1)).get("tgWebAppData");
const inTelegram = Boolean(launchData || window.Telegram?.WebApp || window.TelegramWebviewProxy
  || window.external?.notify || window.parent !== window
  || new URLSearchParams(location.hash.slice(1)).has("tgWebAppVersion"));
const launchStatus = document.getElementById("status");

function signalReady() {
  try {
    if (window.Telegram?.WebApp) {
      window.Telegram.WebApp.ready();
    } else if (window.TelegramWebviewProxy) {
      window.TelegramWebviewProxy.postEvent("web_app_ready", "{}");
    } else {
      window.external?.notify?.(JSON.stringify({eventType: "web_app_ready", eventData: {}}));
    }
  } catch {
    console.warn("Не удалось сообщить Telegram о готовности календаря.");
  }
}

if (inTelegram) signalReady();
else launchStatus.textContent = "Откройте календарь через кнопку меню бота в Telegram.";

const launchTimer = setTimeout(() => {
  if (inTelegram && document.getElementById("dashboard").hidden) {
    launchStatus.textContent = "Календарь не загрузился. Проверьте подключение и откройте приложение заново.";
  }
}, 15000);
