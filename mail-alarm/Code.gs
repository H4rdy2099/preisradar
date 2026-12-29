/**
 * Preisradar: Mail-Alarme.
 * Speichert Anmeldungen erst nach Bestätigung per Mail und schreibt,
 * sobald ein passendes neues Angebot auf der Website steht.
 */
const SEITE = 'https://h4rdy2099.github.io/preisradar/';
const JE_ADRESSE = 10;        // Alarme je Mailadresse
const ANFRAGEN_JE_STUNDE = 30; // Schutz vor Missbrauch
const RESERVE = 10;           // so viele Mails des Tageslimits bleiben für dich frei

/** Einmal ausführen: prüft danach alle 10 Minuten auf neue Angebote. */
function einrichten() {
  ScriptApp.getProjectTriggers().forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('pruefen').timeBased().everyMinutes(10).create();
  PropertiesService.getScriptProperties().setProperty('stand', String(Date.now() / 1000));
}

function doPost(e) {
  let antwort;
  try {
    antwort = anmelden(JSON.parse(e.postData.contents));
  } catch (fehler) {
    antwort = { ok: false, text: 'Das hat nicht geklappt. Versuch es später noch einmal.' };
  }
  return ContentService.createTextOutput(JSON.stringify(antwort))
    .setMimeType(ContentService.MimeType.JSON);
}

