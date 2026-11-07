const SETTINGS = {
  sheetName: "Episodes",
  headers: [
    "synopsis",
    "language",
    "status",
    "series_id",
    "episode_id",
    "script",
    "review_url",
    "error",
  ],
  activeStatuses: new Set([
    "queued",
    "running",
    "review",
    "rejected",
    "failed",
  ]),
};

function configure() {
  const ui = SpreadsheetApp.getUi();
  const basePrompt = ui.prompt(
    "Writers Room API",
    "Enter the Render HTTPS URL, without a trailing slash:",
    ui.ButtonSet.OK_CANCEL,
  );
  if (basePrompt.getSelectedButton() !== ui.Button.OK) return;
  const baseUrl = basePrompt.getResponseText().trim().replace(/\/+$/, "");
  if (!/^https:\/\/[^/]+$/.test(baseUrl)) {
    ui.alert("Enter the HTTPS origin only, for example https://your-app.onrender.com");
    return;
  }

  const keyPrompt = ui.prompt(
    "Admin key",
    "Paste the rotated ADMIN_KEY. It will be stored in your User Properties, not in the Sheet.",
    ui.ButtonSet.OK_CANCEL,
  );
  if (keyPrompt.getSelectedButton() !== ui.Button.OK) return;
  const adminKey = keyPrompt.getResponseText().trim();
  if (!adminKey) {
    ui.alert("The admin key cannot be blank.");
    return;
  }
  PropertiesService.getUserProperties().setProperties({
    API_BASE_URL: baseUrl,
    ADMIN_KEY: adminKey,
  });
  ui.alert("API settings saved privately for your account.");
}

function setup() {
  const spreadsheet = SpreadsheetApp.getActiveSpreadsheet();
  const sheet = spreadsheet.getSheetByName(SETTINGS.sheetName);
  if (!sheet) {
    throw new Error('Create a sheet tab named "Episodes" before setup.');
  }
  requireConfig_();
  ScriptApp.getProjectTriggers().forEach((trigger) => {
    if (
      trigger.getHandlerFunction() === "handleQueueEdit" ||
      trigger.getHandlerFunction() === "syncQueuedRows"
    ) {
      ScriptApp.deleteTrigger(trigger);
    }
  });
  ScriptApp.newTrigger("handleQueueEdit")
    .forSpreadsheet(spreadsheet)
    .onEdit()
    .create();
  ScriptApp.newTrigger("syncQueuedRows").timeBased().everyMinutes(1).create();
  SpreadsheetApp.getUi().alert(
    "Installed: new synopsis edits are submitted, and active episodes sync every minute.",
  );
}

function handleQueueEdit(event) {
  if (!event || !event.range) return;
  const sheet = event.range.getSheet();
  if (
    sheet.getName() !== SETTINGS.sheetName ||
    event.range.getRow() === 1
  ) {
    return;
  }
  const columns = headerColumns_(sheet);
  if (event.range.getColumn() > columns.synopsis) return;
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;
  try {
    const firstRow = event.range.getRow();
    for (let offset = 0; offset < event.range.getNumRows(); offset += 1) {
      submitRow_(sheet, firstRow + offset, columns);
    }
  } finally {
    lock.releaseLock();
  }
}

function submitRow_(sheet, row, columns) {
  const values = sheet.getRange(row, 1, 1, sheet.getLastColumn()).getValues()[0];
  if (String(values[columns.status - 1] || "").trim()) return;

  const synopsis = String(values[columns.synopsis - 1] || "").trim();
  const language = String(values[columns.language - 1] || "hinglish")
    .trim()
    .toLowerCase();
  if (synopsis.length < 20 || synopsis.length > 800) {
    setCell_(sheet, row, columns, "error", "Synopsis must be 20–800 characters.");
    return;
  }
  if (!["hinglish", "hindi", "english"].includes(language)) {
    setCell_(sheet, row, columns, "error", "Language must be hinglish, hindi, or english.");
    return;
  }

  setCell_(sheet, row, columns, "status", "submitting");
  setCell_(sheet, row, columns, "error", "");
  try {
    const result = apiRequest_("/api/series", "post", {
      synopsis: synopsis,
      language: language,
    });
    setCell_(sheet, row, columns, "series_id", result.series_id);
    setCell_(sheet, row, columns, "episode_id", result.episode_id);
    setCell_(sheet, row, columns, "status", "queued");
    setCell_(
      sheet,
      row,
      columns,
      "review_url",
      apiBase_() + "/episodes/" + encodeURIComponent(result.episode_id),
    );
  } catch (error) {
    setCell_(sheet, row, columns, "status", "error");
    setCell_(sheet, row, columns, "error", String(error.message).slice(0, 400));
  }
}

