const I18N = {
  ru: {
    "page-title": "Rezonyr HS Classifier",
    "files-title": "Файлы",
    "no-files": "Нет файлов",
    "console-empty": "Загрузите файл для начала классификации",
    "btn-stop": "Стоп",
    "dash-total": "Итого",
    "dash-current": "Текущий файл",
    "dash-rows": "Строк",
    "dash-verified": "Подтверждено",
    "dash-flagged": "На проверку",
    "dash-ai-time": "AI время",
    "dash-human-time": "Вручную",
    "btn-download": "Скачать",
    "modal-title": "Загрузить файл",
    "dropzone-text": "Перетащите файл сюда",
    "dropzone-or": "или",
    "dropzone-btn": "Выбрать файл",
    "btn-cancel-modal": "Отмена",
    "btn-start": "Начать",
    "custom-filename-placeholder": "Введите имя файла",
    "output-filename-label": "Имя выходного файла (необязательно):",
    "empty-title": "Как начать",
    "empty-step1": "Выберите систему кодов страны сверху",
    "empty-step2": "Нажмите <strong>+</strong> чтобы загрузить .xlsx файл",
    "empty-step3": "ИИ классифицирует каждый товар и присвоит коды",
    "status-ready": "Готов",
    "status-queued": "В очереди",
    "status-processing": "Обработка...",
    "status-done": "Готово",
    "status-failed": "Ошибка",
    "status-cancelled": "Остановлен",
  },
  en: {
    "page-title": "Rezonyr HS Classifier",
    "files-title": "Files",
    "no-files": "No files yet",
    "console-empty": "Upload a file to begin classification",
    "btn-stop": "Stop",
    "dash-total": "Total",
    "dash-current": "Current File",
    "dash-rows": "Rows",
    "dash-verified": "Verified",
    "dash-flagged": "Review",
    "dash-ai-time": "AI Time",
    "dash-human-time": "Manual",
    "btn-download": "Download",
    "modal-title": "Upload File",
    "dropzone-text": "Drag file here",
    "dropzone-or": "or",
    "dropzone-btn": "Choose file",
    "btn-cancel-modal": "Cancel",
    "btn-start": "Start",
    "custom-filename-placeholder": "Enter output file name",
    "output-filename-label": "Output file name (optional):",
    "empty-title": "How to start",
    "empty-step1": "Select a country code system above",
    "empty-step2": "Click <strong>+</strong> to upload your .xlsx file",
    "empty-step3": "AI will classify each product and assign HS codes",
    "status-ready": "Ready",
    "status-queued": "Queued",
    "status-processing": "Processing...",
    "status-done": "Done",
    "status-failed": "Failed",
    "status-cancelled": "Cancelled",
  },
};

const _urlLang = new URLSearchParams(window.location.search).get('lang');
let currentLang = (_urlLang === 'ru' || _urlLang === 'en') ? _urlLang : (localStorage.getItem("lang") || "en");

function setLang(lang) {
  currentLang = lang;
  localStorage.setItem("lang", lang);
  document.documentElement.lang = lang;

  const strings = I18N[lang] || I18N.en;

  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (strings[key] !== undefined) {
      if (el.getAttribute("data-i18n-html") !== null) {
        el.innerHTML = strings[key];
      } else {
        el.textContent = strings[key];
      }
    }
  });

  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
    const key = el.getAttribute("data-i18n-placeholder");
    if (strings[key] !== undefined) {
      el.placeholder = strings[key];
    }
  });

  if (strings["page-title"]) {
    document.title = strings["page-title"];
  }

  document.querySelectorAll(".lang-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.getAttribute("data-lang") === lang);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  setLang(currentLang);
});

window.addEventListener("message", (e) => {
  if (e.data?.type === 'dr-set-lang' && (e.data.lang === 'en' || e.data.lang === 'ru')) {
    setLang(e.data.lang);
  }
});