function anmelden(d) {
  const mail = String(d.mail || '').trim().toLowerCase();
  const artikel = String(d.artikel || '').replace(/[\u0000-\u001f<>]/g, ' ').replace(/\s+/g, ' ').trim();
  const fertig = { ok: true, text: 'Fast geschafft: Bestätige den Alarm über den Link in der Mail. Schau auch im Spam-Ordner nach.' };
  if (d.website) return fertig; // Falle für Bots
  if (!/^[^\s@,;<>"']{1,64}@[a-z0-9.-]{1,190}\.[a-z]{2,24}$/.test(mail)) return { ok: false, text: 'Bitte gib eine gültige E-Mail-Adresse ein.' };
  if (artikel.length < 2 || artikel.length > 60) return { ok: false, text: 'Bitte gib einen Artikel mit 2 bis 60 Zeichen ein.' };
  if (/https?:|www\./i.test(artikel)) return { ok: false, text: 'Bitte gib nur den Namen des Artikels ein.' };
  const sperre = LockService.getScriptLock();
  sperre.waitLock(10000);
  try {
    const cache = CacheService.getScriptCache();
    const zahl = Number(cache.get('anfragen') || 0);
    if (zahl >= ANFRAGEN_JE_STUNDE || MailApp.getRemainingDailyQuota() <= RESERVE) return { ok: false, text: 'Gerade gibt es zu viele Anmeldungen. Versuch es morgen noch einmal.' };
    const alle = alarme().filter(a => a.mail === mail);
    if (alle.length >= JE_ADRESSE) return { ok: false, text: 'Für diese Adresse gibt es schon 10 Alarme.' };
    // Gleiche Antwort, damit niemand herausfindet, wer angemeldet ist.
    if (alle.some(a => a.artikel.toLowerCase() === artikel.toLowerCase())) return fertig;
    if (alle.filter(a => !a.aktiv).length >= 3) return fertig;
    cache.put('anfragen', String(zahl + 1), 3600);
    const id = Utilities.getUuid();
    speichern({ id: id, mail: mail, artikel: artikel, aktiv: false, zeit: Date.now() });
    sende(mail, 'Preisradar: Alarm bestätigen',
      'Hallo,\n\nfür diese Adresse wurde ein Angebots-Alarm für „' + artikel + '“ angelegt.\n\nBestätigen:\n' + link('ok', id) +
      '\n\nWenn du das nicht warst, ignoriere diese Mail. Die Anmeldung wird nach 2 Tagen gelöscht.');
    return fertig;
  } finally {
    sperre.releaseLock();
  }
}

function doGet(e) {
  const p = (e && e.parameter) || {};
  const id = String(p.ok || p.ja || p.weg || p.loeschen || '');
  const a = /^[0-9a-f-]{36}$/.test(id) ? lesen(id) : null;
  if (!a) return seite('Preisradar', 'Diesen Alarm gibt es nicht oder er wurde schon gelöscht.');
  // Zwei Schritte, weil manche Mailprogramme Links vorab öffnen.
  if (p.ok) return seite('Alarm bestätigen', 'Du bekommst eine Mail, sobald „' + a.artikel + '“ im Angebot ist.', link('ja', id), 'Alarm einschalten');
  if (p.weg) return seite('Alarm löschen', 'Der Alarm für „' + a.artikel + '“ und deine Adresse werden gelöscht.', link('loeschen', id), 'Alarm löschen');
  if (p.loeschen) {
    PropertiesService.getScriptProperties().deleteProperty('a_' + id);
    return seite('Gelöscht', 'Du bekommst keine Mails mehr zu „' + a.artikel + '“.');
  }
  if (!a.aktiv) {
    a.aktiv = true;
    speichern(a);
    const jetzt = hole().deals.filter(d => passt(a.artikel, d));
    if (jetzt.length) melde(a, jetzt);
  }
  return seite('Alarm ist an', 'Wir schreiben dir, sobald „' + a.artikel + '“ im Angebot ist.');
}

/** Läuft alle 10 Minuten. */
function pruefen() {
  const props = PropertiesService.getScriptProperties();
  const alle = alarme();
  alle.filter(a => !a.aktiv && Date.now() - a.zeit > 2 * 86400000).forEach(a => props.deleteProperty('a_' + a.id));
  const daten = hole();
  const letzter = Number(props.getProperty('stand') || 0);
  if (daten.jetzt <= letzter) return;
  const neu = daten.deals.filter(d => d.entdeckt > letzter);
  const wartet = [];
  if (neu.length) alle.filter(a => a.aktiv).forEach(a => {
    const treffer = neu.filter(d => passt(a.artikel, d));
    if (!treffer.length) return;
    if (MailApp.getRemainingDailyQuota() > 0) melde(a, treffer); else wartet.push(a.id);
  });
  if (wartet.length) console.warn(wartet.length + ' Alarme nicht verschickt, Tageslimit erreicht');
  props.setProperty('stand', String(daten.jetzt));
}

function hole() {
  return JSON.parse(UrlFetchApp.fetch(SEITE + 'stand.json?t=' + Date.now()).getContentText());
}

/** Alle Wörter müssen vorkommen. „RTX 5070“ meldet auch die 5070 Ti. */
function passt(artikel, d) {
  const text = (d.titel + ' ' + d.marke + ' ' + d.kategorie).toLowerCase();
  if (artikel.toLowerCase() === 'preisfehler') return d.alarm;
  return artikel.toLowerCase().split(/\s+/).every(w => text.indexOf(w) >= 0);
}

function melde(a, deals) {
  const zeilen = deals.slice().sort((x, y) => (y.prozent || 0) - (x.prozent || 0)).slice(0, 8).map(d =>
    d.titel + '\n' + (d.preis == null ? 'Preis im Angebot' : euro(d.preis)) +
    (d.vorher ? ' statt ' + euro(d.vorher) + ' (−' + d.prozent + ' %)' : '') + ' bei ' + d.haendler + '\n' + d.link);
  sende(a.mail, 'Im Angebot: ' + a.artikel, 'Hallo,\n\n„' + a.artikel + '“ ist im Angebot:\n\n' + zeilen.join('\n\n') +
    '\n\nPreise können sich schnell ändern. Alle Angebote: ' + SEITE + '\n\nAlarm löschen: ' + link('weg', a.id));
}

function euro(n) {
  return n.toFixed(2).replace('.', ',').replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ' €';
}
function sende(an, betreff, text) {
  MailApp.sendEmail({ to: an, subject: betreff, body: text, name: 'Preisradar' });
}
function link(art, id) {
  return ScriptApp.getService().getUrl() + '?' + art + '=' + id;
}
function alarme() {
  const p = PropertiesService.getScriptProperties().getProperties();
  return Object.keys(p).filter(k => k.indexOf('a_') === 0).map(k => JSON.parse(p[k]));
}
function lesen(id) {
  const t = PropertiesService.getScriptProperties().getProperty('a_' + id);
  return t ? JSON.parse(t) : null;
}
function speichern(a) {
  PropertiesService.getScriptProperties().setProperty('a_' + a.id, JSON.stringify(a));
}
function seite(titel, text, ziel, knopf) {
  const s = t => String(t).replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  return HtmlService.createHtmlOutput('<!DOCTYPE html><meta name="viewport" content="width=device-width"><body style="margin:0;font:18px/1.5 system-ui,sans-serif;background:#1f3bff;color:#fff;display:grid;place-items:center;min-height:100vh"><main style="max-width:460px;padding:32px"><h1>' + s(titel) + '</h1><p>' + s(text) + '</p>' +
    (ziel ? '<p><a target="_top" href="' + s(ziel) + '" style="display:inline-block;background:#fff;color:#0c0e14;padding:12px 22px;border-radius:14px;text-decoration:none;font-weight:600">' + s(knopf) + '</a></p>' : '') +
    '<p><a target="_top" style="color:#fff" href="' + SEITE + '">Zum Preisradar</a></p></main></body>').setTitle(titel + ' | Preisradar');
}