function syncQueuedRows() {
  const sheet = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(
    SETTINGS.sheetName,
  );
  if (!sheet || sheet.getLastRow() < 2) return;
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;
  try {
    syncQueuedRowsLocked_(sheet);
  } finally {
    lock.releaseLock();
  }
}

function syncQueuedRowsLocked_(sheet) {
  const columns = headerColumns_(sheet);
  const rows = sheet
    .getRange(2, 1, sheet.getLastRow() - 1, sheet.getLastColumn())
    .getValues();

  rows.forEach((values, index) => {
    const row = index + 2;
    const episodeId = String(values[columns.episode_id - 1] || "").trim();
    const status = String(values[columns.status - 1] || "").trim().toLowerCase();
    if (!episodeId || !SETTINGS.activeStatuses.has(status)) return;
    syncRow_(sheet, row, columns, values, episodeId);
  });
}

function syncRow_(sheet, row, columns, values, episodeId) {
  let episode;
  try {
    episode = apiRequest_(
      "/api/episodes/" + encodeURIComponent(episodeId),
      "get",
    );
  } catch (error) {
    setCell_(sheet, row, columns, "error", String(error.message).slice(0, 400));
    return;
  }

  if (episode.status === "rejected" || episode.status === "failed") {
    const seriesId = String(values[columns.series_id - 1] || "").trim();
    try {
      const series = apiRequest_(
        "/api/series/" + encodeURIComponent(seriesId),
        "get",
      );
      const nextAttempt = (series.episodes || [])
        .filter((item) => item.number === episode.number)
        .sort((left, right) => right.attempt - left.attempt)[0];
      if (nextAttempt && nextAttempt.attempt > episode.attempt) {
        setCell_(sheet, row, columns, "episode_id", nextAttempt.id);
        setCell_(sheet, row, columns, "status", nextAttempt.status);
        setCell_(sheet, row, columns, "script", "");
        setCell_(sheet, row, columns, "error", nextAttempt.error || "");
        setCell_(
          sheet,
          row,
          columns,
          "review_url",
          apiBase_() + "/episodes/" + encodeURIComponent(nextAttempt.id),
        );
        return;
      }
    } catch (error) {
      setCell_(sheet, row, columns, "error", String(error.message).slice(0, 400));
      return;
    }
  }

  setCell_(sheet, row, columns, "status", episode.status);
  setCell_(sheet, row, columns, "error", episode.error || "");
  if (episode.final_script) {
    setCell_(sheet, row, columns, "script", episode.final_script);
  }
  setCell_(
    sheet,
    row,
    columns,
    "review_url",
    apiBase_() + "/episodes/" + encodeURIComponent(episodeId),
  );
}

function headerColumns_(sheet) {
  const headers = sheet
    .getRange(1, 1, 1, sheet.getLastColumn())
    .getValues()[0]
    .map((value) => String(value).trim().toLowerCase());
  const columns = {};
  const aliases = {
    script: ["script", "final_script"],
    review_url: ["review_url", "review_link"],
  };
  SETTINGS.headers.forEach((name) => {
    const acceptedNames = aliases[name] || [name];
    columns[name] =
      acceptedNames
        .map((alias) => headers.indexOf(alias) + 1)
        .find((column) => column > 0) || 0;
    if (!columns[name]) {
      throw new Error(
        'Missing column header "' + acceptedNames.join('" or "') + '".',
      );
    }
  });
  return columns;
}

function setCell_(sheet, row, columns, name, value) {
  sheet.getRange(row, columns[name]).setValue(value);
}

function apiBase_() {
  const baseUrl = PropertiesService.getUserProperties().getProperty("API_BASE_URL");
  if (!baseUrl) throw new Error("Run configure() first to set the API URL.");
  return baseUrl.replace(/\/+$/, "");
}

function requireConfig_() {
  const properties = PropertiesService.getUserProperties();
  if (!properties.getProperty("API_BASE_URL") || !properties.getProperty("ADMIN_KEY")) {
    throw new Error("Run configure() first to save the API URL and admin key.");
  }
}

function apiRequest_(path, method, payload) {
  const options = {
    method: method,
    muteHttpExceptions: true,
    headers: {},
  };
  if (method === "post") {
    options.contentType = "application/json";
    options.headers["X-Admin-Key"] = PropertiesService.getUserProperties()
      .getProperty("ADMIN_KEY");
    options.payload = JSON.stringify(payload || {});
  }
  const response = UrlFetchApp.fetch(apiBase_() + path, options);
  const status = response.getResponseCode();
  let data = {};
  try {
    data = JSON.parse(response.getContentText());
  } catch (_error) {
    throw new Error("API returned an unreadable response (HTTP " + status + ").");
  }
  if (status < 200 || status >= 300) {
    const detail = typeof data.detail === "string" ? data.detail : "API request failed.";
    throw new Error(detail + " (HTTP " + status + ")");
  }
  return data;
}
