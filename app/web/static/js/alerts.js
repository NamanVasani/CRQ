// Exploit alerts (S8-T1): newly KEV-listed weaknesses that match this organisation's findings.
// S8-T2: each user chooses where alerts reach them (e-mail, Telegram) and can send a test message.
// Plain JavaScript; server text goes in with textContent (never as HTML).
'use strict';

(() => {
  const q = selector => document.querySelector(selector);
  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };

  async function load() {
    try {
      const data = await (await fetch('/api/alerts?limit=50')).json();
      const body = q('#kev-alert-rows');
      body.replaceChildren();
      for (const alert of data.alerts) {
        const row = make('tr');
        const assets = make('td');
        for (const asset of alert.assets) {
          const line = make('div', '', `${asset.name}${asset.software.length ? ` (${asset.software.join(', ')})` : ''}: ${asset.label_text}`);
          assets.append(line);
        }
        const when = make('td', '', new Date(alert.created_at).toLocaleString());
        if (alert.messages_sent) when.append(make('div', 'hint', `${alert.messages_sent} message${alert.messages_sent === 1 ? '' : 's'} sent`));
        row.append(when, make('td', '', alert.cve_id), assets,
          make('td', '', alert.date_added || 'not given'));
        body.append(row);
      }
      q('#kev-alert-count').textContent = data.alerts.length ? `${data.alerts.length} alert${data.alerts.length === 1 ? '' : 's'}` : 'New attacks on your software';
      if (!data.alerts.length) {
        const row = make('tr');
        const cell = make('td', 'empty', 'No alerts yet. CRQ checks once a day.');
        cell.colSpan = 4;
        row.append(cell);
        body.append(row);
      }
    } catch (error) { /* the rest of the page still works */ }
  }

  const say = text => { q('#alert-channel-message').textContent = text; };

  async function call(method, url, body) {
    const options = { method, headers: {} };
    if (body !== undefined) {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
    const response = await fetch(url, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || data.detail || `failed (${response.status})`);
    return data;
  }

  async function loadChannels() {
    try {
      const data = await call('GET', '/api/alerts/channels');
      // FIX-M3: only channels this CRQ can really send on are shown; none ready = the card stays hidden.
      q('#alert-channels-card').hidden = !(data.ready.email || data.ready.telegram);
      for (const channel of ['email', 'telegram']) {
        const mine = data.channels[channel];
        q(`#${channel}-channel`).hidden = !data.ready[channel];
        q(`#${channel}-status`).textContent = mine ? (channel === 'email' ? `On: ${mine.destination}` : 'On: your chat is linked') : 'Off';
        q(`#${channel}-test`).hidden = !mine;
        q(`#${channel}-off`).hidden = !mine;
      }
      q('#email-on').hidden = Boolean(data.channels.email);
      q('#telegram-link').hidden = Boolean(data.channels.telegram) || !data.ready.telegram;
    } catch (error) { /* the rest of the page still works */ }
  }

  let linkCode = '';

  async function act(work, done) {
    say('Working…');
    try {
      await work();
      say(done);
    } catch (error) {
      say(error.message);
    }
    loadChannels();
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!q('#alert-channels-card')) return;   // BLANK-5: this screen is emptied for a redesign
    load();
    loadChannels();
    q('#email-on').addEventListener('click', () => act(() => call('PUT', '/api/alerts/channels/email'), 'Alerts will be e-mailed to you.'));
    for (const channel of ['email', 'telegram']) {
      q(`#${channel}-test`).addEventListener('click', () => act(() => call('POST', `/api/alerts/channels/${channel}/test`), 'Test message sent. Check that it arrived.'));
      q(`#${channel}-off`).addEventListener('click', () => act(() => call('DELETE', `/api/alerts/channels/${channel}`), 'Stopped.'));
    }
    q('#telegram-link').addEventListener('click', () => act(async () => {
      const data = await call('POST', '/api/alerts/channels/telegram/link');
      linkCode = data.code;
      q('#telegram-bot').textContent = data.bot ? `@${data.bot}` : 'your CRQ bot';
      q('#telegram-code').textContent = data.message;
      q('#telegram-steps').hidden = false;
    }, 'Send the message below to the bot, then press "I sent it".'));
    q('#telegram-check').addEventListener('click', () => act(async () => {
      const data = await call('POST', '/api/alerts/channels/telegram/link/check', { code: linkCode });
      if (!data.linked) throw new Error('CRQ has not seen the message yet. Send it, wait a few seconds, then try again.');
      q('#telegram-steps').hidden = true;
    }, 'Telegram linked. Alerts will arrive in that chat.'));
  });
})();
