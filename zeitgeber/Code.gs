/**
 * Preisradar-Zeitgeber: startet alle 5 Minuten die Aktualisierung bei GitHub.
 * Verschickt keine Nachrichten. Der GitHub-Schlüssel steht nur in den
 * Projekteinstellungen unter Skripteigenschaften als GITHUB_KEY.
 */
const ABLAUF = 'https://api.github.com/repos/H4rdy2099/preisradar/actions/workflows/preisradar.yml/dispatches';

/** Einmal ausführen. */
function einrichten() {
  starten(); // bricht ab, wenn der Schlüssel fehlt oder falsch ist
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('starten').timeBased().everyMinutes(5).create();
  console.log('Fertig: Die Website wird alle 5 Minuten aktualisiert.');
}

function starten() {
  const key = PropertiesService.getScriptProperties().getProperty('GITHUB_KEY');
  if (!key) throw new Error('GITHUB_KEY fehlt in den Skripteigenschaften.');
  const antwort = UrlFetchApp.fetch(ABLAUF, {
    method: 'post',
    contentType: 'application/json',
    headers: { Authorization: 'Bearer ' + key.trim(), Accept: 'application/vnd.github+json' },
    payload: JSON.stringify({ ref: 'main' }),
    muteHttpExceptions: true
  });
  const code = antwort.getResponseCode();
  if (code < 200 || code > 299) throw new Error('GitHub antwortet mit Fehler ' + code + '. Bitte den Schlüssel prüfen.');
}

/** Zum Ausschalten ausführen. */
function ausschalten() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
}
